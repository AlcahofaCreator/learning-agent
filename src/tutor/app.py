"""Aplicación web: página del pizarrón, WebSocket y endpoints MCP en /mcp y /mcp-voz."""

from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import Callable
from contextlib import asynccontextmanager

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from mcp.server.transport_security import TransportSecuritySettings
from starlette.datastructures import MutableHeaders
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from .calculo.limite import precalentar
from .config import CARPETA_WEB, Config, cargar_config
from .mcp_server import crear_mcp
from .orquestador.clase import Clase
from .orquestador.fila import HubDeVoz
from .orquestador.proceso import ProcesoClaude, comando_claude
from .pizarron.hub import PizarronHub
from .voz.muletillas import NOMBRE_MP3, Muletillas
from .voz.pronunciacion import Pronunciador
from .voz.tts import AlmacenAudio, EdgeTTS, MotorTTS, Voz


# Los únicos nombres con los que se llega al servidor, que solo escucha en 127.0.0.1.
ANFITRIONES = ("localhost", "127.0.0.1")

# La página y sus archivos se revalidan en cada carga (con ETag, sin cambios responde 304):
# si no, Chrome reutiliza por horas una versión vieja de los módulos tras actualizar el código.
SIN_CACHE = {"Cache-Control": "no-cache"}


class EstaticosSinCache(StaticFiles):
    def file_response(self, *args, **kwargs) -> Response:
        respuesta = super().file_response(*args, **kwargs)
        respuesta.headers.update(SIN_CACHE)
        return respuesta


class EstaticosMuletillas(StaticFiles):
    """Solo los mp3 que genera Muletillas, siempre como audio: la carpeta está dentro de los datos y
    cualquier otro archivo que aparezca ahí (una página, por ejemplo) no se sirve."""

    async def get_response(self, path: str, scope: Scope) -> Response:
        if not NOMBRE_MP3.fullmatch(path):
            return Response(status_code=404)
        return await super().get_response(path, scope)

    def file_response(self, *args, **kwargs) -> Response:
        respuesta = super().file_response(*args, **kwargs)
        respuesta.headers.update({"Content-Type": "audio/mpeg", "X-Content-Type-Options": "nosniff"})
        return respuesta


