"""Fila ordenada del turno: sincroniza las frases (voz) con los dibujos del pizarrón."""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field

from ..pizarron.hub import PizarronHub
from ..voz.tts import AlmacenAudio, Voz

registro = logging.getLogger(__name__)

DIBUJOS = frozenset(
    f"mcp__pizarron__{nombre}"
    for nombre in (
        "plan_mostrar", "plan_avanzar", "formula", "pasos", "grafica_2d", "histograma",
        "superficie", "campo_vectorial", "resaltar", "borrar", "limpiar",
    )
)


@dataclass
class _Item:
    tipo: str  # "frase" | "dibujo"
    texto: str = ""
    mensaje: dict = field(default_factory=dict)
    tts: asyncio.Task | None = None
    enviado: bool = False


class FilaTurno:
    """Un turno: frases y dibujos salen hacia la pestaña activa en el orden en que llegaron."""

    def __init__(
        self,
        turno: int,
        voz: Voz,
        almacen: AlmacenAudio,
        enviar: Callable[[dict], Awaitable[None]],
        difundir_otros: Callable[[dict], Awaitable[None]],
        espera_emparejar: float = 2.0,
    ) -> None:
        self.turno = turno
        self.activa = True
        self.frases_emitidas: list[str] = []
        self.t_primera_frase: float | None = None
        self.t_ultima_frase: float | None = None
        self._voz = voz
        self._almacen = almacen
        self._enviar = enviar
        self._difundir_otros = difundir_otros
        self._espera = espera_emparejar
        self._items: list[_Item] = []
        self._cola: asyncio.Queue[_Item | None] = asyncio.Queue()
        self._vistas = 0
        self._llegadas = 0
        self._cambio = asyncio.Event()
        self._emisor = asyncio.create_task(self._emitir())

    # --- entrada -------------------------------------------------------------
    def agregar_frase(self, texto: str) -> None:
        if not self.activa:
            return
        item = _Item("frase", texto=texto, tts=asyncio.create_task(self._voz.sintetizar(texto)))
        self._items.append(item)
        self._cola.put_nowait(item)

    def agregar_dibujo(self, mensaje: dict) -> None:
        if not self.activa:
            return
        item = _Item("dibujo", mensaje=mensaje)
        self._items.append(item)
        self._cola.put_nowait(item)

    def herramienta_vista(self) -> None:
        """El orquestador vio un `tool_use` de dibujo: ya están en la fila las frases previas."""
        self._vistas += 1
        self._cambio.set()

    async def esperar_turno_de_dibujo(self) -> None:
        mio = self._llegadas
        self._llegadas += 1
        limite = time.monotonic() + self._espera
        while self._vistas <= mio and self.activa:
            restante = limite - time.monotonic()
            if restante <= 0:
                registro.warning("No llegó el tool_use que acompaña al dibujo; se dibuja de todos modos")
                return
            self._cambio.clear()
            if self._vistas > mio:
                return
            try:
                await asyncio.wait_for(self._cambio.wait(), restante)
            except TimeoutError:
                registro.warning("No llegó el tool_use que acompaña al dibujo; se dibuja de todos modos")
                return

    # --- cierre --------------------------------------------------------------
    async def cerrar(self) -> None:
        """No entra nada más; espera a que todo lo pendiente se emita."""
        if self.activa:
            self.activa = False
            self._cola.put_nowait(None)
        await asyncio.gather(self._emisor, return_exceptions=True)

    async def interrumpir(self) -> list[dict]:
        """Cancela voz y emisor; devuelve los dibujos que no alcanzaron a enviarse."""
        self.activa = False
        self._emisor.cancel()
        tareas = [i.tts for i in self._items if i.tts is not None]
        for t in tareas:
            t.cancel()
        await asyncio.gather(self._emisor, *tareas, return_exceptions=True)
        self._cambio.set()
        return [i.mensaje for i in self._items if i.tipo == "dibujo" and not i.enviado]

    # --- emisor --------------------------------------------------------------
    async def _emitir(self) -> None:
        while (item := await self._cola.get()) is not None:
            try:
                if item.tipo == "frase":
                    await self._emitir_frase(item)
                else:
                    await self._enviar({"tipo": "dibujo", "turno": self.turno, "mensaje": item.mensaje})
                    item.enviado = True
                    await self._difundir_otros(item.mensaje)
            except asyncio.CancelledError:
                raise
            except Exception:
                registro.warning("No se pudo enviar un elemento del turno", exc_info=True)

    async def _emitir_frase(self, item: _Item) -> None:
        try:
            audio = await item.tts
        except asyncio.CancelledError:
            raise
        except Exception:
            registro.warning("Falló la voz de una frase; se manda sin audio", exc_info=True)
            audio = None
        url = f"/audio/{self._almacen.guardar(audio)}" if audio else None
        await self._enviar({"tipo": "frase", "turno": self.turno, "texto": item.texto, "audio": url})
        item.enviado = True
        ahora = time.monotonic()
        if self.t_primera_frase is None:
            self.t_primera_frase = ahora
        self.t_ultima_frase = ahora
        self.frases_emitidas.append(item.texto)


class HubDeVoz:
    """Mismos métodos que `PizarronHub`; durante un turno encola los dibujos en la fila."""

    def __init__(self, hub: PizarronHub) -> None:
        self.hub = hub
        self.fila: FilaTurno | None = None

    async def _op(self, nombre: str, *args):
        fila = self.fila
        operacion = getattr(self.hub, nombre)
        if fila is None or not fila.activa:
            return await operacion(*args)
        await fila.esperar_turno_de_dibujo()
        mensaje = await operacion(*args, difundir=False)
        if fila.activa:
            fila.agregar_dibujo(mensaje)
        else:  # el turno se cerró mientras esperaba: difusión normal
            await self.hub.difundir(mensaje)
        return mensaje

    async def mostrar_plan(self, plan):
        return await self._op("mostrar_plan", plan)

    async def avanzar(self, seccion_id: str):
        return await self._op("avanzar", seccion_id)

    async def poner(self, elemento):
        return await self._op("poner", elemento)

    async def resaltar(self, id: str):
        return await self._op("resaltar", id)

    async def borrar(self, id: str):
        return await self._op("borrar", id)

    async def limpiar(self):
        return await self._op("limpiar")
