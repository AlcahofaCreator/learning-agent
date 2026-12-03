from tutor.voz.texto import Frases, limpiar_para_voz


def test_primera_frase_corta_sale_de_inmediato():
    f = Frases()
    assert f.agregar("Va, mira. ") == ["Va, mira."]


def test_decimales_y_abreviaturas_no_cortan():
    f = Frases()
    f.agregar("Inicio largo de la clase de hoy. ")
    assert f.agregar("Queda aprox. 0.68 del área, p. ej. entre menos uno y uno. ") == [
        "Queda aprox. 0.68 del área, p. ej. entre menos uno y uno."
    ]


def test_cortas_se_juntan_despues_de_la_primera():
    f = Frases()
    f.agregar("Primera frase suficientemente larga. ")
    assert f.agregar("Sí. ") == []
    assert f.agregar("Y luego seguimos con la idea. ") == ["Sí. Y luego seguimos con la idea."]


def test_cortar_emite_pendiente_sin_punto():
    f = Frases()
    f.agregar("Primera frase suficientemente larga. ")
    f.agregar("Te lo apunto")
    assert f.cortar() == ["Te lo apunto"]


def test_salto_de_linea_corta():
    f = Frases()
    assert f.agregar("Primera línea\nsegunda") == ["Primera línea"]
    assert f.cortar() == ["segunda"]


def test_reiniciar_vuelve_a_emitir_la_primera_de_inmediato():
    f = Frases()
    f.agregar("Hola. ")
    f.agregar("Pendiente")
    f.reiniciar()
    assert f.cortar() == []
    assert f.agregar("Va. ") == ["Va."]


def test_fragmentos_minimos_dan_lo_mismo_que_el_texto_entero():
    texto = (
        "Mira. Queda aprox. 0.68 del área, p. ej. entre menos uno y uno. "
        "Sí. Y luego seguimos con la idea.\nOtra línea: sin punto"
    )
    entero = Frases()
    esperado = entero.agregar(texto) + entero.cortar()
    for tam in (1, 2, 3):
        f = Frases()
        obtenido: list[str] = []
        for i in range(0, len(texto), tam):
            obtenido += f.agregar(texto[i : i + tam])
        obtenido += f.cortar()
        assert obtenido == esperado
    assert esperado[0] == "Mira."
    assert any("0.68" in frase and "p. ej." in frase for frase in esperado)


def test_limpiar_markdown_y_latex():
    assert limpiar_para_voz("**Ojo**: la media $\\mu$ y `x`") == "Ojo: la media mu y x"
    assert limpiar_para_voz("- primero\n- segundo") == "primero. segundo"
    assert limpiar_para_voz("# Título") == "Título"


def test_limpiar_numeradas_y_llaves():
    assert limpiar_para_voz("1. uno\n2. dos") == "uno. dos"
    assert limpiar_para_voz("vale $x^{2}$ ya") == "vale x^2 ya"
