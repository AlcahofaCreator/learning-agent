import math

import pytest

from tutor.calculo.errores import ErrorCalculo
from tutor.pizarron.muestreo import muestrear_2d, muestrear_campo, muestrear_superficie, validar_rango


def test_singularidad_deja_huecos_no_infinitos():
    r = muestrear_2d("1/x", (-1, 1))
    assert len(r["x"]) == 400
    assert all(v is None or math.isfinite(v) for v in r["y"])


def test_fuera_de_dominio_es_none():
    r = muestrear_2d("log(x)", (-1, 1))
    assert all(v is None for xv, v in zip(r["x"], r["y"]) if xv <= 0)


def test_superficie():
    r = muestrear_superficie("x^2 - y^2", (-2, 2), (-2, 2), n=5)
    assert len(r["z"]) == 5 and len(r["z"][0]) == 5 and r["z"][0][0] == 0


def test_campo():
    vs = {(v["x"], v["y"]): (v["u"], v["v"]) for v in muestrear_campo(("-y", "x"), (-1, 1), n=3)}
    assert len(vs) == 9 and vs[(1.0, 0.0)] == (0.0, 1.0)


@pytest.mark.parametrize("expr,dom", [("x^2", (3, 1)), ("x +* 1", (0, 1)), ("x*w", (0, 1))])
def test_entradas_invalidas(expr, dom):
    with pytest.raises(ErrorCalculo):
        muestrear_2d(expr, dom)


# --- casos que antes fallaban ---

def _sin_lineas_falsas(r):
    pares = [(a, b) for a, b in zip(r["y"], r["y"][1:]) if a is not None and b is not None]
    return all(not (a * b < 0 and max(abs(a), abs(b)) > 5) for a, b in pares)


@pytest.mark.parametrize("expr,dom", [("1/x", (-2, 2)), ("tan(x)", (-3.14159, 3.14159)), ("1/(x-1)", (-1, 3))])
def test_polos_no_dibujan_lineas_verticales(expr, dom):
    assert _sin_lineas_falsas(muestrear_2d(expr, dom))


@pytest.mark.parametrize("rango", [(-1e308, 1e308), (math.nan, 1), (0, math.inf), (0, 10**400)])
def test_rango_no_finito_o_demasiado_ancho(rango):
    with pytest.raises(ErrorCalculo, match="dominio"):
        validar_rango(rango)


@pytest.mark.parametrize("expr,x,esperado", [
    ("erf(x)", 1.0, 0.8427007929), ("gamma(x)", 4.0, 6.0), ("factorial(x)", 4.0, 24.0), ("binomial(4, x)", 2.0, 6.0),
    ("(1+erf(x/sqrt(2)))/2", 1.0, 0.8413447461),
])
def test_grafica_funciones_de_probabilidad(expr, x, esperado):
    assert muestrear_2d(expr, (x, x + 1), n=2)["y"][0] == pytest.approx(esperado)
