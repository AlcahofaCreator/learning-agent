"""Lector de la salida stream-json de Claude Code: una línea JSON -> un evento tipado."""

import json
from dataclasses import dataclass


@dataclass(frozen=True)
class Init:
    session_id: str
    api_key_source: str


@dataclass(frozen=True)
class TextoDelta:
    texto: str


@dataclass(frozen=True)
class HerramientaInicio:
    id: str
    nombre: str


@dataclass(frozen=True)
class HerramientaResultado:
    tool_use_id: str


@dataclass(frozen=True)
class Limite:
    estado: str
    resets_at: int | None


@dataclass(frozen=True)
class FinTurno:
    ok: bool
    subtipo: str


@dataclass(frozen=True)
class RespuestaControl:
    request_id: str
    ok: bool


Evento = (
    Init | TextoDelta | HerramientaInicio | HerramientaResultado | Limite | FinTurno | RespuestaControl
)


def interpretar(linea: str) -> Evento | None:
    """Devuelve el evento de una línea, o None si es ignorable o no es JSON válido."""
    try:
        msg = json.loads(linea)
    except (json.JSONDecodeError, TypeError):
        return None
    if not isinstance(msg, dict):
        return None
    tipo = msg.get("type")

    if tipo == "system" and msg.get("subtype") == "init":
        return Init(msg.get("session_id", ""), msg.get("apiKeySource", ""))

    if tipo == "stream_event":
        ev = msg.get("event") or {}
        if ev.get("type") == "content_block_delta":
            delta = ev.get("delta") or {}
            # El texto de los subagentes no se dice en voz alta.
            if delta.get("type") == "text_delta" and msg.get("parent_tool_use_id") is None:
                return TextoDelta(delta.get("text", ""))
        elif ev.get("type") == "content_block_start":
            bloque = ev.get("content_block") or {}
            if bloque.get("type") == "tool_use":
                return HerramientaInicio(bloque.get("id", ""), bloque.get("name", ""))
        return None

    if tipo == "user":
        contenido = (msg.get("message") or {}).get("content")
        if isinstance(contenido, list):
            for bloque in contenido:
                if isinstance(bloque, dict) and bloque.get("type") == "tool_result":
                    return HerramientaResultado(bloque.get("tool_use_id", ""))
        return None

    if tipo == "rate_limit_event":
        info = msg.get("rate_limit_info") or {}
        return Limite(info.get("status", ""), info.get("resetsAt"))

    if tipo == "result":
        subtipo = msg.get("subtype", "")
        return FinTurno(ok=subtipo == "success", subtipo=subtipo)

    if tipo == "control_response":
        resp = msg.get("response") or {}
        return RespuestaControl(resp.get("request_id", ""), resp.get("subtype") == "success")

    return None
