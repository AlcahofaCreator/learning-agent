"""Modelos del pizarrón (contrato página ↔ servidor)."""

from __future__ import annotations

from typing import Annotated, Literal, Union

from pydantic import BaseModel, Field


class Seccion(BaseModel):
    id: str
    titulo: str
    objetivo: str = ""


class Plan(BaseModel):
    titulo: str
    secciones: list[Seccion] = Field(default_factory=list)


class Posicion(BaseModel):
    """Dónde va un elemento respecto a otro ya puesto: a su derecha o debajo."""

    relativo_a: str
    lado: Literal["derecha", "abajo"]


class ElementoFormula(BaseModel):
    id: str
    clase: Literal["formula"] = "formula"
    titulo: str | None = None
    posicion: Posicion | None = None
    latex: str


class ElementoPasos(BaseModel):
    id: str
    clase: Literal["pasos"] = "pasos"
    titulo: str | None = None
    posicion: Posicion | None = None
    lineas: list[str]


class ElementoGrafica(BaseModel):
    id: str
    clase: Literal["grafica"] = "grafica"
    titulo: str | None = None
    posicion: Posicion | None = None
    figura: dict


Elemento = Annotated[Union[ElementoFormula, ElementoPasos, ElementoGrafica], Field(discriminator="clase")]
