import asyncio
import json
import os
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path, PurePosixPath, PureWindowsPath

import pytest

from tutor.config import Config
from tutor.orquestador import proceso as modulo_proceso
from tutor.orquestador.eventos import FinTurno, HerramientaInicio, HerramientaResultado, TextoDelta
from tutor.orquestador.proceso import (
    ErrorProceso,
    ProcesoClaude,
    comando_claude,
    entorno_sin_api_key,
    escribir_mcp_config,
    patron_de_permiso,
)

FALSO = str(Path(__file__).resolve().parents[1] / "falsos" / "claude_falso.py")


def instalar_claude(carpeta):
    """Un archivo ejecutable con el nombre de Claude Code; no se llega a lanzar."""
    carpeta.mkdir(parents=True, exist_ok=True)
    exe = carpeta / ("claude.EXE" if sys.platform == "win32" else "claude")
    exe.write_bytes(b"")
    exe.chmod(0o755)
    return exe


@pytest.fixture(autouse=True)
def claude_instalado(tmp_path, monkeypatch):
    """Las pruebas no dependen de que Claude Code esté instalado en la computadora."""
    exe = instalar_claude(tmp_path / "instalado")
    monkeypatch.setenv("PATH", str(exe.parent), prepend=os.pathsep)
    return exe


def falso(guion, *extra):
    return [sys.executable, FALSO, "--guion", json.dumps(guion), *extra]


async def recolectar_hasta_fin(p, timeout=10):
    evs = []

    async def _leer():
        while True:
            e = await p.eventos.get()
            if e is None:
                return
            evs.append(e)
            if isinstance(e, FinTurno):
                return

    await asyncio.wait_for(_leer(), timeout)
    return evs


@pytest.fixture
async def abrir(tmp_path):
    abiertos = []

    async def _abrir(comando):
        p = ProcesoClaude(comando, cwd=tmp_path)
        abiertos.append(p)
        return p

    yield _abrir
    for p in abiertos:
        await p.cerrar()


async def test_turno_con_falso_da_texto_y_fin(abrir):
    p = await abrir(falso([[{"texto": "Hola. Mira.", "trozos": 3}]]))
    await p.iniciar()
    await p.enviar("hola")
    init = await p.esperar_init()
    assert init.api_key_source == "none"
    evs = await recolectar_hasta_fin(p)
    assert "".join(e.texto for e in evs if isinstance(e, TextoDelta)) == "Hola. Mira."
    assert evs[-1] == FinTurno(True, "success")


async def test_herramienta_emite_inicio_y_resultado(abrir):
    p = await abrir(falso([[{"herramienta": "formula", "args": {"id": "f", "latex": "x"}}, {"texto": "Listo."}]]))
    await p.iniciar()
    await p.enviar("hola")
    await p.esperar_init()
    evs = await recolectar_hasta_fin(p)
    ini = [e for e in evs if isinstance(e, HerramientaInicio)]
    assert ini and ini[0].nombre == "mcp__pizarron__formula"
    assert any(isinstance(e, HerramientaResultado) and e.tool_use_id == ini[0].id for e in evs)


async def test_api_key_rechazada_mata_proceso(abrir):
    p = await abrir(falso([], "--api-key-source", "ANTHROPIC_API_KEY"))
    await p.iniciar()
    await p.enviar("hola")
    with pytest.raises(ErrorProceso, match="suscripción"):
        await p.esperar_init()
    assert not p.vivo


async def test_interrumpir_termina_turno_y_sigue_vivo(abrir):
    p = await abrir(falso([[{"espera": 5}], [{"texto": "Sigo."}]]))
    await p.iniciar()
    await p.enviar("largo")
    await p.esperar_init()
    await asyncio.sleep(0.3)
    loop = asyncio.get_running_loop()
    t0 = loop.time()
    await p.interrumpir()
    evs = await recolectar_hasta_fin(p, timeout=5)
    assert loop.time() - t0 < 2
    assert evs[-1] == FinTurno(False, "error_during_execution")
    assert p.vivo
    await p.enviar("otro")
    evs = await recolectar_hasta_fin(p)
    assert "".join(e.texto for e in evs if isinstance(e, TextoDelta)) == "Sigo."


async def test_comando_inexistente_da_error_legible(tmp_path):
    with pytest.raises(ErrorProceso, match="No encontré Claude Code"):
        await ProcesoClaude(["no-existe-claude-xyz"], cwd=tmp_path).iniciar()


