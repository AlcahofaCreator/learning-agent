"""Pronunciación de letras griegas y símbolos para la voz (nunca para los subtítulos).

Dalia lee "mu" a la española; en el salón de clases de México se dice "miu"; escrito "mi-u", Dalia lo pronuncia claro. Este módulo
sustituye, justo antes de sintetizar, los nombres y signos que suenan mal por una escritura
que el motor lee bien. Se pueden agregar o cambiar sustituciones en `<datos>/pronunciaciones.json`
(un objeto plano, p. ej. `{"mu": "mi-u"}`).
"""

from __future__ import annotations

import json
import logging
import re
from pathlib import Path

registro = logging.getLogger(__name__)

# `BASE` mezcla nombres en escritura latina (palabra completa, sin distinguir mayúsculas) con letras
# griegas Unicode y símbolos (en cualquier lugar, distinguiendo mayúsculas: Σ ≠ σ).
BASE: dict[str, str] = {
    # nombres en escritura latina
    "alpha": "alfa", "theta": "teta", "mu": "mi-u", "nu": "ni-u", "xi": "csi", "rho": "ro",
    "phi": "fi", "chi": "ji", "upsilon": "ípsilon", "kappa": "capa", "epsilon": "épsilon",
    # sin el acento, en algunas frases la lee en inglés ("seil")
    "sale": "sále",
    # letras Unicode
    "α": "alfa", "β": "beta", "γ": "gamma", "δ": "delta", "ε": "épsilon", "θ": "teta",
    "κ": "capa", "λ": "lambda", "μ": "mi-u", "ν": "ni-u", "ξ": "csi", "π": "pi", "ρ": "ro",
    "σ": "sigma", "τ": "tau", "υ": "ípsilon", "φ": "fi", "χ": "ji", "ψ": "psi", "ω": "omega",
    "Σ": "sumatoria", "Δ": "delta mayúscula",
    # símbolos
    "≤": "menor o igual que", "≥": "mayor o igual que", "≠": "distinto de",
    "≈": "aproximadamente", "±": "más menos", "√": "raíz de", "∞": "infinito",
    "∫": "integral", "∂": "parcial", "∇": "nabla", "²": "al cuadrado", "³": "al cubo",
    "×": "por", "÷": "entre",
}

# Mayúsculas solas que, tras un artículo, Dalia lee como números romanos ("la V" -> "la quinta").
# Las minúsculas y las demás letras ya las lee bien.
LETRAS: dict[str, str] = {"V": "uve", "X": "equis", "I": "i"}

_ASCII = re.compile(r"[A-Za-z]+")
_PALABRA = re.compile(r"\w+")
_TIENE_PALABRA = re.compile(r"\w")


class Pronunciador:
    """Aplica el diccionario base más las sustituciones del usuario con una sola regex.

    Claves del diccionario base: solo letras ASCII = palabra completa; el resto (griegas, signos)
    = en cualquier lugar. Claves del usuario: si son solo caracteres de palabra (acentos, ñ, dígitos)
    = palabra completa; si mezclan ("x²", "p-valor") = límite de palabra solo en los extremos que
    son de palabra; si no tienen ninguno (signos) = en cualquier lugar. Todo lo de palabra ignora
    mayúsculas.
    """

    def __init__(self, sustituciones: dict[str, str] | None = None) -> None:
        usuario = {
            k: v for k, v in (sustituciones or {}).items() if isinstance(k, str) and k and isinstance(v, str)
        }
        # lo del usuario manda: quita del base la misma clave (sin distinguir mayúsculas si es palabra)
        minusculas = {k.lower() for k in usuario}
        base = {
            k: v for k, v in BASE.items()
            if k not in usuario and not (_ASCII.fullmatch(k) and k.lower() in minusculas)
        }
        self._palabras: dict[str, str] = {}
        self._simbolos: dict[str, str] = {}
        for k, v in base.items():
            if _ASCII.fullmatch(k):
                self._palabras[k] = v
            else:
                self._simbolos[k] = v
        for k, v in usuario.items():
            if _TIENE_PALABRA.search(k):
                self._palabras[k.lower()] = v
            else:
                self._simbolos[k] = v
        self._letras = {k: v for k, v in LETRAS.items() if k.lower() not in minusculas}
        partes = []
        if self._palabras:
            claves = sorted(self._palabras, key=len, reverse=True)
            alternativas = []
            for k in claves:
                antes = r"(?<!\w)" if _TIENE_PALABRA.match(k[0]) else ""
                despues = r"(?!\w)" if _TIENE_PALABRA.match(k[-1]) else ""
                alternativas.append(antes + re.escape(k) + despues)
            partes.append(r"(?i:(?P<palabra>" + "|".join(alternativas) + r"))")
        if self._letras:
            # ² y ³ cuentan como \w, pero en "V²" la letra sí va sola
            partes.append(r"(?P<letra>(?<!\w)[" + "".join(self._letras) + r"](?=[²³]|\W|$))")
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
        fin_con_espacio = -1  # dónde terminó el último signo sustituido que dejó un espacio a la derecha

        def sustituir(m: re.Match) -> str:
            nonlocal fin_con_espacio
            if m.group("palabra") is not None:
                return self._palabras[m.group("palabra").lower()]
            if self._letras and m.group("letra") is not None:  # sin letras no existe el grupo
                return self._letras[m.group("letra")]
            # los signos se pegan al texto vecino: se les da espacio solo donde hace falta
            antes = m.string[m.start() - 1] if m.start() > 0 else " "
            despues = m.string[m.end()] if m.end() < len(m.string) else " "
            izq = "" if antes.isspace() or antes in "([¿¡" or fin_con_espacio == m.start() else " "
            der = "" if despues.isspace() or despues in ".,;:!?)]" else " "
            fin_con_espacio = m.end() if der else -1
            return izq + self._simbolos[m.group("simbolo")] + der

        return self._regex.sub(sustituir, texto)


_BASE = Pronunciador()


def pronunciar(texto: str) -> str:
    """Pronunciación con el diccionario por defecto."""
    return _BASE.pronunciar(texto)
