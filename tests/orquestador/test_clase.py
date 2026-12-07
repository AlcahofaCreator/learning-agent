"""Integración de la Clase: uvicorn real en un hilo, Claude falso por HTTP/MCP y un cliente WebSocket.

Cada espera tiene tope, así que ningún test puede colgarse.
"""

import asyncio
import contextlib
import json
import socket
import sys
import threading
import time
from pathlib import Path

import pytest
import uvicorn
from websockets.sync.client import connect

from tutor.app import crear_app
from tutor.config import Config
from tutor.orquestador.clase import Clase
from tutor.orquestador.eventos import FinTurno, HerramientaInicio, HerramientaResultado, Init, Limite, TextoDelta
from tutor.orquestador.fila import HubDeVoz
from tutor.orquestador.proceso import ErrorProceso, ProcesoClaude
from tutor.pizarron.hub import PizarronHub
from tutor.voz.muletillas import Muletillas
from tutor.voz.tts import AlmacenAudio, Voz

FALSO = str(Path(__file__).resolve().parents[1] / "falsos" / "claude_falso.py")
TOPE = 15.0


class MotorFalso:
    """Instantáneo, salvo las frases con «lenta», que tardan 5 s."""

    async def sintetizar(self, texto: str) -> bytes:
        if "lenta" in texto:
            await asyncio.sleep(5)
        return b"mp3-falso"


def puerto_libre() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Servidor:
    def __init__(self, tmp_path: Path, guiones: list, api_key_source: str, umbral: float) -> None:
        self.puerto = puerto_libre()
        self.datos = tmp_path / "datos"
        url_mcp = f"http://127.0.0.1:{self.puerto}/mcp-voz"
        self.restantes = list(guiones)  # un guion por proceso que se abra

        def fabrica() -> ProcesoClaude:
            guion = self.restantes.pop(0) if self.restantes else []
            comando = [sys.executable, FALSO, "--guion", json.dumps(guion),
                       "--api-key-source", api_key_source, "--mcp-url", url_mcp]
            return ProcesoClaude(comando, tmp_path / "sesion")

        config = Config(puerto=self.puerto, datos=self.datos, carpeta_sesion=tmp_path / "sesion")
        self.app = crear_app(config=config, motor_tts=MotorFalso(), fabrica_proceso=fabrica)
        self.app.state.clase.umbral_muletilla = umbral
        self.servidor = uvicorn.Server(
            uvicorn.Config(self.app, host="127.0.0.1", port=self.puerto, log_level="warning")
        )
        self.hilo = threading.Thread(target=self.servidor.run, daemon=True)
        self.hilo.start()
        limite = time.monotonic() + TOPE
        while not self.servidor.started:
            assert time.monotonic() < limite, "uvicorn no arrancó"
            time.sleep(0.02)
        self.clientes = contextlib.ExitStack()

    def cliente(self):
        """Conecta una pestaña y descarta lo inicial (snapshot, historial, sesión)."""
        ws = self.conectar()
        assert [recibir(ws)["tipo"] for _ in range(3)] == ["snapshot", "historial", "sesion"]
        return ws

    def conectar(self):
        return self.clientes.enter_context(connect(f"ws://127.0.0.1:{self.puerto}/ws", open_timeout=TOPE))

    def cerrar(self) -> None:
        self.clientes.close()
        self.servidor.should_exit = True
        self.hilo.join(TOPE)
        assert not self.hilo.is_alive(), "uvicorn no se detuvo"


@pytest.fixture
def servidor(tmp_path):
    abiertos = []

    def abrir(guiones, *, api_key_source="none", umbral=10.0) -> Servidor:
        s = Servidor(tmp_path, guiones, api_key_source, umbral)
        abiertos.append(s)
        return s

    yield abrir
    for s in abiertos:
        s.cerrar()


def recibir(ws, tope: float = TOPE) -> dict:
    return json.loads(ws.recv(timeout=tope))


