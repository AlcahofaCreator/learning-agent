"""Ejecución de cálculos en un proceso aparte con tiempo máximo."""

from __future__ import annotations

import asyncio
from concurrent.futures import ProcessPoolExecutor
from typing import Any, Callable

from .errores import CalculoTiempoAgotado

_pool: ProcessPoolExecutor | None = None


def _obtener_pool() -> ProcessPoolExecutor:
    global _pool
    if _pool is None:
        _pool = ProcessPoolExecutor(max_workers=1)
    return _pool


def _descartar_pool() -> None:
    global _pool
    pool, _pool = _pool, None
    if pool is None:
        return
    for proc in list(getattr(pool, "_processes", {}).values()):
        try:
            proc.terminate()
        except Exception:
            pass
    pool.shutdown(wait=False, cancel_futures=True)


async def ejecutar_con_limite(fn: Callable[..., Any], *args: Any, limite_s: float = 8.0) -> Any:
    """Ejecuta `fn(*args)` en un proceso aparte; si tarda más de `limite_s`, lo mata.

    `fn` debe ser una función de nivel de módulo (pickleable). Las excepciones de
    `fn` (incluida ErrorCalculo) se propagan tal cual.
    """
    loop = asyncio.get_running_loop()
    futuro = loop.run_in_executor(_obtener_pool(), fn, *args)
    try:
        return await asyncio.wait_for(futuro, timeout=limite_s)
    except asyncio.TimeoutError:
        _descartar_pool()
        raise CalculoTiempoAgotado(
            f"El cálculo tardó más de {limite_s:g} s y lo detuve. "
            "Prueba con una expresión más sencilla o con límites numéricos."
        ) from None
