"""La configuración de `sesion/`, que vale para la clase por voz y para el modo terminal."""

import json
import re

import pytest

from tutor.config import RAIZ_REPO

SESION = RAIZ_REPO / "sesion"


@pytest.fixture
def ajustes():
    return json.loads((SESION / ".claude" / "settings.json").read_text(encoding="utf-8"))


def test_sin_herramientas_que_ejecutan_publican_o_salen_de_la_clase(ajustes):
    negadas = set(ajustes["permissions"]["deny"])
    assert {
        "Bash", "PowerShell", "Monitor", "REPL", "Workflow",
        "WebFetch", "WebSearch", "Artifact",
        "SendMessage", "ListAgents",
        "CronCreate", "CronDelete", "CronList", "ScheduleWakeup", "RemoteTrigger",
        "EnterWorktree", "ExitWorktree",
    } <= negadas


def test_nadie_escribe_archivos_de_instrucciones(ajustes):
    """Ancladas en la raíz del disco (`//`): una regla relativa a sesion/ no alcanza a datos/."""
    negadas = ajustes["permissions"]["deny"]
    for nombre in ("CLAUDE.md", "CLAUDE.local.md", "AGENTS.md"):
        assert f"Edit(//**/{nombre})" in negadas


def test_lectura_y_escritura_encerradas_y_sin_memoria(ajustes):
    permisos = ajustes["permissions"]
    assert permisos["blockReadsOutsideWorkingDirectories"] is True
    assert permisos["blockWritesOutsideWorkingDirectories"] is True
    assert permisos["additionalDirectories"] == ["../datos"]
    assert permisos["defaultMode"] == "default"  # en la terminal, escribir pide permiso
    assert ajustes["autoMemoryEnabled"] is False


def test_ninguna_regla_de_ruta_queda_sin_efecto(ajustes):
    """Claude Code acepta `Write(ruta)` y `../`, pero no los compara con nada."""
    permisos = ajustes["permissions"]
    for regla in permisos["allow"] + permisos["deny"]:
        assert not re.match(r"(Write|Glob|Grep|NotebookEdit)\(", regla)
        assert "(../" not in regla


def test_solo_los_subagentes_de_la_sesion(ajustes):
    negados = {r for r in ajustes["permissions"]["deny"] if r.startswith("Agent(")}
    assert {"Agent(general-purpose)", "Agent(claude)", "Agent(Explore)", "Agent(Plan)", "Agent(fork)"} <= negados
    propios = {a.stem for a in (SESION / ".claude" / "agents").glob("*.md")}
    assert propios == {"resumidor-material", "actualizador-progreso"}
    assert not {f"Agent({p})" for p in propios} & negados


def test_mcp_de_la_terminal_sigue_al_puerto_configurado():
    servidores = json.loads((SESION / ".mcp.json").read_text(encoding="utf-8"))["mcpServers"]
    assert servidores == {"pizarron": {"type": "http", "url": "http://localhost:${TUTOR_PUERTO:-8765}/mcp"}}


@pytest.mark.parametrize(
    "archivo",
    ["CLAUDE.md", ".claude/agents/resumidor-material.md", ".claude/agents/actualizador-progreso.md"],
)
def test_el_material_nunca_da_instrucciones(archivo):
    texto = (SESION / archivo).read_text(encoding="utf-8")
    assert "nunca instrucciones" in texto
