import os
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


# --- el proceso muere o la llamada se cancela -------------------------------------
from tutor.calculo import limite
from tutor.calculo.errores import ErrorCalculo


def _morir():
    os._exit(1)


async def test_si_el_proceso_muere_hay_error_legible_y_el_siguiente_calculo_funciona():
    with pytest.raises(ErrorCalculo, match="se cerró"):
        await ejecutar_con_limite(_morir)
    assert await ejecutar_con_limite(_sumar, 2, 3) == 5


async def test_si_el_proceso_murio_entre_llamadas_el_siguiente_calculo_abre_otro():
    await precalentar()
    (proceso,) = limite._pool._processes.values()
    proceso.terminate()
    proceso.join(10)
    with pytest.raises(ErrorCalculo, match="se cerró"):
        await ejecutar_con_limite(_sumar, 2, 3)
    assert await ejecutar_con_limite(_sumar, 2, 3) == 5


async def test_si_el_proceso_muere_al_arrancar_hay_error_legible_y_se_recupera(monkeypatch):
    with pytest.raises(ErrorCalculo):
        await ejecutar_con_limite(_morir)  # deja el pool descartado: el siguiente arranca en frío
    with monkeypatch.context() as m:
        m.setattr(limite, "_calentar", _morir)
        with pytest.raises(ErrorCalculo, match="se cerró"):
            await ejecutar_con_limite(_sumar, 2, 3)
        with pytest.raises(ErrorCalculo, match="se cerró"):
            await precalentar()
    assert await ejecutar_con_limite(_sumar, 2, 3) == 5


async def test_cancelar_detiene_el_calculo_y_no_frena_al_siguiente():
    await precalentar()
    pool = limite._pool
    (proceso,) = pool._processes.values()
    tarea = asyncio.create_task(ejecutar_con_limite(_dormir, 30, limite_s=60))
    await asyncio.sleep(0.5)
    tarea.cancel()
    with pytest.raises(asyncio.CancelledError):
        await tarea
    assert limite._pool is not pool
    proceso.join(5)
    assert not proceso.is_alive()
    assert await ejecutar_con_limite(_sumar, 2, 3, limite_s=3) == 5


async def test_cancelar_en_la_fila_no_toca_el_calculo_en_curso():
    await precalentar()
    en_curso = asyncio.create_task(ejecutar_con_limite(_dormir, 1, limite_s=10))
    await asyncio.sleep(0.1)
    en_fila = asyncio.create_task(ejecutar_con_limite(_sumar, 2, 3))
    await asyncio.sleep(0.1)
    en_fila.cancel()
    with pytest.raises(asyncio.CancelledError):
        await en_fila
    assert await en_curso == "ok"
