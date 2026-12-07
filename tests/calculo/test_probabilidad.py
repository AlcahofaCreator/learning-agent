import math

import pytest

from tutor.calculo.errores import ErrorCalculo
from tutor.calculo.probabilidad import distribucion, estadistica, soporte_discreto

A = pytest.approx


def test_binomial():
    assert distribucion("binomial", {"n": 10, "p": 0.5}, "densidad", x=5)["valor"] == A(0.24609375)
    # P(2 ≤ X ≤ 4) incluye ambos extremos en discretas
    assert distribucion("binomial", {"n": 10, "p": 0.5}, "intervalo", a=2, b=4)["valor"] == A(375 / 1024)


def test_normal_y_t():
    assert distribucion("normal", {"mu": 0, "sigma": 1}, "acumulada", x=1.96)["valor"] == A(0.9750021, rel=1e-6)
    assert distribucion("normal", {"mu": 0, "sigma": 1}, "cuantil", q=0.975)["valor"] == A(1.959964, rel=1e-6)
    assert distribucion("t", {"gl": 10}, "cuantil", q=0.975)["valor"] == A(2.228139, rel=1e-6)


def test_convenciones_de_clase():
    # exponencial con tasa lambda; geométrica = número de ensayos hasta el primer éxito
    assert distribucion("exponencial", {"lam": 2}, "resumen") == {"media": A(0.5), "varianza": A(0.25), "desviacion": A(0.5)}
    assert distribucion("geometrica", {"p": 0.2}, "resumen")["media"] == A(5)
    assert distribucion("hipergeometrica", {"N": 20, "K": 7, "n": 5}, "densidad", x=2)["valor"] == A(6006 / 15504)
    assert distribucion("poisson", {"lam": 3}, "acumulada", x=2)["valor"] == A(0.4231901, rel=1e-6)


def test_errores_legibles():
    with pytest.raises(ErrorCalculo, match="binomial"):  # el mensaje lista las válidas
        distribucion("gaussiana", {}, "resumen")
    with pytest.raises(ErrorCalculo, match="sigma"):
        distribucion("normal", {"mu": 0}, "resumen")


def test_soporte_discreto_truncado():
    s = soporte_discreto("poisson", {"lam": 3})
    assert s[0] == 0 and 9 <= s[-1] <= 12
    assert soporte_discreto("binomial", {"n": 10, "p": 0.5}) == list(range(11))


def test_estadistica_descriptiva():
    r = estadistica([2, 4, 4, 4, 5, 5, 7, 9])
    assert (r["media"], r["mediana"], r["moda"]) == (5, 4.5, [4])
    assert r["varianza_poblacional"] == A(4) and r["desviacion_poblacional"] == A(2)
    assert r["varianza_muestral"] == A(32 / 7)


@pytest.mark.parametrize("nombre,params", [
    ("normal", {"mu": math.nan, "sigma": 1}),
    ("normal", {"mu": 10**400, "sigma": 1}),
    ("poisson", {"lam": math.inf}),
    ("uniforme", {"a": -math.inf, "b": math.inf}),
    ("uniforme", {"a": -1e308, "b": 1e308}),
    ("t", {"gl": math.inf}),
])
def test_parametros_no_finitos(nombre, params):
    with pytest.raises(ErrorCalculo, match="finito|fuera de rango"):
        distribucion(nombre, params, "resumen")


def test_x_puede_ser_infinito_pero_no_nan():
    z = {"mu": 0, "sigma": 1}
    assert distribucion("normal", z, "intervalo", a=-math.inf, b=0)["valor"] == A(0.5)
    with pytest.raises(ErrorCalculo, match="«x»"):
        distribucion("normal", z, "densidad", x=math.nan)


@pytest.mark.parametrize("datos", [[1, math.nan], [1, math.inf], [1, 10**400], [-1e308, 1e308]])
def test_estadistica_solo_con_numeros_finitos(datos):
    with pytest.raises(ErrorCalculo):
        estadistica(datos)
