"""Proceso de Claude Code headless (stream-json) con hilos lector y escritor."""

from __future__ import annotations

import asyncio
import json
import os
import queue
import shutil
import subprocess
import sys
import threading
from pathlib import Path

from tutor.config import Config
from tutor.orquestador.eventos import Evento, Init, interpretar

ESPERA_INIT_S = 60


class ErrorProceso(Exception):
    """Error legible en español sobre el proceso de Claude Code."""


def comando_claude(config: Config, mcp_config: Path) -> list[str]:
    if config.comando_claude:
        return list(config.comando_claude)
    exe = shutil.which("claude") or "claude"
    comando = [
        exe, "-p",
        "--input-format", "stream-json",
        "--output-format", "stream-json",
        "--verbose",
        "--include-partial-messages",
        "--setting-sources", "project,local",
        "--model", config.modelo,
        "--strict-mcp-config",
        "--mcp-config", str(mcp_config),
        "--allowedTools", "Task",
    ]
    if config.esfuerzo:
        comando += ["--effort", config.esfuerzo]
    return comando


def entorno_sin_api_key() -> dict[str, str]:
    env = dict(os.environ)
    for k in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN"):
        env.pop(k, None)
    # Las herramientas del pizarrón se cargan desde el inicio: sin el viaje extra de
    # ToolSearch antes de cada dibujo (se puede sobreescribir desde el entorno).
    env.setdefault("ENABLE_TOOL_SEARCH", "false")
    return env


