"""Convierte expresiones en números para graficar (NumPy). El modelo nunca manda coordenadas."""

from __future__ import annotations

import math
from typing import Callable, Sequence

import numpy as np
import sympy as sp

from ..calculo.errores import ErrorCalculo
from ..calculo.expresiones import parsear

_LIMITE_Y = 1e6


def validar_rango(r: Sequence[float], nombre: str = "dominio") -> tuple[float, float]:
    try:
        a, b = float(r[0]), float(r[1])
    except (TypeError, ValueError, IndexError, OverflowError) as e:
        raise ErrorCalculo(f"El {nombre} debe ser una pareja de números [a, b].") from e
    if not (math.isfinite(a) and math.isfinite(b)) or a >= b:
        raise ErrorCalculo(f"El {nombre} [{r[0]}, {r[1]}] no es válido: necesito a < b y ambos finitos.")
    if not math.isfinite(b - a):
        raise ErrorCalculo(f"El {nombre} [{r[0]}, {r[1]}] es demasiado ancho para graficarlo.")
    return a, b


def _n(n: int, minimo: int = 2, maximo: int = 2000) -> int:
    if not isinstance(n, int) or not minimo <= n <= maximo:
        raise ErrorCalculo(f"La cantidad de puntos debe estar entre {minimo} y {maximo}.")
    return n


def _funcion(expr: str, variables: list[str]) -> Callable:
    f = parsear(expr)
    permitidas = {sp.Symbol(v) for v in variables}
    sobran = sorted(str(s) for s in f.free_symbols - permitidas)
    if sobran:
        raise ErrorCalculo(
            f"La expresión «{expr}» usa variables no permitidas ({', '.join(sobran)}). "
            f"Usa solo {', '.join(variables)}."
        )
    return sp.lambdify([sp.Symbol(v) for v in variables], f, ["scipy", "numpy"])


def _evaluar(fn: Callable, *args: np.ndarray) -> np.ndarray:
    with np.errstate(all="ignore"):
        try:
            v = fn(*args)
        except Exception as e:
            raise ErrorCalculo("No pude evaluar la expresión en ese rango.") from e
    v = np.asarray(v)
    if v.shape != args[0].shape:
        v = np.broadcast_to(v, args[0].shape)
    if np.iscomplexobj(v):
        v = np.where(np.abs(v.imag) < 1e-12, v.real, np.nan)
    return v.astype(float)


def _limpiar(v: np.ndarray, limite: float | None = None) -> list:
    out = []
    for val in v.tolist():
        if not math.isfinite(val) or (limite is not None and abs(val) > limite):
            out.append(None)
        else:
            out.append(float(val))
    return out


def _cortar_polos(y: np.ndarray) -> np.ndarray:
    """Pone NaN en saltos enormes con cambio de signo (asíntotas), para no dibujar líneas falsas."""
    y = y.copy()
    dy = np.abs(np.diff(y))
    finitos = dy[np.isfinite(dy)]
    if finitos.size == 0:
        return y
    referencia = max(float(np.median(finitos)), 1e-12)
    for i in np.nonzero(np.isfinite(dy) & (dy > 20 * referencia) & (y[:-1] * y[1:] < 0))[0]:
        j = i if abs(y[i]) > abs(y[i + 1]) else i + 1
        y[j] = np.nan
    return y


def rango_y_robusto(ys: list) -> list[float] | None:
    """Rango vertical que ignora picos extremos (percentiles 5–95); None si no hace falta."""
    vals = np.asarray([v for v in ys if v is not None], dtype=float)
    if vals.size < 2:
        return None
    lo, hi = np.percentile(vals, [5, 95])
    total = float(vals.max() - vals.min())
    if hi <= lo or total <= 4 * (hi - lo):
        return None
    margen = 0.15 * (hi - lo)
    return [float(lo - margen), float(hi + margen)]


def muestrear_2d(expr: str, dominio: tuple[float, float], n: int = 400) -> dict:
    a, b = validar_rango(dominio)
    fn = _funcion(expr, ["x"])
    x = np.linspace(a, b, _n(n))
    y = _cortar_polos(_evaluar(fn, x))
    return {"x": [float(v) for v in x], "y": _limpiar(y, _LIMITE_Y)}


def muestrear_superficie(expr: str, rango_x, rango_y, n: int = 60) -> dict:
    ax, bx = validar_rango(rango_x, "rango de x")
    ay, by = validar_rango(rango_y, "rango de y")
    n = _n(n, 2, 300)
    fn = _funcion(expr, ["x", "y"])
    xs, ys = np.linspace(ax, bx, n), np.linspace(ay, by, n)
    X, Y = np.meshgrid(xs, ys)
    Z = _evaluar(fn, X, Y)
    return {"x": [float(v) for v in xs], "y": [float(v) for v in ys], "z": [_limpiar(f) for f in Z]}


def muestrear_campo(F: Sequence[str], rango, n: int = 15) -> list[dict]:
    if len(F) != 2:
        raise ErrorCalculo("El campo vectorial necesita dos componentes: [P(x, y), Q(x, y)].")
    a, b = validar_rango(rango, "rango")
    n = _n(n, 2, 60)
    fu, fv = _funcion(F[0], ["x", "y"]), _funcion(F[1], ["x", "y"])
    xs = np.linspace(a, b, n)
    X, Y = np.meshgrid(xs, xs)
    U, V = _evaluar(fu, X, Y), _evaluar(fv, X, Y)
    puntos = []
    for x, y, u, v in zip(X.ravel(), Y.ravel(), U.ravel(), V.ravel()):
        if math.isfinite(u) and math.isfinite(v):
            puntos.append({"x": float(x), "y": float(y), "u": float(u), "v": float(v)})
    return puntos
