"""Pronunciación de letras griegas y símbolos para la voz (nunca para los subtítulos).

Dalia lee "mu" a la española; en el salón de clases de México se dice "miu". Este módulo
sustituye, justo antes de sintetizar, los nombres y signos que suenan mal por una escritura
que el motor lee bien. Se pueden agregar o cambiar sustituciones en `<datos>/pronunciaciones.json`
(un objeto plano, p. ej. `{"mu": "miu"}`).
"""

from __future__ import annotations

import json
import logging
import re
from pathlib import Path

registro = logging.getLogger(__name__)

# Claves de solo letras ASCII: palabra completa, sin distinguir mayúsculas.
# Las demás (letras griegas, símbolos): en cualquier lugar, distinguiendo mayúsculas (Σ ≠ σ).
BASE: dict[str, str] = {
    # nombres en escritura latina
    "alpha": "alfa", "theta": "teta", "mu": "miu", "nu": "niu", "xi": "csi", "rho": "ro",
    "phi": "fi", "chi": "ji", "upsilon": "ípsilon", "kappa": "capa", "epsilon": "épsilon",
    # letras Unicode
    "α": "alfa", "β": "beta", "γ": "gamma", "δ": "delta", "ε": "épsilon", "θ": "teta",
    "κ": "capa", "λ": "lambda", "μ": "miu", "ν": "niu", "ξ": "csi", "π": "pi", "ρ": "ro",
    "σ": "sigma", "τ": "tau", "υ": "ípsilon", "φ": "fi", "χ": "ji", "ψ": "psi", "ω": "omega",
    "Σ": "sumatoria", "Δ": "delta mayúscula",
    # símbolos
    "≤": "menor o igual que", "≥": "mayor o igual que", "≠": "distinto de",
    "≈": "aproximadamente", "±": "más menos", "√": "raíz de", "∞": "infinito",
    "∫": "integral", "∂": "parcial", "∇": "nabla", "²": "al cuadrado", "³": "al cubo",
    "×": "por", "÷": "entre",
}

_ES_PALABRA = re.compile(r"[A-Za-z]+")


class Pronunciador:
    """Aplica el diccionario base más las sustituciones del usuario con una sola regex."""

    def __init__(self, sustituciones: dict[str, str] | None = None) -> None:
        tabla = dict(BASE)
        for clave, valor in (sustituciones or {}).items():
            if isinstance(clave, str) and clave and isinstance(valor, str):
                tabla[clave.lower() if _ES_PALABRA.fullmatch(clave) else clave] = valor
        self._palabras = {k: v for k, v in tabla.items() if _ES_PALABRA.fullmatch(k)}
        self._simbolos = {k: v for k, v in tabla.items() if k not in self._palabras}
        partes = []
        if self._palabras:
            claves = sorted(self._palabras, key=len, reverse=True)
            partes.append(r"(?<!\w)(?i:(?P<palabra>" + "|".join(map(re.escape, claves)) + r"))(?!\w)")
        if self._simbolos:
            claves = sorted(self._simbolos, key=len, reverse=True)
            partes.append(r"(?P<simbolo>" + "|".join(map(re.escape, claves)) + r")")
        self._regex = re.compile("|".join(partes)) if partes else None

    @classmethod
    def desde_archivo(cls, ruta: Path) -> Pronunciador:
        """Base + `pronunciaciones.json`; si falta o es inválido, solo la base."""
        try:
            datos = json.loads(Path(ruta).read_text(encoding="utf-8"))
        except FileNotFoundError:
            return cls()
        except (OSError, ValueError):
            registro.warning("pronunciaciones.json no se pudo leer; se ignora", exc_info=True)
            return cls()
        if not isinstance(datos, dict):
            registro.warning("pronunciaciones.json debe ser un objeto {\"palabra\": \"cómo suena\"}; se ignora")
            return cls()
        return cls(datos)

    def __call__(self, texto: str) -> str:
        return self.pronunciar(texto)

    def pronunciar(self, texto: str) -> str:
        if self._regex is None or not texto:
            return texto
        hubo_simbolo = False

        def sustituir(m: re.Match) -> str:
            nonlocal hubo_simbolo
            if m.group("palabra") is not None:
                return self._palabras[m.group("palabra").lower()]
            hubo_simbolo = True
            return f" {self._simbolos[m.group('simbolo')]} "

        resultado = self._regex.sub(sustituir, texto)
        if hubo_simbolo:
            resultado = re.sub(r" {2,}", " ", resultado)
            resultado = re.sub(r" +([.,;:!?)\]])", r"\1", resultado)
            resultado = re.sub(r"([(\[¿¡]) +", r"\1", resultado)
            resultado = resultado.strip()
        return resultado


_BASE = Pronunciador()


def pronunciar(texto: str) -> str:
    """Pronunciación con el diccionario por defecto."""
    return _BASE.pronunciar(texto)
