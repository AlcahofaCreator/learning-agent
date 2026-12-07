import pytest
import sympy as sp

from tutor.calculo.errores import ErrorCalculo
from tutor.calculo.expresiones import parsear
from tutor.calculo.limite import ejecutar_con_limite

x, n = sp.symbols("x n")


@pytest.mark.parametrize("texto", [
    "2^200001", "2^-200001", "(1/2)^200001", "2^(-200001)", "(9^10000)^10", "sqrt(2)^500000", "2.0^200001", "x^10001", "(2x)^10001",
    "factorial(10001)", "10001!", "gamma(10002)", "gamma(-10001.5)", "factorial(x + 10001)",
    "binomial(30000, 10001)", "binomial(30000, 19999)", "binomial(x, 10001)", "binomial(10^30, 5000)",
    "exp(150000.0)", "e^150000", "exp(-150000)", "cosh(150000)", "1e70000", "1e-70000",
])
def test_numeros_demasiado_grandes_dan_un_error_claro(texto):
    with pytest.raises(ErrorCalculo, match="demasiado grande"):
        parsear(texto)


def test_expresion_demasiado_larga_o_anidada():
    with pytest.raises(ErrorCalculo, match="demasiado larga"):
        parsear("x" + " " * 2000 + "+1")
    with pytest.raises(ErrorCalculo, match="demasiado anidada"):
        parsear("(" * 51 + "x" + ")" * 51)
    with pytest.raises(ErrorCalculo, match="demasiado anidada"):
        parsear("+".join(["x"] * 202))


@pytest.mark.parametrize("texto,esperado", [
    ("factorial(100)", sp.factorial(100)), ("binomial(1000, 3)", sp.Integer(166167000)), ("2^100", sp.Integer(2)**100),
    ("exp(-x^2/2)", sp.exp(-x**2/2)), ("factorial(1000)/factorial(998)", sp.Integer(999000)),
    ("binomial(1000000, 999997)", sp.Integer(166666166667000000)), ("binomial(1000, 500)", sp.binomial(1000, 500)),
    ("(1+1/1000)^1000", sp.Rational(1001, 1000)**1000), ("(-1)^1000001", sp.Integer(-1)), ("x^100", x**100),
    ("(1+1/n)^n", (1 + 1/n)**n), ("e^(-1000)", sp.exp(-1000)), ("exp(-1000000x)", sp.exp(-1000000*x)), ("2^(x/1000000)", 2**(x/1000000)),
    ("e^(-oo)", sp.Integer(0)), ("2^oo", sp.oo), ("factorial(oo)", sp.oo), ("0^5", sp.Integer(0)), ("1e300", sp.Float("1e300")),
    ("10^50", sp.Integer(10)**50), ("gamma(1/2)", sp.sqrt(sp.pi)), ("exp(3ln(x))", x**3),
])
def test_los_valores_de_clase_caben(texto, esperado):
    assert parsear(texto) == esperado


def test_decimales_con_exponentes_grandes_caben():
    assert float(parsear("1.000001^1000000")) == pytest.approx(2.71828, rel=1e-5)


def test_suma_larga_de_clase_cabe():
    assert parsear("+".join(["x"] * 150)) == 150 * x


@pytest.mark.parametrize("texto", [
    "9^9^9", "9**9**9", "2^9^9^9", "(9^9)^(9^9)", "9^(9^9.0)", "x^9^9^9", "(2x)^(10^9)", "(3/2)^(10^9)", "2^(-10^9)", "sqrt(2)^(10^10)",
    "(sqrt(10^10+1)/10^5)^(10^9)", "1.5^(10^12)", "floor(1.5^(10^9))", "1e999999999", "1e-999999999",
    "factorial(10^9)", "(10^9)!", "9!!!", "factorial(factorial(20))", "20!!", "(20!)!", "gamma(10^9)", "gamma(10^9 + 1/2)", "gamma(exp(25))",
    "binomial(10^10, 5*10^9)", "binomial(10^10 + 1/2, 10^10)", "binomial(x, 10^9)",
    "exp(10^9*ln(2))", "exp(10^9*ln(2x))", "exp(10^9*ln(2) - 693147180)", "x^(10^9*ln(2y)/ln(x))", "exp(exp(exp(5)))", "floor(cosh(10.0^9))",
])
async def test_los_numeros_gigantes_se_rechazan_sin_calcularse(texto):
    # En el proceso de cálculo: si un tope fallara, el tiempo máximo detendría la prueba.
    with pytest.raises(ErrorCalculo) as e:
        await ejecutar_con_limite(parsear, texto, limite_s=2)
    assert "demasiado grande" in str(e.value) or "No pude interpretar" in str(e.value)
