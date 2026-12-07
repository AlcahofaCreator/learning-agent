"""Respuestas que un estudiante escribiría y que deben calificarse bien."""

import pytest

from tutor.calculo.errores import ErrorCalculo
from tutor.calculo.expresiones import parsear
from tutor.calculo.simbolico import calcular, comprobar_respuesta


@pytest.mark.parametrize("resp,esp", [
    ("0", "1/binomial(49,6)"),
    ("1/1000000", "1/binomial(49,6)"),
    ("0", "x/binomial(49,6)"),
    ("raiz(-x)", "raiz(-2x)"),
    ("raiz(x-5)", "2raiz(x-5)"),
    ("arcsen(x)", "arccos(x)"),
])
def test_incorrectas(resp, esp):
    assert comprobar_respuesta(resp, esp)["correcta"] is False


@pytest.mark.parametrize("resp,esp", [
    ("7.1511e-8", "1/binomial(49,6)"),
    ("0.0000001", "0"),
    ("arcsen(x)", "pi/2-arccos(x)"),
    ("raiz(x-5)raiz(x+5)", "raiz(x^2-25)"),
    ("2ln(x)", "ln(x^2)"),
    ("2π", "2pi"),
    ("πr^2", "pi*r^2"),
    ("raiz(-8,3)", "-2"),
])
def test_correctas(resp, esp):
    assert comprobar_respuesta(resp, esp)["correcta"] is True


def test_la_tolerancia_indicada_acepta_redondeos():
    assert comprobar_respuesta("0.0228", "0.02275", tolerancia=1e-4)["correcta"] is True


def test_si_nunca_hay_valores_reales_lo_dice():
    r = comprobar_respuesta("raiz(-1-x^2)", "2raiz(-1-x^2)")
    assert r["correcta"] is False and "None" not in r["detalle"] and "comparar" in r["detalle"]


@pytest.mark.parametrize("texto", ["π", "xπ", "π(x+1)", "sen(π)", "2^π", "x/π"])
def test_el_simbolo_pi_es_la_constante(texto):
    assert parsear(texto) == parsear(texto.replace("π", "*pi" if texto == "xπ" else "pi"))


@pytest.mark.parametrize("texto", ["xsen(x)", "tsen(t)", "senx", "xtan(x)", "xexp(x)"])
def test_una_funcion_pegada_a_una_letra_no_se_lee_como_producto(texto):
    with pytest.raises(ErrorCalculo, match="no conozco"):
        parsear(texto)


def test_raiz_impar_de_un_negativo():
    assert calcular("raiz(-8,3)")["valor"] == -2.0
    assert calcular("raiz(-8,2)")["valor"] is None