"""Claude Code falso: reproduce un guion en el formato stream-json real, sin gastar cuota.

Uso: python claude_falso.py --guion '<json>' [--api-key-source none] [--mcp-url URL]

El guion es una lista de turnos; cada turno, una lista de acciones:
  {"texto": "...", "trozos": 3}                 texto en N deltas
  {"herramienta": "formula", "args": {...}}      tool_use (+ llamada MCP si hay --mcp-url) y tool_result
  {"espera": 0.2}                                pausa en segundos (interrumpible)
  {"eco": true}                                  devuelve como texto el mensaje del usuario
  {"error": "error_during_execution"}            termina el turno con ese result de error (is_error true)
  {"salir": 1}                                   termina el proceso con ese código
Emite system/init al recibir cada mensaje user (nunca al arrancar, como Claude real).
Cada mensaje `user` ejecuta el siguiente turno. Un `interrupt` corta el turno.
"""

import argparse
import json
import os
import queue
import sys
import threading
import time

SESION = "sesion-falsa"


def emitir(obj: dict) -> None:
    sys.stdout.write(json.dumps(obj, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def init(fuente: str) -> None:
    emitir({"type": "system", "subtype": "init", "session_id": SESION, "tools": [], "model": "falso",
            "apiKeySource": fuente})


def evento(ev: dict) -> None:
    emitir({"type": "stream_event", "event": ev, "session_id": SESION, "parent_tool_use_id": None})


def llamar_mcp(url: str, nombre: str, args: dict) -> None:
    import httpx

    cab = {"Accept": "application/json, text/event-stream", "Content-Type": "application/json"}
    with httpx.Client(timeout=10) as c:
        c.post(url, headers=cab, json={"jsonrpc": "2.0", "id": 1, "method": "initialize",
                                       "params": {"protocolVersion": "2025-06-18", "capabilities": {},
                                                  "clientInfo": {"name": "claude-falso", "version": "0"}}})
        c.post(url, headers=cab, json={"jsonrpc": "2.0", "id": 2, "method": "tools/call",
                                       "params": {"name": nombre, "arguments": args}})


class Interrumpido(Exception):
    pass


class ErrorDeTurno(Exception):
    def __init__(self, subtipo: str) -> None:
        self.subtipo = subtipo


def main() -> None:
    sys.stdin.reconfigure(encoding="utf-8")
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--guion", default="[]")
    ap.add_argument("--api-key-source", default="none")
    ap.add_argument("--mcp-url")
    a, _ = ap.parse_known_args()
    # "@ruta" lee el guion de un archivo (útil para TUTOR_COMANDO_CLAUDE)
    if a.guion.startswith("@"):
        with open(a.guion[1:], encoding="utf-8") as f:
            guion = json.load(f)
    else:
        guion = json.loads(a.guion)

    entrada: queue.Queue = queue.Queue()

    def leer() -> None:
        for linea in sys.stdin:
            try:
                entrada.put(json.loads(linea))
            except json.JSONDecodeError:
                pass
        entrada.put(None)

    threading.Thread(target=leer, daemon=True).start()

    def revisar_interrupcion(espera: float = 0.0) -> None:
        try:
            msg = entrada.get(timeout=espera) if espera else entrada.get_nowait()
        except queue.Empty:
            return
        if msg is None:
            raise SystemExit(0)
        if es_interrupt(msg):
            responder_interrupt(msg)
            raise Interrumpido
        pendientes.append(msg)

    def es_interrupt(m: dict) -> bool:
        return m.get("type") == "control_request" and m.get("request", {}).get("subtype") == "interrupt"

    def responder_interrupt(m: dict) -> None:
        emitir({"type": "control_response", "response": {"subtype": "success", "request_id": m.get("request_id", "")}})

    pendientes: list[dict] = []
    ultimo_usuario: dict = {}
    turno = 0
    indice = 0
    while True:
        msg = pendientes.pop(0) if pendientes else entrada.get()
        if msg is None:
            return
        if es_interrupt(msg):
            responder_interrupt(msg)
            continue
        if msg.get("type") != "user":
            continue
        acciones = guion[turno] if turno < len(guion) else []
        turno += 1
        ultimo_usuario = msg
        init(a.api_key_source)
        try:
            for acc in acciones:
                revisar_interrupcion()
                if "texto" in acc:
                    texto = acc["texto"]
                    n = max(1, min(int(acc.get("trozos", 1)), len(texto) or 1))
                    paso = -(-len(texto) // n)
                    evento({"type": "content_block_start", "index": indice,
                            "content_block": {"type": "text", "text": ""}})
                    for i in range(0, len(texto), paso):
                        evento({"type": "content_block_delta", "index": indice,
                                "delta": {"type": "text_delta", "text": texto[i:i + paso]}})
                        revisar_interrupcion()
                    evento({"type": "content_block_stop", "index": indice})
                    indice += 1
                elif "herramienta" in acc:
                    nombre, args = acc["herramienta"], acc.get("args", {})
                    tid = f"toolu_falso_{indice}"
                    evento({"type": "content_block_start", "index": indice,
                            "content_block": {"type": "tool_use", "id": tid,
                                              "name": f"mcp__pizarron__{nombre}", "input": {}}})
                    evento({"type": "content_block_stop", "index": indice})
                    indice += 1
                    if a.mcp_url:
                        llamar_mcp(a.mcp_url, nombre, args)
                    emitir({"type": "user", "parent_tool_use_id": None,
                            "message": {"role": "user", "content": [
                                {"type": "tool_result", "tool_use_id": tid, "content": "ok"}]}})
                elif "eco" in acc:
                    contenido = ultimo_usuario.get("message", {}).get("content", [])
                    texto = "".join(b.get("text", "") for b in contenido if isinstance(b, dict))
                    evento({"type": "content_block_delta", "index": indice,
                            "delta": {"type": "text_delta", "text": texto}})
                elif "error" in acc:
                    raise ErrorDeTurno(str(acc["error"]))
                elif "salir" in acc:
                    sys.stdout.flush()
                    os._exit(int(acc["salir"]))
                elif "espera" in acc:
                    fin = time.monotonic() + float(acc["espera"])
                    while (resto := fin - time.monotonic()) > 0:
                        revisar_interrupcion(min(resto, 0.05))
            emitir({"type": "result", "subtype": "success", "is_error": False, "session_id": SESION})
        except ErrorDeTurno as e:
            emitir({"type": "result", "subtype": e.subtipo, "is_error": True, "session_id": SESION})
        except Interrumpido:
            emitir({"type": "result", "subtype": "error_during_execution", "is_error": True,
                    "session_id": SESION})


if __name__ == "__main__":
    main()
