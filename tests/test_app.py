from fastapi.testclient import TestClient

from tutor.app import crear_app


def test_pagina_y_websocket_snapshot():
    with TestClient(crear_app()) as c:
        assert c.get("/").status_code == 200
        with c.websocket_connect("/ws") as ws:
            assert ws.receive_json()["tipo"] == "snapshot"
