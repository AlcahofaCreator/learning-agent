"""Llena el pizarrón con contenido de ejemplo vía MCP (como lo haría el tutor).

Uso (con `uv run tutor` corriendo): uv run python scripts/demo_pizarron.py
"""

from __future__ import annotations

import asyncio
import os

from mcp import Client

URL = f"http://localhost:{os.environ.get('TUTOR_PUERTO', '8765')}/mcp"

LLAMADAS = [
    ("plan_mostrar", {"titulo": "Distribución normal", "secciones": [
        {"id": "s1", "titulo": "La campana", "objetivo": "Entender la forma y los parámetros μ y σ"},
        {"id": "s2", "titulo": "Estandarización", "objetivo": "Pasar de X a Z para usar tablas"},
        {"id": "s3", "titulo": "Probabilidades", "objetivo": "Calcular P(a < X < b) como áreas"},
    ]}),
    ("plan_avanzar", {"seccion_id": "s1"}),
    ("formula", {"id": "densidad", "titulo": "Densidad normal",
                 "latex": r"f_X(x)=\frac{1}{\sigma\sqrt{2\pi}}\,e^{-\frac{(x-\mu)^2}{2\sigma^2}}"}),
    ("pasos", {"id": "z", "titulo": "Estandarización", "debajo_de": "densidad", "lineas": [
        r"X \sim N(\mu, \sigma^2)",
        r"Z = \dfrac{X-\mu}{\sigma}",
        r"Z \sim N(0, 1)",
    ]}),
    ("grafica_2d", {"id": "campana", "titulo": "P(−1 < Z < 1) ≈ 0.6827",
                    "funciones": [{"expr": "exp(-x^2/2)/sqrt(2pi)", "etiqueta": "N(0,1)"}],
                    "dominio": [-4, 4], "junto_a": "densidad", "sombrear": {"indice": 0, "desde": -1, "hasta": 1},
                    "puntos": [{"x": 0, "y": 0.3989, "etiqueta": "máximo"}]}),
    # Sin ubicación: el pizarrón los acomoda solo (abre otra columna).
    ("histograma", {"id": "binom", "titulo": "Binomial(10, 0.5)",
                    "distribucion": {"nombre": "binomial", "params": {"n": 10, "p": 0.5}}}),
    ("superficie", {"id": "silla", "titulo": "z = x² − y² (punto silla)", "z": "x^2 - y^2",
                    "rango_x": [-2, 2], "rango_y": [-2, 2], "modo": "ambos"}),
    ("campo_vectorial", {"id": "rot", "titulo": "F(x, y) = (−y, x)", "F": ["-y", "x"], "rango": [-2, 2]}),
    ("resaltar", {"id": "densidad"}),
]


async def main() -> None:
    async with Client(URL) as cliente:
        for nombre, args in LLAMADAS:
            res = await cliente.call_tool(nombre, args)
            texto = " ".join(getattr(c, "text", "") for c in res.content)
            marca = "ERROR" if getattr(res, "is_error", False) else "ok"
            print(f"[{marca}] {nombre}: {texto}")


if __name__ == "__main__":
    asyncio.run(main())
