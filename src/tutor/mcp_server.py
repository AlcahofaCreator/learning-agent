"""Servidor MCP «pizarron»: herramientas de pizarrón y de cálculo para el tutor.

Las docstrings de cada herramienta son lo que lee el modelo: explican cuándo usarla
y el formato de las expresiones.
"""

from __future__ import annotations

import functools
from typing import Any, Awaitable, Callable

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

from .calculo import probabilidad, simbolico
from .calculo.errores import ErrorCalculo
from .calculo.limite import ejecutar_con_limite
from .calculo.orquestado import integrar_con_limite
from .pizarron import figuras
from .pizarron.hub import PizarronHub
from .pizarron.modelos import ElementoFormula, ElementoGrafica, ElementoPasos, Plan, Posicion, Seccion

FORMATO_EXPRESIONES = (
    "Expresiones en texto: x^2, 2x, exp(-x^2/2), sqrt(x), ln(x), sen(x), pi, e. "
    "Se permite la multiplicación implícita."
)

INSTRUCCIONES = (
    "Pizarrón del tutor y herramientas de cálculo exacto. Usa el pizarrón para fórmulas, "
    "desarrollos y gráficas. Todo número que digas debe salir de las herramientas de cálculo. "
    + FORMATO_EXPRESIONES
)


def _legible(fn: Callable[..., Awaitable[Any]]) -> Callable[..., Awaitable[Any]]:
    """Convierte los errores previstos en ToolError para que el modelo lea el mensaje."""

    @functools.wraps(fn)
    async def envoltura(*args: Any, **kwargs: Any) -> Any:
        try:
            return await fn(*args, **kwargs)
        except (ErrorCalculo, ValueError) as e:
            raise ToolError(str(e)) from e
        except ToolError:
            raise
        except Exception as e:
            raise ToolError(
                f"Ocurrió un error inesperado ({type(e).__name__}). "
                "Intenta de nuevo con una expresión más sencilla; si se repite, avísale al estudiante."
            ) from e

    return envoltura


def _posicion(junto_a: str | None, debajo_de: str | None) -> Posicion | None:
    junto_a, debajo_de = junto_a or None, debajo_de or None
    if junto_a and debajo_de:
        raise ValueError("usa junto_a o debajo_de, no los dos")
    if junto_a:
        return Posicion(relativo_a=junto_a, lado="derecha")
    if debajo_de:
        return Posicion(relativo_a=debajo_de, lado="abajo")
    return None


