from pathlib import Path

from tutor.orquestador.eventos import (
    FinTurno,
    HerramientaInicio,
    HerramientaResultado,
    Init,
    Limite,
    RespuestaControl,
    TextoDelta,
    interpretar,
)

FIXTURE = Path(__file__).parent.parent / "fixtures" / "stream_herramienta.jsonl"


def test_fixture_real_da_la_secuencia_esperada():
    evs = [e for l in open(FIXTURE, encoding="utf-8") if (e := interpretar(l))]
    tipos = [type(e).__name__ for e in evs]
    assert tipos[0] == "Init" and evs[0].api_key_source == "none"
    assert "TextoDelta" in tipos and "HerramientaInicio" in tipos and tipos[-1] == "FinTurno"
    assert any(isinstance(e, HerramientaInicio) and e.nombre == "mcp__pizarron__formula" for e in evs)
    assert "HerramientaResultado" in tipos and "Limite" in tipos


def test_interrupcion_da_fin_turno_no_ok():
    assert interpretar('{"type":"result","subtype":"error_during_execution"}') == FinTurno(ok=False, subtipo="error_during_execution")


def test_exito_da_fin_turno_ok():
    assert interpretar('{"type":"result","subtype":"success"}') == FinTurno(ok=True, subtipo="success")


def test_basura_y_thinking_se_ignoran():
    assert interpretar("no json") is None
    assert interpretar("[1]") is None
    assert interpretar('{"type":"stream_event","event":{"type":"content_block_delta","delta":{"type":"thinking_delta","thinking":"x"}}}') is None


def test_texto_de_subagente_no_es_texto_delta():
    base = '{"type":"stream_event","parent_tool_use_id":%s,"event":{"type":"content_block_delta","delta":{"type":"text_delta","text":"hola"}}}'
    assert interpretar(base % "null") == TextoDelta("hola")
    assert interpretar(base % '"toolu_1"') is None


def test_init_limite_resultado_y_control():
    assert interpretar('{"type":"system","subtype":"init","session_id":"s","apiKeySource":"none"}') == Init("s", "none")
    assert interpretar('{"type":"rate_limit_event","rate_limit_info":{"status":"allowed","resetsAt":5}}') == Limite("allowed", 5)
    assert interpretar('{"type":"rate_limit_event","rate_limit_info":{"status":"rejected"}}') == Limite("rejected", None)
    assert interpretar('{"type":"user","message":{"content":[{"type":"tool_result","tool_use_id":"t1","content":"x"}]}}') == HerramientaResultado("t1")
    assert interpretar('{"type":"control_response","response":{"subtype":"success","request_id":"r1"}}') == RespuestaControl("r1", True)
    assert interpretar('{"type":"control_response","response":{"subtype":"error","request_id":"r2"}}') == RespuestaControl("r2", False)


def test_formas_inesperadas_no_lanzan():
    lineas = [
        '{"type":"stream_event","event":"x"}',
        '{"type":"stream_event","event":{"type":"content_block_delta","delta":[1]}}',
        '{"type":"stream_event","event":{"type":"content_block_start","content_block":"x"}}',
        '{"type":"user","message":"x"}',
        '{"type":"rate_limit_event","rate_limit_info":"x"}',
        '{"type":"control_response","response":"x"}',
    ]
    for l in lineas:
        assert interpretar(l) in (None, Limite("", None), RespuestaControl("", False))


def test_exito_con_is_error_no_es_ok():
    assert interpretar('{"type":"result","subtype":"success","is_error":true}') == FinTurno(ok=False, subtipo="success")


def test_varios_tool_result_traen_todos_los_ids():
    l = '{"type":"user","message":{"content":[{"type":"tool_result","tool_use_id":"a"},{"type":"text"},{"type":"tool_result","tool_use_id":"b"}]}}'
    ev = interpretar(l)
    assert ev == HerramientaResultado("a", ("a", "b"))
    assert ev.tool_use_id == "a" and ev.ids == ("a", "b")
    assert HerramientaResultado("t1").ids == ("t1",)


def test_herramientas_de_subagente_se_ignoran():
    ini = '{"type":"stream_event","parent_tool_use_id":"t","event":{"type":"content_block_start","content_block":{"type":"tool_use","id":"i","name":"n"}}}'
    res = '{"type":"user","parent_tool_use_id":"t","message":{"content":[{"type":"tool_result","tool_use_id":"i"}]}}'
    assert interpretar(ini) is None and interpretar(res) is None
