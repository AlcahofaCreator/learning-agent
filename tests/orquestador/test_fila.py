import asyncio
import gc
import json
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


def montar(retardos=(), espera=2.0, voz=None, espera_tts=10.0, enviar_falla=False):
    enviados, otros = [], []

    async def enviar(m):
        if enviar_falla:
            raise RuntimeError("socket muerto")
        enviados.append(m)

    async def difundir_otros(m):
        otros.append(m)

    fila = FilaTurno(1, voz or Voz(MotorRetardado(retardos)), AlmacenAudio(), enviar, difundir_otros, espera, espera_tts)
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
    fila.herramienta_vista("t1")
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
    fila.herramienta_vista("t1")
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
    fila.herramienta_vista("t1")
    await hub_voz.poner(formula())
    with warnings.catch_warnings(record=True) as avisos:
        warnings.simplefilter("always")
        pendientes = await fila.interrumpir()
        assert [m["tipo"] for m in pendientes] == ["elemento"]
        assert enviados == [] and otros == [] and not fila.activa
        await asyncio.sleep(0.05)
        assert enviados == []
        del fila, hub_voz
        gc.collect()
    assert [str(a.message) for a in avisos] == []


async def test_tts_que_explota_manda_frase_sin_audio():
    fila, _, enviados, _ = montar(voz=VozQueExplota(MotorQueExplota()))
    fila.agregar_frase("Hola.")
    await fila.cerrar()
    assert enviados[0]["audio"] is None


async def test_sin_fila_difunde_al_instante():
    hub = PizarronHub()
    recibidos = []

    class WS:
        async def send_text(self, t):
            recibidos.append(json.loads(t))

    await hub.conectar(WS())
    hub_voz = HubDeVoz(hub)
    await hub_voz.poner(formula())
    assert recibidos[-1]["tipo"] == "elemento"
    # fila cerrada: también cae a la difusión normal
    fila, hv, enviados, _ = montar()
    await fila.cerrar()
    await hv.poner(formula())
    assert enviados == [] and hv.hub.snapshot()["elementos"][0]["id"] == "f"

 

class MotorColgado:
    async def sintetizar(self, texto):
        await asyncio.Event().wait()


async def test_tts_colgado_se_manda_sin_audio():
    fila, _, enviados, _ = montar(voz=Voz(MotorColgado()), espera_tts=0.1)
    fila.agregar_frase("Hola.")
    await asyncio.wait_for(fila.cerrar(), 2)
    assert enviados[0]["tipo"] == "frase" and enviados[0]["audio"] is None


async def test_dibujo_sin_llamada_no_desfasa_al_siguiente():
    fila, hub_voz, enviados, _ = montar(espera=1.0)
    fila.herramienta_vista("a")  # su llamada MCP nunca llega al hub
    fila.herramienta_terminada("a")
    t = asyncio.create_task(hub_voz.poner(formula()))
    await asyncio.sleep(0.05)
    assert not t.done()  # espera su propio tool_use
    fila.agregar_frase("Antes.")
    fila.herramienta_vista("b")
    await t
    await fila.cerrar()
    assert [m["tipo"] for m in enviados] == ["frase", "dibujo"]


async def test_timeout_no_deja_estado():
    fila, hub_voz, enviados, _ = montar(espera=0.05)
    await hub_voz.poner(formula())  # vence la espera, no consume nada
    t = asyncio.create_task(hub_voz.poner(ElementoFormula(id="g", latex="y")))
    await asyncio.sleep(0.01)
    assert not t.done()  # sigue esperando su tool_use, no pasa de largo por estado viejo
    fila.herramienta_vista("x")
    await t
    await fila.cerrar()
    assert [m["mensaje"]["elemento"]["id"] for m in enviados] == ["f", "g"]


async def test_dos_dibujos_en_orden_de_tool_use():
    fila, hub_voz, enviados, _ = montar()
    fila.agregar_frase("Uno.")
    fila.herramienta_vista("a")
    await hub_voz.poner(formula())
    fila.agregar_frase("Dos.")
    fila.herramienta_vista("b")
    await hub_voz.poner(ElementoFormula(id="g", latex="y"))
    await fila.cerrar()
    assert [m["tipo"] for m in enviados] == ["frase", "dibujo", "frase", "dibujo"]


async def test_enviar_que_falla_aun_difunde_a_otras_pestanas():
    fila, hub_voz, _, otros = montar(espera=0.05, enviar_falla=True)
    await hub_voz.poner(formula())
    await asyncio.wait_for(fila.cerrar(), 2)
    assert [m["tipo"] for m in otros] == ["elemento"]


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


def test_tope_de_voz_por_defecto_crece_con_el_largo():
    async def probar():
        fila, _, _, _ = montar()
        fila._espera_tts = None
        corto, largo = fila._tope_tts("hola"), fila._tope_tts("x" * 400)
        await fila.cerrar()
        return corto, largo

    corto, largo = asyncio.run(probar())
    assert corto > 12.0  # más que 3 intentos de 4 s
    assert largo >= 3 * (4.0 + 0.012 * 400)
