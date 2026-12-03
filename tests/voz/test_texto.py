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


def _en_fragmentos(texto: str, tam: int) -> list[str]:
    f = Frases()
    salida: list[str] = []
    for i in range(0, len(texto), tam):
        salida += f.agregar(texto[i : i + tam])
    return salida + f.cortar()


def test_listas_numeradas_no_se_parten_en_el_numero():
    texto = "Mira esto:\n1. uno largo largo largo\n2. dos largo largo largo\n"
    esperado = ["Mira esto:", "uno largo largo largo dos largo largo largo"]
    assert _en_fragmentos(texto, len(texto)) == esperado
    for tam in (1, 2, 3):
        assert _en_fragmentos(texto, tam) == esperado


def test_formulas_no_se_parten():
    texto = "Vale $a: b$ y $x. y$ listo. "
    esperado = ["Vale $a: b$ y $x. y$ listo."]
    assert _en_fragmentos(texto, len(texto)) == esperado
    for tam in (1, 2, 3):
        assert _en_fragmentos(texto, tam) == esperado


def test_dinero_no_abre_formula():
    texto = "Cuesta $5 la entrada. Luego seguimos con la idea. "
    esperado = ["Cuesta $5 la entrada.", "Luego seguimos con la idea."]
    assert _en_fragmentos(texto, len(texto)) == esperado
    for tam in (1, 2, 3):
        assert _en_fragmentos(texto, tam) == esperado


def test_dolar_sin_cierre_no_silencia_para_siempre():
    texto = "Dice $a y sigue " + "palabra " * 25 + "fin de la frase. Otra frase que sigue ya. "
    esperado = _en_fragmentos(texto, len(texto))
    assert esperado[0].startswith("Dice $a") and len(esperado) == 2
    for tam in (1, 2, 3):
        assert _en_fragmentos(texto, tam) == esperado


def test_linea_en_blanco_cierra_la_retencion():
    texto = "Primera frase larga de prueba. Vale $x\n\nSegunda frase larga de prueba. "
    esperado = _en_fragmentos(texto, len(texto))
    assert esperado == ["Primera frase larga de prueba.", "Vale $x Segunda frase larga de prueba."]
    for tam in (1, 2, 3):
        assert _en_fragmentos(texto, tam) == esperado
