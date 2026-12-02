"""Carpeta de datos personales del tutor (progreso, material, clases)."""

from __future__ import annotations

from pathlib import Path

MATERIAS = {
    "probabilidad-estadistica": "Probabilidad y Estadística",
    "calculo-varias-variables": "Cálculo de varias variables",
}

_PLANTILLA = """# Progreso — {nombre}

## Temas vistos

## Quedó claro

## Sigue flojo

## Ejercicios fallados
"""


def inicializar_datos(raiz: Path) -> None:
    """Crea la estructura de `datos/` sin sobreescribir nada existente."""
    for carpeta in ("material", "clases"):
        (raiz / carpeta).mkdir(parents=True, exist_ok=True)
    for slug, nombre in MATERIAS.items():
        progreso = raiz / "materias" / slug / "progreso.md"
        progreso.parent.mkdir(parents=True, exist_ok=True)
        if not progreso.exists():
            progreso.write_text(_PLANTILLA.format(nombre=nombre), encoding="utf-8")
