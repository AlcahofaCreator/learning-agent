"""Cálculo determinista (SymPy/SciPy) que no consume el límite del modelo."""

from .errores import CalculoTiempoAgotado, ErrorCalculo
from .expresiones import parsear, simbolos
from .limite import ejecutar_con_limite
from .probabilidad import DISTRIBUCIONES, distribucion, es_discreta, estadistica, soporte_discreto
from .simbolico import (
    calcular,
    comprobar_respuesta,
    derivar,
    gradiente,
    hessiana,
    integrar,
    puntos_criticos,
)

__all__ = [
    "DISTRIBUCIONES", "distribucion", "es_discreta", "estadistica", "soporte_discreto",
    "CalculoTiempoAgotado", "ErrorCalculo", "calcular", "comprobar_respuesta", "derivar",
    "ejecutar_con_limite", "gradiente", "hessiana", "integrar", "parsear", "puntos_criticos", "simbolos",
]
