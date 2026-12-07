"""Muletillas: frases cortas pregeneradas que suenan mientras Claude piensa."""

from __future__ import annotations

import hashlib
import logging
import random
import re
from collections.abc import Callable
from pathlib import Path

from .pronunciacion import pronunciar
from .tts import MotorTTS

registro = logging.getLogger(__name__)

NOMBRE_MP3 = re.compile(r"[0-9a-f]{12}\.mp3")  # los nombres que da Muletillas._archivo

CATALOGO: dict[str, list[str]] = {
    # justo después de que el alumno habla
    "arranque": [
        # neutras: no adelantan nada de la respuesta, así no chocan si es corta ("Sí, es 5")
        "Hmm…",  # "Mmm" lo lee "eme eme eme"
        "A ver…",
        "Okey…",
        "Ajá…",
    ],
    # mientras corre una herramienta o un subagente
    "trabajando": [
        "Dame un segundo, lo estoy calculando.",
        "Ahorita lo saco.",
        "Ya casi, un momento.",
        "Un momentito, ya casi lo tengo.",
    ],
}


class Muletillas:
    def __init__(
        self, carpeta: Path, motor: MotorTTS, voz_id: str, pronunciador: Callable[[str], str] | None = None
    ) -> None:
        self.carpeta = carpeta
        self.motor = motor
        self.voz_id = voz_id
        self.pronunciar = pronunciador or pronunciar
        self._listas: dict[str, list[dict]] = {}
        self._ultima: dict[str, str] = {}

    def _archivo(self, hablado: str) -> str:
        """El nombre depende de lo que suena: si cambia la pronunciación, se regenera el mp3."""
        return hashlib.sha1((self.voz_id + hablado).encode("utf-8")).hexdigest()[:12] + ".mp3"

    async def preparar(self) -> None:
        """Genera las muletillas que falten; si el motor falla, se deshabilita esa frase."""
        self.carpeta.mkdir(parents=True, exist_ok=True)
        for situacion, frases in CATALOGO.items():
            listas = []
            for texto in frases:
                hablado = self.pronunciar(texto)
                nombre = self._archivo(hablado)
                ruta = self.carpeta / nombre
                if not ruta.exists():
                    try:
                        audio = await self.motor.sintetizar(hablado)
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
