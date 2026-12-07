import json

import pytest

from tutor.pizarron.hub import PizarronHub
from tutor.pizarron.modelos import ElementoFormula, Plan, Seccion


class WSFalso:
    def __init__(self):
        self.recibidos = []

    async def send_text(self, t):
        self.recibidos.append(json.loads(t))


async def test_reemplazo_conserva_orden_y_snapshot_tardio():
    hub = PizarronHub()
    await hub.mostrar_plan(Plan(titulo="Normal", secciones=[Seccion(id="s1", titulo="Densidad", objetivo="…")]))
    await hub.avanzar("s1")
    await hub.poner(ElementoFormula(id="a", clase="formula", titulo=None, latex="x"))
    await hub.poner(ElementoFormula(id="b", clase="formula", titulo=None, latex="y"))
    await hub.poner(ElementoFormula(id="a", clase="formula", titulo=None, latex="z"))
    ws = WSFalso()
    await hub.conectar(ws)
    snap = ws.recibidos[0]
    assert snap["tipo"] == "snapshot" and snap["seccion_actual"] == "s1"
    assert [(e["id"], e["latex"]) for e in snap["elementos"]] == [("a", "z"), ("b", "y")]


async def test_limpiar_conserva_plan_y_seq_crece():
    hub = PizarronHub()
    ws = WSFalso()
    await hub.conectar(ws)
    await hub.mostrar_plan(Plan(titulo="T", secciones=[]))
    await hub.poner(ElementoFormula(id="a", clase="formula", titulo=None, latex="x"))
    await hub.limpiar()
    assert hub.snapshot()["elementos"] == [] and hub.snapshot()["plan"]["titulo"] == "T"
    seqs = [m["seq"] for m in ws.recibidos]
    assert seqs == sorted(seqs) and len(set(seqs)) == len(seqs)


async def test_id_inexistente_no_difunde():
    hub = PizarronHub()
    ws = WSFalso()
    await hub.conectar(ws)
    with pytest.raises(ValueError, match="no existe"):
        await hub.borrar("fantasma")
    assert len(ws.recibidos) == 1  # solo el snapshot


async def test_difundir_false_actualiza_estado_sin_enviar():
    hub, ws = PizarronHub(), WSFalso()
    await hub.conectar(ws)
    msg = await hub.poner(ElementoFormula(id="a", latex="x"), difundir=False)
    assert msg["tipo"] == "elemento" and hub.snapshot()["elementos"][0]["id"] == "a"
    assert len(ws.recibidos) == 1  # solo el snapshot


async def test_difundir_excepto_y_solo():
    hub, a, b = PizarronHub(), WSFalso(), WSFalso()
    await hub.conectar(a)
    await hub.conectar(b)
    await hub.difundir({"tipo": "limpiar"}, excepto=a)
    await hub.difundir({"tipo": "limpiar"}, solo=a)
    assert len(a.recibidos) == 2 and len(b.recibidos) == 2


async def test_validacion_sigue_con_difundir_false():
    with pytest.raises(ValueError, match="no existe"):
        await PizarronHub().borrar("x", difundir=False)


async def test_operaciones_devuelven_el_mensaje_sin_seq():
    hub = PizarronHub()
    msg = await hub.limpiar(difundir=False)
    assert msg == {"tipo": "limpiar"}


async def test_enviar_a_no_usa_seq_y_descarta_conexion_muerta():
    class Muerta:
        viva = True

        async def send_text(self, t):
            if not self.viva:
                raise RuntimeError("cerrada")

    hub, ws, muerta = PizarronHub(), WSFalso(), Muerta()
    await hub.conectar(ws)
    await hub.conectar(muerta)
    muerta.viva = False
    await hub.enviar_a(ws, {"tipo": "x"})
    assert ws.recibidos[-1] == {"tipo": "x"}
    await hub.enviar_a(muerta, {"tipo": "x"})
    assert hub.conexiones == frozenset({ws})


# --- posición relativa (pizarrón 2D) ---------------------------------------
from tutor.pizarron.modelos import Posicion


def _f(id, latex="x", posicion=None):
    return ElementoFormula(id=id, latex=latex, posicion=posicion)


async def test_posicion_se_guarda_y_sale_en_snapshot_y_mensaje():
    hub = PizarronHub()
    ws = WSFalso()
    await hub.conectar(ws)
    await hub.poner(_f("a"))
    msg = await hub.poner(_f("b", posicion=Posicion(relativo_a="a", lado="derecha")))
    assert msg["elemento"]["posicion"] == {"relativo_a": "a", "lado": "derecha"}
    assert hub.snapshot()["elementos"][0]["posicion"] is None
    assert hub.snapshot()["elementos"][1]["posicion"] == {"relativo_a": "a", "lado": "derecha"}


async def test_referencia_inexistente_falla_sin_difundir():
    hub = PizarronHub()
    ws = WSFalso()
    await hub.conectar(ws)
    antes = len(ws.recibidos)
    with pytest.raises(ValueError, match="no existe el elemento «x» para ponerlo junto a él"):
        await hub.poner(_f("b", posicion=Posicion(relativo_a="x", lado="derecha")))
    with pytest.raises(ValueError, match="no existe el elemento «x» para ponerlo debajo de él"):
        await hub.poner(_f("b", posicion=Posicion(relativo_a="x", lado="abajo")))
    assert len(ws.recibidos) == antes and hub.snapshot()["elementos"] == []


