from tutor.voz.muletillas import CATALOGO, NOMBRE_MP3, Muletillas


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


async def test_muletillas_se_pronuncian_y_el_cache_depende_de_lo_hablado(tmp_path):
    class Motor:
        def __init__(self):
            self.textos = []

        async def sintetizar(self, texto):
            self.textos.append(texto)
            return b"mp3"

    m1, m2 = Motor(), Motor()
    await Muletillas(tmp_path, m1, "v", lambda t: t.replace("Ahorita", "AHORITA")).preparar()
    assert "AHORITA lo saco." in m1.textos
    await Muletillas(tmp_path, m2, "v").preparar()  # otra pronunciación: solo se regenera lo que cambió
    assert m2.textos == ["Ahorita lo saco."]


async def test_todos_los_archivos_generados_cumplen_el_patron(tmp_path):
    await Muletillas(tmp_path, MotorContador(), "voz").preparar()
    nombres = [r.name for r in tmp_path.iterdir()]
    assert len(nombres) == 8 and all(NOMBRE_MP3.fullmatch(n) for n in nombres)
