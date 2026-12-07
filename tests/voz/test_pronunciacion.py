import json
import logging

import pytest

from tutor.orquestador.fila import FilaTurno
from tutor.voz.pronunciacion import Pronunciador, pronunciar
from tutor.voz.tts import AlmacenAudio, Voz


def test_letras_griegas_con_nombre_latino():
    assert pronunciar("La media es mu y nu grados") == "La media es mi-u y ni-u grados"
    assert pronunciar("xi, rho, phi, chi") == "csi, ro, fi, ji"
    assert pronunciar("upsilon kappa theta alpha") == "ípsilon capa teta alfa"


def test_mayusculas_y_minusculas():
    assert pronunciar("Mu y MU") == "mi-u y mi-u"


def test_no_toca_palabras_que_contienen_la_clave():
    texto = "muy etapa pino chico numero rhombus alphabet"
    assert pronunciar(texto) == texto


def test_letras_unicode():
    assert pronunciar("μ y ν") == "mi-u y ni-u"
    assert pronunciar("σ, λ, β, γ, δ, ε, τ, ψ, ω, π") == (
        "sigma, lambda, beta, gamma, delta, épsilon, tau, psi, omega, pi"
    )
    assert pronunciar("α θ ξ ρ φ χ υ κ") == "alfa teta csi ro fi ji ípsilon capa"


def test_mayusculas_griegas_con_nombre_propio():
    assert "sumatoria" in pronunciar("Σ x")
    assert "delta mayúscula" in pronunciar("Δ x")


def test_simbolos():
    assert pronunciar("x ≤ 1") == "x menor o igual que 1"
    assert pronunciar("x ≥ 1") == "x mayor o igual que 1"
    assert pronunciar("a ≠ b") == "a distinto de b"
    assert pronunciar("a ≈ b") == "a aproximadamente b"
    assert pronunciar("±2") == "más menos 2"
    assert pronunciar("√x") == "raíz de x"
    assert pronunciar("∞") == "infinito"
    assert pronunciar("∫ f") == "integral f"
    assert pronunciar("∂f") == "parcial f"
    assert pronunciar("∇f") == "nabla f"
    assert pronunciar("2×3÷4") == "2 por 3 entre 4"


def test_potencias_con_espacios_normalizados():
    assert pronunciar("x² + y³") == "x al cuadrado + y al cubo"


def test_sin_cambios_devuelve_igual():
    assert pronunciar("Hola, ¿cómo estás?") == "Hola, ¿cómo estás?"


def test_frase_mixta():
    assert pronunciar("Si μ = 0 y σ = 1") == "Si mi-u = 0 y sigma = 1"


def test_sustituciones_del_usuario(tmp_path):
    ruta = tmp_path / "pronunciaciones.json"
    ruta.write_text(json.dumps({"mu": "mi-u", "gauss": "gaus"}), encoding="utf-8")
    p = Pronunciador.desde_archivo(ruta)
    assert p("mu y Gauss") == "mi-u y gaus"
    assert p("sigma") == "sigma"
    assert p("nu") == "ni-u"  # el resto del diccionario sigue


def test_claves_del_usuario_con_acentos_ene_digitos_y_guiones(tmp_path):
    ruta = tmp_path / "pronunciaciones.json"
    ruta.write_text(
        json.dumps({"año": "anio", "Ñandú": "nandu", "r2": "erre dos", "p-valor": "pe valor", "x²": "equis cuadrada"}),
        encoding="utf-8",
    )
    p = Pronunciador.desde_archivo(ruta)
    assert p("los años y el año") == "los años y el anio"
    assert p("el ÑANDÚ corre") == "el nandu corre"
    assert p("r2 y r22") == "erre dos y r22"
    assert p("el p-valor y el p-valores") == "el pe valor y el p-valores"
    assert p("x² y ax²") == "equis cuadrada y ax al cuadrado"


def test_clave_de_solo_signos_del_usuario():
    p = Pronunciador({"%": "por ciento"})
    assert p("10% de 5") == "10 por ciento de 5"


def test_espacios_solo_alrededor_de_lo_sustituido():
    assert pronunciar("x²,  y   z") == "x al cuadrado,  y   z"
    assert pronunciar("(x²)") == "(x al cuadrado)"
    assert pronunciar("x²³") == "x al cuadrado al cubo"


