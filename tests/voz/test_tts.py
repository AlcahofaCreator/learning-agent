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
