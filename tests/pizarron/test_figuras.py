from tutor.pizarron.figuras import figura_2d, figura_histograma, figura_superficie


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
