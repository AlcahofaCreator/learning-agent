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
