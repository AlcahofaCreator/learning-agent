"""Configuración del servidor desde variables de entorno."""

from __future__ import annotations

import os
import shlex
from dataclasses import dataclass
from pathlib import Path

RAIZ_REPO = Path(__file__).resolve().parents[2]
CARPETA_WEB = RAIZ_REPO / "web"


@dataclass(frozen=True)
class Config:
    puerto: int = 8765
    datos: Path = RAIZ_REPO / "datos"
    voz: str = "es-MX-DaliaNeural"
    velocidad: str = "+0%"
    modelo: str = "sonnet"
    esfuerzo: str | None = None  # --effort de Claude Code (low, medium, high…); None = el de siempre
    comando_claude: list[str] | None = None
    carpeta_sesion: Path = RAIZ_REPO / "sesion"


def cargar_config() -> Config:
    puerto = int(os.environ.get("TUTOR_PUERTO", "8765"))
    datos = Path(os.environ["TUTOR_DATOS"]) if os.environ.get("TUTOR_DATOS") else RAIZ_REPO / "datos"
    comando = os.environ.get("TUTOR_COMANDO_CLAUDE")
    return Config(
        puerto=puerto,
        datos=datos,
        voz=os.environ.get("TUTOR_VOZ", "es-MX-DaliaNeural"),
        velocidad=os.environ.get("TUTOR_VELOCIDAD", "+0%"),
        modelo=os.environ.get("TUTOR_MODELO", "sonnet"),
        esfuerzo=os.environ.get("TUTOR_ESFUERZO") or None,
        comando_claude=shlex.split(comando, posix=False) if comando else None,
    )
