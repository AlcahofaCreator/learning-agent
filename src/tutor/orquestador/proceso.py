"""Proceso de Claude Code headless (stream-json) con hilos lector y escritor."""

from __future__ import annotations

import asyncio
import atexit
import json
import os
import queue
import re
import shutil
import subprocess
import sys
import tempfile
import threading
from pathlib import Path, PurePath

from tutor.config import Config
from tutor.orquestador.eventos import Evento, Init, interpretar

ESPERA_INIT_S = 60

# Lo único que usa el tutor, además del pizarrón: `--tools` no afecta a las herramientas MCP.
HERRAMIENTAS = "Read,Glob,Edit,Write,Agent"


class ErrorProceso(Exception):
    """Error legible en español sobre el proceso de Claude Code."""


# Carpetas temporales de configuración MCP que todavía no se borran.
_mcp_pendientes: set[Path] = set()


def escribir_mcp_config(url: str) -> Path:
    """Escribe la configuración MCP de un lanzamiento de Claude Code y devuelve su ruta.

    Ese archivo decide qué servidores (y por tanto qué comandos) arranca Claude Code. Por eso
    va en una carpeta temporal privada y nueva cada vez, nunca en `datos/`, donde el tutor
    puede escribir. La borra `ProcesoClaude.cerrar()` o, si no, la salida del servidor.
    """
    contenido = {"mcpServers": {"pizarron": {"type": "http", "url": url}}}
    try:
        carpeta = Path(tempfile.mkdtemp(prefix="tutor-mcp-")).resolve()
        _mcp_pendientes.add(carpeta)
        ruta = carpeta / "mcp.json"
        ruta.write_text(json.dumps(contenido, indent=2), encoding="utf-8")
    except OSError as e:
        raise ErrorProceso(
            f"No pude preparar la conexión de Claude Code con el pizarrón en la carpeta temporal: {e}"
        ) from e
    return ruta


def _borrar_mcp_config(ruta: Path | None) -> None:
    """Borra la carpeta de `escribir_mcp_config`; cualquier otra ruta se deja como está."""
    if ruta is not None and ruta.parent in _mcp_pendientes:
        shutil.rmtree(ruta.parent, ignore_errors=True)
        if not ruta.parent.exists():  # si no se pudo, se reintenta al salir
            _mcp_pendientes.discard(ruta.parent)


@atexit.register
def _borrar_pendientes() -> None:
    while _mcp_pendientes:
        shutil.rmtree(_mcp_pendientes.pop(), ignore_errors=True)


def _pasa_por_cmd(exe: str) -> bool:
    return exe.lower().endswith((".cmd", ".bat"))


def _revisar_para_cmd(comando: list[str]) -> None:
    """Windows corre un .cmd con cmd.exe, que cambia estos caracteres o parte el comando en dos.

    No hay forma segura de escaparlos (`%` se expande incluso entre comillas), así que se rechazan.
    """
    for argumento in comando:
        if re.search(r"[&|<>^%!\r\n]", argumento):
            raise ErrorProceso(
                f"No puedo lanzar Claude Code con «{argumento}»: la versión instalada con npm no "
                "admite los caracteres & | < > ^ % !. Cambia ese nombre o instala la versión con "
                "claude.exe, como explica https://code.claude.com/docs/es/setup."
            )


def buscar_claude() -> str:
    """Ruta absoluta del Claude Code instalado.

    Se revisa el PATH carpeta por carpeta, sin las relativas ni la actual: en Windows,
    `shutil.which("claude")` empieza por la carpeta actual y lanzaría un `claude` ajeno.
    Un `claude.cmd` (el de npm en Windows) solo se usa si no hay un `claude.exe`.
    """
    actual = Path.cwd().resolve()
    de_npm = None
    for carpeta in os.environ.get("PATH", "").split(os.pathsep):
        carpeta = carpeta.strip('"')
        if not os.path.isabs(carpeta) or Path(carpeta).resolve() == actual:
            continue
        if exe := shutil.which(os.path.join(carpeta, "claude")):
            if not _pasa_por_cmd(exe):
                return exe
            de_npm = de_npm or exe
    if de_npm:
        return de_npm
    raise ErrorProceso(
        "No encontré Claude Code. Instálalo como explica https://code.claude.com/docs/es/setup, "
        "ejecuta `claude` en una terminal para iniciar sesión con tu suscripción y vuelve a "
        "arrancar el tutor desde una terminal nueva."
    )