class SinMarcos:
    """Impide que otra página muestre el pizarrón en un marco, para que no pueda provocar clics en
    él. Es ASGI puro: no retiene las respuestas en flujo de /mcp."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        async def enviar(mensaje: Message) -> None:
            if mensaje["type"] == "http.response.start":
                MutableHeaders(scope=mensaje).update(
                    {"X-Frame-Options": "DENY", "Content-Security-Policy": "frame-ancestors 'none'"}
                )
            await send(mensaje)

        await self.app(scope, receive, enviar)


registro = logging.getLogger(__name__)


async def _preparar_muletillas(muletillas: Muletillas) -> None:
    """Pregenera las muletillas en segundo plano; un fallo nunca rompe el arranque."""
    try:
        await muletillas.preparar()
    except asyncio.CancelledError:
        raise
    except Exception:
        registro.warning("No se pudieron preparar las muletillas", exc_info=True)


def _leer_json(texto: str | None) -> dict | None:
    """El objeto JSON de un mensaje de texto, o None si no lo es."""
    if not isinstance(texto, str):
        return None
    try:
        datos = json.loads(texto)
    except ValueError:
        return None
    return datos if isinstance(datos, dict) else None


def crear_app(
    hub: PizarronHub | None = None,
    *,
    config: Config | None = None,
    motor_tts: MotorTTS | None = None,
    fabrica_proceso: Callable[[], ProcesoClaude] | None = None,
    puerto: int | None = None,
) -> FastAPI:
    """Arma la app. `fabrica_proceso` crea el proceso de Claude Code de la clase por voz (por
    defecto, `claude` con `datos/cache/mcp-voz.json`); `puerto` es en el que escucha la app: el de
    `/mcp-voz` en ese archivo y el de los orígenes permitidos (por defecto, `config.puerto`)."""
    hub = hub or PizarronHub()
    config = config or cargar_config()
    puerto = puerto or config.puerto
    origenes = [f"http://{anfitrion}:{puerto}" for anfitrion in ANFITRIONES]
    motor = motor_tts or EdgeTTS(config.voz, config.velocidad)
    pronunciador = Pronunciador.desde_archivo(config.datos / "pronunciaciones.json")
    voz = Voz(motor, pronunciador=pronunciador)
    carpeta_muletillas = config.datos / "cache" / "muletillas"
    carpeta_muletillas.mkdir(parents=True, exist_ok=True)
    muletillas = Muletillas(carpeta_muletillas, motor, config.voz, pronunciador)
    almacen = AlmacenAudio()
    hub_voz = HubDeVoz(hub)
    # Explícita, para no depender de lo que el SDK de MCP active por defecto.
    seguridad_mcp = TransportSecuritySettings(
        enable_dns_rebinding_protection=True,
        allowed_hosts=[f"{anfitrion}:{puerto}" for anfitrion in ANFITRIONES],
        allowed_origins=origenes,
    )
    mcp = crear_mcp(hub)
    # La ruta /mcp de la app MCP se agrega tal cual a FastAPI: responde sin redirección.
    mcp_app = mcp.streamable_http_app(
        streamable_http_path="/mcp", stateless_http=True, transport_security=seguridad_mcp
    )
    # Segundo MCP, el que usa el tutor por voz: sus dibujos pasan por la fila del turno.
    mcp_voz = crear_mcp(hub_voz)
    mcp_voz_app = mcp_voz.streamable_http_app(
        streamable_http_path="/mcp-voz", stateless_http=True, transport_security=seguridad_mcp
    )
    # El Claude Code de la clase por voz solo ve este servidor MCP, con el nombre `pizarron`.
    mcp_json = config.datos / "cache" / "mcp-voz.json"
    mcp_json.parent.mkdir(parents=True, exist_ok=True)
    url_mcp_voz = f"http://localhost:{puerto}/mcp-voz"
    mcp_json.write_text(
        json.dumps({"mcpServers": {"pizarron": {"type": "http", "url": url_mcp_voz}}}, indent=2),
        encoding="utf-8",
    )
    fabrica = fabrica_proceso or (
        lambda: ProcesoClaude(comando_claude(config, mcp_json), config.carpeta_sesion)
    )
    clase = Clase(
        hub, hub_voz, voz, almacen, muletillas, fabrica, config.datos / "registros" / "voz.jsonl"
    )

    @asynccontextmanager
    async def ciclo_de_vida(_: FastAPI):
        # arranca el proceso de cálculo en segundo plano para que la primera llamada sea rápida
        calentando = asyncio.create_task(precalentar())
        preparando = asyncio.create_task(_preparar_muletillas(muletillas))
        async with (
            mcp_app.router.lifespan_context(mcp_app),
            mcp_voz_app.router.lifespan_context(mcp_voz_app),
        ):
            try:
                yield
            finally:
                await clase.cerrar()  # mata el proceso de Claude Code
        calentando.cancel()
        preparando.cancel()

    app = FastAPI(
        title="Pizarrón del tutor", lifespan=ciclo_de_vida, docs_url=None, redoc_url=None, openapi_url=None
    )
    # Un dominio ajeno que se haga apuntar a 127.0.0.1 (DNS rebinding) llega con su propio Host.
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=list(ANFITRIONES))
    app.add_middleware(SinMarcos)
    app.state.hub = hub
    app.state.mcp = mcp
    app.state.config = config
    app.state.voz = voz
    app.state.almacen = almacen
    app.state.hub_voz = hub_voz
    app.state.muletillas = muletillas
    app.state.clase = clase

    @app.get("/", include_in_schema=False)
    async def pagina() -> FileResponse:
        return FileResponse(CARPETA_WEB / "index.html", headers=SIN_CACHE)

    @app.websocket("/ws")
    async def ws(socket: WebSocket) -> None:
        # El navegador deja que cualquier página abra un WebSocket a localhost, pero siempre manda
        # su Origin. Sin Origin no es un navegador.
        origen = socket.headers.get("origin")
        if origen is not None and origen not in origenes:
            registro.warning("Rechacé una conexión a /ws desde otra página: %r", origen)
            await socket.close(code=1008)
            return
        await socket.accept()
        await hub.conectar(socket)
        try:
            await clase.conectar(socket)
            while True:
                recibido = await socket.receive()
                if recibido["type"] == "websocket.disconnect":
                    break
                msg = _leer_json(recibido.get("text"))
                if msg is None:
                    registro.info("La página mandó algo que no es un objeto JSON; lo ignoro")
                    continue
                try:
                    await clase.recibir(socket, msg)
                except Exception:
                    registro.warning("Falló un mensaje de la página", exc_info=True)
        except WebSocketDisconnect:
            pass
        finally:
            clase.desconectar(socket)
            hub.desconectar(socket)

    @app.get("/audio/{id}", include_in_schema=False)
    async def audio(id: str) -> Response:
        datos = almacen.obtener(id)
        if datos is None:
            return Response(status_code=404)
        return Response(datos, media_type="audio/mpeg")

    app.router.routes.extend(mcp_app.routes)
    app.router.routes.extend(mcp_voz_app.routes)
    app.mount("/muletillas", EstaticosMuletillas(directory=carpeta_muletillas), name="muletillas")
    app.mount("/static", EstaticosSinCache(directory=CARPETA_WEB), name="static")
    return app
