import asyncio
import gc
import warnings

from fastapi.testclient import TestClient

from tutor.app import crear_app
from tutor.orquestador.fila import DIBUJOS, FilaTurno, HubDeVoz
from tutor.pizarron.hub import PizarronHub
from tutor.pizarron.modelos import ElementoFormula
from tutor.voz.tts import AlmacenAudio, Voz


class MotorRetardado:
    def __init__(self, retardos):
        self.retardos = list(retardos)

    async def sintetizar(self, texto):
        await asyncio.sleep(self.retardos.pop(0) if self.retardos else 0)
        return texto.encode()


class MotorQueExplota:
    async def sintetizar(self, texto):
        raise RuntimeError("no debería escapar")


class VozQueExplota(Voz):
    async def sintetizar(self, texto):
        raise RuntimeError("falla inesperada")


def montar(retardos=(), espera=2.0, voz=None):
    enviados, otros = [], []

    async def enviar(m):
        enviados.append(m)

    async def difundir_otros(m):
        otros.append(m)

    fila = FilaTurno(1, voz or Voz(MotorRetardado(retardos)), AlmacenAudio(), enviar, difundir_otros, espera)
    hub_voz = HubDeVoz(PizarronHub())
    hub_voz.fila = fila
    return fila, hub_voz, enviados, otros


def formula():
    return ElementoFormula(id="f", latex="x")


def test_dibujos_conocidos():
    assert "mcp__pizarron__formula" in DIBUJOS and "mcp__pizarron__limpiar" in DIBUJOS


async def test_orden_frase_dibujo_frase():
    fila, hub_voz, enviados, otros = montar([0.2, 0.0])
    fila.agregar_frase("Uno.")
    fila.herramienta_vista()
    await hub_voz.poner(formula())
    fila.agregar_frase("Dos.")
    await fila.cerrar()
    assert [m["tipo"] for m in enviados] == ["frase", "dibujo", "frase"]
    assert otros[0]["tipo"] == "elemento"
    assert enviados[0]["audio"].startswith("/audio/")
    assert fila.frases_emitidas == ["Uno.", "Dos."]
    assert fila.t_primera_frase is not None and fila.t_ultima_frase >= fila.t_primera_frase


async def test_mcp_espera_al_tool_use():
    fila, hub_voz, enviados, _ = montar()
    t = asyncio.create_task(hub_voz.poner(formula()))
    await asyncio.sleep(0.05)
    assert not t.done()
    fila.agregar_frase("Antes.")
    fila.herramienta_vista()
    await t
    await fila.cerrar()
    assert [m["tipo"] for m in enviados] == ["frase", "dibujo"]


async def test_sin_tool_use_no_se_atora():
    fila, hub_voz, enviados, _ = montar(espera=0.1)
    await asyncio.wait_for(hub_voz.poner(formula()), 1)
    await fila.cerrar()
    assert [m["tipo"] for m in enviados] == ["dibujo"]


async def test_interrumpir_devuelve_dibujos_pendientes():
    fila, hub_voz, enviados, otros = montar([5.0])
    fila.agregar_frase("Lenta.")
    fila.herramienta_vista()
    await hub_voz.poner(formula())
    pendientes = await fila.interrumpir()
    assert [m["tipo"] for m in pendientes] == ["elemento"]
    assert enviados == [] and otros == [] and not fila.activa
    await asyncio.sleep(0.05)
    assert enviados == []
    gc.collect()


async def test_tts_que_explota_manda_frase_sin_audio():
    fila, _, enviados, _ = montar(voz=VozQueExplota(MotorQueExplota()))
    fila.agregar_frase("Hola.")
    await fila.cerrar()
    assert enviados[0]["audio"] is None


async def test_sin_fila_difunde_al_instante():
    hub = PizarronHub()
    recibidos = []

    class WS:
        async def send_json(self, d):
            recibidos.append(d)

    await hub.conectar(WS())
    hub_voz = HubDeVoz(hub)
    await hub_voz.poner(formula())
    assert recibidos[-1]["tipo"] == "elemento"
    # fila cerrada: también cae a la difusión normal
    fila, hv, enviados, _ = montar()
    await fila.cerrar()
    await hv.poner(formula())
    assert enviados == [] and hv.hub.snapshot()["elementos"][0]["id"] == "f"


def test_rutas_mcp_voz_y_audio():
    with TestClient(crear_app(), base_url="http://localhost:8765") as c:
        r = c.post(
            "/mcp-voz",
            headers={"Accept": "application/json, text/event-stream", "Content-Type": "application/json"},
            json={"jsonrpc": "2.0", "id": 1, "method": "initialize",
                  "params": {"protocolVersion": "2025-06-18", "capabilities": {},
                             "clientInfo": {"name": "test", "version": "0"}}},
            follow_redirects=False,
        )
        assert r.status_code == 200
        assert c.get("/audio/nada").status_code == 404
        id_ = c.app.state.almacen.guardar(b"mp3")
        r = c.get(f"/audio/{id_}")
        assert r.status_code == 200 and r.headers["content-type"] == "audio/mpeg"
