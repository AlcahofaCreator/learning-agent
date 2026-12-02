"""Ejecución de cálculos en un proceso aparte con tiempo máximo.

- Un solo proceso de cálculo; las llamadas se atienden de una en una (en paralelo se
  forman en fila en vez de quitarse tiempo entre sí).
- El tiempo máximo empieza cuando el cálculo empieza a correr, no mientras espera.
- El arranque del proceso (en Windows: crear el proceso e importar SymPy/SciPy, varios
  segundos) se hace "en caliente" fuera del tiempo medido.
- Si un cálculo se pasa del tiempo, se mata solo el proceso en el que corría.
"""

from __future__ import annotations

import asyncio
from concurrent.futures import ProcessPoolExecutor
from typing import Any, Callable

from .errores import CalculoTiempoAgotado

_ESPERA_ARRANQUE_S = 120.0

_pool: ProcessPoolExecutor | None = None
_pool_caliente = False
_turno: asyncio.Lock | None = None
_turno_loop: asyncio.AbstractEventLoop | None = None


def _calentar() -> bool:
    """Se ejecuta en el proceso de cálculo: importa lo pesado de una vez."""
    import scipy.stats  # noqa: F401
    import sympy  # noqa: F401

    from . import probabilidad, simbolico  # noqa: F401
    from ..pizarron import figuras  # noqa: F401

    return True


def _obtener_turno() -> asyncio.Lock:
    global _turno, _turno_loop
    loop = asyncio.get_running_loop()
    if _turno is None or _turno_loop is not loop:
        _turno, _turno_loop = asyncio.Lock(), loop
    return _turno


def _descartar(pool: ProcessPoolExecutor) -> None:
    global _pool, _pool_caliente
    if _pool is pool:
        _pool, _pool_caliente = None, False
    for proc in list(getattr(pool, "_processes", {}).values()):
        try:
            proc.terminate()
        except Exception:
            pass
    pool.shutdown(wait=False, cancel_futures=True)


async def _pool_listo() -> ProcessPoolExecutor:
    """Devuelve un pool con el proceso ya arrancado e importado (sin contar en el límite)."""
    global _pool, _pool_caliente
    if _pool is None:
        _pool, _pool_caliente = ProcessPoolExecutor(max_workers=1), False
    if not _pool_caliente:
        pool = _pool
        loop = asyncio.get_running_loop()
        try:
            await asyncio.wait_for(loop.run_in_executor(pool, _calentar), timeout=_ESPERA_ARRANQUE_S)
        except BaseException:
            _descartar(pool)
            raise
        _pool_caliente = True
    return _pool


async def precalentar() -> None:
    """Arranca el proceso de cálculo por adelantado (p. ej. al iniciar el servidor)."""
    async with _obtener_turno():
        await _pool_listo()


async def ejecutar_con_limite(fn: Callable[..., Any], *args: Any, limite_s: float = 8.0) -> Any:
    """Ejecuta `fn(*args)` en el proceso de cálculo; si tarda más de `limite_s`, lo mata.

    `fn` debe ser una función de nivel de módulo (pickleable). Las excepciones de
    `fn` (incluida ErrorCalculo) se propagan tal cual.
    """
    async with _obtener_turno():
        pool = await _pool_listo()
        loop = asyncio.get_running_loop()
        futuro = loop.run_in_executor(pool, fn, *args)
        try:
            return await asyncio.wait_for(futuro, timeout=limite_s)
        except asyncio.TimeoutError:
            _descartar(pool)
            raise CalculoTiempoAgotado(
                f"El cálculo tardó más de {limite_s:g} s y lo detuve. "
                "Prueba con una expresión más sencilla o con límites numéricos."
            ) from None