async def test_cerrar_termina_hijo(abrir):
    p = await abrir(falso([]))
    await p.iniciar()
    assert p.vivo
    await p.cerrar()
    assert not p.vivo


def test_comando_y_entorno(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "x")
    monkeypatch.setenv("ANTHROPIC_AUTH_TOKEN", "y")
    env = entorno_sin_api_key()
    assert "ANTHROPIC_API_KEY" not in env and "ANTHROPIC_AUTH_TOKEN" not in env
    c = comando_claude(Config(), Path("m.json"))
    assert "--bare" not in c and c[c.index("--setting-sources") + 1] == "project,local"
    assert c[c.index("--allowedTools") + 1] == "Task" and "--strict-mcp-config" in c
    assert c[c.index("--mcp-config") + 1] == "m.json" and c[c.index("--model") + 1] == "sonnet"


def test_busqueda_de_herramientas_apagada_y_esfuerzo_opcional(monkeypatch):
    monkeypatch.delenv("ENABLE_TOOL_SEARCH", raising=False)
    assert entorno_sin_api_key()["ENABLE_TOOL_SEARCH"] == "false"
    monkeypatch.setenv("ENABLE_TOOL_SEARCH", "auto")
    assert entorno_sin_api_key()["ENABLE_TOOL_SEARCH"] == "auto"
    assert "--effort" not in comando_claude(Config(), Path("m.json"))
    c = comando_claude(Config(esfuerzo="low"), Path("m.json"))
    assert c[c.index("--effort") + 1] == "low"


def test_comando_configurado_se_usa(monkeypatch):
    c = comando_claude(Config(comando_claude=["py", "falso.py"]), Path("m.json"))
    assert c == ["py", "falso.py"]


async def test_falso_llama_al_mcp_por_http(abrir):
    recibidos = []

    class H(BaseHTTPRequestHandler):
        def do_POST(self):
            cuerpo = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            recibidos.append(cuerpo)
            datos = json.dumps({"jsonrpc": "2.0", "id": cuerpo.get("id"), "result": {}}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(datos)))
            self.end_headers()
            self.wfile.write(datos)

        def log_message(self, *a):
            pass

    srv = HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        url = f"http://127.0.0.1:{srv.server_port}/mcp"
        p = await abrir(falso([[{"herramienta": "formula", "args": {"id": "f"}}]], "--mcp-url", url))
        await p.iniciar()
        await p.enviar("hola")
        await p.esperar_init()
        evs = await recolectar_hasta_fin(p)
    finally:
        srv.shutdown()
        srv.server_close()
    metodos = [r["method"] for r in recibidos]
    assert "initialize" in metodos and "tools/call" in metodos
    llamada = next(r for r in recibidos if r["method"] == "tools/call")
    assert llamada["params"] == {"name": "formula", "arguments": {"id": "f"}}
    assert any(isinstance(e, HerramientaResultado) for e in evs)


async def test_muerte_nada_mas_iniciar_da_error_con_detalle(tmp_path):
    cmd = [sys.executable, "-c", "import sys; sys.stderr.write('boom\n'); sys.exit(3)"]
    with pytest.raises(ErrorProceso, match="se cerró nada más iniciar"):
        await ProcesoClaude(cmd, cwd=tmp_path).iniciar()


async def test_muerte_antes_del_init(tmp_path):
    cmd = [sys.executable, "-c", "import sys; sys.stdin.readline(); sys.exit(1)"]
    p = ProcesoClaude(cmd, cwd=tmp_path)
    await p.iniciar()
    await p.enviar("hola")
    with pytest.raises(ErrorProceso, match="antes de iniciar"):
        await p.esperar_init(timeout=10)
    assert not p.vivo


async def test_timeout_del_init(abrir):
    p = await abrir(falso([]))
    await p.iniciar()  # sin mensaje, el falso no emite init
    with pytest.raises(ErrorProceso, match="a tiempo"):
        await p.esperar_init(timeout=0.5)
    assert not p.vivo


async def test_muerte_a_mitad_da_none_y_enviar_falla(abrir):
    p = await abrir(falso([[{"salir": 1}]]))
    await p.iniciar()
    await p.enviar("hola")
    await p.esperar_init()
    assert await asyncio.wait_for(p.eventos.get(), 10) is None
    await asyncio.sleep(0.2)
    assert not p.vivo
    with pytest.raises(ErrorProceso):
        await p.enviar("otro")
    await p.interrumpir()  # no hace nada


