"""Texto para la voz: separa el flujo del tutor en frases y limpia markdown/LaTeX."""

from __future__ import annotations

import re

_TERMINADORES = ".?!:…"
_ABREVIATURAS = {"aprox", "p", "ej", "etc", "pág", "núm", "vs"}
_MAX_FORMULA = 150
_ULTIMA_PALABRA =re.compile(r"(\w+)$")


class Frases:
    """Acumula fragmentos de texto y entrega frases completas.

    Solo corta cuando ya llegó el carácter que sigue al terminador, así el
    resultado no depende de cómo lleguen partidos los fragmentos.
    """

    def __init__(self, min_chars: int = 25) -> None:
        self.min_chars = min_chars
        self.reiniciar()

    def reiniciar(self) -> None:
        self._buffer = ""
        self._acumulado = ""
        self._hubo_salida = False

    def agregar(self, delta: str) -> list[str]:
        self._buffer += delta
        salida: list[str] = []
        while (corte := self._buscar_corte()) is not None:
            fin, salto = corte
            segmento = self._buffer[: fin + (0 if salto else 1)].strip()
            self._buffer = self._buffer[fin + 1 :].lstrip(" ") if not salto else self._buffer[fin + 1 :]
            self._incorporar(segmento, salida)
        return salida

    def cortar(self) -> list[str]:
        resto = f"{self._acumulado} {self._buffer}".strip()
        self._buffer = ""
        self._acumulado = ""
        if not resto:
            return []
        self._hubo_salida = True
        return [resto]

    def _buscar_corte(self) -> tuple[int, bool] | None:
        """Devuelve (posición, es_salto_de_línea) del primer corte posible."""
        b = self._buffer
        apertura: int | None = None  # posición del "$" que abre una fórmula
        i = 0
        while i < len(b):
            c = b[i]
            if apertura is not None:
                # La retención es acotada: un "$" sin cierre se toma como literal.
                if i - apertura > _MAX_FORMULA or b[i : i + 2] == "\n\n":
                    i, apertura = apertura + 1, None
                    continue
                if c == "$":
                    apertura = None
                i += 1
                continue
            if c == "$":
                if not (i + 1 < len(b) and b[i + 1].isdigit()):  # "$5" es dinero
                    apertura = i
            elif c == "\n":
                return i, True
            elif c in _TERMINADORES and i + 1 < len(b) and b[i + 1].isspace():
                if not (c == "." and self._no_termina_frase(b[:i])):
                    return i, False
            i += 1
        return None

    @staticmethod
    def _no_termina_frase(antes: str) -> bool:
        """Abreviaturas y numeración de lista ("1.") no terminan la frase."""
        m = _ULTIMA_PALABRA.search(antes)
        if not m:
            return False
        palabra = m.group(1)
        if palabra.lower() in _ABREVIATURAS:
            return True
        # Una cifra sola al inicio de línea es numeración de lista.
        return palabra.isdigit() and antes[: m.start()].rsplit("\n", 1)[-1].strip() == ""

    def _incorporar(self, segmento: str, salida: list[str]) -> None:
        segmento = _VINETA.sub("", segmento)
        if not segmento:
            return
        if not self._hubo_salida:
            self._hubo_salida = True
            salida.append(segmento)
            return
        self._acumulado = f"{self._acumulado} {segmento}".strip()
        if len(self._acumulado) >= self.min_chars:
            salida.append(self._acumulado)
            self._acumulado = ""


_VINETA = re.compile(r"^\s*(?:[-*]|\d+\.)\s+")
_ENCABEZADO = re.compile(r"^\s*#+\s*")
_FORMULA = re.compile(r"\$([^$]*)\$")


def limpiar_para_voz(texto: str) -> str:
    """Quita marcas de markdown y LaTeX para que no se lean en voz alta."""
    texto = _FORMULA.sub(lambda m: re.sub(r"[\\{}]", "", m.group(1)), texto)
    lineas: list[str] = []
    for linea in texto.splitlines():
        linea = _ENCABEZADO.sub("", linea)
        linea = _VINETA.sub("", linea)
        linea = linea.replace("**", "").replace("__", "").replace("`", "")
        linea = re.sub(r"\s+", " ", linea).strip()
        if linea:
            lineas.append(linea)
    resultado = ""
    for linea in lineas:
        if resultado:
            resultado += " " if resultado[-1] in ".?!:…" else ". "
        resultado += linea
    return resultado
