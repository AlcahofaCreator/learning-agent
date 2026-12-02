"""Distribuciones de probabilidad y estadística descriptiva (SciPy/NumPy).

Convenciones de clase:
- geométrica: número de ensayos hasta el primer éxito (soporte 1, 2, …);
- exponencial: parámetro de tasa λ (media 1/λ);
- varianza muestral con n − 1.
"""

from __future__ import annotations

from collections import Counter
from typing import Any, Callable

import numpy as np
from scipy import stats

from .errores import ErrorCalculo

# nombre -> (parámetros requeridos, es discreta, constructor scipy)
DISTRIBUCIONES: dict[str, tuple[tuple[str, ...], bool, Callable[..., Any]]] = {
    "binomial": (("n", "p"), True, lambda n, p: stats.binom(int(n), p)),
    "poisson": (("lam",), True, lambda lam: stats.poisson(lam)),
    "geometrica": (("p",), True, lambda p: stats.geom(p)),
    "hipergeometrica": (("N", "K", "n"), True, lambda N, K, n: stats.hypergeom(M=int(N), n=int(K), N=int(n))),
    "normal": (("mu", "sigma"), False, lambda mu, sigma: stats.norm(mu, sigma)),
    "exponencial": (("lam",), False, lambda lam: stats.expon(scale=1 / lam)),
    "uniforme": (("a", "b"), False, lambda a, b: stats.uniform(loc=a, scale=b - a)),
    "t": (("gl",), False, lambda gl: stats.t(gl)),
    "chi2": (("gl",), False, lambda gl: stats.chi2(gl)),
    "f": (("gl1", "gl2"), False, lambda gl1, gl2: stats.f(gl1, gl2)),
}

OPERACIONES = ("densidad", "acumulada", "cola", "intervalo", "cuantil", "resumen")


def _validar_params(nombre: str, params: dict) -> None:
    p = params
    reglas = {
        "binomial": lambda: p["n"] >= 0 and float(p["n"]).is_integer() and 0 <= p["p"] <= 1,
        "poisson": lambda: p["lam"] > 0,
        "geometrica": lambda: 0 < p["p"] <= 1,
        "hipergeometrica": lambda: all(float(p[k]).is_integer() for k in ("N", "K", "n"))
        and 0 <= p["K"] <= p["N"] and 0 <= p["n"] <= p["N"],
        "normal": lambda: p["sigma"] > 0,
        "exponencial": lambda: p["lam"] > 0,
        "uniforme": lambda: p["a"] < p["b"],
        "t": lambda: p["gl"] > 0,
        "chi2": lambda: p["gl"] > 0,
        "f": lambda: p["gl1"] > 0 and p["gl2"] > 0,
    }
    if not reglas[nombre]():
        raise ErrorCalculo(f"Parámetros fuera de rango para la distribución {nombre}: {params}.")


def _construir(nombre: str, params: dict | None):
    if nombre not in DISTRIBUCIONES:
        validas = ", ".join(DISTRIBUCIONES)
        raise ErrorCalculo(f"No conozco la distribución «{nombre}». Las válidas son: {validas}.")
    requeridos, discreta, fabrica = DISTRIBUCIONES[nombre]
    params = params or {}
    faltan = [k for k in requeridos if k not in params]
    if faltan:
        raise ErrorCalculo(
            f"A la distribución {nombre} le faltan parámetros: {', '.join(faltan)} "
            f"(requiere {', '.join(requeridos)})."
        )
    try:
        valores = {k: float(params[k]) for k in requeridos}
    except (TypeError, ValueError) as e:
        raise ErrorCalculo(f"Los parámetros de {nombre} deben ser números: {params}.") from e
    _validar_params(nombre, valores)
    return fabrica(**valores), discreta


def es_discreta(nombre: str) -> bool:
    if nombre not in DISTRIBUCIONES:
        raise ErrorCalculo(f"No conozco la distribución «{nombre}». Las válidas son: {', '.join(DISTRIBUCIONES)}.")
    return DISTRIBUCIONES[nombre][1]


