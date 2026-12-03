import pytest

from tutor.pizarron.hub import PizarronHub
from tutor.pizarron.modelos import ElementoFormula, Plan, Seccion


class WSFalso:
    def __init__(self):
        self.recibidos = []

    async def send_json(self, m):
        self.recibidos.append(m)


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

        async def send_json(self, m):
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
