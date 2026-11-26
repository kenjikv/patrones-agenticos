"""Modelos de datos del planificador.

El plan es un artefacto: el modelo lo produce con este esquema (salidas
estructuradas) y nuestro código lo lee, lo valida y lo dibuja.
"""

from __future__ import annotations

from pydantic import BaseModel, Field


def miles(monto: float) -> str:
    """Formatea un monto con punto de miles, como se escribe en Bolivia: 15.000."""
    return f"{monto:,.0f}".replace(",", ".")


class Persona(BaseModel):
    """Integrante del equipo; el plan solo puede asignar tareas a estas personas."""

    nombre: str
    rol: str


class Restricciones(BaseModel):
    """Límites que el plan debe respetar: plazo, presupuesto y equipo disponible."""

    plazo_dias: int
    presupuesto_bs: float
    equipo: list[Persona]

    def nombres(self) -> list[str]:
        """Nombres de las personas del equipo, tal como deben aparecer en el plan."""
        return [persona.nombre for persona in self.equipo]

    def a_texto(self) -> str:
        """Descripción legible de las restricciones, para incluirla en los prompts."""
        equipo = "\n".join(f"  - {p.nombre}: {p.rol}" for p in self.equipo)
        return (
            f"- Plazo: {self.plazo_dias} días corridos.\n"
            f"- Presupuesto: Bs {miles(self.presupuesto_bs)} de gasto directo.\n"
            f"- Equipo:\n{equipo}"
        )


class Tarea(BaseModel):
    """Una unidad de trabajo pequeña, con duración, costo, responsable y dependencias."""

    id: str = Field(description="Identificador corto y único: T1, T2, ...")
    titulo: str = Field(description="Nombre breve de la tarea (máximo 6 palabras).")
    descripcion: str = Field(description="Qué se hace y qué entrega la tarea, en una frase.")
    duracion_dias: int = Field(description="Días corridos que toma la tarea (entero, 1 o más).")
    depende_de: list[str] = Field(description="Ids de las tareas que deben terminar antes.")
    responsable: str = Field(description="Nombre exacto de una persona del equipo.")
    costo_bs: float = Field(description="Gasto directo en bolivianos (0 si no hay gasto).")


class Plan(BaseModel):
    """El producto del patrón: un resumen, las tareas ordenables y los supuestos."""

    resumen: str = Field(description="El enfoque del plan en dos o tres frases.")
    tareas: list[Tarea]
    supuestos: list[str] = Field(description="Lo que el plan da por hecho.")

    def costo_total(self) -> float:
        """Suma del costo de todas las tareas."""
        return sum(tarea.costo_bs for tarea in self.tareas)