def recibir_hasta(ws, condicion, tope: float = TOPE) -> list[dict]:
    """Mensajes hasta el primero que cumple `condicion` (un tipo o una función), incluido."""
    cumple = (lambda m: m["tipo"] == condicion) if isinstance(condicion, str) else condicion
    mensajes = []
    limite = time.monotonic() + tope
    while True:
        restante = limite - time.monotonic()
        try:
            m = recibir(ws, max(restante, 0.01))
        except TimeoutError:
            raise AssertionError(f"no llegó lo esperado; llegaron: {mensajes}") from None
        mensajes.append(m)
        if cumple(m):
            return mensajes


def mandar(ws, datos) -> None:
    ws.send(datos if isinstance(datos, str) else json.dumps(datos))


def tipos(mensajes) -> list[str]:
    return [m["tipo"] for m in mensajes]


FORMULA = {"herramienta": "formula", "args": {"id": "f1", "latex": "x^2"}}


def test_turno_completo_por_ws(servidor):
    s = servidor([[[{"texto": "Mira esta fórmula.", "trozos": 3}, FORMULA, {"texto": "Es una parábola."}]]])
    ws = s.cliente()
    mandar(ws, "esto no es json")
    mandar(ws, {"tipo": "desconocido"})
    mandar(ws, {"tipo": "mensaje", "texto": "   ", "origen": "texto"})
    mandar(ws, {"tipo": "mensaje", "texto": "hola", "origen": "voz"})
    mensajes = recibir_hasta(ws, "turno_fin")
    assert tipos(mensajes) == [
        "historial_agregar", "sesion", "turno_inicio", "frase", "dibujo", "frase", "historial_agregar", "turno_fin",
    ]
    assert mensajes[0]["entrada"] == {"quien": "tu", "texto": "hola"}
    assert isinstance(mensajes[1]["inicio"], float)
    assert mensajes[2]["turno"] == 1
    assert mensajes[3]["texto"] == "Mira esta fórmula." and mensajes[3]["audio"].startswith("/audio/")
    assert mensajes[4]["mensaje"]["tipo"] == "elemento"
    assert mensajes[6]["entrada"] == {"quien": "tutor", "texto": "Mira esta fórmula. Es una parábola."}
    assert mensajes[7] == {"tipo": "turno_fin", "turno": 1, "interrumpido": False}
    # una pestaña nueva recibe el historial completo
    ws2 = s.conectar()
    iniciales = [recibir(ws2) for _ in range(3)]
    assert iniciales[0]["elementos"][0]["id"] == "f1"
    assert [e["quien"] for e in iniciales[1]["entradas"]] == ["tu", "tutor"]
    assert iniciales[2]["inicio"] == mensajes[1]["inicio"]


async def test_cada_lanzamiento_escribe_su_configuracion_mcp_fuera_de_los_datos(tmp_path, monkeypatch):
    rutas = []

    def comando(config, mcp_config):
        rutas.append(mcp_config)
        return ["claude"]

    monkeypatch.setattr("tutor.app.comando_claude", comando)
    app = crear_app(config=Config(puerto=9123, datos=tmp_path / "d"), motor_tts=MotorFalso())
    assert not (tmp_path / "d" / "cache" / "mcp-voz.json").exists()
    procesos = []
    for _ in range(2):
        procesos.append(app.state.clase._fabrica())
        datos = json.loads(rutas[-1].read_text(encoding="utf-8"))
        assert datos == {"mcpServers": {"pizarron": {"type": "http", "url": "http://localhost:9123/mcp-voz"}}}
        assert not rutas[-1].is_relative_to((tmp_path / "d").resolve())
        rutas[-1].write_text("{}", encoding="utf-8")  # lo que le pase no llega al siguiente lanzamiento
    assert rutas[0] != rutas[1]
    for proceso in procesos:
        await proceso.cerrar()
    assert not any(ruta.exists() for ruta in rutas)


