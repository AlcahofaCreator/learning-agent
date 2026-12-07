import json

import pytest
from fastapi.testclient import TestClient

from tutor.app import crear_app
from tutor.mcp_server import crear_mcp
from tutor.pizarron.hub import PizarronHub


async def _llamar(mcp, nombre, args):
    """Devuelve (es_error, texto) sin importar si el SDK lanza o marca el error."""
    try:
        res = await mcp.call_tool(nombre, args)
    except Exception as e:  # versiones que lanzan ToolError
        return True, str(e)
    es_error = bool(getattr(res, "is_error", getattr(res, "isError", False)))
    partes = [getattr(c, "text", "") for c in getattr(res, "content", [])]
    estructurado = getattr(res, "structured_content", None) or getattr(res, "structuredContent", None)
    return es_error, " ".join(partes) + (json.dumps(estructurado) if estructurado else "")


async def test_formula_llega_al_hub():
    hub = PizarronHub()
    mcp = crear_mcp(hub)
    es_error, _ = await _llamar(mcp, "formula", {"id": "f1", "latex": r"\int_0^1 x^2\,dx"})
    assert not es_error
    assert hub.snapshot()["elementos"][0]["id"] == "f1"


async def test_grafica_invalida_devuelve_error_y_no_dibuja():
    hub = PizarronHub()
    mcp = crear_mcp(hub)
    es_error, texto = await _llamar(mcp, "grafica_2d", {"id": "g", "funciones": [{"expr": "x +* 1"}], "dominio": [0, 1]})
    assert es_error and "No pude interpretar" in texto
    assert hub.snapshot()["elementos"] == []


async def test_id_inexistente_devuelve_error():
    mcp = crear_mcp(PizarronHub())
    es_error, texto = await _llamar(mcp, "resaltar", {"id": "nada"})
    assert es_error and "no existe" in texto


async def test_calculo_via_mcp():
    mcp = crear_mcp(PizarronHub())
    es_error, texto = await _llamar(mcp, "distribucion", {"nombre": "binomial", "params": {"n": 10, "p": 0.5},
                                                          "operacion": "densidad", "x": 5})
    assert not es_error and "0.246" in texto


def test_endpoint_mcp_sin_redireccion():
    # Host real que usa Claude Code (la protección anti DNS-rebinding rechaza "testserver")
    with TestClient(crear_app(), base_url="http://localhost:8765") as c:
        r = c.post("/mcp", headers={"Accept": "application/json, text/event-stream",
                                    "Content-Type": "application/json"},
                   json={"jsonrpc": "2.0", "id": 1, "method": "initialize",
                         "params": {"protocolVersion": "2025-06-18", "capabilities": {},
                                    "clientInfo": {"name": "test", "version": "0"}}},
                   follow_redirects=False)
        assert r.status_code == 200


async def test_error_inesperado_tambien_es_legible(monkeypatch):
    import tutor.mcp_server as ms

    async def falla(*a, **k):
        raise RuntimeError("se rompió el proceso")

    monkeypatch.setattr(ms, "ejecutar_con_limite", falla)
    es_error, texto = await _llamar(ms.crear_mcp(PizarronHub()), "calcular", {"expr": "1+1"})
    assert es_error and "inesperado" in texto


async def test_junto_a_y_debajo_de_guardan_posicion():
    hub = PizarronHub()
    mcp = crear_mcp(hub)
    await _llamar(mcp, "formula", {"id": "dens", "latex": "x"})
    e1, _ = await _llamar(mcp, "pasos", {"id": "z", "lineas": ["a"], "debajo_de": "dens"})
    e2, _ = await _llamar(mcp, "grafica_2d", {"id": "g", "funciones": [{"expr": "x"}], "dominio": [0, 1],
                                              "junto_a": "dens"})
    assert not e1 and not e2
    els = {e["id"]: e for e in hub.snapshot()["elementos"]}
    assert els["z"]["posicion"] == {"relativo_a": "dens", "lado": "abajo"}
    assert els["g"]["posicion"] == {"relativo_a": "dens", "lado": "derecha"}


async def test_junto_a_y_debajo_de_a_la_vez_es_error():
    hub = PizarronHub()
    mcp = crear_mcp(hub)
    await _llamar(mcp, "formula", {"id": "dens", "latex": "x"})
    es_error, texto = await _llamar(mcp, "formula", {"id": "f", "latex": "y", "junto_a": "dens", "debajo_de": "dens"})
    assert es_error and "usa junto_a o debajo_de, no los dos" in texto
    assert [e["id"] for e in hub.snapshot()["elementos"]] == ["dens"]


async def test_referencia_inexistente_es_error_legible():
    hub = PizarronHub()
    mcp = crear_mcp(hub)
    es_error, texto = await _llamar(mcp, "formula", {"id": "f", "latex": "y", "junto_a": "nada"})
    assert es_error and "no existe el elemento «nada»" in texto
    assert hub.snapshot()["elementos"] == []


async def test_cadenas_vacias_cuentan_como_no_dadas():
    hub = PizarronHub()
    mcp = crear_mcp(hub)
    es_error, _ = await _llamar(mcp, "formula", {"id": "f", "latex": "y", "junto_a": "", "debajo_de": ""})
    assert not es_error and hub.snapshot()["elementos"][0]["posicion"] is None