def crear_mcp(hub: PizarronHub) -> MCPServer:
    mcp = MCPServer("pizarron", instructions=INSTRUCCIONES)

    # ------------------------------------------------------------------ plan
    @mcp.tool()
    @_legible
    async def plan_mostrar(titulo: str, secciones: list[dict]) -> str:
        """Muestra (o actualiza) el borrador de la clase en el panel lateral.

        secciones: lista de {"id": "s1", "titulo": "...", "objetivo": "qué se busca entender"}.
        Úsala al proponer el borrador y cada vez que el estudiante pida cambios.
        """
        try:
            plan = Plan(titulo=titulo, secciones=[Seccion(**s) for s in secciones])
        except Exception as e:
            raise ValueError('Cada sección debe ser {"id": "...", "titulo": "...", "objetivo": "..."}.') from e
        await hub.mostrar_plan(plan)
        return f"Listo: plan «{titulo}» con {len(plan.secciones)} secciones en el pizarrón."

    @mcp.tool()
    @_legible
    async def plan_avanzar(seccion_id: str) -> str:
        """Marca en el panel la sección del plan que se está explicando ahora."""
        await hub.avanzar(seccion_id)
        return f"Listo: sección actual «{seccion_id}»."

    # ------------------------------------------------------------- elementos
    @mcp.tool()
    @_legible
    async def formula(id: str, latex: str, titulo: str | None = None, junto_a: str | None = None,
                      debajo_de: str | None = None, grupo: str | None = None) -> str:
        """Escribe una fórmula en LaTeX. Reusar un id reemplaza la fórmula en su lugar.

        junto_a / debajo_de: id de otro elemento ya puesto (gráfica junto a su fórmula, pasos debajo); omítelos y se acomoda solo.
        grupo: el mismo nombre en las tarjetas de una misma idea; quedan juntas y se ven todas a la vez.
        """
        pos = _posicion(junto_a, debajo_de)
        await hub.poner(ElementoFormula(id=id, latex=latex, titulo=titulo, posicion=pos, grupo=grupo or None))
        return f"Listo: fórmula «{id}» en el pizarrón."

    @mcp.tool()
    @_legible
    async def pasos(id: str, lineas: list[str], titulo: str | None = None, junto_a: str | None = None,
                    debajo_de: str | None = None, grupo: str | None = None) -> str:
        """Desarrollo paso a paso: cada línea es LaTeX y aparece una por una.

        junto_a / debajo_de: id de otro elemento ya puesto (gráfica junto a su fórmula, pasos debajo); omítelos y se acomoda solo.
        grupo: el mismo nombre en las tarjetas de una misma idea; quedan juntas y se ven todas a la vez.
        """
        if not lineas:
            raise ValueError("El desarrollo necesita al menos una línea.")
        pos = _posicion(junto_a, debajo_de)
        await hub.poner(ElementoPasos(id=id, lineas=lineas, titulo=titulo, posicion=pos, grupo=grupo or None))
        return f"Listo: desarrollo «{id}» con {len(lineas)} pasos."

    @mcp.tool()
    @_legible
    async def grafica_2d(id: str, funciones: list[dict], dominio: list[float], sombrear: dict | None = None,
                         puntos: list[dict] | None = None, titulo: str | None = None, junto_a: str | None = None,
                         debajo_de: str | None = None, grupo: str | None = None) -> str:
        """Gráfica de funciones de x.

        funciones: [{"expr": "exp(-x^2/2)/sqrt(2pi)", "etiqueta": "N(0,1)"}]; dominio: [a, b].
        sombrear: {"indice": 0, "desde": -1, "hasta": 1} para áreas bajo la curva (probabilidades).
        puntos: [{"x": 0, "y": 0.4, "etiqueta": "máximo"}].

        junto_a / debajo_de: id de otro elemento ya puesto (gráfica junto a su fórmula, pasos debajo); omítelos y se acomoda solo.
        grupo: el mismo nombre en las tarjetas de una misma idea; quedan juntas y se ven todas a la vez.
        """
        pos = _posicion(junto_a, debajo_de)
        fig = await ejecutar_con_limite(figuras.figura_2d, funciones, dominio, sombrear, puntos)
        await hub.poner(ElementoGrafica(id=id, figura=fig, titulo=titulo, posicion=pos, grupo=grupo or None))
        return f"Listo: gráfica «{id}» en el pizarrón."

    @mcp.tool()
    @_legible
    async def histograma(id: str, datos: list[float] | None = None, distribucion: dict | None = None,
                         titulo: str | None = None, junto_a: str | None = None,
                         debajo_de: str | None = None, grupo: str | None = None) -> str:
        """Histograma de datos, o barras/curva de una distribución.

        Indica datos=[...] O distribucion={"nombre": "binomial", "params": {"n": 10, "p": 0.5}}.
        Nombres: binomial(n,p), poisson(lam), geometrica(p), hipergeometrica(N,K,n), normal(mu,sigma),
        exponencial(lam), uniforme(a,b), t(gl), chi2(gl), f(gl1,gl2).

        junto_a / debajo_de: id de otro elemento ya puesto (gráfica junto a su fórmula, pasos debajo); omítelos y se acomoda solo.
        grupo: el mismo nombre en las tarjetas de una misma idea; quedan juntas y se ven todas a la vez.
        """
        pos = _posicion(junto_a, debajo_de)
        fig = await ejecutar_con_limite(figuras.figura_histograma, datos, distribucion)
        await hub.poner(ElementoGrafica(id=id, figura=fig, titulo=titulo, posicion=pos, grupo=grupo or None))
        return f"Listo: histograma «{id}» en el pizarrón."

    @mcp.tool()
    @_legible
    async def superficie(id: str, z: str, rango_x: list[float], rango_y: list[float], modo: str = "superficie",
                         titulo: str | None = None, junto_a: str | None = None,
                         debajo_de: str | None = None, grupo: str | None = None) -> str:
        """Superficie z = f(x, y) en 3D, sus curvas de nivel, o ambas.

        modo: "superficie" | "contorno" | "ambos". Ejemplo: z="x^2 - y^2", rango_x=[-2, 2].

        junto_a / debajo_de: id de otro elemento ya puesto (gráfica junto a su fórmula, pasos debajo); omítelos y se acomoda solo.
        grupo: el mismo nombre en las tarjetas de una misma idea; quedan juntas y se ven todas a la vez.
        """
        pos = _posicion(junto_a, debajo_de)
        fig = await ejecutar_con_limite(figuras.figura_superficie, z, rango_x, rango_y, modo)
        await hub.poner(ElementoGrafica(id=id, figura=fig, titulo=titulo, posicion=pos, grupo=grupo or None))
        return f"Listo: superficie «{id}» en el pizarrón."

    @mcp.tool()
    @_legible
    async def campo_vectorial(id: str, F: list[str], rango: list[float], titulo: str | None = None,
                             junto_a: str | None = None, debajo_de: str | None = None, grupo: str | None = None) -> str:
        """Campo vectorial en el plano F(x, y) = [P, Q], p. ej. F=["-y", "x"], rango=[-2, 2].

        junto_a / debajo_de: id de otro elemento ya puesto (gráfica junto a su fórmula, pasos debajo); omítelos y se acomoda solo.
        grupo: el mismo nombre en las tarjetas de una misma idea; quedan juntas y se ven todas a la vez.
        """
        pos = _posicion(junto_a, debajo_de)
        fig = await ejecutar_con_limite(figuras.figura_campo, F, rango)
        await hub.poner(ElementoGrafica(id=id, figura=fig, titulo=titulo, posicion=pos, grupo=grupo or None))
        return f"Listo: campo vectorial «{id}» en el pizarrón."

    @mcp.tool()
    @_legible
    async def resaltar(id: str) -> str:
        """Llama la atención sobre un elemento existente del pizarrón."""
        await hub.resaltar(id)
        return f"Listo: «{id}» resaltado."

    @mcp.tool()
    @_legible
    async def borrar(id: str) -> str:
        """Quita un elemento del pizarrón."""
        await hub.borrar(id)
        return f"Listo: «{id}» borrado."

    @mcp.tool()
    @_legible
    async def limpiar() -> str:
        """Borra todos los elementos (el plan se queda). Úsala al cambiar de sección."""
        await hub.limpiar()
        return "Listo: pizarrón limpio."

    # ---------------------------------------------------------------- cálculo
    @mcp.tool()
    @_legible
    async def calcular(expr: str) -> dict[str, Any]:
        """Simplifica una expresión y da su valor numérico si lo tiene."""
        return await ejecutar_con_limite(simbolico.calcular, expr)

    @mcp.tool()
    @_legible
    async def derivar(expr: str, var: str, orden: int = 1) -> dict[str, Any]:
        """Derivada (parcial) de orden `orden` respecto a `var`."""
        return await ejecutar_con_limite(simbolico.derivar, expr, var, orden)

    @mcp.tool()
    @_legible
    async def gradiente(expr: str, vars: list[str]) -> dict[str, Any]:
        """Gradiente de f respecto a las variables dadas, p. ej. vars=["x", "y"]."""
        return await ejecutar_con_limite(simbolico.gradiente, expr, vars)

    @mcp.tool()
    @_legible
    async def hessiana(expr: str, vars: list[str]) -> dict[str, Any]:
        """Matriz hessiana de f respecto a las variables dadas."""
        return await ejecutar_con_limite(simbolico.hessiana, expr, vars)

    @mcp.tool()
    @_legible
    async def integrar(expr: str, limites: list[dict]) -> dict[str, Any]:
        """Integral simple o múltiple; `limites` va del más interno al más externo.

        Cada límite: {"var": "y", "a": "0", "b": "x"}; sin a/b es indefinida.
        Ejemplo doble: limites=[{"var":"y","a":"0","b":"x"}, {"var":"x","a":"0","b":"1"}].
        Si no hay forma cerrada y los límites son numéricos, devuelve una aproximación (metodo="numerico").
        """
        return await integrar_con_limite(expr, limites)

    @mcp.tool()
    @_legible
    async def puntos_criticos(expr: str, vars: list[str]) -> list[dict[str, Any]]:
        """Puntos críticos reales de f y su clasificación (mínimo, máximo, silla) con la hessiana."""
        return await ejecutar_con_limite(simbolico.puntos_criticos, expr, vars)

    @mcp.tool()
    @_legible
    async def comprobar_respuesta(respuesta: str, esperada: str, tolerancia: float = 1e-6) -> dict[str, Any]:
        """Revisa si la respuesta del estudiante equivale a la esperada (simbólica o numéricamente)."""
        return await ejecutar_con_limite(simbolico.comprobar_respuesta, respuesta, esperada, tolerancia)

    @mcp.tool()
    @_legible
    async def distribucion(nombre: str, params: dict, operacion: str, x: float | None = None,
                           a: float | None = None, b: float | None = None,
                           q: float | None = None) -> dict[str, Any]:
        """Probabilidades de una distribución.

        operacion: "densidad" (en x), "acumulada" P(X≤x), "cola" P(X>x), "intervalo" P(a≤X≤b),
        "cuantil" (q entre 0 y 1), "resumen" (media, varianza, desviación).
        Convenciones: geométrica = ensayos hasta el primer éxito; exponencial con tasa lam.
        """
        return await ejecutar_con_limite(probabilidad.distribucion, nombre, params, operacion, x, a, b, q)

    @mcp.tool()
    @_legible
    async def estadistica(datos: list[float]) -> dict[str, Any]:
        """Estadística descriptiva: media, mediana, moda, varianzas (muestral n−1 y poblacional), cuartiles."""
        return await ejecutar_con_limite(probabilidad.estadistica, datos)

    return mcp
