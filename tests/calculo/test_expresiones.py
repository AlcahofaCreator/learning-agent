import pytest
import sympy as sp

from tutor.calculo.errores import ErrorCalculo
from tutor.calculo.expresiones import parsear, simbolos

x, y = sp.symbols("x y")


@pytest.mark.parametrize("texto,esperado", [
    ("x^2 + 2x", x**2 + 2*x),
    ("e^(-x^2/2)", sp.exp(-x**2/2)),
    ("sen(x) + cos(y)", sp.sin(x) + sp.cos(y)),
    ("ln(x)", sp.log(x)),
    ("raiz(x) + sqrt(y)", sp.sqrt(x) + sp.sqrt(y)),
    ("2pi", 2*sp.pi),
    ("3xy", 3*x*y),
])
def test_parsear_notacion_de_clase(texto, esperado):
    assert sp.simplify(parsear(texto) - esperado) == 0


@pytest.mark.parametrize("malo", ["__import__('os')", "x +* 2", "lambda: 1", "", "open('a')"])
def test_parsear_rechaza_con_error_legible(malo):
    with pytest.raises(ErrorCalculo) as e:
        parsear(malo)
    assert "No pude interpretar" in str(e.value)


# --- casos que antes fallaban ---

def test_parametros_de_varias_letras_no_se_parten():
    lam = sp.Symbol("lam")
    assert sp.simplify(parsear("lam*e^(-lam x)") - lam * sp.exp(-lam * x)) == 0


@pytest.mark.parametrize("texto,esperado", [
    ("sec(x)", sp.sec(x)), ("csc(x)", sp.csc(x)), ("cot(x)", sp.cot(x)),
    ("erf(x)", sp.erf(x)), ("gamma(x)", sp.gamma(x)), ("floor(x)", sp.floor(x)),
])
def test_funciones_extra(texto, esperado):
    assert parsear(texto) == esperado


def test_variables_indicadas_son_atomicas():
    x1, x2 = sp.symbols("x1 x2")
    assert parsear("x1^2 + x2", ["x1", "x2"]) == x1**2 + x2


def test_nombre_desconocido_de_varias_letras_es_error():
    with pytest.raises(ErrorCalculo, match="foo"):
        parsear("foo(x) + 1")


@pytest.mark.parametrize("malo", ["x.series(x,0,None)", "x . func", "(x).args", "x.diff(x)", "(x+1).expand()"])
def test_rechaza_acceso_a_atributos(malo):
    with pytest.raises(ErrorCalculo):
        parsear(malo)


def test_decimales_siguen_funcionando():
    assert parsear("2.5x") == sp.Float(2.5) * x


# --- solo se acepta lo permitido -------------------------------------------------

@pytest.mark.parametrize("malo", [
    "(x^3).ｄiff(x)",                      # letras de ancho completo: Python las lee como "diff"
    "x.ｓubs(x, (Catalan).ｎame)",
    "(x^3).\U0001d41diff(x)",                  # letra matemática en negrita
    "x.#\ndiff(x)",                            # comentario entre el punto y el nombre
    "(x^3).\\ndiff(x)",
    "x.＿＿class＿＿",         # guiones bajos de ancho completo
    "x＿＿y",
    "ｓin(x)", "x²", "2·x", "ñ", "x\ty", "x\n+1", "x # y", "x; y", "'x'", "x[0]", "{x}", "x=1", "x<1", "x@y",
])
def test_rechaza_caracteres_fuera_de_la_lista(malo):
    with pytest.raises(ErrorCalculo, match="(?s)No pude interpretar.*no se permite"):
        parsear(malo)


