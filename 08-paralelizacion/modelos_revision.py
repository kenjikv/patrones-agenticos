"""Datos que circulan por la revisión: lo que devuelve el modelo y lo que arma el código.

Los modelos Pydantic (`Hallazgo`, `Hallazgos`, `Voto`) son esquemas de salida
estructurada: la API garantiza que la respuesta los cumple. Las dataclasses
(`ResultadoRevisor`, `Veredicto`, `Informe`) las llena nuestro código.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

from pydantic import BaseModel, Field

Severidad = Literal["critica", "alta", "media", "baja"]


class Hallazgo(BaseModel):
    """Un defecto concreto del cambio, con su ubicación y cómo corregirlo."""

    linea: int = Field(description="Número de línea donde está el defecto.")
    severidad: Severidad
    titulo: str = Field(description="Nombre corto del defecto (máximo 8 palabras).")
    explicacion: str = Field(description="Por qué es un problema, en una o dos frases.")
    sugerencia: str = Field(description="Cómo corregirlo, en una o dos frases.")

    def resumen(self) -> str:
        """Una línea legible del hallazgo, para pasarla a los jueces o a la consola."""
        return f"L{self.linea} ({self.severidad}) {self.titulo}: {self.explicacion}"


class Hallazgos(BaseModel):
    """Respuesta de un revisor: la lista de defectos de su especialidad (puede estar vacía)."""

    hallazgos: list[Hallazgo]


class Voto(BaseModel):
    """Respuesta de un juez a la pregunta de si se bloquea la fusión."""

    bloquear: bool
    motivo: str = Field(description="La razón principal del voto, en una frase.")


@dataclass
class ResultadoRevisor:
    """Lo que dejó un revisor: sus hallazgos, cuánto tardó y, si falló, el error."""

    nombre: str
    hallazgos: list[Hallazgo] = field(default_factory=list)
    segundos: float = 0.0
    error: str | None = None


@dataclass
class Veredicto:
    """Decisión del jurado, contada por el código a partir de los votos individuales."""

    bloquear: bool
    votos_a_favor: int
    votos_en_contra: int
    motivos: list[str] = field(default_factory=list)
    segundos_por_juez: list[float] = field(default_factory=list)
    errores: list[str] = field(default_factory=list)


@dataclass
class Informe:
    """Resultado completo de una revisión, con los tiempos de cada etapa."""

    resultados: list[ResultadoRevisor]
    hallazgos: list[Hallazgo]
    veredicto: Veredicto
    markdown: str
    segundos_revisores: float
    segundos_jurado: float
    segundos_totales: float

    @property
    def suma_individual(self) -> float:
        """Suma de lo que tardó cada llamada paralelizable: lo que costaría hacerlas en fila."""
        return sum(r.segundos for r in self.resultados) + sum(self.veredicto.segundos_por_juez)
