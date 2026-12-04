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
from tutor.orquestador.eventos import Init, TextoDelta
from tutor.orquestador.fila import HubDeVoz
from tutor.orquestador.proceso import ProcesoClaude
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


def test_mcp_voz_json_apunta_al_puerto(tmp_path):
    crear_app(config=Config(puerto=9123, datos=tmp_path / "d"), motor_tts=MotorFalso())
    datos = json.loads((tmp_path / "d" / "cache" / "mcp-voz.json").read_text(encoding="utf-8"))
    assert datos == {"mcpServers": {"pizarron": {"type": "http", "url": "http://localhost:9123/mcp-voz"}}}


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
    mensajes = recibir_hasta(ws, "aviso")
    assert "turno_inicio" not in tipos(mensajes)
    assert mensajes[-1]["nivel"] == "error" and "suscripción" in mensajes[-1]["texto"]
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


# --- sin servidor: un proceso falso en memoria que no contesta a la interrupción -------------

class ProcesoSordo:
    """Contesta el primer mensaje con texto y nunca manda el `result`, ni al interrumpirlo."""

    def __init__(self):
        self.eventos = asyncio.Queue()
        self.vivo = True
        self.cerrado = False
        self.enviados = []

    async def iniciar(self):
        pass

    async def enviar(self, texto):
        self.enviados.append(texto)
        self.eventos.put_nowait(Init("s", "none"))
        self.eventos.put_nowait(TextoDelta("Hablo sin parar. "))

    async def esperar_init(self, timeout):
        return await self.eventos.get()

    async def interrumpir(self):
        pass

    async def cerrar(self):
        self.vivo = False
        self.cerrado = True


class WSFalso:
    def __init__(self):
        self.recibidos = []

    async def send_json(self, m):
        self.recibidos.append(m)


async def test_interrupcion_sin_result_mata_el_proceso_y_sigue(tmp_path):
    hub = PizarronHub()
    voz = Voz(MotorFalso())
    muletillas = Muletillas(tmp_path / "m", MotorFalso(), "v")
    procesos = []

    def fabrica():
        procesos.append(ProcesoSordo())
        return procesos[-1]

    clase = Clase(hub, HubDeVoz(hub), voz, AlmacenAudio(), muletillas, fabrica, tmp_path / "r.jsonl",
                  umbral_muletilla=10)
    ws = WSFalso()
    await hub.conectar(ws)
    await clase.conectar(ws)
    await clase.recibir(ws, {"tipo": "mensaje", "texto": "hola", "origen": "voz"})
    await asyncio.sleep(0.2)
    inicio = time.monotonic()
    await asyncio.wait_for(clase.recibir(ws, {"tipo": "interrumpir", "ultima_frase": None}), 6)
    assert 2.5 < time.monotonic() - inicio < 5  # esperó el `result` 3 s y se rindió
    assert procesos[0].cerrado
    await asyncio.wait_for(clase.recibir(ws, {"tipo": "mensaje", "texto": "otra", "origen": "voz"}), 6)
    assert len(procesos) == 2 and procesos[1].enviados == ["[Te interrumpí.]\notra"]
    tipos_ = tipos(ws.recibidos)
    assert tipos_.count("turno_inicio") == 2 and tipos_.count("turno_fin") == 1
    await clase.cerrar()
    assert procesos[1].cerrado
