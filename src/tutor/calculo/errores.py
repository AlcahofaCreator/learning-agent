"""Errores del cálculo, con mensajes en español pensados para el usuario."""


class ErrorCalculo(Exception):
    """Error legible que se le puede mostrar al modelo o al usuario."""


class CalculoTiempoAgotado(ErrorCalculo):
    """El cálculo superó su tiempo máximo."""
