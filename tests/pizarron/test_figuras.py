import json
import math

import pytest

from tutor.calculo.errores import ErrorCalculo
from tutor.pizarron.figuras import figura_2d, figura_campo, figura_histograma, figura_superficie

INF, NAN = math.inf, math.nan


def test_figura_2d_con_sombreado_y_puntos():
    f = figura_2d([{"expr": "exp(-x^2/2)/sqrt(2pi)", "etiqueta": "N(0,1)"}], (-4, 4),
                  sombrear={"indice": 0, "desde": -1, "hasta": 1}, puntos=[{"x": 0, "y": 0.3989}])
    tipos = [t.get("fill") for t in f["data"]]
    assert "tozeroy" in tipos and len(f["data"]) == 3


def test_histograma_de_distribucion_discreta_usa_barras():
    f = figura_histograma(distribucion={"nombre": "binomial", "params": {"n": 10, "p": 0.5}})
    assert f["data"][0]["type"] == "bar" and len(f["data"][0]["x"]) == 11


def test_superficie_ambos():
    tipos = {t["type"] for t in figura_superficie("x^2+y^2", (-1, 1), (-1, 1), modo="ambos")["data"]}
    assert tipos == {"surface", "contour"}


def test_rango_y_robusto_ante_picos():
    f = figura_2d([{"expr": "1/x^2"}], (-1, 1))
    lo, hi = f["layout"]["yaxis"]["range"]
    assert hi < 1000


# --- solo números finitos: NaN e Infinity no son JSON y la página no podría leer el mensaje ---

@pytest.mark.parametrize("nombre,params", [
    ("normal", {"mu": NAN, "sigma": 1}),
    ("normal", {"mu": "nan", "sigma": 1}),
    ("normal", {"mu": 10**400, "sigma": 1}),
    ("normal", {"mu": 0, "sigma": 1e308}),  # finitos, pero la curva se sale de los números
    ("poisson", {"lam": INF}),
    ("exponencial", {"lam": INF}),
    ("exponencial", {"lam": 1e-320}),
    ("uniforme", {"a": -INF, "b": INF}),
    ("uniforme", {"a": -1e308, "b": 1e308}),
])
def test_distribucion_no_finita_es_error(nombre, params):
    with pytest.raises(ErrorCalculo):
        figura_histograma(distribucion={"nombre": nombre, "params": params})


@pytest.mark.parametrize("datos", [[1, NAN], [1, INF], [1, 10**400], [-1e308, 1e308]])
def test_datos_no_finitos_son_error(datos):
    with pytest.raises(ErrorCalculo, match="finito"):
        figura_histograma(datos)


@pytest.mark.parametrize("punto", [{"x": NAN, "y": 0}, {"x": 0, "y": -INF}, {"x": 10**400, "y": 0}])
def test_puntos_no_finitos_son_error(punto):
    with pytest.raises(ErrorCalculo, match="finito"):
        figura_2d([{"expr": "x"}], (0, 1), puntos=[punto])


@pytest.mark.parametrize("sombrear", [
    {"desde": NAN, "hasta": 1}, {"desde": 0, "hasta": NAN}, {"indice": INF, "desde": 0, "hasta": 1},
])
def test_sombreado_que_no_es_numero_es_error(sombrear):
    with pytest.raises(ErrorCalculo, match="sombreado"):
        figura_2d([{"expr": "x"}], (0, 1), sombrear=sombrear)


def test_sombrear_una_cola_infinita_se_recorta_al_dominio():
    f = figura_2d([{"expr": "x"}], (0, 1), sombrear={"desde": "-inf", "hasta": INF})
    assert (f["data"][1]["x"][0], f["data"][1]["x"][-1]) == (0, 1)


@pytest.mark.parametrize("F", [["1e-320*x", "0"], ["1.7e308", "1.7e308"]])
def test_campo_que_no_se_puede_escalar_es_error(F):
    with pytest.raises(ErrorCalculo):
        figura_campo(F, (-1, 1))


def test_los_polos_siguen_siendo_huecos():
    assert None in figura_2d([{"expr": "1/(x-1)"}], (0, 2))["data"][0]["y"]
    superficie = figura_superficie("log(x)", (-1, 1), (-1, 1))
    assert superficie["data"][0]["z"][0][0] is None
    json.dumps(superficie, allow_nan=False)


# --- Plotly interpreta HTML en los textos: ninguno que venga de fuera puede llevar etiquetas ---

@pytest.mark.parametrize("entrada,salida", [
    ('<a href="https://x.y">clic</a>', '‹a href="https://x.y"›clic‹/a›'),
    ("&lt;b&gt;", "‹b›"),
    ("&#60;b&#x3E;", "‹b›"),
    ("&amp;lt;b&amp;amp;gt;", "‹b›"),  # cada pasada de Plotly decodifica una capa
    ("&#&#54;0;b>", "‹b›"),
    ("A & B, &mu; = 2", "A & B, μ = 2"),
    ("P(X&lt2) &copia", "P(X&lt2) &copia"),  # sin punto y coma Plotly no lo decodifica
])
def test_las_etiquetas_no_llevan_html(entrada, salida):
    f = figura_2d([{"expr": "x", "etiqueta": entrada}], (0, 1), puntos=[{"x": 0, "y": 0, "etiqueta": entrada}])
    assert f["data"][0]["name"] == salida
    assert f["data"][1]["text"] == [salida]


def test_el_nombre_tomado_de_la_expresion_tampoco_lleva_html(monkeypatch):
    # Hoy el filtro de expresiones ya rechaza «<»; la figura no depende de eso.
    monkeypatch.setattr("tutor.pizarron.figuras.muestrear_2d", lambda *a, **k: {"x": [0.0], "y": [0.0]})
    assert figura_2d([{"expr": "x<b>"}], (0, 1))["data"][0]["name"] == "x‹b›"
