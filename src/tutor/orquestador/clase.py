"""La clase por voz: un proceso de Claude Code, turnos, interrupción, muletillas, historial y registro.

Las transiciones de turno (empezar, interrumpir) pasan todas por un candado; la tarea lectora de
cada turno solo termina su propio turno. Así dos turnos nunca se mezclan: el siguiente empieza
cuando el lector del anterior ya acabó (o, si no llega su `result` en 3 s, tras matar el proceso).
"""

from __future__ import annotations

import asyncio
import json
import logging
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from ..pizarron.hub import Conexion, PizarronHub
from ..voz.muletillas import Muletillas
from ..voz.texto import Frases, limpiar_para_voz
from ..voz.tts import AlmacenAudio, Voz
from .eventos import Evento, FinTurno, HerramientaInicio, HerramientaResultado, Limite, TextoDelta
from .fila import DIBUJOS, FilaTurno, HubDeVoz
from .proceso import ErrorProceso, ProcesoClaude

registro = logging.getLogger(__name__)

MAX_TEXTO = 4000
MAX_ULTIMA_FRASE = 500
ESPERA_FIN_INTERRUPCION = 3.0
AVISO_DESCONEXION = "El tutor se desconectó; tu próximo mensaje abre una sesión nueva."
AVISO_ERROR_TURNO = "El tutor tuvo un problema al responder; vuelve a intentarlo."
AVISO_NAVEGADOR = "La voz de Dalia no responde; sigo con la voz del navegador."
AVISO_REINICIO = (
    "Reinicié la conexión con el tutor; empieza una sesión nueva y no recuerda lo anterior de esta clase."
)


@dataclass(eq=False)
class _Turno:
    numero: int
    ws: Conexion
    proceso: ProcesoClaude
    t0: float  # time.monotonic() al recibir el mensaje
    fila: FilaTurno = None  # type: ignore[assignment]  # se asigna justo después de crear el turno
    t_primer_texto: float | None = None
    t_primera_muletilla: float | None = None
    t_ultima_muletilla: float | None = None
    muletillas: int = 0
    sin_audio: int = 0
    trabajando: set[str] = field(default_factory=set)  # tool_use en curso
    interrumpido: bool = False
    fin_recibido: bool = False  # el lector ya vio el `result` (o la muerte del proceso)
    cerrado: bool = False  # ya se mandó (o se está mandando) `turno_fin`
    lector: asyncio.Task | None = None
    vigia: asyncio.Task | None = None


def texto_limite(resets_at: int | None) -> str:
    base = "Llegaste al límite de uso de tu suscripción de Claude"
    try:
        hora = datetime.fromtimestamp(resets_at).strftime("%H:%M") if resets_at else None
    except (OverflowError, OSError, ValueError, TypeError):
        hora = None
    return f"{base}; se reinicia a las {hora}." if hora else f"{base}."


