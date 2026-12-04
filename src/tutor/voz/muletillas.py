"""Muletillas: frases cortas pregeneradas que suenan mientras Claude piensa."""

from __future__ import annotations

import hashlib
import logging
import random
from pathlib import Path

from .tts import MotorTTS

registro = logging.getLogger(__name__)

CATALOGO: dict[str, list[str]] = {
    # justo después de que el alumno habla
    "arranque": [
        "Déjame pensarlo tantito.",
        "Va, a ver…",
        "Mmm, buena pregunta.",
        "Okey, vamos a verlo.",
    ],
    # mientras corre una herramienta o un subagente
    "trabajando": [
        "Dame un segundo, lo estoy calculando.",
        "Ahorita lo saco.",
        "Ya casi, un momento.",
        "Estoy revisando los números.",
    ],
}


class Muletillas:
    def __init__(self, carpeta: Path, motor: MotorTTS, voz_id: str) -> None:
        self.carpeta = carpeta
        self.motor = motor
        self.voz_id = voz_id
        self._listas: dict[str, list[dict]] = {}
        self._ultima: dict[str, str] = {}

    def _archivo(self, texto: str) -> str:
        return hashlib.sha1((self.voz_id + texto).encode("utf-8")).hexdigest()[:12] + ".mp3"

    async def preparar(self) -> None:
        """Genera las muletillas que falten; si el motor falla, se deshabilita esa frase."""
        self.carpeta.mkdir(parents=True, exist_ok=True)
        for situacion, frases in CATALOGO.items():
            listas = []
            for texto in frases:
                nombre = self._archivo(texto)
                ruta = self.carpeta / nombre
                if not ruta.exists():
                    try:
                        audio = await self.motor.sintetizar(texto)
                        temporal = ruta.with_suffix(".tmp")
                        temporal.write_bytes(audio)
                        temporal.replace(ruta)
                    except Exception:
                        registro.warning("No se pudo generar la muletilla %r", texto, exc_info=True)
                        continue
                listas.append({"texto": texto, "audio": f"/muletillas/{nombre}"})
            self._listas[situacion] = listas

    def elegir(self, situacion: str) -> dict | None:
        """Una muletilla de la situación, distinta de la última que se dio."""
        opciones = self._listas.get(situacion)
        if not opciones:
            return None
        distintas = [o for o in opciones if o["texto"] != self._ultima.get(situacion)]
        elegida = random.choice(distintas or opciones)
        self._ultima[situacion] = elegida["texto"]
        return elegida
