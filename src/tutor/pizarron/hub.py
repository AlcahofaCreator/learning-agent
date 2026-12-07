"""Estado del pizarrón y difusión a las páginas conectadas por WebSocket."""

from __future__ import annotations

import asyncio
import json
from typing import Any, Protocol

from .modelos import Plan


class Conexion(Protocol):
    async def send_text(self, data: str) -> None: ...


def _a_texto(mensaje: dict[str, Any]) -> str:
    """JSON en ASCII: un carácter Unicode incompleto viaja escapado en lugar de tirar la conexión."""
    return json.dumps(mensaje, separators=(",", ":"))


class PizarronHub:
    """Guarda el plan, la sección actual y los elementos; los difunde a las conexiones."""

    def __init__(self) -> None:
        self._plan: Plan | None = None
        self._seccion: str | None = None
        self._elementos: dict[str, dict] = {}
        self._conexiones: set[Conexion] = set()
        self._seq = 0
        self._candado = asyncio.Lock()

    # --- estado -------------------------------------------------------------
    def snapshot(self) -> dict:
        return {
            "tipo": "snapshot",
            "plan": self._plan.model_dump() if self._plan else None,
            "seccion_actual": self._seccion,
            "elementos": list(self._elementos.values()),
        }

    def _existe(self, id: str) -> None:
        if id not in self._elementos:
            raise ValueError(f"El elemento «{id}» no existe en el pizarrón.")

    # --- conexiones ---------------------------------------------------------
    async def conectar(self, ws: Conexion) -> None:
        async with self._candado:
            self._seq += 1
            await ws.send_text(_a_texto({**self.snapshot(), "seq": self._seq}))
            self._conexiones.add(ws)

    def desconectar(self, ws: Conexion) -> None:
        self._conexiones.discard(ws)

    @property
    def conexiones(self) -> frozenset[Conexion]:
        return frozenset(self._conexiones)

    async def _enviar(self, ws: Conexion, mensaje: dict) -> None:
        # Quien llama ya tiene el candado; una conexión que falla se descarta.
        try:
            await ws.send_text(_a_texto(mensaje))
        except Exception:
            self._conexiones.discard(ws)

    async def difundir(
        self, mensaje: dict, *, solo: Conexion | None = None, excepto: Conexion | None = None
    ) -> None:
        """Asigna `seq` y envía a todas las conexiones, a una sola (`solo`) o a todas menos una."""
        async with self._candado:
            self._seq += 1
            mensaje = {**mensaje, "seq": self._seq}
            destinos = [solo] if solo is not None else [w for w in self._conexiones if w is not excepto]
            for ws in destinos:
                await self._enviar(ws, mensaje)

    async def enviar_a(self, ws: Conexion, mensaje: dict) -> None:
        """Envía a una conexión un mensaje que no es del hub (sin `seq`)."""
        async with self._candado:
            await self._enviar(ws, mensaje)

    async def _emitir(self, mensaje: dict, difundir: bool) -> dict:
        if difundir:
            await self.difundir(mensaje)
        return mensaje

    # --- operaciones --------------------------------------------------------
    async def mostrar_plan(self, plan: Plan, *, difundir: bool = True) -> dict:
        self._plan = plan
        if self._seccion and not any(s.id == self._seccion for s in plan.secciones):
            self._seccion = None
        return await self._emitir(
            {"tipo": "plan", "plan": plan.model_dump(), "seccion_actual": self._seccion}, difundir
        )

    async def avanzar(self, seccion_id: str, *, difundir: bool = True) -> dict:
        if not self._plan or not any(s.id == seccion_id for s in self._plan.secciones):
            raise ValueError(f"La sección «{seccion_id}» no existe en el plan actual.")
        self._seccion = seccion_id
        return await self._emitir(
            {"tipo": "plan", "plan": self._plan.model_dump(), "seccion_actual": seccion_id}, difundir
        )

    async def poner(self, elemento, *, difundir: bool = True) -> dict:
        datos = elemento.model_dump()
        pos = datos.get("posicion")
        if pos is not None:
            junto = pos["lado"] == "derecha"
            if pos["relativo_a"] == datos["id"]:
                raise ValueError(
                    "un elemento no puede ir junto a sí mismo" if junto
                    else "un elemento no puede ir debajo de sí mismo"
                )
            if pos["relativo_a"] not in self._elementos:
                raise ValueError(
                    f"no existe el elemento «{pos['relativo_a']}» para ponerlo "
                    + ("junto a él" if junto else "debajo de él")
                )
            # Sin ciclos: la cadena de referencias de «relativo_a» no puede llegar al elemento.
            # (Una referencia hacia adelante, a un elemento puesto después, sí se permite.)
            visto, actual = set(), pos["relativo_a"]
            while actual is not None and actual not in visto:
                if actual == datos["id"]:
                    raise ValueError(
                        f"no puedes ponerlo ahí: «{pos['relativo_a']}» ya depende de «{datos['id']}»"
                    )
                visto.add(actual)
                sig = (self._elementos.get(actual) or {}).get("posicion")
                actual = sig["relativo_a"] if sig else None
        elif datos["id"] in self._elementos:
            # Reemplazar sin posición nueva conserva la que ya tenía.
            datos["posicion"] = self._elementos[datos["id"]].get("posicion")
        if datos["grupo"] is None and datos["id"] in self._elementos:
            datos["grupo"] = self._elementos[datos["id"]].get("grupo")  # igual con el grupo
        # Reemplazar conserva el orden de inserción.
        self._elementos[datos["id"]] = datos
        return await self._emitir({"tipo": "elemento", "elemento": datos}, difundir)

    async def resaltar(self, id: str, *, difundir: bool = True) -> dict:
        self._existe(id)
        return await self._emitir({"tipo": "resaltar", "id": id}, difundir)

    async def borrar(self, id: str, *, difundir: bool = True) -> dict:
        self._existe(id)
        del self._elementos[id]
        # Los que dependían de él quedan «sin posición» (la página ya los acomoda solos);
        # así, si luego se reusa el id para otra cosa, no se le pegan.
        for e in self._elementos.values():
            if (e.get("posicion") or {}).get("relativo_a") == id:
                e["posicion"] = None
        return await self._emitir({"tipo": "borrar", "id": id}, difundir)

    async def limpiar(self, *, difundir: bool = True) -> dict:
        self._elementos.clear()
        return await self._emitir({"tipo": "limpiar"}, difundir)
