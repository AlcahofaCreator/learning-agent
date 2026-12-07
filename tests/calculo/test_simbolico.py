import mpmath
import pytest

from tutor.calculo.errores import ErrorCalculo
from tutor.calculo.simbolico import (
    calcular,
    comprobar_respuesta,
    derivar,
    gradiente,
    hessiana,
    integrar,
    puntos_criticos,
)


def test_calcular_simplifica_y_da_valor():
    r = calcular("sqrt(2)*sqrt(8)")
    assert r["resultado"] == "4" and r["valor"] == 4.0


def test_derivar_parcial():
    assert derivar("x^3*y", "x")["resultado"] == "3*x**2*y"


def test_gradiente_y_hessiana():
    assert gradiente("x^2+y^2", ["x", "y"])["resultado"] == "[2*x, 2*y]"
    assert hessiana("x^2*y", ["x", "y"])["resultado"] == "[[2*y, 2*x], [2*x, 0]]"


def test_integral_definida_e_indefinida():
    assert integrar("x^2", [{"var": "x", "a": "0", "b": "1"}])["valor"] == pytest.approx(1 / 3)
    assert integrar("cos(x)", [{"var": "x", "a": None, "b": None}])["resultado"] == "sin(x)"


def test_integral_doble_con_limite_variable():
    r = integrar("x*y", [{"var": "y", "a": "0", "b": "x"}, {"var": "x", "a": "0", "b": "1"}])
    assert r["valor"] == pytest.approx(1 / 8)


def test_integral_dificil_cae_a_numerico():
    r = integrar("exp(-x^2)*cos(x^3)", [{"var": "x", "a": "0", "b": "1"}])
    esperado = float(mpmath.quad(lambda t: mpmath.exp(-t**2) * mpmath.cos(t**3), [0, 1]))
    assert r["metodo"] == "numerico" and r["valor"] == pytest.approx(esperado, rel=1e-6)


def test_puntos_criticos_clasificados():
    assert puntos_criticos("x^2 - y^2", ["x", "y"]) == [
        {"punto": {"x": "0", "y": "0"}, "valor": "0", "tipo": "punto silla"}]
    tipos = {p["punto"]["x"]: p["tipo"] for p in puntos_criticos("x^3 - 3x + y^2", ["x", "y"])}
    assert tipos == {"1": "mínimo local", "-1": "punto silla"}


@pytest.mark.parametrize("resp,esp,ok", [
    ("1/3", "0.333333", True), ("2x", "x*2", True), ("x^2", "2x", False)])
def test_comprobar_respuesta(resp, esp, ok):
    assert comprobar_respuesta(resp, esp, tolerancia=1e-5)["correcta"] is ok


# --- casos que antes fallaban ---

def test_derivar_respecto_a_parametro_lam():
    r = derivar("lam*e^(-lam x)", "lam")
    assert r["resultado"] != "0" and "lam" in r["resultado"]


def test_identidad_trigonometrica_con_sec():
    assert comprobar_respuesta("sec(x)^2", "1+tan(x)^2")["correcta"] is True


def test_gradiente_con_variables_indexadas():
    assert gradiente("x1^2 + x2^2", ["x1", "x2"])["resultado"] == "[2*x1, 2*x2]"


@pytest.mark.parametrize("var", ["Integer", "sin", "x__y", "x.y", None])
def test_integrar_valida_la_variable_antes_de_usarla(var):
    with pytest.raises(ErrorCalculo, match="variable"):
        integrar("x + 2", [{"var": var, "a": "0", "b": "1"}])


def test_la_variable_e_se_distingue_de_la_constante():
    assert derivar("e^2", "e")["resultado"] == "2*e"
    assert derivar("e^x", "x")["resultado"] == "exp(x)"


def test_puntos_criticos_ordena_sin_volver_a_interpretar_texto(monkeypatch):
    def no_se_usa(*a, **k):
        raise AssertionError("los puntos se deben ordenar con sus valores, no con su texto")

    monkeypatch.setattr("tutor.calculo.simbolico.sp.sympify", no_se_usa)
    assert [p["punto"] for p in puntos_criticos("(x^2-2)^2 + y^2", ["x", "y"])] == [
        {"x": "-sqrt(2)", "y": "0"}, {"x": "0", "y": "0"}, {"x": "sqrt(2)", "y": "0"}]
    assert puntos_criticos("x^2", ["x", "y"])[0]["punto"] == {"x": "0", "y": "cualquier valor"}


@pytest.mark.parametrize("resp,esp", [
    ("0/0", "x^2"), ("1/0", "x^2"), ("oo", "x^2"), ("-oo", "x^2"), ("0/0", "0/0"), ("1/0", "1/0"), ("0/0", "5"), ("1/0", "5"), ("oo", "5"),
    ("0/0", "oo"), ("1/0", "oo"), ("oo", "-oo"), ("-oo", "oo"), ("oo", "1/0"), ("5", "oo"), ("x^2", "oo"), ("x^2", "0/0"),
    ("oo - oo", "0"), ("x + 0/0", "x"), ("x/0", "x"), ("oo*x", "oo*x"), ("sin(oo)", "sin(oo)"), ("ln(0)", "x"), ("sqrt(-1)", "1"),
    ("x", "10^400*x"), ("10^400*x", "x"), ("1/(sen(x)^2+cos(x)^2-1)", "x^2"), ("ln(x-x*(sen(y)^2+cos(y)^2))", "x^2"),
])
def test_una_respuesta_no_finita_es_incorrecta(resp, esp):
    assert comprobar_respuesta(resp, esp)["correcta"] is False


@pytest.mark.parametrize("resp,esp", [("oo", "oo"), ("-oo", "-oo"), ("inf", "oo"), ("2*oo", "oo"), ("1/oo", "0"), ("e^(-oo)", "0")])
def test_un_infinito_esperado_es_correcto(resp, esp):
    assert comprobar_respuesta(resp, esp)["correcta"] is True
