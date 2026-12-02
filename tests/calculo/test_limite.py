import time

import pytest

from tutor.calculo.errores import CalculoTiempoAgotado
from tutor.calculo.limite import ejecutar_con_limite, precalentar


def _dormir(s):
    time.sleep(s)
    return "ok"


def _sumar(a, b):
    return a + b


async def test_tiempo_agotado_y_el_pool_se_recupera():
    await precalentar()  # el arranque en frío no cuenta; medimos solo el corte
    t0 = time.monotonic()
    with pytest.raises(CalculoTiempoAgotado):
        await ejecutar_con_limite(_dormir, 10, limite_s=0.5)
    assert time.monotonic() - t0 < 5
    assert await ejecutar_con_limite(_sumar, 2, 3) == 5


# --- casos que antes fallaban ---
import asyncio
import threading


def _dormir_ok(s):
    time.sleep(s)
    return "ok"


async def test_reinicio_del_proceso_no_cuenta_en_el_limite():
    # el arranque en frío (spawn + importar sympy/scipy) tarda segundos en Windows
    with pytest.raises(CalculoTiempoAgotado):
        await ejecutar_con_limite(_dormir, 10, limite_s=0.5)
    assert await ejecutar_con_limite(_dormir_ok, 0.3, limite_s=1.5) == "ok"


async def test_llamadas_paralelas_no_se_matan_entre_si():
    lento, rapido = await asyncio.gather(
        ejecutar_con_limite(_dormir, 10, limite_s=1.0),
        ejecutar_con_limite(_sumar, 2, 3, limite_s=1.0),
        return_exceptions=True,
    )
    assert isinstance(lento, CalculoTiempoAgotado) and rapido == 5


async def test_integral_dificil_no_deja_hilos_vivos_en_el_worker():
    from tutor.calculo.orquestado import integrar_con_limite
    r = await integrar_con_limite("exp(-x^2)*cos(x^3)", [{"var": "x", "a": "0", "b": "1"}])
    assert r["metodo"] == "numerico"
    assert await ejecutar_con_limite(threading.active_count) == 1
