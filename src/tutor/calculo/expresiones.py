"""Interpretación segura de expresiones escritas "como en clase".

Solo se acepta lo que está en una lista de lo permitido, en dos capas: primero los
caracteres del texto y después el árbol que resulta de interpretarlo. Nunca se usa `eval`:
el mismo árbol que se revisó se recorre con operaciones aritméticas y funciones conocidas.
"""

from __future__ import annotations

import ast
import keyword
import operator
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
    split_symbols_custom,
    stringify_expr,
)

from .errores import ErrorCalculo
from .topes import (
    LARGO_MAXIMO,
    PARENTESIS_MAXIMOS,
    PROFUNDIDAD_MAXIMA,
    TOPES,
    revisar_decimal,
    revisar_potencia,
)

# Capa 1: los únicos caracteres que se usan al escribir matemáticas. Las letras van una por
# una o en rangos ASCII porque Python convierte otras letras Unicode (ancho completo, negritas
# matemáticas…) en letras normales, y así se podía escribir un nombre sin que el filtro lo viera.
_GRIEGAS = "αβγδεζηθικλμνξοπρσςτυφχψωΑΒΓΔΕΖΗΘΙΚΛΜΝΞΟΠΡΣΤΥΦΧΨΩ"
_NO_PERMITIDO = re.compile(rf"__|[^A-Za-z0-9{_GRIEGAS} +\-*/^(),.!_]")
_PALABRA = re.compile(rf"[A-Za-z{_GRIEGAS}_][A-Za-z0-9{_GRIEGAS}_]*")
_NUMERO = re.compile(r"[0-9_]*\.?[0-9_]*([eE][+-]?[0-9_]+)?")

# Capa 2: las únicas operaciones que puede tener el árbol.
_OPERACIONES = {
    ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
    ast.Div: operator.truediv, ast.Pow: operator.pow,
}
_SIGNOS = {ast.UAdd: operator.pos, ast.USub: operator.neg}

def _raiz(x: sp.Expr, indice: sp.Expr = sp.Integer(2)) -> sp.Expr:
    """raiz(x) es la cuadrada y raiz(x, 3) la cúbica; `sp.sqrt` ignora el segundo argumento."""
    if indice.is_zero:
        raise ErrorCalculo("El índice de una raíz no puede ser cero.")
    revisar_potencia(x, 1 / indice)
    if x.is_negative and indice.is_odd:
        return -sp.root(-x, indice)  # la raíz real: raiz(-8, 3) = -2
    return sp.root(x, indice)


_FUNCIONES: dict[str, object] = {
    "sin": sp.sin, "sen": sp.sin, "cos": sp.cos, "tan": sp.tan,
    "sec": sp.sec, "csc": sp.csc, "cot": sp.cot,
    "asin": sp.asin, "acos": sp.acos, "atan": sp.atan, "arcsen": sp.asin, "arccos": sp.acos, "arctan": sp.atan,
    "sinh": sp.sinh, "senh": sp.sinh, "cosh": sp.cosh, "tanh": sp.tanh, "asinh": sp.asinh, "acosh": sp.acosh, "atanh": sp.atanh,
    "exp": sp.exp, "log": sp.log, "ln": sp.log,
    "sqrt": _raiz, "raiz": _raiz, "Abs": sp.Abs, "abs": sp.Abs,
    "factorial": sp.factorial, "binomial": sp.binomial, "gamma": sp.gamma,
    "erf": sp.erf, "floor": sp.floor, "ceiling": sp.ceiling, "sign": sp.sign,
    "min": sp.Min, "max": sp.Max,
    "e": sp.E, "E": sp.E, "pi": sp.pi, "oo": sp.oo, "inf": sp.oo,
}

# Parámetros de clase que se escriben con varias letras y nunca deben partirse.
PARAMETROS = ("lam", "mu", "sigma", "alpha", "beta", "theta", "rho", "tau", "phi", "omega", "delta", "epsilon")

# Letras que se pueden juntar por multiplicación implícita: "3xy" = 3*x*y, "xe^x" = x*e^x.
_LETRAS_PARTIBLES = set("abcdeknpqrstuvwxyz")

