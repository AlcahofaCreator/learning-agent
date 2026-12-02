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