def test_turno_con_error_sin_frases_avisa(servidor):
    s = servidor([[[{"error": "error_during_execution"}]]])
    ws = s.cliente()
    mandar(ws, {"tipo": "mensaje", "texto": "hola", "origen": "texto"})
    mensajes = recibir_hasta(ws, "turno_fin")
    avisos = [m for m in mensajes if m["tipo"] == "aviso"]
    assert avisos == [{"tipo": "aviso", "nivel": "error",
                       "texto": "El tutor tuvo un problema al responder; vuelve a intentarlo."}]
    assert mensajes[-1]["interrumpido"] is False


def test_turno_con_error_pero_con_frases_no_avisa(servidor):
    s = servidor([[[{"texto": "Algo dije."}, {"error": "error_during_execution"}]]])
    ws = s.cliente()
    mandar(ws, {"tipo": "mensaje", "texto": "hola", "origen": "texto"})
    assert "aviso" not in tipos(recibir_hasta(ws, "turno_fin"))


def test_muletilla_si_tarda(servidor):
    s = servidor([[[{"espera": 1.0}, {"texto": "Listo, ya lo tengo."}]]], umbral=0.2)
    ws = s.cliente()
    mandar(ws, {"tipo": "mensaje", "texto": "hola", "origen": "voz"})
    mensajes = recibir_hasta(ws, "turno_fin")
    t = tipos(mensajes)
    assert "muletilla" in t and t.index("muletilla") < t.index("frase")
    assert 1 <= t.count("muletilla") <= 2
    muletilla = mensajes[t.index("muletilla")]
    assert muletilla["turno"] == 1 and muletilla["audio"].startswith("/muletillas/") and muletilla["texto"]


def test_mensaje_durante_turno_interrumpe_y_no_mezcla(servidor):
    s = servidor([[
        [{"texto": "Empiezo el turno uno. "}, {"espera": 3}, {"texto": "Esto no debe salir. "}],
        [{"texto": "Respuesta del turno dos."}],
    ]])
    ws = s.cliente()
    mandar(ws, {"tipo": "mensaje", "texto": "hola", "origen": "voz"})
    recibir_hasta(ws, "frase")
    mandar(ws, {"tipo": "mensaje", "texto": "otra cosa", "origen": "texto"})
    mensajes = recibir_hasta(ws, lambda m: m["tipo"] == "turno_fin" and m["turno"] == 2)
    t = tipos(mensajes)
    fin1 = next(i for i, m in enumerate(mensajes) if m["tipo"] == "turno_fin" and m["turno"] == 1)
    inicio2 = next(i for i, m in enumerate(mensajes) if m["tipo"] == "turno_inicio" and m["turno"] == 2)
    assert mensajes[fin1]["interrumpido"] is True
    assert fin1 < inicio2
    assert not any(m.get("turno") == 1 for m in mensajes[fin1 + 1:])
    assert "Esto no debe salir." not in json.dumps(mensajes, ensure_ascii=False)
    frases2 = [m["texto"] for m in mensajes if m["tipo"] == "frase" and m["turno"] == 2]
    assert frases2 == ["Respuesta del turno dos."]
    assert t[-1] == "turno_fin" and mensajes[-1]["interrumpido"] is False


def test_interrumpir_aplica_dibujos_y_deja_nota(servidor):
    s = servidor([[
        [{"texto": "Esta frase es lenta. "}, FORMULA, {"espera": 3}],
        [{"eco": True}],
    ]])
    ws = s.cliente()
    mandar(ws, {"tipo": "mensaje", "texto": "hola", "origen": "voz"})
    recibir_hasta(ws, "turno_inicio")
    # espera a que el dibujo esté en la fila (el hub ya lo tiene en su estado), detrás de la frase lenta
    limite = time.monotonic() + TOPE
    while not s.app.state.hub.snapshot()["elementos"]:
        assert time.monotonic() < limite, "el dibujo nunca llegó al hub"
        time.sleep(0.05)
    mandar(ws, {"tipo": "interrumpir", "ultima_frase": "Hola de prueba"})
    mensajes = recibir_hasta(ws, "turno_fin")
    assert tipos(mensajes) == ["elemento", "turno_fin"]  # la frase lenta nunca sale; el dibujo sí
    assert mensajes[0]["elemento"]["id"] == "f1" and "seq" in mensajes[0]
    assert mensajes[1] == {"tipo": "turno_fin", "turno": 1, "interrumpido": True}
    mandar(ws, {"tipo": "mensaje", "texto": "sigue", "origen": "voz"})
    mensajes = recibir_hasta(ws, "turno_fin")
    tutor = [m["entrada"]["texto"] for m in mensajes
             if m["tipo"] == "historial_agregar" and m["entrada"]["quien"] == "tutor"]
    assert tutor == ["[Te interrumpí. Alcanzaste a decir: «Hola de prueba»] sigue"]


