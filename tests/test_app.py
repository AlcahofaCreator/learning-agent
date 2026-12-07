import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from tutor.app import crear_app
from tutor.config import Config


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


@pytest.mark.parametrize("origen", [None, "http://localhost:9123", "http://127.0.0.1:9123"])
def test_ws_acepta_la_pagina_y_a_quien_no_es_navegador(tmp_path, origen):
    app = crear_app(config=Config(puerto=9123, datos=tmp_path / "d"))
    with TestClient(app) as c:
        with c.websocket_connect("ws://localhost:9123/ws", headers={"Origin": origen} if origen else {}) as ws:
            assert ws.receive_json()["tipo"] == "snapshot"


@pytest.mark.parametrize("origen", [
    "https://ejemplo.com", "null", "", "http://localhost:9124", "http://localhost", "https://localhost:9123",
    "http://localhost:9123.ejemplo.com", "http://ejemplo.com:9123",
])
def test_ws_rechaza_otras_paginas(tmp_path, origen):
    # Cualquier página abierta en el navegador puede intentar un WebSocket a localhost.
    app = crear_app(config=Config(puerto=9123, datos=tmp_path / "d"))
    with TestClient(app) as c:
        with pytest.raises(WebSocketDisconnect) as cierre:
            with c.websocket_connect("ws://localhost:9123/ws", headers={"Origin": origen}) as ws:
                ws.receive_json()
        assert cierre.value.code == 1008
        assert not app.state.hub.conexiones


def test_ws_usa_el_puerto_que_recibe_la_app(tmp_path):
    app = crear_app(config=Config(puerto=9123, datos=tmp_path / "d"), puerto=9200)
    with TestClient(app) as c:
        with c.websocket_connect("ws://localhost:9200/ws", headers={"Origin": "http://localhost:9200"}) as ws:
            assert ws.receive_json()["tipo"] == "snapshot"
        with pytest.raises(WebSocketDisconnect):
            with c.websocket_connect("ws://localhost:9200/ws", headers={"Origin": "http://localhost:9123"}) as ws:
                ws.receive_json()