# Lo que escriben las transformaciones de SymPy alrededor de números y nombres: 2 → Integer(2),
# 2.5 → Float('2.5'), x → Symbol('x'), foo( → Function('foo')(.
_GENERADOS: dict[str, object] = {
    "Integer": sp.Integer, "Float": sp.Float, "Symbol": sp.Symbol, "Function": sp.Function,
}


# "xsen(x)" no es x*s*e*n*(x): si el nombre de una función va pegado a otra letra, se avisa.
_NOMBRES_DE_FUNCION = tuple(n for n, f in _FUNCIONES.items() if len(n) > 2 and callable(f) and not isinstance(f, sp.Basic))


def _partir(nombre: str) -> bool:
    return (len(nombre) > 1 and nombre not in PARAMETROS and all(c in _LETRAS_PARTIBLES for c in nombre)
            and not any(f in nombre for f in _NOMBRES_DE_FUNCION))


_TRANSFORMACIONES = (
    auto_symbol, auto_number, factorial_notation,
    split_symbols_custom(_partir), implicit_multiplication, implicit_application,
    function_exponentiation, convert_xor,
)


def _error(texto: str, detalle: str = "") -> ErrorCalculo:
    extra = f" ({detalle})" if detalle else ""
    return ErrorCalculo(
        f"No pude interpretar la expresión «{texto}»{extra}. "
        "Usa notación como x^2, 2x, exp(-x^2/2), sqrt(x), ln(x), sen(x)."
    )


def _anidada() -> ErrorCalculo:
    return ErrorCalculo("La expresión tiene demasiados términos o está demasiado anidada. Divídela en partes más cortas.")


def _es_funcion(valor: object) -> bool:
    return callable(valor) and not isinstance(valor, sp.Basic)


def _validar_variables(nombres: list[str]) -> None:
    """Las constantes (e, E, pi) sí se pueden usar como variable; las funciones no, salvo la letra griega gamma."""
    for n in nombres:
        if not isinstance(n, str) or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*", n) or "__" in n or keyword.iskeyword(n):
            raise ErrorCalculo(f"«{n}» no es un nombre de variable válido.")
        if n in _GENERADOS or (_es_funcion(_FUNCIONES.get(n)) and n != "gamma"):
            raise ErrorCalculo(f"«{n}» no puede ser una variable porque ya es el nombre de una función.")


class _NoPermitido(Exception):
    """El árbol tiene algo que no es aritmética ni una función conocida."""


def _es_generado(nodo: ast.AST) -> bool:
    """¿Es Integer(2), Float('2.5'), Symbol('x') o Function('foo'), con un argumento válido?"""
    if not (isinstance(nodo, ast.Call) and isinstance(nodo.func, ast.Name) and nodo.func.id in _GENERADOS
            and len(nodo.args) == 1 and not nodo.keywords and isinstance(nodo.args[0], ast.Constant)):
        return False
    valor = nodo.args[0].value
    if nodo.func.id == "Integer":
        return type(valor) is int
    patron = _NUMERO if nodo.func.id == "Float" else _PALABRA
    return type(valor) is str and patron.fullmatch(valor) is not None


def _revisar(nodo: ast.AST, nombres: dict[str, object]) -> None:
    """Lanza `_NoPermitido` si el árbol tiene algo más que aritmética y llamadas a funciones de `nombres`."""
    if isinstance(nodo, ast.BinOp) and type(nodo.op) in _OPERACIONES:
        _revisar(nodo.left, nombres)
        _revisar(nodo.right, nombres)
    elif isinstance(nodo, ast.UnaryOp) and type(nodo.op) in _SIGNOS:
        _revisar(nodo.operand, nombres)
    elif isinstance(nodo, ast.Name) and nodo.id in nombres:
        if _es_funcion(nombres[nodo.id]):
            raise _NoPermitido(f"a «{nodo.id}» le falta su argumento entre paréntesis")
    elif _es_generado(nodo) and nodo.func.id != "Function":
        pass
    elif isinstance(nodo, ast.Call) and not nodo.keywords:
        conocida = isinstance(nodo.func, ast.Name) and _es_funcion(nombres.get(nodo.func.id))
        desconocida = _es_generado(nodo.func) and nodo.func.func.id == "Function"  # parsear dice cuál es
        if not (conocida or desconocida):
            raise _NoPermitido("solo se pueden llamar funciones conocidas")
        for arg in nodo.args:
            _revisar(arg, nombres)
    elif isinstance(nodo, ast.Attribute):
        raise _NoPermitido("no se permite un punto seguido de un nombre")
    else:
        raise _NoPermitido("no es una expresión matemática")


