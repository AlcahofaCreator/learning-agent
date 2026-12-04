"""Síntesis de voz (TTS) intercambiable, con respaldo a la voz del navegador."""

from __future__ import annotations

import asyncio
import logging
import uuid
from collections import OrderedDict
from contextlib import aclosing
from collections.abc import Awaitable, Callable
from typing import Protocol

import edge_tts

from .pronunciacion import pronunciar

registro = logging.getLogger(__name__)


class MotorTTS(Protocol):
    async def sintetizar(self, texto: str) -> bytes:
        """Devuelve el audio (mp3) del texto."""
        ...


class EdgeTTS:
    """edge-tts a veces se cuelga (~1 de cada 6 llamadas): cada intento tiene tope y se reintenta.

    El tope de cada intento crece con el largo del texto (`espera_intento + 0.012 * len(texto)`).
    En el peor caso tarda `cota(texto)` y lanza una sola vez. Como máximo `MAX_PARALELAS` síntesis a la vez.
    """

    MAX_PARALELAS = 3
    SEGUNDOS_POR_CARACTER = 0.012

    def __init__(self, voz: str, velocidad: str, espera_intento: float = 4.0, reintentos: int = 2) -> None:
        self.voz = voz
        self.velocidad = velocidad
        self.espera_intento = espera_intento
        self.reintentos = reintentos
        self._cupo = asyncio.Semaphore(self.MAX_PARALELAS)

    def espera_para(self, texto: str) -> float:
        """Tope de un intento para este texto."""
        return self.espera_intento + self.SEGUNDOS_POR_CARACTER * len(texto)

    def cota(self, texto: str) -> float:
        """Peor caso de `sintetizar` (sin contar la espera por un cupo)."""
        return (self.reintentos + 1) * self.espera_para(texto)

    async def sintetizar(self, texto: str) -> bytes:
        ultimo: Exception | None = None
        for intento in range(1, self.reintentos + 2):
            try:
                async with self._cupo:  # el `async with` libera el cupo aunque se cancele la espera
                    return await asyncio.wait_for(self._intento(texto), self.espera_para(texto))
            except asyncio.CancelledError:
                raise
            except Exception as e:  # incluye TimeoutError: wait_for ya canceló el intento
                ultimo = e
                registro.info("edge-tts falló en el intento %d: %r", intento, e)
        raise RuntimeError(f"edge-tts falló {self.reintentos + 1} veces") from ultimo

    async def _intento(self, texto: str) -> bytes:
        datos = bytearray()
        # Communicate nuevo en cada intento; aclosing cierra la conexión aunque se cancele.
        async with aclosing(edge_tts.Communicate(texto, self.voz, rate=self.velocidad).stream()) as flujo:
            async for parte in flujo:
                if parte["type"] == "audio":
                    datos.extend(parte["data"])
        if not datos:
            raise RuntimeError("edge-tts no devolvió audio")
        return bytes(datos)


class Voz:
    """Envuelve un motor; tras `max_fallos` fallos seguidos pasa al navegador."""

    def __init__(
        self, motor: MotorTTS, max_fallos: int = 3, pronunciador: Callable[[str], str] | None = None
    ) -> None:
        self.motor = motor
        self.pronunciar = pronunciador or pronunciar
        self.max_fallos = max_fallos
        self.usando_navegador = False
        self.on_cambio_a_navegador: Callable[[], Awaitable[None]] | None = None
        self._fallos = 0

    async def sintetizar(self, texto: str) -> bytes | None:
        """Audio mp3, o `None` si la voz la debe decir el navegador."""
        if self.usando_navegador or not texto.strip():
            return None
        try:
            audio = await self.motor.sintetizar(self.pronunciar(texto))
        except Exception:
            self._fallos += 1
            registro.warning(
                "Falló la síntesis de voz (%d de %d)", self._fallos, self.max_fallos, exc_info=True
            )
            if self._fallos >= self.max_fallos:
                self.usando_navegador = True
                registro.warning("Se usará la voz del navegador el resto de la sesión")
                if self.on_cambio_a_navegador is not None:
                    await self.on_cambio_a_navegador()
            return None
        self._fallos = 0
        return audio


class AlmacenAudio:
    """Guarda en memoria los últimos audios generados (máximo 200)."""

    MAXIMO = 200

    def __init__(self) -> None:
        self._audios: OrderedDict[str, bytes] = OrderedDict()

    def guardar(self, datos: bytes) -> str:
        id_ = uuid.uuid4().hex
        self._audios[id_] = datos
        while len(self._audios) > self.MAXIMO:
            self._audios.popitem(last=False)
        return id_

    def obtener(self, id: str) -> bytes | None:
        return self._audios.get(id)