class Clase:
    """Orquesta la clase por voz de todo el servidor (hay un solo alumno y un solo proceso)."""

    def __init__(
        self,
        hub: PizarronHub,
        hub_voz: HubDeVoz,
        voz: Voz,
        almacen: AlmacenAudio,
        muletillas: Muletillas,
        fabrica_proceso: Callable[[], ProcesoClaude],
        registro: Path,
        umbral_muletilla: float = 2.5,
        max_muletillas: int = 2,
        espera_init: float = 60.0,
    ) -> None:
        self._hub = hub
        self._hub_voz = hub_voz
        self._voz = voz
        self._almacen = almacen
        self._muletillas = muletillas
        self._fabrica = fabrica_proceso
        self._registro = registro
        self.umbral_muletilla = umbral_muletilla
        self.max_muletillas = max_muletillas
        self._espera_init = espera_init
        self._proceso: ProcesoClaude | None = None
        self._turno: _Turno | None = None  # el último turno, hasta que su lector termina
        self._numero = 0
        self._historial: list[dict] = []
        self._inicio: float | None = None
        self._nota: str | None = None
        self._hubo_sesion = False  # algún proceso ya pasó el init: uno nuevo pierde la memoria
        self._sesion_nueva_avisada = False  # el aviso de muerte a media respuesta ya lo dijo
        self._candado = asyncio.Lock()  # transiciones de turno
        self._candado_historial = asyncio.Lock()  # que una pestaña nueva no reciba una entrada dos veces
        voz.on_cambio_a_navegador = self._avisar_navegador

    # --- pestañas ------------------------------------------------------------
    async def conectar(self, ws: Conexion) -> None:
        async with self._candado_historial:
            await self._hub.enviar_a(ws, {"tipo": "historial", "entradas": list(self._historial)})
            await self._hub.enviar_a(ws, {"tipo": "sesion", "inicio": self._inicio})

    def desconectar(self, ws: Conexion) -> None:
        """No hace falta nada: el hub ya la quitó y lo que se le mande a ella se pierde sin error."""

    async def _a_todas(self, mensaje: dict) -> None:
        for ws in self._hub.conexiones:
            await self._hub.enviar_a(ws, mensaje)

    async def _aviso(self, nivel: str, texto: str) -> None:
        await self._a_todas({"tipo": "aviso", "nivel": nivel, "texto": texto})

    async def _avisar_navegador(self) -> None:
        await self._aviso("info", AVISO_NAVEGADOR)

    async def _agregar_historial(self, quien: str, texto: str) -> None:
        async with self._candado_historial:
            entrada = {"quien": quien, "texto": texto}
            self._historial.append(entrada)
            await self._a_todas({"tipo": "historial_agregar", "entrada": entrada})
            if self._inicio is None and quien == "tu":
                self._inicio = time.time()
                await self._a_todas({"tipo": "sesion", "inicio": self._inicio})

    # --- mensajes de la página ----------------------------------------------
    async def recibir(self, ws: Conexion, msg: dict) -> None:
        """`mensaje` o `interrumpir`. La pestaña que manda el `mensaje` es la activa: los mensajes
        de su turno van solo a ella (el `turno_fin` de una interrupción también)."""
        tipo = msg.get("tipo")
        if tipo == "mensaje":
            texto = msg.get("texto")
            if not isinstance(texto, str) or not texto.strip():
                return
            t0 = time.monotonic()
            async with self._candado:
                await self._interrumpir(None, explicita=False)
                await self._empezar(ws, texto.strip()[:MAX_TEXTO], t0)
        elif tipo == "interrumpir":
            ultima = msg.get("ultima_frase")
            ultima = ultima.strip()[:MAX_ULTIMA_FRASE] if isinstance(ultima, str) and ultima.strip() else None
            async with self._candado:
                await self._interrumpir(ultima, explicita=True)
        else:
            registro.info("Mensaje de la página que no conozco: %r", tipo)

    # --- turno ---------------------------------------------------------------
    async def _empezar(self, ws: Conexion, texto: str, t0: float) -> None:
        """Abre el proceso si hace falta, anuncia el turno y le manda el mensaje.

        `turno_inicio` (y la vigía de muletillas) salen antes de esperar el primer `system/init`,
        para que en el arranque en frío suene algo a tiempo; si el init falla (p. ej. no es la
        suscripción), el turno termina limpio con un aviso de error y `turno_fin`.
        """
        await self._agregar_historial("tu", texto)

        proceso = self._proceso
        if proceso is not None and not proceso.vivo:  # murió entre turnos
            await self._descartar(proceso)
            proceso = None
        nuevo = proceso is None
        if proceso is None:
            if self._hubo_sesion:  # la conversación anterior se pierde: se dice y la nota ya no aplica
                self._nota = None
                if not self._sesion_nueva_avisada:
                    await self._aviso("info", AVISO_REINICIO)
                self._sesion_nueva_avisada = False
            try:
                proceso = self._fabrica()
                await proceso.iniciar()
            except ErrorProceso as e:
                await self._aviso("error", str(e))
                return
            self._proceso = proceso

        turno = _Turno(self._numero + 1, ws, proceso, t0)

        async def enviar(m: dict) -> None:
            if m.get("tipo") == "frase" and m.get("audio") is None:
                turno.sin_audio += 1
            await self._hub.enviar_a(ws, m)

        async def difundir_otros(m: dict) -> None:
            await self._hub.difundir(m, excepto=ws)

        # La fila existe antes de enviar: una llamada MCP de este turno nunca se difunde de largo.
        turno.fila = FilaTurno(turno.numero, self._voz, self._almacen, enviar, difundir_otros)
        self._hub_voz.fila = turno.fila
        self._numero = turno.numero
        self._turno = turno
        await self._hub.enviar_a(ws, {"tipo": "turno_inicio", "turno": turno.numero})
        turno.vigia = asyncio.create_task(self._vigilar(turno))

        nota, self._nota = self._nota, None
        try:
            await proceso.enviar(f"{nota}\n{texto}" if nota else texto)
            if nuevo:  # el primer `system/init` llega tras el primer mensaje: aquí se revisa la suscripción
                await proceso.esperar_init(self._espera_init)
        except ErrorProceso as e:
            self._nota = nota
            turno.fin_recibido = True
            for dibujo in await turno.fila.interrumpir():
                await self._hub.difundir(dibujo)
            await self._descartar(proceso)
            await self._aviso("error", str(e))
            await self._cerrar_turno(turno)
            return
        if nuevo:
            self._hubo_sesion = True
        turno.lector = asyncio.create_task(self._leer(turno))

    async def _leer(self, turno: _Turno) -> None:
        frases = Frases()
        murio = False
        fallo = False
        while True:
            ev = await turno.proceso.eventos.get()
            if ev is None:
                murio = True
                break
            if isinstance(ev, FinTurno):
                fallo = not ev.ok
                break
            if turno.interrumpido:  # se descarta lo que queda del turno interrumpido
                continue
            try:
                await self._procesar(turno, frases, ev)
            except Exception:
                registro.warning("No se pudo procesar un evento del turno", exc_info=True)
        turno.fin_recibido = True
        try:
            if murio:
                self._sesion_nueva_avisada = True
                await self._aviso("error", AVISO_DESCONEXION)
                await self._descartar(turno.proceso)
            if not turno.interrumpido:
                self._a_fila(turno, frases.cortar())
                await turno.fila.cerrar()
                if fallo and not murio and not turno.fila.frases_emitidas:
                    await self._aviso("error", AVISO_ERROR_TURNO)
        finally:
            if not turno.interrumpido:  # si se interrumpió, ya lo cerró quien interrumpió
                await self._cerrar_turno(turno)

    async def _procesar(self, turno: _Turno, frases: Frases, ev: Evento) -> None:
        if isinstance(ev, TextoDelta):
            if turno.t_primer_texto is None:
                turno.t_primer_texto = time.monotonic()
            self._a_fila(turno, frases.agregar(ev.texto))
        elif isinstance(ev, HerramientaInicio):
            self._a_fila(turno, frases.cortar())
            if ev.nombre in DIBUJOS:
                turno.fila.herramienta_vista(ev.id)
            turno.trabajando.add(ev.id)
        elif isinstance(ev, HerramientaResultado):
            for id_ in ev.ids:  # varias si corrieron en paralelo
                turno.fila.herramienta_terminada(id_)
                turno.trabajando.discard(id_)
        elif isinstance(ev, Limite) and ev.estado and not ev.estado.startswith("allowed"):
            await self._aviso("error", texto_limite(ev.resets_at))
        # Init (Claude lo repite en cada turno) y RespuestaControl no cambian nada.

    @staticmethod
    def _a_fila(turno: _Turno, frases: list[str]) -> None:
        for frase in frases:
            limpia = limpiar_para_voz(frase)
            if limpia:
                turno.fila.agregar_frase(limpia)

    async def _cerrar_turno(self, turno: _Turno) -> None:
        """Historial (lo que alcanzó a salir), registro y `turno_fin`; una sola vez por turno."""
        if turno.cerrado:
            return
        turno.cerrado = True
        if self._hub_voz.fila is turno.fila:
            self._hub_voz.fila = None
        if turno.vigia is not None:
            turno.vigia.cancel()
            await asyncio.gather(turno.vigia, return_exceptions=True)
        dicho = " ".join(turno.fila.frases_emitidas)
        if dicho:
            await self._agregar_historial("tutor", dicho)
        self._escribir_registro(turno)
        await self._hub.enviar_a(
            turno.ws, {"tipo": "turno_fin", "turno": turno.numero, "interrumpido": turno.interrumpido}
        )

    async def _interrumpir(self, ultima_frase: str | None, *, explicita: bool) -> None:
        """Interrumpe el turno en curso (si lo hay) y espera a que su lector termine."""
        turno = self._turno
        activo = turno is not None and not turno.cerrado
        # Sin turno en curso, la página aún puede estar diciendo el último: si manda la frase, vale la nota.
        if activo or (explicita and ultima_frase and turno is not None):
            self._nota = (
                f"[Te interrumpí. Alcanzaste a decir: «{ultima_frase}»]" if ultima_frase else "[Te interrumpí.]"
            )
        if turno is None:
            return
        if activo:
            turno.interrumpido = True
            if not turno.fin_recibido:
                await turno.proceso.interrumpir()
            # Los dibujos que el tutor ya pidió y no se mostraron se aplican ya, en todas las pestañas.
            for dibujo in await turno.fila.interrumpir():
                await self._hub.difundir(dibujo)
            await self._cerrar_turno(turno)
        await self._esperar_lector(turno)
        self._turno = None

    async def _esperar_lector(self, turno: _Turno) -> None:
        if turno.lector is None:
            return
        try:
            await asyncio.wait_for(asyncio.shield(turno.lector), ESPERA_FIN_INTERRUPCION)
        except TimeoutError:
            registro.warning("El turno interrumpido no terminó a tiempo; cierro el proceso")
            turno.lector.cancel()
            await asyncio.gather(turno.lector, return_exceptions=True)
            await self._descartar(turno.proceso)
        except Exception:
            registro.warning("El lector del turno falló", exc_info=True)

    async def _descartar(self, proceso: ProcesoClaude) -> None:
        if self._proceso is proceso:
            self._proceso = None
        await proceso.cerrar()

    # --- muletillas ----------------------------------------------------------
    async def _vigilar(self, turno: _Turno) -> None:
        """Cada 0.1 s: si el tutor lleva `umbral_muletilla` sin audio, manda una muletilla."""
        while True:
            await asyncio.sleep(0.1)
            if turno.cerrado or turno.interrumpido or turno.muletillas >= self.max_muletillas:
                return
            fila = turno.fila
            if turno.trabajando:
                situacion = "trabajando"
                referencias = (turno.t0, fila.t_ultima_frase, turno.t_ultima_muletilla)
            elif fila.t_primera_frase is None:
                situacion = "arranque"
                referencias = (turno.t0, turno.t_ultima_muletilla)
            else:
                continue
            ahora = time.monotonic()
            if ahora - max(t for t in referencias if t is not None) < self.umbral_muletilla:
                continue
            elegida = self._muletillas.elegir(situacion)
            if elegida is None:  # aún no están listas (o no se pudieron generar)
                continue
            turno.muletillas += 1
            turno.t_ultima_muletilla = ahora
            if turno.t_primera_muletilla is None:
                turno.t_primera_muletilla = ahora
            await self._hub.enviar_a(
                turno.ws,
                {"tipo": "muletilla", "turno": turno.numero, "texto": elegida["texto"], "audio": elegida["audio"]},
            )

    # --- registro ------------------------------------------------------------
    def _escribir_registro(self, turno: _Turno) -> None:
        """Una línea JSON por turno; los tiempos, en segundos desde el mensaje.

        `fallos_tts` cuenta las frases que salieron sin audio de Dalia (fallo o voz del navegador).
        """

        def desde(t: float | None) -> float | None:
            return None if t is None else round(t - turno.t0, 3)

        linea = {
            "turno": turno.numero,
            "t_primer_texto": desde(turno.t_primer_texto),
            "t_primer_audio": desde(turno.fila.t_primera_frase),
            "t_primera_muletilla": desde(turno.t_primera_muletilla),
            "duracion": desde(time.monotonic()),
            "interrumpido": turno.interrumpido,
            "fallos_tts": turno.sin_audio,
        }
        registro.info("Turno de voz: %s", linea)
        try:
            self._registro.parent.mkdir(parents=True, exist_ok=True)
            with self._registro.open("a", encoding="utf-8") as f:
                f.write(json.dumps(linea, ensure_ascii=False) + "\n")
        except OSError:
            registro.warning("No se pudo escribir el registro de voz", exc_info=True)

    # --- cierre --------------------------------------------------------------
    async def cerrar(self) -> None:
        """Al apagar el servidor: cancela el turno en curso y mata el proceso."""
        turno, self._turno = self._turno, None
        if turno is not None:
            turno.interrumpido = True
            turno.cerrado = True
            tareas = [t for t in (turno.lector, turno.vigia) if t is not None]
            for t in tareas:
                t.cancel()
            await asyncio.gather(*tareas, return_exceptions=True)
            await turno.fila.interrumpir()
            if self._hub_voz.fila is turno.fila:
                self._hub_voz.fila = None
        if self._proceso is not None:
            await self._descartar(self._proceso)
