import pytest
import sympy as sp

from tutor.calculo.errores import ErrorCalculo
from tutor.calculo.expresiones import parsear

x, y = sp.symbols("x y")


@pytest.mark.parametrize("texto,esperado", [
    ("x^2 + 2x", x**2 + 2*x),
    ("e^(-x^2/2)", sp.exp(-x**2/2)),
    ("sen(x) + cos(y)", sp.sin(x) + sp.cos(y)),
    ("ln(x)", sp.log(x)),
    ("raiz(x) + sqrt(y)", sp.sqrt(x) + sp.sqrt(y)),
    ("2pi", 2*sp.pi),
    ("3xy", 3*x*y),
])
def test_parsear_notacion_de_clase(texto, esperado):
    assert sp.simplify(parsear(texto) - esperado) == 0


@pytest.mark.parametrize("malo", ["__import__('os')", "x +* 2", "lambda: 1", "", "open('a')"])
def test_parsear_rechaza_con_error_legible(malo):
    with pytest.raises(ErrorCalculo) as e:
        parsear(malo)
    assert "No pude interpretar" in str(e.value)


# --- casos que antes fallaban ---

def test_parametros_de_varias_letras_no_se_parten():
    lam = sp.Symbol("lam")
    assert sp.simplify(parsear("lam*e^(-lam x)") - lam * sp.exp(-lam * x)) == 0


@pytest.mark.parametrize("texto,esperado", [
    ("sec(x)", sp.sec(x)), ("csc(x)", sp.csc(x)), ("cot(x)", sp.cot(x)),
    ("erf(x)", sp.erf(x)), ("gamma(x)", sp.gamma(x)), ("floor(x)", sp.floor(x)),
])
def test_funciones_extra(texto, esperado):
    assert parsear(texto) == esperado


def test_variables_indicadas_son_atomicas():
    x1, x2 = sp.symbols("x1 x2")
    assert parsear("x1^2 + x2", ["x1", "x2"]) == x1**2 + x2


def test_nombre_desconocido_de_varias_letras_es_error():
    with pytest.raises(ErrorCalculo, match="foo"):
        parsear("foo(x) + 1")


@pytest.mark.parametrize("malo", ["x.series(x,0,None)", "x . func", "(x).args", "x.diff(x)", "(x+1).expand()"])
def test_rechaza_acceso_a_atributos(malo):
    with pytest.raises(ErrorCalculo):
        parsear(malo)


def test_decimales_siguen_funcionando():
    assert parsear("2.5x") == sp.Float(2.5) * x