class ProcesoClaude:
    def __init__(self, comando: list[str], cwd: Path):
        self._comando = comando
        self._cwd = Path(cwd)
        self._proc: subprocess.Popen | None = None
        self._salida: queue.Queue[str | None] = queue.Queue()
        self._hilos: list[threading.Thread] = []
        self._stderr: list[str] = []
        self._loop: asyncio.AbstractEventLoop | None = None
        self._contador = 0
        self.eventos: asyncio.Queue[Evento | None] = asyncio.Queue()

    @property
    def vivo(self) -> bool:
        return self._proc is not None and self._proc.poll() is None

    def _publicar(self, ev: Evento | None) -> None:
        try:
            self._loop.call_soon_threadsafe(self.eventos.put_nowait, ev)  # type: ignore[union-attr]
        except RuntimeError:  # el loop ya se cerró
            pass

    def _lector(self) -> None:
        try:
            for linea in self._proc.stdout:  # type: ignore[union-attr]
                ev = interpretar(linea.strip())
                if ev is not None:
                    self._publicar(ev)
        except (ValueError, OSError):
            pass
        self._publicar(None)

    def _lector_stderr(self) -> None:
        try:
            for linea in self._proc.stderr:  # type: ignore[union-attr]
                self._stderr.append(linea.rstrip())
                del self._stderr[:-20]
        except (ValueError, OSError):
            pass

    def _escritor(self) -> None:
        stdin = self._proc.stdin  # type: ignore[union-attr]
        while True:
            linea = self._salida.get()
            if linea is None:
                break
            try:
                stdin.buffer.write(linea.encode("utf-8"))  # bytes: no traduce LF a CRLF
                stdin.buffer.flush()
            except (ValueError, OSError):
                break
        try:
            stdin.close()
        except (ValueError, OSError):
            pass

    async def iniciar(self, espera_vivo: float = 1.0) -> None:
        """Lanza el proceso y confirma que sigue vivo tras `espera_vivo` s.

        Claude Code no emite nada (ni `system/init`) hasta recibir el primer mensaje
        `user`; por eso el `Init` se espera aparte con `esperar_init()`.
        """
        self._loop = asyncio.get_running_loop()
        self._cwd.mkdir(parents=True, exist_ok=True)
        try:
            self._proc = subprocess.Popen(
                self._comando, cwd=self._cwd, env=entorno_sin_api_key(),
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                text=True, encoding="utf-8", errors="replace", bufsize=1,
            )
        except OSError as e:
            raise ErrorProceso(
                "No encontré Claude Code. Instálalo e inicia sesión con tu suscripción "
                f"(comando: {self._comando[0]})."
            ) from e
        for destino in (self._lector, self._lector_stderr, self._escritor):
            h = threading.Thread(target=destino, daemon=True)
            h.start()
            self._hilos.append(h)
        limite = self._loop.time() + espera_vivo
        while self._loop.time() < limite:
            if not self.vivo:
                break
            await asyncio.sleep(0.05)
        if not self.vivo:
            await asyncio.sleep(0.1)  # deja que el hilo de stderr termine de leer
            detalle = f" Detalle: {self._stderr[-1]}" if self._stderr else ""
            await self.cerrar()
            raise ErrorProceso(f"Claude Code se cerró nada más iniciar.{detalle}")

    async def esperar_init(self, timeout: float = 60.0) -> Init:
        """Espera el primer `Init` (llega tras el primer `enviar`) y lo consume.

        Los eventos anteriores al `Init`, si los hubiera, se descartan. Si el proceso
        muere o se agota el tiempo, lanza ErrorProceso; si `api_key_source != "none"`,
        mata el proceso y lanza ErrorProceso.
        """
        try:
            init = await asyncio.wait_for(self._esperar_init(), timeout)
        except asyncio.TimeoutError:
            await self.cerrar()
            raise ErrorProceso("Claude Code no respondió a tiempo al iniciar.") from None
        except ErrorProceso:
            await self.cerrar()
            raise
        if init.api_key_source != "none":
            await self.cerrar()
            raise ErrorProceso(
                "Claude Code intentó usar una API key en lugar de tu suscripción. "
                "Cerré el proceso para no gastar crédito de API; revisa tu sesión de Claude Code."
            )
        return init

    async def _esperar_init(self) -> Init:
        while True:
            ev = await self.eventos.get()
            if ev is None:
                detalle = f" Detalle: {self._stderr[-1]}" if self._stderr else ""
                raise ErrorProceso(f"Claude Code se cerró antes de iniciar.{detalle}")
            if isinstance(ev, Init):
                return ev

    def _escribir(self, obj: dict) -> None:
        self._salida.put(json.dumps(obj, ensure_ascii=False) + "\n")

    async def enviar(self, texto: str) -> None:
        if not self.vivo:
            raise ErrorProceso("Claude Code ya no está en ejecución; no puedo enviarle el mensaje.")
        self._escribir({"type": "user", "message": {"role": "user", "content": [{"type": "text", "text": texto}]}})

    async def interrumpir(self) -> None:
        """Pide interrumpir el turno actual. Sin proceso vivo no hace nada."""
        if not self.vivo:
            return
        self._contador += 1
        self._escribir({"type": "control_request", "request_id": f"int-{self._contador}",
                        "request": {"subtype": "interrupt"}})

    def _matar(self) -> None:
        proc = self._proc
        if proc is None or proc.poll() is not None:
            return
        if sys.platform == "win32":  # mata también a los nietos (servidor MCP, node)
            try:
                subprocess.run(["taskkill", "/T", "/F", "/PID", str(proc.pid)],
                               capture_output=True, check=False, timeout=10)
            except subprocess.TimeoutExpired:
                proc.kill()
        else:
            proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=5)

    def _cerrar_sync(self) -> None:
        proc = self._proc
        if proc is None:
            return
        self._salida.put(None)
        self._matar()
        for h in self._hilos:
            h.join(timeout=5)
        if not any(h.is_alive() for h in self._hilos):
            for f in (proc.stdout, proc.stderr):
                try:
                    f.close()  # type: ignore[union-attr]
                except (ValueError, OSError):
                    pass
        self._hilos.clear()

    async def cerrar(self) -> None:
        await asyncio.to_thread(self._cerrar_sync)
