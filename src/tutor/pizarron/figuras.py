"""Figuras de Plotly (como dict) listas para `Plotly.react` en la página."""

from __future__ import annotations

import html
import json
import math
import re
from typing import Literal

import numpy as np

from ..calculo.errores import ErrorCalculo
from ..calculo.probabilidad import construir, finitos, soporte_discreto
from .muestreo import muestrear_2d, muestrear_campo, muestrear_superficie, rango_y_robusto, validar_rango

COLORES = ["#1f6feb", "#d1495b", "#2a9d8f", "#e9a03b", "#7b5ea7"]
_MAX_ETIQUETA = 200
_ENTIDAD = re.compile(r"&(?:#\d+|#x[\da-f]+|[a-z]+);", re.IGNORECASE)


def _layout(**extra) -> dict:
    base = {
        "margin": {"l": 50, "r": 20, "t": 20, "b": 40},
        "showlegend": False,
        "hovermode": "closest",
        "xaxis": {"zeroline": True},
        "yaxis": {"zeroline": True},
    }
    base.update(extra)
    return base


def _sin_html(texto: str) -> str:
    """Cambia < y > por ‹ y ›: Plotly interpreta HTML (enlaces, estilos) en todos sus textos.

    Escaparlos no sirve, porque Plotly decodifica las entidades; por lo mismo, aquí se
    decodifican primero las que ya vengan en el texto, hasta que no quede ninguna.
    """
    while (decodificado := _ENTIDAD.sub(lambda m: html.unescape(m.group()), texto)) != texto:
        texto = decodificado
    return texto.replace("<", "‹").replace(">", "›")


def _etiqueta(valor) -> str:
    """Texto libre que se escribe dentro de la gráfica; vacío si no hay."""
    texto = "" if valor is None else str(valor)
    if len(texto) > _MAX_ETIQUETA:
        raise ErrorCalculo(f"El máximo es {_MAX_ETIQUETA} caracteres por etiqueta y llegaron {len(texto)}.")
    return _sin_html(texto)


def _figura(data: list[dict], layout: dict) -> dict:
    """Arma la figura y exige que sea JSON válido: ni NaN ni Infinity (los huecos son None)."""
    figura = {"data": data, "layout": layout}
    try:
        json.dumps(figura, allow_nan=False)
    except ValueError as e:
        raise ErrorCalculo(
            "La gráfica sale con números desmesurados o no finitos. Prueba con valores más moderados."
        ) from e
    return figura


def figura_2d(funciones: list[dict], dominio, sombrear: dict | None = None,
              puntos: list[dict] | None = None) -> dict:
    if not funciones:
        raise ErrorCalculo("Indica al menos una función para graficar.")
    a, b = validar_rango(dominio)
    data = []
    for i, fn in enumerate(funciones):
        if not isinstance(fn, dict) or "expr" not in fn:
            raise ErrorCalculo('Cada función debe ser {"expr": "...", "etiqueta": "..."}.')
        m = muestrear_2d(fn["expr"], (a, b))
        data.append({"type": "scatter", "mode": "lines", "x": m["x"], "y": m["y"],
                     "name": _etiqueta(fn.get("etiqueta")) or _sin_html(fn["expr"]),
                     "line": {"color": COLORES[i % len(COLORES)], "width": 3}})
    if sombrear:
        try:
            i = int(sombrear.get("indice", 0))
            desde, hasta = float(sombrear["desde"]), float(sombrear["hasta"])
            if math.isnan(desde) or math.isnan(hasta):  # ±infinito sí vale: se recorta al dominio
                raise ValueError("NaN")
        except (KeyError, TypeError, ValueError, OverflowError) as e:
            raise ErrorCalculo('El sombreado debe ser {"indice": 0, "desde": a, "hasta": b}.') from e
        if not 0 <= i < len(funciones):
            raise ErrorCalculo(f"El sombreado apunta a la función {i}, que no existe.")
        desde, hasta = max(desde, a), min(hasta, b)
        if desde >= hasta:
            raise ErrorCalculo("El intervalo a sombrear queda fuera del dominio o está vacío.")
        m = muestrear_2d(funciones[i]["expr"], (desde, hasta), n=200)
        data.append({"type": "scatter", "mode": "lines", "x": m["x"], "y": m["y"], "fill": "tozeroy",
                     "name": "área", "line": {"width": 0, "color": COLORES[i % len(COLORES)]},
                     "opacity": 0.35})
    if puntos:
        try:
            xs = finitos((p["x"] for p in puntos), "Las x de los puntos")
            ys = finitos((p["y"] for p in puntos), "Las y de los puntos")
        except (KeyError, TypeError, ValueError) as e:
            raise ErrorCalculo('Cada punto debe ser {"x": número, "y": número, "etiqueta": "..."}.') from e
        data.append({"type": "scatter", "mode": "markers+text", "x": xs, "y": ys,
                     "text": [_etiqueta(p.get("etiqueta")) for p in puntos], "textposition": "top center",
                     "marker": {"size": 10, "color": "#7b8494"}, "name": "puntos"})
    layout = _layout(showlegend=len(funciones) > 1)
    todas_y = [v for traza in data[: len(funciones)] for v in traza["y"]]
    rango = rango_y_robusto(todas_y)
    if rango:
        layout["yaxis"] = {**layout["yaxis"], "range": rango}
    return _figura(data, layout)


