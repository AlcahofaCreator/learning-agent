"""Configuración del servidor desde variables de entorno."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

RAIZ_REPO = Path(__file__).resolve().parents[2]
CARPETA_WEB = RAIZ_REPO / "web"


@dataclass(frozen=True)
class Config:
    puerto: int = 8765
    datos: Path = RAIZ_REPO / "datos"


def cargar_config() -> Config:
    puerto = int(os.environ.get("TUTOR_PUERTO", "8765"))
    datos = Path(os.environ["TUTOR_DATOS"]) if os.environ.get("TUTOR_DATOS") else RAIZ_REPO / "datos"
    return Config(puerto=puerto, datos=datos)