def _profundidad(arbol: ast.AST) -> int:
    """Niveles del árbol, contados sin recursión para poder medir árboles de cualquier tamaño."""
    niveles, capa = 0, [arbol]
    while capa:
        niveles += 1
        capa = [hijo for nodo in capa for hijo in ast.iter_child_nodes(nodo) if isinstance(hijo, ast.expr)]
    return niveles


def _parentesis_anidados(texto: str) -> int:
    abiertos = maximo = 0
    for c in texto:
        abiertos += (c == "(") - (c == ")")
        maximo = max(maximo, abiertos)
    return maximo


def _evaluar(nodo: ast.AST, nombres: dict[str, object]) -> object:
    """Calcula un árbol que ya pasó por `_revisar`; revisa el tamaño de cada operación antes de hacerla."""
    if isinstance(nodo, ast.BinOp):
        a, b = _evaluar(nodo.left, nombres), _evaluar(nodo.right, nombres)
        if isinstance(nodo.op, ast.Pow):
            revisar_potencia(a, b)
        return _OPERACIONES[type(nodo.op)](a, b)
    if isinstance(nodo, ast.UnaryOp):
        return _SIGNOS[type(nodo.op)](_evaluar(nodo.operand, nombres))
    if isinstance(nodo, ast.Name):
        return nombres[nodo.id]
    if _es_generado(nodo):
        if nodo.func.id == "Float":
            revisar_decimal(nodo.args[0].value)
        return _GENERADOS[nodo.func.id](nodo.args[0].value)
    funcion = nombres[nodo.func.id] if isinstance(nodo.func, ast.Name) else _evaluar(nodo.func, nombres)
    args = [_evaluar(arg, nombres) for arg in nodo.args]
    if funcion in TOPES:
        TOPES[funcion](*args)
    return funcion(*args)


def parsear(texto: str, variables: list[str] | None = None) -> sp.Expr:
    """Convierte texto de clase (x^2, 2x, sen(x), ln(x), raiz(x)…) en una expresión SymPy.

    `variables` son nombres que se tratan como un solo símbolo (p. ej. ["x1", "x2"]).
    Los parámetros de `PARAMETROS` (lam, mu, sigma…) también son símbolos completos.
    """
    if not isinstance(texto, str) or not texto.strip():
        raise _error(str(texto), "está vacía")
    texto = texto.strip()
    if len(texto) > LARGO_MAXIMO:
        raise ErrorCalculo(f"La expresión es demasiado larga ({len(texto)} caracteres; el máximo es {LARGO_MAXIMO}).")
    m = _NO_PERMITIDO.search(texto)
    if m:
        raise _error(texto, f"no se permite «{m.group(0) if m.group(0).isprintable() else repr(m.group(0))[1:-1]}»")
    reservada = next((p for p in _PALABRA.findall(texto) if keyword.iskeyword(p)), None)
    if reservada:
        raise _error(texto, f"no se permite «{reservada}»")
    if _parentesis_anidados(texto) > PARENTESIS_MAXIMOS:
        raise _anidada()
    variables = variables or []
    _validar_variables(variables)
    codigo = texto.replace("π", " pi ").strip()  # con espacios, para que 2πr sea 2*pi*r
    locales = dict(_FUNCIONES)
    for nombre in (*PARAMETROS, *variables):
        locales[nombre] = sp.Symbol(nombre)
    try:
        arbol = ast.parse(stringify_expr(codigo, locales, _GENERADOS, _TRANSFORMACIONES), mode="eval").body
        if _profundidad(arbol) > PROFUNDIDAD_MAXIMA:
            raise _anidada()
        _revisar(arbol, locales)
        expr = _evaluar(arbol, locales)
    except ErrorCalculo:
        raise
    except _NoPermitido as e:
        raise _error(texto, str(e)) from e
    except Exception as e:  # SyntaxError, TypeError, TokenError…
        raise _error(texto) from e
    if not isinstance(expr, sp.Expr):
        raise _error(texto, "no es una expresión matemática")
    conocidos = {*PARAMETROS, *variables}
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
    _validar_variables(nombres)
    return [sp.Symbol(n) for n in nombres]