def figura_histograma(datos: list[float] | None = None, distribucion: dict | None = None) -> dict:
    if (datos is None) == (distribucion is None):
        raise ErrorCalculo("Para el histograma indica datos o una distribución, pero no ambos.")
    if datos is not None:
        try:
            xs = finitos(datos, "Los datos del histograma")
        except (TypeError, ValueError) as e:
            raise ErrorCalculo("Los datos del histograma deben ser números.") from e
        if not xs:
            raise ErrorCalculo("El histograma necesita al menos un dato.")
        return _figura([{"type": "histogram", "x": xs, "marker": {"color": COLORES[0]}, "opacity": 0.85}],
                       _layout(bargap=0.05))
    if not isinstance(distribucion, dict) or "nombre" not in distribucion:
        raise ErrorCalculo('La distribución debe ser {"nombre": "...", "params": {...}}.')
    nombre, params = distribucion["nombre"], distribucion.get("params", {})
    d, discreta = construir(nombre, params)
    if discreta:
        ks = soporte_discreto(nombre, params)
        return _figura([{"type": "bar", "x": ks, "y": [float(d.pmf(k)) for k in ks],
                         "marker": {"color": COLORES[0]}}],
                       _layout(bargap=0.15))
    a, b = float(d.ppf(0.001)), float(d.ppf(0.999))
    xs = np.linspace(a, b, 400)
    ys = [float(v) if math.isfinite(v) else None for v in d.pdf(xs)]
    return _figura([{"type": "scatter", "mode": "lines", "x": xs.tolist(), "y": ys,
                     "line": {"color": COLORES[0], "width": 3}}],
                   _layout())


def figura_superficie(expr: str, rango_x, rango_y,
                      modo: Literal["superficie", "contorno", "ambos"] = "superficie") -> dict:
    if modo not in ("superficie", "contorno", "ambos"):
        raise ErrorCalculo("El modo debe ser «superficie», «contorno» o «ambos».")
    m = muestrear_superficie(expr, rango_x, rango_y)
    data = []
    layout = _layout()
    if modo in ("superficie", "ambos"):
        data.append({"type": "surface", "x": m["x"], "y": m["y"], "z": m["z"],
                     "colorscale": "Viridis", "showscale": False})
        layout["scene"] = {"domain": {"x": [0, 0.55] if modo == "ambos" else [0, 1]},
                           "xaxis": {"title": {"text": "x"}}, "yaxis": {"title": {"text": "y"}},
                           "zaxis": {"title": {"text": "z"}}}
    if modo in ("contorno", "ambos"):
        data.append({"type": "contour", "x": m["x"], "y": m["y"], "z": m["z"], "colorscale": "Viridis",
                     "showscale": False, "contours": {"showlabels": True}})
        if modo == "ambos":
            layout["xaxis"] = {"domain": [0.62, 1], "title": {"text": "x"}}
            layout["yaxis"] = {"title": {"text": "y"}}
    return _figura(data, layout)


def figura_campo(F, rango) -> dict:
    a, b = validar_rango(rango, "rango")
    n = 15
    puntos = muestrear_campo(F, (a, b), n=n)
    celda = (b - a) / (n - 1)
    mag_max = max((math.hypot(p["u"], p["v"]) for p in puntos), default=0.0)
    if not math.isfinite(mag_max):
        raise ErrorCalculo("Los vectores del campo son demasiado grandes para dibujarlos en ese rango.")
    escala = 0.8 * celda / mag_max if mag_max > 0 else 0.0
    xs: list = []
    ys: list = []
    for p in puntos:
        x0, y0 = p["x"], p["y"]
        dx, dy = p["u"] * escala, p["v"] * escala
        x1, y1 = x0 + dx, y0 + dy
        xs += [x0, x1, None]
        ys += [y0, y1, None]
        largo = math.hypot(dx, dy)
        if largo > 0:
            ang = math.atan2(dy, dx)
            punta = 0.3 * largo
            for giro in (2.6, -2.6):
                xs += [x1, x1 + punta * math.cos(ang + giro), None]
                ys += [y1, y1 + punta * math.sin(ang + giro), None]
    data = [{"type": "scatter", "mode": "lines", "x": xs, "y": ys,
             "line": {"color": COLORES[0], "width": 2}, "hoverinfo": "skip"}]
    return _figura(data, _layout(yaxis={"scaleanchor": "x", "zeroline": True}))
