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
    """`tool_use_id` es el primero; `ids`, todos los `tool_result` del mensaje (llamadas en paralelo)."""

    tool_use_id: str
    ids: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if not self.ids:
            object.__setattr__(self, "ids", (self.tool_use_id,))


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


def _obj(x) -> dict:
    """Devuelve x si es un objeto JSON; si no, un dict vacío."""
    return x if isinstance(x, dict) else {}


def interpretar(linea: str) -> Evento | None:
    """Devuelve el evento de una línea, o None si es ignorable o no es JSON válido.

    Nunca lanza por formas inesperadas. Un mensaje `user` con varios `tool_result`
    (herramientas en paralelo) da un solo HerramientaResultado con todos los ids.
    Las líneas de subagentes (`parent_tool_use_id` no nulo) no producen
    TextoDelta, HerramientaInicio ni HerramientaResultado.
    """
    try:
        msg = json.loads(linea)
    except (json.JSONDecodeError, TypeError):
        return None
    if not isinstance(msg, dict):
        return None
    tipo = msg.get("type")
    es_principal = msg.get("parent_tool_use_id") is None

    if tipo == "system" and msg.get("subtype") == "init":
        return Init(msg.get("session_id", ""), msg.get("apiKeySource", ""))

    if tipo == "stream_event":
        if not es_principal:
            return None
        ev = _obj(msg.get("event"))
        if ev.get("type") == "content_block_delta":
            delta = _obj(ev.get("delta"))
            if delta.get("type") == "text_delta":
                return TextoDelta(str(delta.get("text", "")))
        elif ev.get("type") == "content_block_start":
            bloque = _obj(ev.get("content_block"))
            if bloque.get("type") == "tool_use":
                return HerramientaInicio(bloque.get("id", ""), bloque.get("name", ""))
        return None

    if tipo == "user":
        if not es_principal:
            return None
        contenido = _obj(msg.get("message")).get("content")
        if isinstance(contenido, list):
            ids = tuple(
                str(bloque.get("tool_use_id", ""))
                for bloque in contenido
                if isinstance(bloque, dict) and bloque.get("type") == "tool_result"
            )
            if ids:
                return HerramientaResultado(ids[0], ids)
        return None

    if tipo == "rate_limit_event":
        info = _obj(msg.get("rate_limit_info"))
        return Limite(info.get("status", ""), info.get("resetsAt"))

    if tipo == "result":
        subtipo = msg.get("subtype", "")
        return FinTurno(ok=subtipo == "success" and msg.get("is_error") is not True, subtipo=subtipo)

    if tipo == "control_response":
        resp = _obj(msg.get("response"))
        return RespuestaControl(resp.get("request_id", ""), resp.get("subtype") == "success")

    return None