async def test_utf8_en_ambos_sentidos(abrir):
    p = await abrir(falso([[{"eco": True}, {"texto": " Sí, más ñandú."}]]))
    await p.iniciar()
    await p.enviar("¿Qué es la desviación estándar?")
    await p.esperar_init()
    evs = await recolectar_hasta_fin(p)
    assert "".join(e.texto for e in evs if isinstance(e, TextoDelta)) == (
        "¿Qué es la desviación estándar? Sí, más ñandú."
    )


URL_MCP = "http://localhost:9123/mcp-voz"


@pytest.fixture
def temporales(tmp_path, monkeypatch):
    """La carpeta temporal del sistema, aislada para contar lo que queda en ella."""
    carpeta = tmp_path / "temporales"
    carpeta.mkdir()
    monkeypatch.setattr(modulo_proceso.tempfile, "tempdir", str(carpeta))
    return carpeta


def test_mcp_config_va_en_una_carpeta_temporal_nueva_por_lanzamiento(temporales):
    uno, otro = escribir_mcp_config(URL_MCP), escribir_mcp_config(URL_MCP)
    assert uno != otro and uno.parent != otro.parent
    for ruta in (uno, otro):
        assert ruta.is_absolute() and ruta.parent.parent == temporales
        assert json.loads(ruta.read_text(encoding="utf-8")) == {
            "mcpServers": {"pizarron": {"type": "http", "url": URL_MCP}}
        }


async def test_cerrar_borra_la_mcp_config(temporales, tmp_path):
    p = ProcesoClaude(falso([]), tmp_path / "sesion", mcp_config=escribir_mcp_config(URL_MCP))
    await p.iniciar()
    assert list(temporales.iterdir())
    await p.cerrar()
    assert not list(temporales.iterdir())


async def test_si_no_arranca_tambien_borra_la_mcp_config(temporales, tmp_path):
    p = ProcesoClaude(["no-existe-claude-xyz"], tmp_path / "sesion", mcp_config=escribir_mcp_config(URL_MCP))
    with pytest.raises(ErrorProceso):
        await p.iniciar()
    assert not list(temporales.iterdir())


async def test_cerrar_no_borra_un_archivo_que_no_creo(tmp_path):
    ajeno = tmp_path / "ajena" / "mcp.json"
    ajeno.parent.mkdir()
    ajeno.write_text("{}", encoding="utf-8")
    p = ProcesoClaude(falso([]), tmp_path / "sesion", mcp_config=ajeno)
    await p.iniciar()
    await p.cerrar()
    assert ajeno.exists()


def test_al_salir_del_servidor_se_borran_las_mcp_config_pendientes(temporales):
    escribir_mcp_config(URL_MCP)
    modulo_proceso._borrar_pendientes()
    assert not list(temporales.iterdir())


def test_mcp_config_que_no_se_puede_escribir_da_error_legible(tmp_path, monkeypatch):
    monkeypatch.setattr(modulo_proceso.tempfile, "tempdir", str(tmp_path / "no-existe"))
    with pytest.raises(ErrorProceso, match="carpeta temporal"):
        escribir_mcp_config(URL_MCP)


def ajustes(comando):
    return json.loads(comando[comando.index("--settings") + 1])


def test_solo_se_permite_escribir_en_materias_clases_y_resumenes(tmp_path):
    datos = tmp_path / "mis datos (2026)"
    c = comando_claude(Config(datos=datos), Path("m.json"))
    raiz = patron_de_permiso(datos)
    assert raiz.startswith("//") and raiz.endswith("/mis datos (2026)")
    assert ajustes(c)["permissions"]["allow"] == [
        "mcp__pizarron",
        f"Edit({raiz}/materias/**)",
        f"Edit({raiz}/clases/**)",
        f"Edit({raiz}/material/**/*.resumen.md)",
    ]
    assert c[c.index("--add-dir") + 1] == str(datos)


def test_datos_relativos_se_pasan_absolutos(tmp_path, monkeypatch):
    """Claude Code corre en `sesion/`: una ruta relativa al servidor allá sería otra carpeta."""
    monkeypatch.chdir(tmp_path)
    c = comando_claude(Config(datos=Path("d")), Path("m.json"))
    assert c[c.index("--add-dir") + 1] == str(tmp_path / "d")
    assert f"Edit({patron_de_permiso(tmp_path / 'd')}/clases/**)" in ajustes(c)["permissions"]["allow"]


