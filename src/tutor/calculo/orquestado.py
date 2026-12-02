"""Cálculos de varios pasos, cada paso con su propio tiempo máximo en el proceso de cálculo."""

from __future__ import annotations

from .errores import CalculoTiempoAgotado, ErrorCalculo
from .limite import ejecutar_con_limite
from .simbolico import integrar_numerico, integrar_simbolico

LIMITE_SIMBOLICO_S = 3.0
LIMITE_NUMERICO_S = 8.0


async def integrar_con_limite(expr: str, limites: list[dict]) -> dict:
    """Intenta la forma cerrada (3 s); si no hay o no alcanza, aproxima numéricamente (8 s).

    Si el intento simbólico se pasa del tiempo, su proceso se mata: no quedan hilos
    trabajando en segundo plano que frenen los cálculos siguientes.
    """
    try:
        r = await ejecutar_con_limite(integrar_simbolico, expr, limites, limite_s=LIMITE_SIMBOLICO_S)
    except CalculoTiempoAgotado:
        r = None
    if r is not None:
        return r
    try:
        return await ejecutar_con_limite(integrar_numerico, expr, limites, limite_s=LIMITE_NUMERICO_S)
    except CalculoTiempoAgotado as e:
        raise ErrorCalculo(
            "No encontré forma cerrada y la aproximación numérica también tardó demasiado. "
            "Prueba con límites más pequeños o una función más sencilla."
        ) from e
