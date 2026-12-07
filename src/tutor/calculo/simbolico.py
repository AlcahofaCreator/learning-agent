"""Cálculo simbólico con SymPy.

Todas las funciones son síncronas, de nivel de módulo y devuelven datos
serializables, para poder correr dentro de `ejecutar_con_limite`.
"""

from __future__ import annotations

import math
import random
import threading
from typing import Any

import sympy as sp

from .errores import ErrorCalculo
from .expresiones import parsear, simbolos

_ESPERA_SIMBOLICA_S = 3.0


def _valor(expr: Any) -> float | None:
    try:
        if getattr(expr, "free_symbols", None):
            return None
        v = complex(sp.N(expr))
    except (TypeError, ValueError):
        return None
    if abs(v.imag) > 1e-12:
        return None
    return float(v.real)


def _resultado(expr: Any) -> dict:
    if isinstance(expr, sp.MatrixBase):
        filas = expr.tolist()
        lista = [f[0] for f in filas] if expr.shape[1] == 1 else filas
        return {"resultado": str(lista), "latex": sp.latex(expr), "valor": None}
    return {"resultado": str(expr), "latex": sp.latex(expr), "valor": _valor(expr)}


def calcular(expr: str) -> dict:
    """Simplifica la expresión y, si es numérica, da su valor."""
    return _resultado(sp.simplify(parsear(expr)))


def derivar(expr: str, var: str, orden: int = 1) -> dict:
    """Derivada (parcial) de orden `orden` respecto a `var`."""
    if not isinstance(orden, int) or orden < 1:
        raise ErrorCalculo("El orden de la derivada debe ser un entero mayor o igual a 1.")
    (v,) = simbolos([var])
    return _resultado(sp.diff(parsear(expr, [var]), v, orden))


def gradiente(expr: str, vars: list[str]) -> dict:
    """Vector gradiente en el orden de `vars`."""
    xs = simbolos(vars)
    f = parsear(expr, vars)
    return _resultado(sp.Matrix([sp.diff(f, v) for v in xs]))


def hessiana(expr: str, vars: list[str]) -> dict:
    """Matriz hessiana en el orden de `vars`."""
    xs = simbolos(vars)
    return _resultado(sp.hessian(parsear(expr, vars), xs))


def _integrar_con_espera(f: sp.Expr, args: list) -> sp.Expr | None:
    """Intenta `sp.integrate` en un hilo daemon; None si no termina a tiempo."""
    caja: dict[str, Any] = {}

    def trabajo() -> None:
        try:
            caja["r"] = sp.integrate(f, *args)
        except Exception as e:  # pragma: no cover - depende de SymPy
            caja["e"] = e

    hilo = threading.Thread(target=trabajo, daemon=True)
    hilo.start()
    hilo.join(_ESPERA_SIMBOLICA_S)
    if hilo.is_alive() or "e" in caja:
        return None
    return caja.get("r")


_SIN_FORMA_CERRADA = (
    "No encontré una forma cerrada para esta integral. "
    "Si le pones límites numéricos, la puedo calcular de forma aproximada."
)


def _preparar_integral(expr: str, limites: list[dict]) -> tuple[sp.Expr, list, bool]:
    if not limites:
        raise ErrorCalculo("Indica al menos una variable de integración.")
    nombres = []
    for lim in limites:
        if not isinstance(lim, dict) or "var" not in lim:
            raise ErrorCalculo('Cada límite debe ser {"var": "x", "a": "0", "b": "1"}.')
        nombres.append(lim["var"])
    f = parsear(expr, nombres)
    args: list = []
    definida = True
    for lim in limites:
        (v,) = simbolos([lim["var"]])
        a, b = lim.get("a"), lim.get("b")
        if (a is None) != (b is None):
            raise ErrorCalculo(f"Para «{lim['var']}» indica ambos límites o ninguno.")
        if a is None:
            definida = False
            args.append(v)
        else:
            args.append((v, parsear(str(a), nombres), parsear(str(b), nombres)))
    return f, args, definida


