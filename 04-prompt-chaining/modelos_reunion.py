"""Esquemas de los hechos que se extraen de una reunión.

Son el contrato entre el primer eslabón y el resto de la cadena: la minuta y el
correo se redactan a partir de estos objetos, no de la transcripción.
"""

from __future__ import annotations

from pydantic import BaseModel, Field


class TareaAcordada(BaseModel):
    """Un compromiso concreto que salió de la reunión."""

    descripcion: str = Field(description="Qué hay que hacer, en una frase.")
    responsable: str | None = Field(
        description="Quién la asumió o a quién se la asignaron; null si no quedó claro."
    )
    fecha_limite: str | None = Field(
        description="Fecha límite tal como se acordó; null si no se dijo o si es ambigua."
    )

    def pendientes(self) -> list[str]:
        """Nombres de los datos que faltan en la tarea (responsable, fecha límite)."""
        faltan = []
        if not self.responsable:
            faltan.append("responsable")
        if not self.fecha_limite:
            faltan.append("fecha límite")
        return faltan


class HechosReunion(BaseModel):
    """Lo que de verdad se dijo y acordó en una reunión, sin redacción."""

    asunto: str = Field(description="Tema principal de la reunión, en pocas palabras.")
    asistentes: list[str] = Field(description="Nombres de quienes hablaron.")
    decisiones: list[str] = Field(description="Acuerdos explícitos del grupo.")
    tareas: list[TareaAcordada] = Field(description="Compromisos concretos.")
    temas_abiertos: list[str] = Field(description="Temas discutidos que quedaron sin cerrar.")
    dudas: list[str] = Field(
        description="Ambigüedades que conviene confirmar (por ejemplo, una fecha con dos lecturas)."
    )