def test_api_key_no_suscripcion_avisa(servidor):
    s = servidor([[[{"texto": "No debería contestar."}]]], api_key_source="ANTHROPIC_API_KEY")
    ws = s.cliente()
    mandar(ws, {"tipo": "mensaje", "texto": "hola", "origen": "voz"})
    mensajes = recibir_hasta(ws, "turno_fin")
    # El turno se anuncia antes del init (para que pueda sonar una muletilla) y termina limpio.
    assert tipos(mensajes) == ["historial_agregar", "sesion", "turno_inicio", "aviso", "turno_fin"]
    assert mensajes[3]["nivel"] == "error" and "suscripción" in mensajes[3]["texto"]
    assert mensajes[4] == {"tipo": "turno_fin", "turno": 1, "interrumpido": False}
    with pytest.raises(TimeoutError):  # no llega nada más
        ws.recv(timeout=0.5)


def test_proceso_muerto_avisa_y_reabre(servidor):
    s = servidor([
        [[{"texto": "Empiezo a explicar. "}, {"salir": 1}]],
        [[{"texto": "Proceso nuevo responde."}]],
    ])
    ws = s.cliente()
    mandar(ws, {"tipo": "mensaje", "texto": "hola", "origen": "voz"})
    mensajes = recibir_hasta(ws, "turno_fin")
    avisos = [m for m in mensajes if m["tipo"] == "aviso"]
    assert len(avisos) == 1 and "se desconectó" in avisos[0]["texto"]
    assert mensajes[-1]["interrumpido"] is False
    mandar(ws, {"tipo": "mensaje", "texto": "¿sigues?", "origen": "texto"})
    mensajes = recibir_hasta(ws, "turno_fin")
    assert "aviso" not in tipos(mensajes)  # ya se avisó de la sesión nueva al morir
    assert [m["texto"] for m in mensajes if m["tipo"] == "frase"] == ["Proceso nuevo responde."]
    assert mensajes[-1] == {"tipo": "turno_fin", "turno": 2, "interrumpido": False}
    assert s.restantes == []  # se abrieron los dos procesos


def test_registro_escribe_linea(servidor):
    s = servidor([[[{"texto": "Hola, va."}]]])
    ws = s.cliente()
    mandar(ws, {"tipo": "mensaje", "texto": "hola", "origen": "voz"})
    recibir_hasta(ws, "turno_fin")
    lineas = (s.datos / "registros" / "voz.jsonl").read_text(encoding="utf-8").splitlines()
    assert len(lineas) == 1
    reg = json.loads(lineas[0])
    assert set(reg) == {"turno", "t_primer_texto", "t_primer_audio", "t_primera_muletilla",
                        "duracion", "interrumpido", "fallos_tts"}
    assert reg["turno"] == 1 and reg["interrumpido"] is False and reg["fallos_tts"] == 0
    assert reg["t_primera_muletilla"] is None
    assert 0 < reg["t_primer_texto"] <= reg["t_primer_audio"] <= reg["duracion"]


# --- sin servidor: un proceso falso en memoria ------------------------------------------------