async def test_referencia_a_si_mismo_falla():
    hub = PizarronHub()
    await hub.poner(_f("a"))
    with pytest.raises(ValueError, match="junto a sí mismo"):
        await hub.poner(_f("a", posicion=Posicion(relativo_a="a", lado="derecha")))
    with pytest.raises(ValueError, match="debajo de sí mismo"):
        await hub.poner(_f("a", posicion=Posicion(relativo_a="a", lado="abajo")))


async def test_reemplazo_sin_posicion_la_conserva_y_con_posicion_la_cambia():
    hub = PizarronHub()
    await hub.poner(_f("a"))
    await hub.poner(_f("c"))
    await hub.poner(_f("b", posicion=Posicion(relativo_a="a", lado="derecha")))
    await hub.poner(_f("b", latex="y"))
    e = hub.snapshot()["elementos"][2]
    assert e["latex"] == "y" and e["posicion"] == {"relativo_a": "a", "lado": "derecha"}
    await hub.poner(_f("b", posicion=Posicion(relativo_a="c", lado="abajo")))
    snap = hub.snapshot()["elementos"]
    assert [x["id"] for x in snap] == ["a", "c", "b"]
    assert snap[2]["posicion"] == {"relativo_a": "c", "lado": "abajo"}


async def test_borrar_referenciado_suelta_a_los_dependientes():
    hub = PizarronHub()
    await hub.poner(_f("a"))
    await hub.poner(_f("b", posicion=Posicion(relativo_a="a", lado="abajo")))
    await hub.borrar("a")
    assert hub.snapshot()["elementos"][0]["posicion"] is None
    # Reusar el id «a» después no le pega «b» ni lo bloquea como ciclo.
    await hub.poner(_f("a", posicion=Posicion(relativo_a="b", lado="abajo")))
    snap = {e["id"]: e for e in hub.snapshot()["elementos"]}
    assert snap["b"]["posicion"] is None
    assert snap["a"]["posicion"] == {"relativo_a": "b", "lado": "abajo"}


async def test_ciclo_directo_y_de_dos_pasos_se_rechazan_sin_tocar_estado():
    hub = PizarronHub()
    await hub.poner(_f("a"))
    await hub.poner(_f("b", posicion=Posicion(relativo_a="a", lado="derecha")))
    await hub.poner(_f("c", posicion=Posicion(relativo_a="b", lado="abajo")))
    antes = hub.snapshot()
    with pytest.raises(ValueError, match="«b» ya depende de «a»"):
        await hub.poner(_f("a", posicion=Posicion(relativo_a="b", lado="abajo")))
    with pytest.raises(ValueError, match="«c» ya depende de «a»"):
        await hub.poner(_f("a", posicion=Posicion(relativo_a="c", lado="derecha")))
    assert hub.snapshot() == antes


async def test_referencia_hacia_adelante_sin_ciclo_se_permite():
    hub = PizarronHub()
    await hub.poner(_f("a"))
    await hub.poner(_f("b"))
    await hub.poner(_f("a", posicion=Posicion(relativo_a="b", lado="derecha")))
    assert hub.snapshot()["elementos"][0]["posicion"]["relativo_a"] == "b"


async def test_reemplazo_sin_grupo_lo_conserva_y_con_otro_lo_cambia():
    hub = PizarronHub()
    msg = await hub.poner(ElementoFormula(id="a", latex="x", grupo="g1"))
    assert msg["elemento"]["grupo"] == "g1"
    msg = await hub.poner(ElementoFormula(id="a", latex="y"))
    assert msg["elemento"]["grupo"] == "g1" and msg["elemento"]["latex"] == "y"
    await hub.poner(ElementoFormula(id="a", latex="y", grupo="g2"))
    assert hub.snapshot()["elementos"][0]["grupo"] == "g2"


async def test_borrar_saca_del_grupo_aunque_se_reuse_el_id():
    hub = PizarronHub()
    await hub.poner(ElementoFormula(id="a", latex="x", grupo="g"))
    await hub.borrar("a")
    await hub.poner(ElementoFormula(id="a", latex="x"))
    assert hub.snapshot()["elementos"][0]["grupo"] is None


async def test_un_caracter_unicode_incompleto_no_tira_la_conexion():
    # "\ud835" es la primera mitad de letras como 𝑥; por sí sola no se puede enviar en UTF-8.
    class Red(WSFalso):
        async def send_text(self, t):
            t.encode("utf-8")
            await super().send_text(t)

    hub, abierta, nueva = PizarronHub(), Red(), Red()
    await hub.conectar(abierta)
    await hub.poner(ElementoFormula(id="a", clase="formula", titulo=None, latex="x \ud835"))
    await hub.conectar(nueva)
    assert hub.conexiones == {abierta, nueva}
    assert nueva.recibidos[0]["elementos"][0]["latex"] == "x \ud835"
