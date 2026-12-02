"""Interpretación segura de expresiones escritas "como en clase"."""

from __future__ import annotations

import re

import sympy as sp
from sympy.parsing.sympy_parser import (
    convert_xor,
    implicit_multiplication_application,
    parse_expr,
    standard_transformations,
)

from .errores import ErrorCalculo

_TRANSFORMACIONES = standard_transformations + (implicit_multiplication_application, convert_xor)

_PROHIBIDO = re.compile(r"__|\b(import|lambda|open|exec|eval)\b|[" + re.escape(";\'\"`\\") + "]")

_FUNCIONES: dict[str, object] = {
    "sin": sp.sin, "sen": sp.sin, "cos": sp.cos, "tan": sp.tan,
    "asin": sp.asin, "acos": sp.acos, "atan": sp.atan, "arcsen": sp.asin, "arccos": sp.acos, "arctan": sp.atan,
    "sinh": sp.sinh, "cosh": sp.cosh, "tanh": sp.tanh,
    "exp": sp.exp, "log": sp.log, "ln": sp.log,
    "sqrt": sp.sqrt, "raiz": sp.sqrt, "Abs": sp.Abs, "abs": sp.Abs,
    "factorial": sp.factorial, "binomial": sp.binomial,
    "e": sp.E, "E": sp.E, "pi": sp.pi, "oo": sp.oo, "inf": sp.oo,
}

_GLOBALES: dict[str, object] = {
    "__builtins__": {},
    "Integer": sp.Integer, "Float": sp.Float, "Rational": sp.Rational,
    "Symbol": sp.Symbol, "Function": sp.Function,
}


def _error(texto: str, detalle: str = "") -> ErrorCalculo:
    extra = f" ({detalle})" if detalle else ""
    return ErrorCalculo(
        f"No pude interpretar la expresión «{texto}»{extra}. "
        "Usa notación como x^2, 2x, exp(-x^2/2), sqrt(x), ln(x), sen(x)."
    )


def parsear(texto: str) -> sp.Expr:
    """Convierte texto de clase (x^2, 2x, sen(x), ln(x), raiz(x)…) en una expresión SymPy."""
    if not isinstance(texto, str) or not texto.strip():
        raise _error(str(texto), "está vacía")
    if _PROHIBIDO.search(texto):
        raise _error(texto, "contiene caracteres o palabras no permitidas")
    try:
        expr = parse_expr(
            texto.strip(),
            local_dict=dict(_FUNCIONES),
            global_dict=dict(_GLOBALES),
            transformations=_TRANSFORMACIONES,
            evaluate=True,
        )
    except Exception as e:  # SyntaxError, TypeError, TokenError…
        raise _error(texto) from e
    if not isinstance(expr, sp.Expr):
        raise _error(texto, "no es una expresión matemática")
    return expr


def simbolos(nombres: list[str]) -> list[sp.Symbol]:
    """Crea los símbolos de las variables indicadas (p. ej. ["x", "y"])."""
    if not nombres:
        raise ErrorCalculo("Indica al menos una variable.")
    for n in nombres:
        if not isinstance(n, str) or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*", n):
            raise ErrorCalculo(f"«{n}» no es un nombre de variable válido.")
    return [sp.Symbol(n) for n in nombres]