class ProcesoEnMemoria:
    """Cada `enviar` emite Init y los eventos del siguiente turno; sin FinTurno, el turno no acaba
    nunca (ni al interrumpirlo)."""

    retraso_init = 0.0

    def __init__(self, turnos):
        self.turnos = list(turnos)
        self.eventos = asyncio.Queue()
        self.vivo = True
        self.cerrado = False
        self.enviados = []

    async def iniciar(self):
        pass

    async def enviar(self, texto):
        self.enviados.append(texto)
        self.eventos.put_nowait(Init("s", "none"))
        for ev in self.turnos.pop(0) if self.turnos else []:
            self.eventos.put_nowait(ev)

    async def esperar_init(self, timeout):
        await asyncio.sleep(self.retraso_init)
        return await self.eventos.get()

    async def interrumpir(self):
        pass

    async def cerrar(self):
        self.vivo = False
        self.cerrado = True


class WSFalso:
    def __init__(self):
        self.recibidos = []

    async def send_text(self, t):
        self.recibidos.append(json.loads(t))


SORDO = [TextoDelta("Hablo sin parar. ")]
NORMAL = [TextoDelta("Va. "), FinTurno(True, "success")]


@pytest.fixture
async def en_memoria(tmp_path):
    """(clase, ws, procesos, abrir): `abrir(*turnos_por_proceso)` fija lo que contesta cada proceso."""
    hub = PizarronHub()
    planes, procesos = [], []

    def fabrica():
        procesos.append(ProcesoEnMemoria(planes.pop(0) if planes else []))
        return procesos[-1]

    clase = Clase(hub, HubDeVoz(hub), Voz(MotorFalso()), AlmacenAudio(),
                  Muletillas(tmp_path / "m", MotorFalso(), "v"), fabrica, tmp_path / "r.jsonl",
                  umbral_muletilla=10)
    ws = WSFalso()
    await hub.conectar(ws)
    await clase.conectar(ws)
    def abrir(*turnos_por_proceso):
        planes.extend(turnos_por_proceso)

    yield clase, ws, procesos, abrir
    await clase.cerrar()


async def mensaje(clase, ws, texto):
    await asyncio.wait_for(clase.recibir(ws, {"tipo": "mensaje", "texto": texto, "origen": "voz"}), 6)


async def esperar_tipo(ws, tipo, cuantos=1):
    async def _esperar():
        while tipos(ws.recibidos).count(tipo) < cuantos:
            await asyncio.sleep(0.01)
    await asyncio.wait_for(_esperar(), 5)


def avisos(ws, nivel):
    return [m["texto"] for m in ws.recibidos if m["tipo"] == "aviso" and m["nivel"] == nivel]


async def test_interrupcion_sin_result_mata_el_proceso_avisa_y_sigue(en_memoria):
    clase, ws, procesos, abrir = en_memoria
    abrir([SORDO], [SORDO])
    await mensaje(clase, ws, "hola")
    await asyncio.sleep(0.2)
    inicio = time.monotonic()
    await asyncio.wait_for(clase.recibir(ws, {"tipo": "interrumpir", "ultima_frase": "Hablo"}), 6)
    assert 2.5 < time.monotonic() - inicio < 5  # esperó el `result` 3 s y se rindió
    assert procesos[0].cerrado
    await mensaje(clase, ws, "otra")
    # sesión nueva: se avisa una vez y la nota de la interrupción no se le manda a quien no la entiende
    assert len(procesos) == 2 and procesos[1].enviados == ["otra"]
    assert len(avisos(ws, "info")) == 1 and "sesión nueva" in avisos(ws, "info")[0]
    t = tipos(ws.recibidos)
    assert t.count("turno_inicio") == 2 and t.count("turno_fin") == 1


async def test_la_ultima_frase_se_recorta_antes_de_llegar_a_claude(en_memoria):
    clase, ws, procesos, abrir = en_memoria
    abrir([NORMAL, NORMAL])
    await mensaje(clase, ws, "uno")
    await esperar_tipo(ws, "turno_fin")
    await clase.recibir(ws, {"tipo": "interrumpir", "ultima_frase": "  " + "a" * 500 + "b" * 5000})
    await mensaje(clase, ws, "dos")
    assert procesos[0].enviados[1] == f"[Te interrumpí. Alcanzaste a decir: «{'a' * 500}»]\ndos"


