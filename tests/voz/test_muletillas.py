from tutor.voz.muletillas import CATALOGO, Muletillas


class MotorContador:
    def __init__(self, falla=False):
        self.llamadas = 0
        self.falla = falla

    async def sintetizar(self, texto: str) -> bytes:
        self.llamadas += 1
        if self.falla:
            raise RuntimeError("sin red")
        return b"mp3"


def test_catalogo_tiene_cuatro_por_situacion():
    assert set(CATALOGO) == {"arranque", "trabajando"}
    assert all(len(v) == 4 for v in CATALOGO.values())


async def test_preparar_genera_una_vez(tmp_path):
    motor = MotorContador()
    m = Muletillas(tmp_path / "c", motor, "voz")
    await m.preparar()
    assert motor.llamadas == 8
    await Muletillas(tmp_path / "c", motor, "voz").preparar()
    assert motor.llamadas == 8
    assert not list((tmp_path / "c").glob("*.tmp"))


async def test_elegir_no_repite_seguida(tmp_path):
    m = Muletillas(tmp_path, MotorContador(), "voz")
    await m.preparar()
    elegidas = [m.elegir("arranque")["texto"] for _ in range(10)]
    assert all(a != b for a, b in zip(elegidas, elegidas[1:]))
    assert m.elegir("arranque")["audio"].startswith("/muletillas/")
    assert m.elegir("inexistente") is None


async def test_motor_caido_no_rompe(tmp_path):
    m = Muletillas(tmp_path, MotorContador(falla=True), "voz")
    await m.preparar()
    assert m.elegir("arranque") is None
