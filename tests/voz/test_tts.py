import pytest
import asyncio

from tutor.config import cargar_config
from tutor.voz.tts import AlmacenAudio, Voz


class MotorFalso:
    """Motor que devuelve o lanza, en orden, lo que se le indique."""

    def __init__(self, respuestas):
        self.respuestas = list(respuestas)
        self.llamadas = 0

    async def sintetizar(self, texto: str) -> bytes:
        self.llamadas += 1
        r = self.respuestas.pop(0)
        if isinstance(r, Exception):
            raise r
        return r


async def test_exito_devuelve_bytes():
    assert await Voz(MotorFalso([b"mp3"])).sintetizar("hola") == b"mp3"


async def test_fallo_usa_navegador_y_tres_fallos_fijan_navegador():
    avisos = []
    motor = MotorFalso([Exception(), Exception(), Exception(), b"x"])
    v = Voz(motor, max_fallos=3)

    async def aviso():
        avisos.append(1)

    v.on_cambio_a_navegador = aviso
    assert [await v.sintetizar("a") for _ in range(4)] == [None, None, None, None]
    assert v.usando_navegador and avisos == [1]
    assert motor.llamadas == 3  # el 4.º ya ni llama al motor


async def test_un_exito_reinicia_la_cuenta():
    v = Voz(MotorFalso([Exception(), b"ok", Exception(), Exception()]), max_fallos=3)
    assert [await v.sintetizar("a") for _ in range(4)] == [None, b"ok", None, None]
    assert not v.usando_navegador


async def test_texto_vacio_no_llama_al_motor():
    motor = MotorFalso([])
    assert await Voz(motor).sintetizar("   ") is None
    assert motor.llamadas == 0


def test_almacen_guarda_y_obtiene():
    a = AlmacenAudio()
    i = a.guardar(b"datos")
    assert a.obtener(i) == b"datos"
    assert a.obtener("no-existe") is None


def test_almacen_descarta_viejos():
    a = AlmacenAudio()
    ids = [a.guardar(bytes([n % 256])) for n in range(201)]
    assert a.obtener(ids[0]) is None
    assert a.obtener(ids[1]) is not None
    assert a.obtener(ids[-1]) is not None
    assert len(set(ids)) == 201


def test_config_lee_entorno(monkeypatch):
    c = cargar_config()
    assert c.voz == "es-MX-DaliaNeural" and c.modelo == "sonnet"
    assert c.velocidad == "+0%" and c.comando_claude is None
    monkeypatch.setenv("TUTOR_VOZ", "es-MX-JorgeNeural")
    monkeypatch.setenv("TUTOR_VELOCIDAD", "+10%")
    monkeypatch.setenv("TUTOR_MODELO", "opus")
    monkeypatch.setenv("TUTOR_COMANDO_CLAUDE", "python falso.py --x")
    c = cargar_config()
    assert c.voz == "es-MX-JorgeNeural" and c.velocidad == "+10%" and c.modelo == "opus"
    assert c.comando_claude == ["python", "falso.py", "--x"]


# --- EdgeTTS con reintentos: un Communicate falso, sin red -------------------------------------

from tutor.voz import tts  # noqa: E402

# conftest sustituye EdgeTTS.sintetizar en cada test; aquí se guarda el real (al importar el módulo).
SINTETIZAR_REAL = tts.EdgeTTS.sintetizar


class ComunicarFalso:
    """Cada instancia sigue el siguiente plan: "colgar", "fallar" o los bytes del audio."""

    planes: list = []
    creados = 0
    cerrados = 0

    def __init__(self, texto, voz, rate=None):
        ComunicarFalso.creados += 1
        self.plan = ComunicarFalso.planes.pop(0)

    async def stream(self):
        try:
            if self.plan == "colgar":
                await asyncio.Event().wait()
            if self.plan == "fallar":
                raise ConnectionError("sin red")
            yield {"type": "audio", "data": self.plan}
        finally:
            ComunicarFalso.cerrados += 1


