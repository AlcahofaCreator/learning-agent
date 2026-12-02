from tutor.datos import inicializar_datos


def test_inicializar_es_idempotente(tmp_path):
    inicializar_datos(tmp_path)
    p = tmp_path / "materias/probabilidad-estadistica/progreso.md"
    assert "## Sigue flojo" in p.read_text(encoding="utf-8")
    p.write_text("mío", encoding="utf-8")
    inicializar_datos(tmp_path)
    assert p.read_text(encoding="utf-8") == "mío"
    assert (tmp_path / "material").is_dir() and (tmp_path / "clases").is_dir()
    assert (tmp_path / "materias/calculo-varias-variables/progreso.md").exists()
