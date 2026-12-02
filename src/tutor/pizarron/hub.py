"""Estado del pizarrón y difusión a las páginas conectadas por WebSocket."""

from __future__ import annotations

import asyncio
from typing import Any, Protocol

from .modelos import Plan


class Conexion(Protocol):
    async def send_json(self, data: Any) -> None: ...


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
            await ws.send_json({**self.snapshot(), "seq": self._seq})
            self._conexiones.add(ws)

    def desconectar(self, ws: Conexion) -> None:
        self._conexiones.discard(ws)

    async def _difundir(self, mensaje: dict) -> None:
        async with self._candado:
            self._seq += 1
            mensaje = {**mensaje, "seq": self._seq}
            muertas = []
            for ws in list(self._conexiones):
                try:
                    await ws.send_json(mensaje)
                except Exception:
                    muertas.append(ws)
            for ws in muertas:
                self._conexiones.discard(ws)

    # --- operaciones --------------------------------------------------------
    async def mostrar_plan(self, plan: Plan) -> None:
        self._plan = plan
        if self._seccion and not any(s.id == self._seccion for s in plan.secciones):
            self._seccion = None
        await self._difundir({"tipo": "plan", "plan": plan.model_dump(), "seccion_actual": self._seccion})

    async def avanzar(self, seccion_id: str) -> None:
        if not self._plan or not any(s.id == seccion_id for s in self._plan.secciones):
            raise ValueError(f"La sección «{seccion_id}» no existe en el plan actual.")
        self._seccion = seccion_id
        await self._difundir({"tipo": "plan", "plan": self._plan.model_dump(), "seccion_actual": seccion_id})

    async def poner(self, elemento) -> None:
        datos = elemento.model_dump()
        self._elementos[datos["id"]] = datos  # reemplazar conserva la posición
        await self._difundir({"tipo": "elemento", "elemento": datos})

    async def resaltar(self, id: str) -> None:
        self._existe(id)
        await self._difundir({"tipo": "resaltar", "id": id})

    async def borrar(self, id: str) -> None:
        self._existe(id)
        del self._elementos[id]
        await self._difundir({"tipo": "borrar", "id": id})

    async def limpiar(self) -> None:
        self._elementos.clear()
        await self._difundir({"tipo": "limpiar"})