@pytest.mark.parametrize("malo", [
    "x.diff", "x.diff(x)", "(x^3).diff(x)", "x . diff(x)", "sin(x).diff(x)", "2.5.real", "x._hash", "x.__class__",
    "(x, y)", "x, y", "x,", "()", "sin((x, y))", "max((1, 2))",
    "max(*x)", "sin(*(x, y))", "sin(**x)",
    "sin", "sin + 1", "max(sin, 2)", "(sin)(x)(y)", "sin(x)(y, z)", "x(y, z)", "(x+1)(y, z)",
    "lambda", "lambda x", "x if y else z", "x and y", "not x", "x in y", "x is y", "x for x in y", "True", "None",
    "x//2", "1j",
    "Integer", "Symbol(x)", "Function(x)", "Integer(x)", "Float(x)", "Symbol", "Integer(2, 3)",
])
def test_rechaza_estructuras_que_no_son_aritmetica(malo):
    with pytest.raises(ErrorCalculo, match="No pude interpretar"):
        parsear(malo)


def test_el_arbol_se_revisa_completo_antes_de_evaluar(monkeypatch):
    from tutor.calculo import expresiones

    llamadas = []
    monkeypatch.setitem(expresiones._FUNCIONES, "sin", lambda v: llamadas.append(v) or v)
    parsear("sin(x) + 1")
    assert len(llamadas) == 1
    with pytest.raises(ErrorCalculo):
        parsear("sin(x) + x.diff")
    assert len(llamadas) == 1


@pytest.mark.parametrize("texto,esperado", [
    ("sen 2x", sp.sin(2*x)), ("xe^x", x*sp.exp(x)), ("(x+1)(x-1)", (x + 1)*(x - 1)), ("x**2", x**2),
    ("5!/(2!3!)", sp.Integer(10)), ("-x^2", -x**2), ("+x", x), ("max(2, x, 3)", sp.Max(3, x)), ("log(8, 2)", sp.Integer(3)),
    ("2.5e-3x", sp.Float("2.5e-3")*x), ("λ*e^(-λ*x)", sp.Symbol("λ")*sp.exp(-sp.Symbol("λ")*x)), ("oo", sp.oo),
])
def test_la_notacion_de_clase_sigue_igual(texto, esperado):
    assert parsear(texto) == esperado


# --- nombres de variables --------------------------------------------------------

@pytest.mark.parametrize("nombre", [
    "x__y", "__class__", "_x", "x.y", "x y", "1x", "", "ｘ", "x\n", "ñ", "lambda", "if", "None",
    "Integer", "Float", "Symbol", "Function", "sin", "sen", "sqrt", "factorial", "max", None, 3, ["x"],
])
def test_rechaza_nombres_de_variable_invalidos(nombre):
    with pytest.raises(ErrorCalculo, match="variable"):
        parsear("x + 2", [nombre])
    with pytest.raises(ErrorCalculo, match="variable"):
        simbolos([nombre])


@pytest.mark.parametrize("nombre", ["x", "x1", "x_1", "T", "lam", "theta", "e", "E", "gamma", "pi", "rx"])
def test_nombres_de_variable_legitimos(nombre):
    s = sp.Symbol(nombre)
    assert parsear(f"{nombre}^2 + 1", [nombre]) == s**2 + 1 and simbolos([nombre]) == [s]


def test_seno_hiperbolico_tambien_se_escribe_senh():
    assert parsear("senh(x)") == parsear("sinh(x)") == sp.sinh(sp.Symbol("x"))


@pytest.mark.parametrize("texto, esperado", [
    ("raiz(8, 3)", 2), ("sqrt(16, 4)", 2), ("raiz(9)", 3), ("raiz(9, 2)", 3),
    ("raiz(x, 3)", sp.Symbol("x") ** sp.Rational(1, 3)),
])
def test_la_raiz_respeta_su_indice(texto, esperado):
    assert parsear(texto) == esperado


@pytest.mark.parametrize("malo", ["raiz(8, 0)", "raiz(2, 1/10^9)", "raiz(8, 3, 1)"])
def test_la_raiz_rechaza_indices_que_no_sirven(malo):
    with pytest.raises(ErrorCalculo):
        parsear(malo)