async def test_las_seis_herramientas_de_dibujo_aceptan_grupo():
    hub = PizarronHub()
    mcp = crear_mcp(hub)
    for nombre, args in [
        ("formula", {"latex": "x"}),
        ("pasos", {"lineas": ["x"]}),
        ("grafica_2d", {"funciones": [{"expr": "x"}], "dominio": [0, 1]}),
        ("histograma", {"datos": [1, 2, 2, 3]}),
        ("superficie", {"z": "x*y", "rango_x": [0, 1], "rango_y": [0, 1]}),
        ("campo_vectorial", {"F": ["-y", "x"], "rango": [-1, 1]}),
    ]:
        es_error, texto = await _llamar(mcp, nombre, {"id": nombre, "grupo": "idea", **args})
        assert not es_error, texto
    assert [e["grupo"] for e in hub.snapshot()["elementos"]] == ["idea"] * 6


async def test_grupo_vacio_cuenta_como_sin_grupo():
    hub = PizarronHub()
    await _llamar(crear_mcp(hub), "formula", {"id": "f", "latex": "y", "grupo": ""})
    assert hub.snapshot()["elementos"][0]["grupo"] is None


# --- topes de cantidad y de largo ---------------------------------------------
G2D = {"id": "g", "funciones": [{"expr": "x"}], "dominio": [0, 1]}


@pytest.mark.parametrize("nombre,args,mensaje", [
    ("formula", {"id": "f", "latex": "x" * 5001}, "5000"),
    ("formula", {"id": "f" * 101, "latex": "x"}, "100"),
    ("formula", {"id": "f", "latex": "x", "titulo": "t" * 301}, "300"),
    ("formula", {"id": "f", "latex": "x", "grupo": "g" * 101}, "100"),
    ("formula", {"id": "f", "latex": "x", "junto_a": "g" * 101}, "100"),
    ("pasos", {"id": "p", "lineas": ["x"] * 51}, "50 líneas"),
    ("pasos", {"id": "p", "lineas": ["x", "x" * 5001]}, "5000"),
    ("grafica_2d", {**G2D, "funciones": [{"expr": "x"}] * 11}, "10 funciones"),
    ("grafica_2d", {**G2D, "puntos": [{"x": 0, "y": 0}] * 201}, "200 puntos"),
    ("grafica_2d", {**G2D, "funciones": [{"expr": "x", "etiqueta": "e" * 201}]}, "200 caracteres"),
    ("grafica_2d", {**G2D, "puntos": [{"x": 0, "y": 0, "etiqueta": "e" * 201}]}, "200 caracteres"),
    ("histograma", {"id": "h", "datos": [1.0] * 10_001}, "10000 datos"),
    ("superficie", {"id": "s", "z": "x", "rango_x": [0, 1], "rango_y": [0, 1], "titulo": "t" * 301}, "300"),
    ("campo_vectorial", {"id": "c", "F": ["x", "y"], "rango": [0, 1], "titulo": "t" * 301}, "300"),
    ("plan_mostrar", {"titulo": "t" * 301, "secciones": []}, "300"),
    ("plan_mostrar", {"titulo": "t", "secciones": [{"id": "s", "titulo": "t"}] * 51}, "50 secciones"),
    ("plan_mostrar", {"titulo": "t", "secciones": [{"id": "s", "titulo": "t", "objetivo": "o" * 1001}]}, "1000"),
])
async def test_dibujos_con_tope_no_dibujan(nombre, args, mensaje):
    hub = PizarronHub()
    es_error, texto = await _llamar(crear_mcp(hub), nombre, args)
    assert es_error and "máximo" in texto and mensaje in texto
    assert hub.snapshot()["elementos"] == [] and hub.snapshot()["plan"] is None


@pytest.mark.parametrize("nombre,args,mensaje", [
    ("derivar", {"expr": "x", "var": "x", "orden": 21}, "orden 20"),
    ("gradiente", {"expr": "x", "vars": ["x"] * 7}, "6 variables"),
    ("hessiana", {"expr": "x", "vars": ["x"] * 7}, "6 variables"),
    ("puntos_criticos", {"expr": "x", "vars": ["x"] * 7}, "6 variables"),
    ("integrar", {"expr": "x", "limites": [{"var": "x"}] * 5}, "4 límites"),
    ("estadistica", {"datos": [1.0] * 10_001}, "10000 datos"),
    ("distribucion", {"nombre": "binomial", "params": {"n": 1e300, "p": 0.5}, "operacion": "resumen"}, "1000000000"),
    ("distribucion", {"nombre": "hipergeometrica", "params": {"N": 1e300, "K": 1, "n": 1}, "operacion": "resumen"},
     "1000000000"),
])
async def test_calculos_con_tope(nombre, args, mensaje):
    es_error, texto = await _llamar(crear_mcp(PizarronHub()), nombre, args)
    assert es_error and "máximo" in texto and mensaje in texto


async def test_en_el_tope_todavia_se_puede():
    mcp = crear_mcp(PizarronHub())
    for nombre, args in [
        ("formula", {"id": "f" * 100, "latex": "x" * 5000, "titulo": "t" * 300}),
        ("pasos", {"id": "p", "lineas": ["x"] * 50}),
        ("grafica_2d", {**G2D, "funciones": [{"expr": "x", "etiqueta": "e" * 200}] * 10,
                        "puntos": [{"x": 0, "y": 0}] * 200}),
        ("histograma", {"id": "h", "datos": [1.0] * 10_000}),
        ("derivar", {"expr": "exp(2x)", "var": "x", "orden": 20}),
    ]:
        es_error, texto = await _llamar(mcp, nombre, args)
        assert not es_error, texto
