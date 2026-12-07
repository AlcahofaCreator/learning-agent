import json
import socket
import threading
import time

import pytest
import uvicorn
from fastapi.testclient import TestClient
from starlette.testclient import WebSocketDenialResponse
from starlette.websockets import WebSocketDisconnect
from websockets.exceptions import ConnectionClosed
from websockets.sync.client import connect

from tutor import __main__ as principal
from tutor.app import crear_app
from tutor.config import Config
from tutor.orquestador.clase import MAX_TEXTO


URL = "http://localhost:8765"  # el servidor no responde al Host "testserver" que pone TestClient


def test_pagina_y_websocket_snapshot():
    with TestClient(crear_app(), base_url=URL) as c:
        assert c.get("/").status_code == 200
        with c.websocket_connect("ws://localhost:8765/ws") as ws:
            assert ws.receive_json()["tipo"] == "snapshot"


def test_la_pagina_y_sus_archivos_siempre_se_revalidan():
    # Sin esto Chrome reutiliza un voz.js viejo de su caché tras actualizar el código.
    with TestClient(crear_app(), base_url=URL) as c:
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


def test_el_servidor_corta_los_mensajes_enormes_del_ws(monkeypatch):
    # Arranca uvicorn con los mismos parámetros que `uv run tutor`, en un puerto libre.
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        puerto = s.getsockname()[1]
    monkeypatch.setenv("TUTOR_PUERTO", str(puerto))
    llamadas = []
    monkeypatch.setattr(principal.uvicorn, "run", lambda app, **opciones: llamadas.append((app, opciones)))
    principal.main()
    [(app, opciones)] = llamadas
    servidor = uvicorn.Server(uvicorn.Config(app, **opciones))
    hilo = threading.Thread(target=servidor.run, daemon=True)
    hilo.start()
    try:
        limite = time.monotonic() + 15
        while not servidor.started:
            assert time.monotonic() < limite, "uvicorn no arrancó"
            time.sleep(0.02)
        with connect(f"ws://127.0.0.1:{puerto}/ws", open_timeout=15) as ws:
            for _ in range(3):  # snapshot, historial y sesión
                ws.recv(timeout=15)
            # El mensaje legítimo más pesado: todo el texto que se acepta, en escapes \uXXXX\uXXXX.
            # (Con un tipo desconocido, para no abrir Claude Code.)
            ws.send(json.dumps({"tipo": "prueba", "texto": "😀" * MAX_TEXTO, "origen": "texto"}))
            ws.ping().wait(15)
            ws.send(json.dumps({"tipo": "prueba", "texto": "a" * 70_000}))
            with pytest.raises(ConnectionClosed) as cierre:
                ws.recv(timeout=15)
            assert cierre.value.rcvd.code == 1009
    finally:
        servidor.should_exit = True
        hilo.join(15)
    assert not hilo.is_alive(), "uvicorn no se detuvo"


def test_muletillas_solo_sirve_los_mp3_que_genera(tmp_path):
    app = crear_app(config=Config(puerto=9123, datos=tmp_path / "d"))
    carpeta = tmp_path / "d" / "cache" / "muletillas"
    ajenos = ["pagina.html", "0123456789ab.html", "0123456789ab.mp3.html", "otro.mp3", "0123456789AB.mp3",
              "0123456789ab.tmp"]
    with TestClient(app, base_url="http://localhost:9123") as c:
        limite = time.monotonic() + 15
        while (elegida := app.state.muletillas.elegir("trabajando")) is None:
            assert time.monotonic() < limite, "no se prepararon las muletillas"
            time.sleep(0.02)
        r = c.get(elegida["audio"])
        assert r.status_code == 200 and r.content == b"mp3-falso"
        assert r.headers["content-type"] == "audio/mpeg"
        assert r.headers["x-content-type-options"] == "nosniff"

        (carpeta / "sub").mkdir()
        for nombre in [*ajenos, "sub/0123456789ab.mp3"]:
            (carpeta / nombre).write_text("<script>alert(1)</script>", encoding="utf-8")
            assert c.get(f"/muletillas/{nombre}").status_code == 404, nombre


def test_no_publica_la_documentacion_de_la_api():
    with TestClient(crear_app(), base_url=URL) as c:
        for ruta in ("/docs", "/docs/oauth2-redirect", "/redoc", "/openapi.json"):
            assert c.get(ruta).status_code == 404, ruta


def test_solo_responde_a_los_nombres_locales():
    # Con DNS rebinding, el dominio de otra página apunta a 127.0.0.1 y llega con su propio Host.
    with TestClient(crear_app(), base_url=URL) as c:
        for host in ("localhost:8765", "127.0.0.1:8765"):
            assert c.get("/", headers={"Host": host}).status_code == 200, host
        for host in ("ejemplo.com", "ejemplo.com:8765", "localhost.ejemplo.com:8765", "testserver"):
            for ruta in ("/", "/static/js/voz.js", "/audio/nada", "/mcp"):
                assert c.get(ruta, headers={"Host": host}).status_code == 400, (host, ruta)
        with pytest.raises(WebSocketDenialResponse) as rechazo:
            with c.websocket_connect("ws://ejemplo.com:8765/ws") as ws:
                ws.receive_json()
        assert rechazo.value.status_code == 400


def test_ninguna_pagina_puede_meter_el_pizarron_en_un_marco():
    with TestClient(crear_app(), base_url=URL) as c:
        for ruta in ("/", "/static/index.html", "/no-existe"):
            r = c.get(ruta)
            assert r.headers.get("x-frame-options") == "DENY", ruta
            assert r.headers.get("content-security-policy") == "frame-ancestors 'none'", ruta


INICIALIZAR = {"jsonrpc": "2.0", "id": 1, "method": "initialize",
               "params": {"protocolVersion": "2025-06-18", "capabilities": {},
                          "clientInfo": {"name": "prueba", "version": "0"}}}


@pytest.mark.parametrize("ruta", ["/mcp", "/mcp-voz"])
def test_los_mcp_solo_aceptan_el_origen_y_el_host_de_la_app(tmp_path, ruta):
    app = crear_app(config=Config(puerto=9123, datos=tmp_path / "d"))
    with TestClient(app, base_url="http://localhost:9123") as c:
        def estado(**encabezados) -> int:
            aceptar = {"Accept": "application/json, text/event-stream"}
            return c.post(ruta, headers=aceptar | encabezados, json=INICIALIZAR).status_code

        assert estado() == 200  # Claude Code no manda Origin
        for anfitrion in ("localhost:9123", "127.0.0.1:9123"):
            assert estado(Host=anfitrion, Origin=f"http://{anfitrion}") == 200, anfitrion
        for origen in ("https://ejemplo.com", "null", "http://localhost:9124", "http://localhost:9123.ejemplo.com"):
            assert estado(Origin=origen) == 403, origen
        assert estado(Host="localhost:9124") == 421