@pytest.mark.parametrize(
    ("ruta", "patron"),
    [
        (PureWindowsPath(r"C:\Users\ana\Mis cosas\datos"), "//c/Users/ana/Mis cosas/datos"),
        (PurePosixPath("/home/ana/mis cosas/datos"), "//home/ana/mis cosas/datos"),
        (PureWindowsPath(r"D:\[2026] cálculo\datos"), "//d/[[]2026] cálculo/datos"),
        (PurePosixPath("/home/ana/¿que?*/datos"), "//home/ana/¿que[?][*]/datos"),
        (PurePosixPath(r"/home/ana/a\b/datos"), r"//home/ana/a\\b/datos"),
    ],
)
def test_patron_de_permiso(ruta, patron):
    """Forma absoluta documentada (`//c/…`), con los comodines de la ruta tomados literales."""
    assert patron_de_permiso(ruta) == patron


def test_solo_las_herramientas_y_los_subagentes_del_tutor(monkeypatch):
    c = comando_claude(Config(), Path("m.json"))
    assert c[c.index("--tools") + 1] == "Read,Glob,Edit,Write,Agent"
    assert c[c.index("--permission-mode") + 1] == "dontAsk"
    monkeypatch.setenv("CLAUDE_AGENT_SDK_DISABLE_BUILTIN_AGENTS", "0")
    monkeypatch.setenv("CLAUDE_CODE_DISABLE_AUTO_MEMORY", "0")
    monkeypatch.setenv("CLAUDE_CODE_ADDITIONAL_DIRECTORIES_CLAUDE_MD", "1")
    env = entorno_sin_api_key()
    assert env["CLAUDE_AGENT_SDK_DISABLE_BUILTIN_AGENTS"] == "1"
    assert env["CLAUDE_CODE_DISABLE_AUTO_MEMORY"] == "1"
    assert "CLAUDE_CODE_ADDITIONAL_DIRECTORIES_CLAUDE_MD" not in env


def test_el_entorno_no_desvia_a_claude_de_la_suscripcion(monkeypatch):
    desvian = [
        "ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN",
        "CLAUDE_CODE_USE_BEDROCK", "CLAUDE_CODE_USE_MANTLE", "CLAUDE_CODE_USE_VERTEX",
        "CLAUDE_CODE_USE_FOUNDRY", "CLAUDE_CODE_USE_ANTHROPIC_AWS", "CLAUDE_CODE_USE_ANTHROPIC_GOOGLE_CLOUD",
        "ANTHROPIC_BASE_URL", "ANTHROPIC_CUSTOM_HEADERS",
        "ANTHROPIC_PROFILE", "ANTHROPIC_FEDERATION_RULE_ID", "ANTHROPIC_ORGANIZATION_ID",
        "ANTHROPIC_IDENTITY_TOKEN", "ANTHROPIC_IDENTITY_TOKEN_FILE", "ANTHROPIC_SERVICE_ACCOUNT_ID",
        "ANTHROPIC_WORKSPACE_ID",
        "CLAUDE_CODE_SIMPLE",
    ]
    # El inicio de sesión de la suscripción: el token de `claude setup-token`, la carpeta
    # donde Claude Code guarda la sesión y lo que necesita para salir a internet.
    necesarias = ["CLAUDE_CODE_OAUTH_TOKEN", "CLAUDE_CONFIG_DIR", "HTTPS_PROXY", "NODE_EXTRA_CA_CERTS", "PATH"]
    for nombre in desvian + necesarias:
        monkeypatch.setenv(nombre, "x")
    env = entorno_sin_api_key()
    assert [n for n in desvian if n in env] == []
    assert [n for n in necesarias if env.get(n) != "x"] == []


def test_claude_se_lanza_por_su_ruta_absoluta(claude_instalado):
    assert Path(comando_claude(Config(), Path("m.json"))[0]) == claude_instalado


@pytest.mark.parametrize("entrada", [None, "", ".", "absoluta", "relativa"])
def test_no_toma_un_claude_de_la_carpeta_actual(entrada, tmp_path, monkeypatch, claude_instalado):
    """Windows busca primero en la carpeta actual, y el PATH puede traerla de varias formas."""
    actual = tmp_path / "actual"
    instalar_claude(actual)
    instalar_claude(actual / "bin")
    monkeypatch.chdir(actual)
    monkeypatch.delenv("NoDefaultCurrentDirectoryInExePath", raising=False)
    primero = {"absoluta": str(actual), "relativa": "bin"}.get(entrada, entrada)
    rutas = [str(claude_instalado.parent)] if primero is None else [primero, str(claude_instalado.parent)]
    monkeypatch.setenv("PATH", os.pathsep.join(rutas))
    assert Path(comando_claude(Config(), Path("m.json"))[0]) == claude_instalado