def test_archivo_inexistente_usa_el_diccionario_base(tmp_path):
    p = Pronunciador.desde_archivo(tmp_path / "nada.json")
    assert p("mu") == "mi-u"


def test_archivo_invalido_se_ignora_con_aviso(tmp_path, caplog):
    ruta = tmp_path / "pronunciaciones.json"
    ruta.write_text("{esto no es json", encoding="utf-8")
    with caplog.at_level(logging.WARNING):
        p = Pronunciador.desde_archivo(ruta)
    assert p("mu") == "mi-u"
    assert any("pronunciaciones" in r.getMessage() for r in caplog.records)


def test_archivo_que_no_es_objeto_se_ignora(tmp_path, caplog):
    ruta = tmp_path / "pronunciaciones.json"
    ruta.write_text('["mu"]', encoding="utf-8")
    with caplog.at_level(logging.WARNING):
        p = Pronunciador.desde_archivo(ruta)
    assert p("mu") == "mi-u"


class MotorEco:
    def __init__(self):
        self.textos = []

    async def sintetizar(self, texto):
        self.textos.append(texto)
        return b"mp3"


async def test_voz_entrega_al_motor_el_texto_pronunciado():
    motor = MotorEco()
    await Voz(motor).sintetizar("La media es mu.")
    assert motor.textos == ["La media es mi-u."]


async def test_voz_usa_el_pronunciador_dado():
    motor = MotorEco()
    p = Pronunciador({"mu": "mi-u"})
    await Voz(motor, pronunciador=p).sintetizar("mu")
    assert motor.textos == ["mi-u"]


async def _frases(texto, voz):
    enviados = []

    async def enviar(m):
        enviados.append(m)

    async def difundir(m):
        pass

    fila = FilaTurno(1, voz, AlmacenAudio(), enviar, difundir, 2.0, 10.0)
    fila.agregar_frase(texto)
    await fila.cerrar()
    return [m for m in enviados if m["tipo"] == "frase"]


async def test_frase_lleva_voz_solo_si_cambia():
    [con] = await _frases("La media es mu.", Voz(MotorEco()))
    assert con["texto"] == "La media es mu."
    assert con["voz"] == "La media es mi-u."
    [sin] = await _frases("Hola a todos.", Voz(MotorEco()))
    assert "voz" not in sin


@pytest.mark.parametrize("texto, dicho", [
    ("Sale 32 pi tercios.", "sále 32 pi tercios."),
    ("Si calculas sale 5.", "Si calculas sále 5."),
    ("Le salen dos y usa el salero.", "Le salen dos y usa el salero."),
])
def test_sale_se_escribe_con_acento_para_que_no_suene_en_ingles(texto, dicho):
    assert pronunciar(texto) == dicho


@pytest.mark.parametrize("texto, dicho", [
    ("La V está en phi.", "La uve está en fi."),
    ("la V, la X y la I.", "la uve, la equis y la i."),
    ("P(X=5)", "P(equis=5)"),
    ("La V² crece", "La uve al cuadrado crece"),
    ("V", "uve"),
])
def test_v_x_i_mayusculas_solas_son_letras_y_no_numeros_romanos(texto, dicho):
    assert pronunciar(texto) == dicho


@pytest.mark.parametrize("texto", [
    "Error tipo II y tipo III.", "El IVA, Iván y Ximena.", "x, v e i van en minúscula.", "La C, la D, la L y la M.", "X1 y V_2",
])
def test_lo_demas_no_se_toma_como_letra_suelta(texto):
    assert pronunciar(texto) == texto


def test_el_usuario_manda_sobre_las_letras_y_sobre_sale():
    p = Pronunciador({"V": "ve chica", "sale": "sale"})
    assert p("La V sale de la X.") == "La ve chica sale de la equis."


def test_personalizar_todas_las_letras_solas_no_rompe_la_voz():
    p = Pronunciador({"v": "be", "x": "equis", "i": "i latina"})
    assert p.pronunciar("la V, sigma y ≤ 3") == "la be, sigma y menor o igual que 3"
