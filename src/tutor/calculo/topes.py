"""Topes de tamaño: se revisan con los operandos ya calculados y ANTES de hacer cada operación.

SymPy calcula los números exactos en cuanto se escriben: 9^9^9 o factorial(10^9) ocuparían toda
la memoria antes de que el tiempo máximo alcance a detenerlos.
"""

from __future__ import annotations

import math

import mpmath
import sympy as sp

from .errores import ErrorCalculo

LARGO_MAXIMO = 2000  # caracteres de la expresión
PARENTESIS_MAXIMOS = 50  # unos dentro de otros
PROFUNDIDAD_MAXIMA = 200  # niveles del árbol; cada término de una suma cuenta como un nivel
ARGUMENTO_MAXIMO = 10_000  # de factorial y gamma, y la k de binomial
EXPONENTE_MAXIMO = 10_000  # cuando la base tiene variables
BITS_MAXIMOS = 200_000  # de un número (unas 60 000 cifras)

_INFINITOS = (sp.oo, -sp.oo, sp.zoo, sp.nan)


def _demasiado(que: str) -> ErrorCalculo:
    return ErrorCalculo(
        f"No calculé {que} porque el número es demasiado grande. "
        "Usa valores más pequeños o, si es una potencia de un número cercano a 1, escríbelo con decimales."
    )


def _bits(expr: sp.Expr) -> float:
    """Tamaño del mayor número exacto que aparece en la expresión."""
    return max((math.log2(max(abs(r.p), r.q)) for r in expr.atoms(sp.Rational) if r.p), default=0.0)


def _log2(expr: sp.Expr) -> float | None:
    """log2 de |expr|, o None si no es un número finito distinto de cero."""
    if not expr.is_number or expr in _INFINITOS:
        return None
    v = sp.N(sp.Abs(sp.N(expr)))
    if not isinstance(v, sp.Float) or not v:
        return None
    return float(mpmath.log(mpmath.mpf(v), 2))


def _magnitud_escrita(expr: sp.Expr) -> float:
    """El mayor número escrito dentro de la expresión, sin signo."""
    logs = [_log2(a) for a in expr.atoms(sp.Rational, sp.Float)]
    return max((_desde_log2(v) for v in logs if v is not None), default=0.0)


def _desde_log2(v: float) -> float:
    return 2.0**v if v < 1000 else math.inf


def _magnitud(expr: sp.Expr) -> float:
    """|expr| si es un número; si tiene variables, el mayor número escrito en ella."""
    v = _log2(expr)
    return _magnitud_escrita(expr) if v is None else _desde_log2(v)


def _excede(veces: float, bits: float) -> bool:
    return bits > 0 and veces * bits > BITS_MAXIMOS


def revisar_decimal(texto: str) -> None:
    """Un decimal como '1e70000', antes de convertirlo."""
    _, _, exponente = texto.lower().partition("e")
    if exponente and _excede(abs(int(exponente)), math.log2(10)):
        raise _demasiado(f"«{texto}»")


def revisar_potencia(base: sp.Expr, exponente: sp.Expr) -> None:
    if base in _INFINITOS or exponente in _INFINITOS:
        return
    veces = _magnitud(exponente)
    bits = _bits(base)
    if exponente.is_number:
        bits = max(bits, abs(_log2(base) or 0.0))
        if not base.is_number and veces > EXPONENTE_MAXIMO:
            raise _demasiado("la potencia")
    if _excede(veces, bits):
        raise _demasiado("la potencia")
    # SymPy convierte exp(n*log(a)) en a^n (y lo calcula), aunque otro término lo compense.
    if exponente.has(sp.log) and _excede(_magnitud_escrita(exponente), max(1.0, _bits(exponente))):
        raise _demasiado("la potencia")


def revisar_exponencial(arg: sp.Expr) -> None:
    revisar_potencia(sp.E, arg)


def revisar_factorial(arg: sp.Expr) -> None:
    if _magnitud(arg) > ARGUMENTO_MAXIMO:
        raise _demasiado("el factorial o la función gamma")


def revisar_binomial(n: sp.Expr, k: sp.Expr) -> None:
    if n.is_Integer and k.is_Integer and 0 <= k <= n:
        k = min(k, n - k)  # así lo calcula SymPy
    veces = _magnitud(k)
    if veces > ARGUMENTO_MAXIMO or _excede(veces, max(_bits(n), _log2(n) or 0.0)):
        raise _demasiado("el binomial")


TOPES = {
    sp.exp: revisar_exponencial, sp.sinh: revisar_exponencial, sp.cosh: revisar_exponencial,
    sp.factorial: revisar_factorial, sp.gamma: revisar_factorial, sp.binomial: revisar_binomial,
}
