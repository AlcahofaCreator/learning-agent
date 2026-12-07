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