def _resultado_integral(r: sp.Expr) -> dict:
    if r.has(sp.oo, -sp.oo, sp.zoo) or r is sp.nan:
        raise ErrorCalculo("La integral diverge (no tiene un valor finito).")
    return {**_resultado(r), "metodo": "simbolico"}


def integrar_simbolico(expr: str, limites: list[dict]) -> dict | None:
    """Intenta la forma cerrada con SymPy; None si no la encuentra. Pensada para correr con límite de tiempo."""
    f, args, _ = _preparar_integral(expr, limites)
    r = sp.integrate(f, *args)
    if r.has(sp.Integral):
        return None
    return _resultado_integral(r)


def integrar_numerico(expr: str, limites: list[dict]) -> dict:
    """Aproximación numérica de una integral definida (límites finitos)."""
    f, args, definida = _preparar_integral(expr, limites)
    if not definida:
        raise ErrorCalculo(_SIN_FORMA_CERRADA)
    try:
        num = sp.Integral(f, *args).evalf()
    except Exception as e:
        raise ErrorCalculo("No pude calcular la integral ni simbólica ni numéricamente.") from e
    valor = _valor(num)
    if valor is None or not math.isfinite(valor):
        raise ErrorCalculo("No pude obtener un valor numérico finito para esta integral (¿diverge?).")
    return {"resultado": str(sp.Float(valor, 12)), "latex": sp.latex(sp.Float(valor, 12)),
            "valor": valor, "metodo": "numerico"}


def integrar(expr: str, limites: list[dict]) -> dict:
    """Integral simple o múltiple. `limites` va del más interno al más externo.

    Cada límite es {"var": str, "a": str | None, "b": str | None}; sin a/b es indefinida.
    Si SymPy no encuentra forma cerrada a tiempo y los límites son finitos, se calcula numéricamente.
    Versión síncrona para uso directo; el servidor usa `orquestado.integrar_con_limite`.
    """
    f, args, definida = _preparar_integral(expr, limites)
    r = _integrar_con_espera(f, args)
    if r is not None and not r.has(sp.Integral):
        return _resultado_integral(r)
    if definida:
        return integrar_numerico(expr, limites)
    raise ErrorCalculo(_SIN_FORMA_CERRADA)


def _clasificar(autovalores: list) -> str:
    vals = [complex(sp.N(a)) for a in autovalores]
    reales = [v.real for v in vals]
    if any(abs(v) < 1e-12 for v in reales):
        return "no concluyente"
    if all(v > 0 for v in reales):
        return "mínimo local"
    if all(v < 0 for v in reales):
        return "máximo local"
    return "punto silla"


def puntos_criticos(expr: str, vars: list[str]) -> list[dict]:
    """Puntos críticos reales y su clasificación con la hessiana."""
    xs = simbolos(vars)
    f = parsear(expr, vars)
    grad = [sp.diff(f, v) for v in xs]
    try:
        soluciones = sp.solve(grad, xs, dict=True)
    except NotImplementedError as e:
        raise ErrorCalculo("No pude resolver el sistema ∇f = 0 de forma exacta.") from e
    H = sp.hessian(f, xs)
    puntos = []
    for sol in soluciones:
        if not all(val.is_real for val in sol.values()):
            continue
        punto = {str(v): (str(sol[v]) if v in sol else "cualquier valor") for v in xs}
        if len(sol) < len(xs):
            tipo = "no concluyente"
            valor = f.subs(sol)
        else:
            tipo = _clasificar(list(H.subs(sol).eigenvals(multiple=True)))
            valor = f.subs(sol)
        orden = tuple((_valor(sol[v]) or 0.0) if v in sol else 0.0 for v in xs)
        puntos.append((orden, {"punto": punto, "valor": str(sp.simplify(valor)), "tipo": tipo}))
    return [p for _, p in sorted(puntos, key=lambda par: par[0])]


