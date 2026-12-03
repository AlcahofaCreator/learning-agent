"""Proceso de Claude Code headless (stream-json) con hilos lector y escritor."""

from __future__ import annotations

import asyncio
import json
import os
import queue
import shutil
import subprocess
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
    return [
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


def entorno_sin_api_key() -> dict[str, str]:
    env = dict(os.environ)
    for k in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN"):
        env.pop(k, None)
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
                stdin.write(linea)
                stdin.flush()
            except (ValueError, OSError):
                break
        try:
            stdin.close()
        except (ValueError, OSError):
            pass

    async def iniciar(self) -> Init:
        self._loop = asyncio.get_running_loop()
        self._cwd.mkdir(parents=True, exist_ok=True)
        try:
            self._proc = subprocess.Popen(
                self._comando, cwd=self._cwd, env=entorno_sin_api_key(),
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                text=True, encoding="utf-8", bufsize=1,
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
        try:
            init = await asyncio.wait_for(self._esperar_init(), ESPERA_INIT_S)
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
        self._escribir({"type": "user", "message": {"role": "user", "content": [{"type": "text", "text": texto}]}})

    async def interrumpir(self) -> None:
        self._escribir({"type": "control_request", "request_id": f"int-{id(object())}",
                        "request": {"subtype": "interrupt"}})

    def _cerrar_sync(self) -> None:
        proc = self._proc
        if proc is not None:
            self._salida.put(None)
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait(timeout=5)
            for f in (proc.stdout, proc.stderr):
                try:
                    f.close()  # type: ignore[union-attr]
                except (ValueError, OSError):
                    pass
        for h in self._hilos:
            h.join(timeout=5)
        self._hilos.clear()

    async def cerrar(self) -> None:
        await asyncio.to_thread(self._cerrar_sync)