def patron_de_permiso(ruta: PurePath) -> str:
    """La ruta absoluta como la esperan las reglas de permisos: `//c/Users/…` o `//home/…`.

    Las reglas son patrones de gitignore, así que los comodines que traiga la ruta van escapados.
    """
    texto = ruta.as_posix()
    if ruta.drive:  # C:/Users -> /c/Users
        texto = f"/{ruta.drive[0].lower()}{texto[len(ruta.drive):]}"
    return "/" + re.sub(r"[\[*?]", r"[\g<0>]", texto.replace("\\", r"\\"))


def ajustes_de_permisos(datos: Path) -> dict:
    """Permisos que dependen de dónde está `datos/`; los fijos viven en `sesion/.claude/settings.json`.

    Van por `--settings` porque Claude Code no aplica los `allow` de un proyecto cuya carpeta
    nunca se marcó como de confianza, y con `-p` no lo pregunta. Para escribir cuenta la regla
    `Edit(ruta)`, también con la herramienta Write; una regla `Write(ruta)` no hace nada.
    """
    permitir = ["mcp__pizarron"]
    for raiz in dict.fromkeys(patron_de_permiso(r) for r in (datos, datos.resolve())):
        permitir += [
            f"Edit({raiz}/materias/**)",
            f"Edit({raiz}/clases/**)",
            f"Edit({raiz}/material/**/*.resumen.md)",
        ]
    return {"permissions": {"allow": permitir}}


def comando_claude(config: Config, mcp_config: Path) -> list[str]:
    if config.comando_claude:
        return list(config.comando_claude)
    datos = Path(os.path.abspath(config.datos))  # Claude Code corre en otra carpeta
    comando = [
        buscar_claude(), "-p",
        "--input-format", "stream-json",
        "--output-format", "stream-json",
        "--verbose",
        "--include-partial-messages",
        "--setting-sources", "project,local",
        "--model", config.modelo,
        "--strict-mcp-config",
        "--mcp-config", str(mcp_config),
        "--settings", json.dumps(ajustes_de_permisos(datos)),
        "--add-dir", str(datos),
        "--permission-mode", "dontAsk",  # lo que no está permitido se niega
        "--tools", HERRAMIENTAS,
        "--allowedTools", "Task",
    ]
    if config.esfuerzo:
        comando += ["--effort", config.esfuerzo]
    if _pasa_por_cmd(comando[0]):
        _revisar_para_cmd([str(datos), *comando])  # `datos` primero: se entiende mejor que el JSON
    return comando


# Variables que harían que Claude Code use otra cuenta, otro proveedor u otro servidor en vez
# de la sesión de la suscripción. CLAUDE_CODE_OAUTH_TOKEN se queda: es de la suscripción.
DESVIAN_DE_LA_SUSCRIPCION = (
    "ANTHROPIC_API_KEY",
    "ANTHROPIC_AUTH_TOKEN",
    # Otros proveedores
    "CLAUDE_CODE_USE_BEDROCK",
    "CLAUDE_CODE_USE_MANTLE",
    "CLAUDE_CODE_USE_VERTEX",
    "CLAUDE_CODE_USE_FOUNDRY",
    "CLAUDE_CODE_USE_ANTHROPIC_AWS",
    "CLAUDE_CODE_USE_ANTHROPIC_GOOGLE_CLOUD",
    # Otro servidor o credenciales en los encabezados
    "ANTHROPIC_BASE_URL",
    "ANTHROPIC_CUSTOM_HEADERS",
    # Perfiles y federación de identidad: van antes que la sesión de /login
    "ANTHROPIC_PROFILE",
    "ANTHROPIC_FEDERATION_RULE_ID",
    "ANTHROPIC_ORGANIZATION_ID",
    "ANTHROPIC_IDENTITY_TOKEN",
    "ANTHROPIC_IDENTITY_TOKEN_FILE",
    "ANTHROPIC_SERVICE_ACCOUNT_ID",
    "ANTHROPIC_WORKSPACE_ID",
    # Modo mínimo (--bare): no lee la sesión de la suscripción
    "CLAUDE_CODE_SIMPLE",
)


