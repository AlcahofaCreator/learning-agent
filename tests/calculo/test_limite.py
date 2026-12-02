import time

import pytest

from tutor.calculo.errores import CalculoTiempoAgotado
from tutor.calculo.limite import ejecutar_con_limite


def _dormir(s):
    time.sleep(s)
    return "ok"


def _sumar(a, b):
    return a + b


async def test_tiempo_agotado_y_el_pool_se_recupera():
    t0 = time.monotonic()
    with pytest.raises(CalculoTiempoAgotado):
        await ejecutar_con_limite(_dormir, 10, limite_s=0.5)
    assert time.monotonic() - t0 < 5
    assert await ejecutar_con_limite(_sumar, 2, 3) == 5