def _no_finita(expr: sp.Expr) -> bool:
    return expr.has(sp.nan, sp.zoo, sp.oo, -sp.oo, sp.AccumBounds)


# Intervalos donde se comparan dos expresiones con variables. Se pasa al siguiente solo si faltan
# puntos con valor real: arcsen(x) pide |x| ≤ 1, raiz(x-5) pide x ≥ 5 y ln(-x) pide x < 0.
_INTERVALOS = ((0.3, 2.7), (0.02, 0.98), (3.0, 30.0), (-0.98, -0.02), (-30.0, -3.0))
_PUNTOS_A_COMPARAR = 5


def _cercanos(valor: float, esperado: float, margen: float) -> bool:
    """Si lo esperado es diminuto, el margen se reduce al 5 % de su valor para no aceptar un cero."""
    if abs(esperado) > 1e-12:
        margen = min(margen, 0.05 * abs(esperado))
    return abs(valor - esperado) <= margen


def _valor_finito(expr: Any) -> float | None:
    v = _valor(expr)
    return v if v is not None and math.isfinite(v) else None


def _comparar_en_puntos(r: sp.Expr, e: sp.Expr, libres: list, tolerancia: float) -> dict:
    def texto(v: float | None) -> str:
        return "no da un valor real" if v is None else f"da {v:.6g}"

    rnd = random.Random(0)
    comparados = 0
    for intervalo in _INTERVALOS:
        for _ in range(_PUNTOS_A_COMPARAR):
            sub = {s: sp.Float(rnd.uniform(*intervalo)) for s in libres}
            vr, ve = _valor_finito(r.subs(sub)), _valor_finito(e.subs(sub))
            if vr is None and ve is None:
                continue
            if vr is None or ve is None or not _cercanos(vr, ve, tolerancia * max(1.0, abs(ve))):
                donde = ", ".join(f"{k}={float(v):.3g}" for k, v in sub.items())
                return {"correcta": False,
                        "detalle": f"No son equivalentes: por ejemplo en {donde} "
                                   f"tu respuesta {texto(vr)} y la esperada {texto(ve)}."}
            comparados += 1
        if comparados >= 3:
            return {"correcta": True, "detalle": "Coincide numéricamente en varios puntos."}
    return {"correcta": False, "detalle": "No encontré suficientes valores reales para comparar las dos expresiones."}


def comprobar_respuesta(respuesta: str, esperada: str, tolerancia: float = 1e-6) -> dict:
    """Compara la respuesta del estudiante con la esperada (simbólica o numéricamente)."""
    r, e = parsear(respuesta), parsear(esperada)
    if _no_finita(r) or _no_finita(e):
        if r == e and r in (sp.oo, -sp.oo):
            return {"correcta": True, "detalle": "Es el mismo infinito que se esperaba."}
        if _no_finita(r):
            return {"correcta": False, "detalle": "Tu respuesta no da un valor finito (por ejemplo, divide entre cero)."}
        return {"correcta": False, "detalle": "Tu respuesta es finita y la esperada no."}
    if sp.simplify(r - e) == 0:
        return {"correcta": True, "detalle": "Es equivalente a la respuesta esperada."}
    libres = sorted(r.free_symbols | e.free_symbols, key=str)
    if not libres:
        vr, ve = _valor(r), _valor(e)
        if vr is not None and ve is not None:
            dif = abs(vr - ve)
            if _cercanos(vr, ve, tolerancia):
                return {"correcta": True, "detalle": f"Coincide numéricamente (diferencia {dif:.2g})."}
            return {"correcta": False, "detalle": f"Da {vr:.6g} y se esperaba {ve:.6g}."}
        return {"correcta": False, "detalle": "No son equivalentes."}
    return _comparar_en_puntos(r, e, libres, tolerancia)