def _requiere(valor: float | None, nombre: str, operacion: str) -> float:
    if valor is None:
        raise ErrorCalculo(f"La operación «{operacion}» necesita el valor «{nombre}».")
    return float(valor)


def distribucion(nombre: str, params: dict, operacion: str, x: float | None = None,
                 a: float | None = None, b: float | None = None, q: float | None = None) -> dict:
    """Probabilidades, cuantiles y resumen de una distribución.

    operacion: densidad (pmf/pdf en x), acumulada P(X≤x), cola P(X>x),
    intervalo P(a≤X≤b), cuantil (q), resumen (media, varianza, desviación).
    """
    d, discreta = _construir(nombre, params)
    if operacion == "densidad":
        xv = _requiere(x, "x", operacion)
        return {"valor": float(d.pmf(xv) if discreta else d.pdf(xv))}
    if operacion == "acumulada":
        return {"valor": float(d.cdf(_requiere(x, "x", operacion)))}
    if operacion == "cola":
        return {"valor": float(d.sf(_requiere(x, "x", operacion)))}
    if operacion == "intervalo":
        av, bv = _requiere(a, "a", operacion), _requiere(b, "b", operacion)
        if av > bv:
            raise ErrorCalculo("En un intervalo, «a» debe ser menor o igual que «b».")
        inferior = d.cdf(np.ceil(av) - 1) if discreta else d.cdf(av)
        return {"valor": float(d.cdf(bv) - inferior)}
    if operacion == "cuantil":
        qv = _requiere(q, "q", operacion)
        if not 0 < qv < 1:
            raise ErrorCalculo("El cuantil «q» debe estar entre 0 y 1 (sin incluirlos).")
        return {"valor": float(d.ppf(qv))}
    if operacion == "resumen":
        media, var = d.stats(moments="mv")
        return {"media": float(media), "varianza": float(var), "desviacion": float(np.sqrt(var))}
    raise ErrorCalculo(f"Operación «{operacion}» no válida. Usa una de: {', '.join(OPERACIONES)}.")


def soporte_discreto(nombre: str, params: dict) -> list[int]:
    """Valores del soporte hasta acumular ≥ 0.9999 (sin pasar del máximo del soporte)."""
    d, discreta = _construir(nombre, params)
    if not discreta:
        raise ErrorCalculo(f"La distribución {nombre} es continua; no tiene soporte discreto.")
    inicio, fin = d.support()
    k = int(inicio)
    valores = [k]
    while d.cdf(k) < 0.9999 and k < fin and len(valores) < 10_000:
        k += 1
        valores.append(k)
    return valores


def estadistica(datos: list[float]) -> dict:
    """Estadística descriptiva de una lista de datos."""
    if not datos or len(datos) < 1:
        raise ErrorCalculo("Necesito al menos un dato.")
    try:
        arr = np.asarray([float(v) for v in datos])
    except (TypeError, ValueError) as e:
        raise ErrorCalculo("Todos los datos deben ser números.") from e
    conteo = Counter(arr.tolist())
    maximo = max(conteo.values())
    moda = sorted(v for v, c in conteo.items() if c == maximo) if maximo > 1 else []
    n = len(arr)
    var_m = float(np.var(arr, ddof=1)) if n > 1 else None

    def limpio(v: float) -> float | int:
        return int(v) if float(v).is_integer() else float(v)

    return {
        "n": n,
        "media": limpio(float(np.mean(arr))),
        "mediana": limpio(float(np.median(arr))),
        "moda": [limpio(v) for v in moda],
        "varianza_muestral": var_m,
        "varianza_poblacional": float(np.var(arr)),
        "desviacion_muestral": float(np.sqrt(var_m)) if var_m is not None else None,
        "desviacion_poblacional": float(np.std(arr)),
        "q1": float(np.percentile(arr, 25)),
        "q3": float(np.percentile(arr, 75)),
        "min": limpio(float(arr.min())),
        "max": limpio(float(arr.max())),
        "rango": limpio(float(arr.max() - arr.min())),
        "metodo_cuartiles": "lineal (numpy)",
    }