def preparar_edge(monkeypatch, planes):
    monkeypatch.setattr(tts.EdgeTTS, "sintetizar", SINTETIZAR_REAL)
    monkeypatch.setattr(tts.edge_tts, "Communicate", ComunicarFalso)
    ComunicarFalso.planes = list(planes)
    ComunicarFalso.creados = ComunicarFalso.cerrados = 0
    return tts.EdgeTTS("es-MX-DaliaNeural", "+0%", espera_intento=0.1, reintentos=2)


async def test_edge_colgado_se_corta_y_reintenta(monkeypatch):
    edge = preparar_edge(monkeypatch, ["colgar", b"mp3"])
    assert await asyncio.wait_for(edge.sintetizar("hola"), 2) == b"mp3"
    assert ComunicarFalso.creados == 2  # un Communicate nuevo por intento
    assert ComunicarFalso.cerrados == 2  # el intento colgado se canceló y cerró limpio


async def test_edge_falla_solo_tras_todos_los_intentos(monkeypatch):
    edge = preparar_edge(monkeypatch, ["fallar", "colgar", "fallar"])
    voz = Voz(edge)
    assert await asyncio.wait_for(voz.sintetizar("hola"), 2) is None
    assert ComunicarFalso.creados == 3 and ComunicarFalso.cerrados == 3
    assert voz._fallos == 1  # la Voz cuenta un solo fallo por frase


def test_tope_por_intento_crece_con_el_largo():
    edge = tts.EdgeTTS("es-MX-DaliaNeural", "+0%")
    assert edge.espera_para("") == 4.0
    assert edge.espera_para("x" * 400) == pytest.approx(4.0 + 0.012 * 400)
    assert edge.cota("x" * 400) == pytest.approx(3 * (4.0 + 4.8))


async def test_edge_largo_no_se_corta_con_el_tope_base(monkeypatch):
    class Lento(ComunicarFalso):
        async def stream(self):
            await asyncio.sleep(0.15)  # más que la base (0.1) pero menos que base + 0.012 * 400
            yield {"type": "audio", "data": b"mp3"}

    edge = preparar_edge(monkeypatch, [b"x"])
    monkeypatch.setattr(tts.edge_tts, "Communicate", Lento)
    Lento.planes = [None]
    assert await asyncio.wait_for(edge.sintetizar("x" * 400), 2) == b"mp3"


async def test_edge_limita_sintesis_paralelas(monkeypatch):
    activos = maximo = 0

    class Contador(ComunicarFalso):
        async def stream(self):
            nonlocal activos, maximo
            activos += 1
            maximo = max(maximo, activos)
            try:
                await asyncio.sleep(0.05)
                yield {"type": "audio", "data": b"mp3"}
            finally:
                activos -= 1

    edge = preparar_edge(monkeypatch, [b"x"] * 8)
    monkeypatch.setattr(tts.edge_tts, "Communicate", Contador)
    Contador.planes = [None] * 8
    edge.espera_intento = 2.0
    await asyncio.wait_for(asyncio.gather(*(edge.sintetizar("hola") for _ in range(8))), 5)
    assert maximo == 3


async def test_cancelar_una_espera_no_pierde_el_cupo(monkeypatch):
    edge = preparar_edge(monkeypatch, ["colgar"] * 3)
    edge.espera_intento = 30
    colgadas = [asyncio.create_task(edge.sintetizar("a")) for _ in range(3)]
    esperando = asyncio.create_task(edge.sintetizar("b"))
    await asyncio.sleep(0.05)
    esperando.cancel()
    for t in colgadas:
        t.cancel()
    await asyncio.gather(esperando, *colgadas, return_exceptions=True)
    ComunicarFalso.planes = [b"mp3"]
    assert await asyncio.wait_for(edge.sintetizar("c"), 2) == b"mp3"
