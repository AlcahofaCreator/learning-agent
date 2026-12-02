"""Interpretación segura de expresiones escritas "como en clase"."""

from __future__ import annotations

import re

import sympy as sp
from sympy.parsing.sympy_parser import (
    auto_number,
    auto_symbol,
    convert_xor,
    factorial_notation,
    function_exponentiation,
    implicit_application,
    implicit_multiplication,
    lambda_notation,
    parse_expr,
    repeated_decimals,
    split_symbols_custom,
)

from .errores import ErrorCalculo

# Palabras peligrosas, caracteres de cadena/sentencia y CUALQUIER acceso a atributos
# (un punto seguido de letra o guion bajo; los decimales como 2.5 siguen permitidos).
_PROHIBIDO = re.compile(
    r"__|\b(import|lambda|open|exec|eval)\b|\.\s*[A-Za-z_]|[" + re.escape(";'\"`\\[]{}") + "]"
)

_FUNCIONES: dict[str, object] = {
    "sin": sp.sin, "sen": sp.sin, "cos": sp.cos, "tan": sp.tan,
    "sec": sp.sec, "csc": sp.csc, "cot": sp.cot,
    "asin": sp.asin, "acos": sp.acos, "atan": sp.atan, "arcsen": sp.asin, "arccos": sp.acos, "arctan": sp.atan,
    "sinh": sp.sinh, "cosh": sp.cosh, "tanh": sp.tanh, "asinh": sp.asinh, "acosh": sp.acosh, "atanh": sp.atanh,
    "exp": sp.exp, "log": sp.log, "ln": sp.log,
    "sqrt": sp.sqrt, "raiz": sp.sqrt, "Abs": sp.Abs, "abs": sp.Abs,
    "factorial": sp.factorial, "binomial": sp.binomial, "gamma": sp.gamma,
    "erf": sp.erf, "floor": sp.floor, "ceiling": sp.ceiling, "sign": sp.sign,
    "min": sp.Min, "max": sp.Max,
    "e": sp.E, "E": sp.E, "pi": sp.pi, "oo": sp.oo, "inf": sp.oo,
}

# Parámetros de clase que se escriben con varias letras y nunca deben partirse.
PARAMETROS = ("lam", "mu", "sigma", "alpha", "beta", "theta", "rho", "tau", "phi", "omega", "delta", "epsilon")

# Letras que se pueden juntar por multiplicación implícita: "3xy" = 3*x*y, "xe^x" = x*e^x.
_LETRAS_PARTIBLES = set("abcdeknpqrstuvwxyz")

_GLOBALES: dict[str, object] = {
    "__builtins__": {},
    "Integer": sp.Integer, "Float": sp.Float, "Rational": sp.Rational,
    "Symbol": sp.Symbol, "Function": sp.Function,
}


def _partir(nombre: str) -> bool:
    return len(nombre) > 1 and nombre not in PARAMETROS and all(c in _LETRAS_PARTIBLES for c in nombre)


_TRANSFORMACIONES = (
    lambda_notation, auto_symbol, repeated_decimals, auto_number, factorial_notation,
    split_symbols_custom(_partir), implicit_multiplication, implicit_application,
    function_exponentiation, convert_xor,
)


def _error(texto: str, detalle: str = "") -> ErrorCalculo:
    extra = f" ({detalle})" if detalle else ""
    return ErrorCalculo(
        f"No pude interpretar la expresión «{texto}»{extra}. "
        "Usa notación como x^2, 2x, exp(-x^2/2), sqrt(x), ln(x), sen(x)."
    )


def parsear(texto: str, variables: list[str] | None = None) -> sp.Expr:
    """Convierte texto de clase (x^2, 2x, sen(x), ln(x), raiz(x)…) en una expresión SymPy.

    `variables` son nombres que se tratan como un solo símbolo (p. ej. ["x1", "x2"]).
    Los parámetros de `PARAMETROS` (lam, mu, sigma…) también son símbolos completos.
    """
    if not isinstance(texto, str) or not texto.strip():
        raise _error(str(texto), "está vacía")
    m = _PROHIBIDO.search(texto)
    if m:
        raise _error(texto, f"no se permite «{m.group(0).strip()}»")
    locales = dict(_FUNCIONES)
    for nombre in (*PARAMETROS, *(variables or [])):
        locales[nombre] = sp.Symbol(nombre)
    try:
        expr = parse_expr(texto.strip(), local_dict=locales, global_dict=dict(_GLOBALES),
                          transformations=_TRANSFORMACIONES, evaluate=True)
    except Exception as e:  # SyntaxError, TypeError, TokenError…
        raise _error(texto) from e
    if not isinstance(expr, sp.Expr):
        raise _error(texto, "no es una expresión matemática")
    conocidos = set(PARAMETROS) | set(variables or [])
    desconocidos = sorted(
        {str(s) for s in expr.free_symbols if len(str(s)) > 1 and str(s) not in conocidos}
        | {str(f.func) for f in expr.atoms(sp.core.function.AppliedUndef)}
    )
    if desconocidos:
        raise ErrorCalculo(
            f"En «{texto}» no conozco: {', '.join(desconocidos)}. Usa variables de una letra, "
            f"parámetros como {', '.join(PARAMETROS[:3])}, o indica las variables en la herramienta."
        )
    return expr


def simbolos(nombres: list[str]) -> list[sp.Symbol]:
    """Crea los símbolos de las variables indicadas (p. ej. ["x", "y"])."""
    if not nombres:
        raise ErrorCalculo("Indica al menos una variable.")
    for n in nombres:
        if not isinstance(n, str) or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*", n):
            raise ErrorCalculo(f"«{n}» no es un nombre de variable válido.")
    return [sp.Symbol(n) for n in nombres]
