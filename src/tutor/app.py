"""Aplicación web: página del pizarrón, WebSocket y endpoints MCP en /mcp y /mcp-voz."""

from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles

from .calculo.limite import precalentar
from .config import CARPETA_WEB, Config, cargar_config
from .mcp_server import crear_mcp
from .orquestador.fila import HubDeVoz
from .pizarron.hub import PizarronHub
from .voz.muletillas import Muletillas
from .voz.tts import AlmacenAudio, EdgeTTS, MotorTTS, Voz


registro = logging.getLogger(__name__)


async def _preparar_muletillas(muletillas: Muletillas) -> None:
    """Pregenera las muletillas en segundo plano; un fallo nunca rompe el arranque."""
    try:
        await muletillas.preparar()
    except asyncio.CancelledError:
        raise
    except Exception:
        registro.warning("No se pudieron preparar las muletillas", exc_info=True)


def crear_app(
    hub: PizarronHub | None = None,
    *,
    config: Config | None = None,
    motor_tts: MotorTTS | None = None,
) -> FastAPI:
    hub = hub or PizarronHub()
    config = config or cargar_config()
    motor = motor_tts or EdgeTTS(config.voz, config.velocidad)
    voz = Voz(motor)
    carpeta_muletillas = config.datos / "cache" / "muletillas"
    carpeta_muletillas.mkdir(parents=True, exist_ok=True)
    muletillas = Muletillas(carpeta_muletillas, motor, config.voz)
    almacen = AlmacenAudio()
    hub_voz = HubDeVoz(hub)
    mcp = crear_mcp(hub)
    # La ruta /mcp de la app MCP se agrega tal cual a FastAPI: responde sin redirección.
    mcp_app = mcp.streamable_http_app(streamable_http_path="/mcp", stateless_http=True)
    # Segundo MCP, el que usa el tutor por voz: sus dibujos pasan por la fila del turno.
    mcp_voz = crear_mcp(hub_voz)
    mcp_voz_app = mcp_voz.streamable_http_app(streamable_http_path="/mcp-voz", stateless_http=True)

    @asynccontextmanager
    async def ciclo_de_vida(_: FastAPI):
        # arranca el proceso de cálculo en segundo plano para que la primera llamada sea rápida
        calentando = asyncio.create_task(precalentar())
        preparando = asyncio.create_task(_preparar_muletillas(muletillas))
        async with (
            mcp_app.router.lifespan_context(mcp_app),
            mcp_voz_app.router.lifespan_context(mcp_voz_app),
        ):
            yield
        calentando.cancel()
        preparando.cancel()

    app = FastAPI(title="Pizarrón del tutor", lifespan=ciclo_de_vida)
    app.state.hub = hub
    app.state.mcp = mcp
    app.state.config = config
    app.state.voz = voz
    app.state.almacen = almacen
    app.state.hub_voz = hub_voz
    app.state.muletillas = muletillas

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

    @app.get("/audio/{id}", include_in_schema=False)
    async def audio(id: str) -> Response:
        datos = almacen.obtener(id)
        if datos is None:
            return Response(status_code=404)
        return Response(datos, media_type="audio/mpeg")

    app.router.routes.extend(mcp_app.routes)
    app.router.routes.extend(mcp_voz_app.routes)
    app.mount("/muletillas", StaticFiles(directory=carpeta_muletillas), name="muletillas")
    app.mount("/static", StaticFiles(directory=CARPETA_WEB), name="static")
    return app