async def test_si_no_se_puede_preparar_el_proceso_avisa_y_el_siguiente_mensaje_reintenta(en_memoria, monkeypatch):
    clase, ws, procesos, abrir = en_memoria
    abrir([NORMAL])

    def fabrica_rota():
        raise ErrorProceso("No pude preparar Claude Code.")

    with monkeypatch.context() as m:
        m.setattr(clase, "_fabrica", fabrica_rota)
        await mensaje(clase, ws, "uno")
    assert avisos(ws, "error") == ["No pude preparar Claude Code."]
    await mensaje(clase, ws, "dos")
    await esperar_tipo(ws, "turno_fin")
    assert procesos[0].enviados == ["dos"]


async def test_proceso_muerto_entre_turnos_avisa_sesion_nueva(en_memoria):
    clase, ws, procesos, abrir = en_memoria
    abrir([NORMAL, NORMAL], [NORMAL])
    await mensaje(clase, ws, "uno")
    await esperar_tipo(ws, "turno_fin")
    await mensaje(clase, ws, "dos")
    await esperar_tipo(ws, "turno_fin", 2)
    assert avisos(ws, "info") == [] and len(procesos) == 1  # mismo proceso, sin aviso
    await clase.recibir(ws, {"tipo": "interrumpir", "ultima_frase": "Va."})  # deja nota pendiente
    procesos[0].vivo = False
    await mensaje(clase, ws, "tres")
    await esperar_tipo(ws, "turno_fin", 3)
    assert len(procesos) == 2 and procesos[1].enviados == ["tres"]
    assert len(avisos(ws, "info")) == 1 and "no recuerda" in avisos(ws, "info")[0]


async def test_limite_vacio_no_avisa_y_rechazado_si(en_memoria):
    clase, ws, procesos, abrir = en_memoria
    abrir([[Limite("", None), Limite("allowed_warning", 1), Limite("rejected", 1_900_000_000),
            FinTurno(True, "success")]])
    await mensaje(clase, ws, "hola")
    await esperar_tipo(ws, "turno_fin")
    errores = avisos(ws, "error")
    assert len(errores) == 1 and "límite" in errores[0] and "se reinicia a las" in errores[0]


async def test_resultados_en_paralelo_terminan_todas_las_herramientas(en_memoria):
    clase, ws, procesos, abrir = en_memoria
    abrir([[HerramientaInicio("a", "mcp__pizarron__calcular"), HerramientaInicio("b", "mcp__pizarron__formula"),
            HerramientaResultado("a", ("a", "b")), TextoDelta("Listo. ")]])
    await mensaje(clase, ws, "hola")
    turno = clase._turno
    await esperar_tipo(ws, "frase")  # la frase sale después de procesar el resultado
    assert turno.trabajando == set() and not turno.fila._pendientes


async def test_lector_siempre_manda_turno_fin(en_memoria, monkeypatch):
    """Si algo del final del lector lanza, el turno igual termina con `turno_fin`."""
    clase, ws, procesos, abrir = en_memoria
    abrir([[TextoDelta("Hola. ")]])  # sin FinTurno: el proceso "muere" a media respuesta
    await mensaje(clase, ws, "hola")

    async def descartar_que_falla(proceso):
        raise RuntimeError("falla al cerrar")

    monkeypatch.setattr(clase, "_descartar", descartar_que_falla)
    procesos[0].eventos.put_nowait(None)
    await esperar_tipo(ws, "turno_fin")
    monkeypatch.undo()  # antes del cierre de la fixture


async def test_arranque_en_frio_suena_muletilla_mientras_llega_el_init(en_memoria, monkeypatch):
    clase, ws, procesos, abrir = en_memoria
    await clase._muletillas.preparar()
    clase.umbral_muletilla = 0.2
    monkeypatch.setattr(ProcesoEnMemoria, "retraso_init", 0.8)
    abrir([NORMAL])
    await mensaje(clase, ws, "hola")  # vuelve tras el init
    t = tipos(ws.recibidos)
    assert t.index("turno_inicio") < t.index("muletilla")  # sonó antes de que llegara el init
    await esperar_tipo(ws, "turno_fin")