def entorno_sin_api_key() -> dict[str, str]:
    env = dict(os.environ)
    for k in DESVIAN_DE_LA_SUSCRIPCION:
        env.pop(k, None)
    # Las herramientas del pizarrón se cargan desde el inicio: sin el viaje extra de
    # ToolSearch antes de cada dibujo (se puede sobreescribir desde el entorno).
    env.setdefault("ENABLE_TOOL_SEARCH", "false")
    # Solo los subagentes de sesion/.claude/agents, sin memoria entre clases y sin tomar
    # instrucciones de un CLAUDE.md que aparezca en datos/.
    env["CLAUDE_AGENT_SDK_DISABLE_BUILTIN_AGENTS"] = "1"
    env["CLAUDE_CODE_DISABLE_AUTO_MEMORY"] = "1"
    env.pop("CLAUDE_CODE_ADDITIONAL_DIRECTORIES_CLAUDE_MD", None)
    return env


class ProcesoClaude:
    def __init__(self, comando: list[str], cwd: Path, *, mcp_config: Path | None = None):
        """`mcp_config`: el archivo de `escribir_mcp_config`, que se borra al cerrar."""
        self._comando = comando
        self._cwd = Path(cwd)
        self._mcp_config = mcp_config
        self._proc: subprocess.Popen | None = None
        self._salida: queue.Queue[str | None] = queue.Queue()
        self._hilos: list[threading.Thread] = []
        self._stderr: list[str] = []
        self._loop: asyncio.AbstractEventLoop | None = None
        self._contador = 0
        self.eventos: asyncio.Queue[Evento | None] = asyncio.Queue()

    @property
    def vivo(self) -> bool:
        return self._proc is not None and self._proc.poll() is None

    def _publicar(self, ev: Evento | None) -> None:
        try:
            self._loop.call_soon_threadsafe(self.eventos.put_nowait, ev)  # type: ignore[union-attr]
        except RuntimeError:  # el loop ya se cerró
            pass

    def _lector(self) -> None:
        try:
            for linea in self._proc.stdout:  # type: ignore[union-attr]
                ev = interpretar(linea.strip())
                if ev is not None:
                    self._publicar(ev)
        except (ValueError, OSError):
            pass
        self._publicar(None)

    def _lector_stderr(self) -> None:
        try:
            for linea in self._proc.stderr:  # type: ignore[union-attr]
                self._stderr.append(linea.rstrip())
                del self._stderr[:-20]
        except (ValueError, OSError):
            pass

    def _escritor(self) -> None:
        stdin = self._proc.stdin  # type: ignore[union-attr]
        while True:
            linea = self._salida.get()
            if linea is None:
                break
            try:
                stdin.buffer.write(linea.encode("utf-8"))  # bytes: no traduce LF a CRLF
                stdin.buffer.flush()
            except (ValueError, OSError):
                break
        try:
            stdin.close()
        except (ValueError, OSError):
            pass

    async def iniciar(self, espera_vivo: float = 1.0) -> None:
        """Lanza el proceso y confirma que sigue vivo tras `espera_vivo` s.

        Claude Code no emite nada (ni `system/init`) hasta recibir el primer mensaje
        `user`; por eso el `Init` se espera aparte con `esperar_init()`.
        """
        self._loop = asyncio.get_running_loop()
        self._cwd.mkdir(parents=True, exist_ok=True)
        try:
            self._proc = subprocess.Popen(
                self._comando, cwd=self._cwd, env=entorno_sin_api_key(),
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                text=True, encoding="utf-8", errors="replace", bufsize=1,
            )
        except OSError as e:
            _borrar_mcp_config(self._mcp_config)
            raise ErrorProceso(
                "No encontré Claude Code. Instálalo e inicia sesión con tu suscripción "
                f"(comando: {self._comando[0]})."
            ) from e
        for destino in (self._lector, self._lector_stderr, self._escritor):
            h = threading.Thread(target=destino, daemon=True)
            h.start()
            self._hilos.append(h)
        limite = self._loop.time() + espera_vivo
        while self._loop.time() < limite:
            if not self.vivo:
                break
            await asyncio.sleep(0.05)
        if not self.vivo:
            await asyncio.sleep(0.1)  # deja que el hilo de stderr termine de leer
            detalle = f" Detalle: {self._stderr[-1]}" if self._stderr else ""
            await self.cerrar()
            raise ErrorProceso(f"Claude Code se cerró nada más iniciar.{detalle}")

    async def esperar_init(self, timeout: float = 60.0) -> Init:
        """Espera el primer `Init` (llega tras el primer `enviar`) y lo consume.

        Los eventos anteriores al `Init`, si los hubiera, se descartan. Si el proceso
        muere o se agota el tiempo, lanza ErrorProceso; si `api_key_source != "none"`,
        mata el proceso y lanza ErrorProceso.
        """
        try:
            init = await asyncio.wait_for(self._esperar_init(), timeout)
        except asyncio.TimeoutError:
            await self.cerrar()
            raise ErrorProceso("Claude Code no respondió a tiempo al iniciar.") from None
        except ErrorProceso:
            await self.cerrar()
            raise
        if init.api_key_source != "none":
            await self.cerrar()
            raise ErrorProceso(
                "Claude Code intentó usar una API key en lugar de tu suscripción. "
                "Cerré el proceso para no gastar crédito de API; revisa tu sesión de Claude Code."
            )
        return init

    async def _esperar_init(self) -> Init:
        while True:
            ev = await self.eventos.get()
            if ev is None:
                detalle = f" Detalle: {self._stderr[-1]}" if self._stderr else ""
                raise ErrorProceso(f"Claude Code se cerró antes de iniciar.{detalle}")
            if isinstance(ev, Init):
                return ev

    def _escribir(self, obj: dict) -> None:
        self._salida.put(json.dumps(obj) + "\n")  # en ASCII, por si el texto trae un carácter incompleto

    async def enviar(self, texto: str) -> None:
        if not self.vivo:
            raise ErrorProceso("Claude Code ya no está en ejecución; no puedo enviarle el mensaje.")
        self._escribir({"type": "user", "message": {"role": "user", "content": [{"type": "text", "text": texto}]}})

    async def interrumpir(self) -> None:
        """Pide interrumpir el turno actual. Sin proceso vivo no hace nada."""
        if not self.vivo:
            return
        self._contador += 1
        self._escribir({"type": "control_request", "request_id": f"int-{self._contador}",
                        "request": {"subtype": "interrupt"}})

    def _matar(self) -> None:
        proc = self._proc
        if proc is None or proc.poll() is not None:
            return
        if sys.platform == "win32":  # mata también a los nietos (servidor MCP, node)
            taskkill = Path(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "taskkill.exe")
            try:
                subprocess.run([str(taskkill), "/T", "/F", "/PID", str(proc.pid)],
                               capture_output=True, check=False, timeout=10)
            except (subprocess.TimeoutExpired, OSError):
                proc.kill()
        else:
            proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=5)

    def _cerrar_sync(self) -> None:
        proc = self._proc
        if proc is None:
            _borrar_mcp_config(self._mcp_config)
            return
        self._salida.put(None)
        self._matar()
        for h in self._hilos:
            h.join(timeout=5)
        if not any(h.is_alive() for h in self._hilos):
            for f in (proc.stdout, proc.stderr):
                try:
                    f.close()  # type: ignore[union-attr]
                except (ValueError, OSError):
                    pass
        self._hilos.clear()
        _borrar_mcp_config(self._mcp_config)

    async def cerrar(self) -> None:
        await asyncio.to_thread(self._cerrar_sync)
