from fastapi.testclient import TestClient

from tutor.app import crear_app


def test_pagina_y_websocket_snapshot():
    with TestClient(crear_app()) as c:
        assert c.get("/").status_code == 200
        with c.websocket_connect("/ws") as ws:
            assert ws.receive_json()["tipo"] == "snapshot"


def test_la_pagina_y_sus_archivos_siempre_se_revalidan():
    # Sin esto Chrome reutiliza un voz.js viejo de su caché tras actualizar el código.
    with TestClient(crear_app()) as c:
        for ruta in ("/", "/static/js/voz.js", "/static/estilos.css"):
            r = c.get(ruta)
            assert r.status_code == 200, ruta
            assert r.headers.get("cache-control") == "no-cache", ruta