def test_sin_claude_instalado_dice_como_instalarlo(tmp_path, monkeypatch):
    instalar_claude(tmp_path / "actual")
    monkeypatch.chdir(tmp_path / "actual")
    monkeypatch.setenv("PATH", str(tmp_path / "vacia"))
    with pytest.raises(ErrorProceso, match="No encontré Claude Code") as e:
        comando_claude(Config(), Path("m.json"))
    assert "https://code.claude.com/docs/es/setup" in str(e.value)
    # el Claude falso de las pruebas no necesita uno instalado
    assert comando_claude(Config(comando_claude=["py", "falso.py"]), Path("m.json")) == ["py", "falso.py"]


@pytest.mark.skipif(sys.platform != "win32", reason="taskkill solo existe en Windows")
async def test_taskkill_se_llama_por_su_ruta_completa(abrir, monkeypatch):
    p = await abrir(falso([]))
    await p.iniciar()
    llamadas = []
    run = subprocess.run

    def espiar(comando, **kw):
        llamadas.append(comando)
        return run(comando, **kw)

    monkeypatch.setattr(modulo_proceso.subprocess, "run", espiar)
    await p.cerrar()
    assert not p.vivo
    exe = Path(llamadas[0][0])
    assert exe.is_absolute() and exe.is_file()
    assert [x.lower() for x in exe.parts[-2:]] == ["system32", "taskkill.exe"]


solo_windows = pytest.mark.skipif(sys.platform != "win32", reason="los .cmd solo existen en Windows")


@pytest.fixture
def claude_de_npm(tmp_path, monkeypatch):
    """Un `claude.cmd` como el que genera npm, que reenvía a un programa que imprime sus argumentos."""
    npm = tmp_path / "npm"
    npm.mkdir()
    (npm / "eco.py").write_text("import json, sys; print(json.dumps(sys.argv[1:]))", encoding="utf-8")
    cmd = npm / "claude.CMD"
    cmd.write_text(
        "@ECHO off\nGOTO start\n:find_dp0\nSET dp0=%~dp0\nEXIT /b\n:start\nSETLOCAL\nCALL :find_dp0\n"
        f'"{sys.executable}" "%dp0%\\eco.py"   %*\n',
        encoding="utf-8",
    )
    monkeypatch.setenv("PATH", str(npm))
    return cmd


@solo_windows
def test_prefiere_el_exe_aunque_npm_este_antes_en_el_path(claude_de_npm, claude_instalado, monkeypatch):
    monkeypatch.setenv("PATH", os.pathsep.join([str(claude_de_npm.parent), str(claude_instalado.parent)]))
    c = comando_claude(Config(datos=Path("C:/R&D/datos")), Path("m.json"))
    assert Path(c[0]) == claude_instalado  # y a un .exe le llega cualquier ruta tal cual


@solo_windows
def test_por_el_cmd_de_npm_los_argumentos_llegan_intactos(claude_de_npm, tmp_path):
    c = comando_claude(Config(datos=tmp_path / "Mis cosas (cálculo) [2026]" / "datos"), Path("m.json"))
    assert Path(c[0]) == claude_de_npm
    salida = subprocess.run(c, capture_output=True, check=True, text=True).stdout
    assert json.loads(salida) == c[1:]


@solo_windows
@pytest.mark.parametrize("carpeta", ["a&echo INYECTADO", "con espacio & echo INYECTADO", "x%OS%", "a^b", "a!b"])
def test_por_el_cmd_de_npm_no_pasa_una_ruta_que_cmd_interpreta(claude_de_npm, tmp_path, carpeta):
    """cmd.exe cambiaría la ruta o ejecutaría una parte como otro comando."""
    with pytest.raises(ErrorProceso, match="claude.exe") as e:
        comando_claude(Config(datos=tmp_path / carpeta / "datos"), Path("m.json"))
    assert str(tmp_path / carpeta / "datos") in str(e.value)


@solo_windows
def test_por_el_cmd_de_npm_se_revisan_todos_los_argumentos(claude_de_npm, tmp_path):
    datos = tmp_path / "datos"
    for config, mcp in (
        (Config(datos=datos, modelo="sonnet&echo INYECTADO"), Path("m.json")),
        (Config(datos=datos, esfuerzo="low|more"), Path("m.json")),
        (Config(datos=datos), Path("C:/Users/R&D/Temp/mcp.json")),
    ):
        with pytest.raises(ErrorProceso, match="claude.exe"):
            comando_claude(config, mcp)
