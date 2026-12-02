"""Aplicación web: página del pizarrón, WebSocket y (en la tarea 8) el endpoint MCP."""

from __future__ import annotations

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from .config import CARPETA_WEB
from .pizarron.hub import PizarronHub


def crear_app(hub: PizarronHub | None = None) -> FastAPI:
    hub = hub or PizarronHub()
    app = FastAPI(title="Pizarrón del tutor")
    app.state.hub = hub

    @app.get("/", include_in_schema=False)
    async def pagina() -> FileResponse:
        return FileResponse(CARPETA_WEB / "index.html")

    @app.websocket("/ws")
    async def ws(socket: WebSocket) -> None:
        await socket.accept()
        await hub.conectar(socket)
        try:
            while True:
                await socket.receive_text()  # la página no manda nada por ahora
        except WebSocketDisconnect:
            pass
        finally:
            hub.desconectar(socket)

    app.mount("/static", StaticFiles(directory=CARPETA_WEB), name="static")
    return app
