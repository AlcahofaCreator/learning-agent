"""Aplicación web: página del pizarrón, WebSocket y endpoint MCP en /mcp."""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from .calculo.limite import precalentar
from .config import CARPETA_WEB
from .mcp_server import crear_mcp
from .pizarron.hub import PizarronHub


def crear_app(hub: PizarronHub | None = None) -> FastAPI:
    hub = hub or PizarronHub()
    mcp = crear_mcp(hub)
    # La ruta /mcp de la app MCP se agrega tal cual a FastAPI: responde sin redirección.
    mcp_app = mcp.streamable_http_app(streamable_http_path="/mcp", stateless_http=True)

    @asynccontextmanager
    async def ciclo_de_vida(_: FastAPI):
        # arranca el proceso de cálculo en segundo plano para que la primera llamada sea rápida
        calentando = asyncio.create_task(precalentar())
        async with mcp_app.router.lifespan_context(mcp_app):
            yield
        calentando.cancel()

    app = FastAPI(title="Pizarrón del tutor", lifespan=ciclo_de_vida)
    app.state.hub = hub
    app.state.mcp = mcp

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

    app.router.routes.extend(mcp_app.routes)
    app.mount("/static", StaticFiles(directory=CARPETA_WEB), name="static")
    return app
