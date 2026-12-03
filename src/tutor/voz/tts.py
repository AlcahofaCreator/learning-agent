"""Síntesis de voz (TTS) intercambiable, con respaldo a la voz del navegador."""

from __future__ import annotations

import logging
import uuid
from collections import OrderedDict
from collections.abc import Awaitable, Callable
from typing import Protocol

import edge_tts

registro = logging.getLogger(__name__)


class MotorTTS(Protocol):
    async def sintetizar(self, texto: str) -> bytes:
        """Devuelve el audio (mp3) del texto."""
        ...


class EdgeTTS:
    def __init__(self, voz: str, velocidad: str) -> None:
        self.voz = voz
        self.velocidad = velocidad

    async def sintetizar(self, texto: str) -> bytes:
        datos = bytearray()
        async for parte in edge_tts.Communicate(texto, self.voz, rate=self.velocidad).stream():
            if parte["type"] == "audio":
                datos.extend(parte["data"])
        if not datos:
            raise RuntimeError("edge-tts no devolvió audio")
        return bytes(datos)


class Voz:
    """Envuelve un motor; tras `max_fallos` fallos seguidos pasa al navegador."""

    def __init__(self, motor: MotorTTS, max_fallos: int = 3) -> None:
        self.motor = motor
        self.max_fallos = max_fallos
        self.usando_navegador = False
        self.on_cambio_a_navegador: Callable[[], Awaitable[None]] | None = None
        self._fallos = 0

    async def sintetizar(self, texto: str) -> bytes | None:
        """Audio mp3, o `None` si la voz la debe decir el navegador."""
        if self.usando_navegador or not texto.strip():
            return None
        try:
            audio = await self.motor.sintetizar(texto)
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
