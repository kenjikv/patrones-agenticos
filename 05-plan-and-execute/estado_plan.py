"""Estado compartido del patrón: el plan, lo que ya se hizo y lo que falta.

Los esquemas Pydantic son el contrato con el modelo grande: el planificador
devuelve un `PlanPropuesto` y el replanificador una `DecisionReplan`.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

from pydantic import BaseModel, Field


class PlanPropuesto(BaseModel):
    """Plan inicial que escribe el planificador."""

    pasos: list[str] = Field(
        description="Entre 3 y 6 pasos de investigación, en orden, cada uno en una frase."
    )


class DecisionReplan(BaseModel):
    """Qué hacer después de cada paso ejecutado."""

    accion: Literal["continuar", "modificar", "terminar"] = Field(
        description="continuar: el plan sirve. modificar: reemplazar los pasos pendientes. "
        "terminar: ya hay suficiente para responder."
    )
    motivo: str = Field(description="Una frase que justifica la decisión.")
    pasos_nuevos: list[str] = Field(
        description="Solo con 'modificar': los pasos que reemplazan a TODOS los pendientes. "
        "En otro caso, lista vacía."
    )


@dataclass
class PasoPlan:
    """Un paso del plan; `resultado` queda en None hasta que el ejecutor lo realiza."""

    numero: int
    descripcion: str
    resultado: str | None = None


@dataclass
class EstadoPlan:
    """Objetivo, pasos hechos (con su hallazgo) y pasos pendientes."""

    objetivo: str
    pasos: list[PasoPlan] = field(default_factory=list)

    def agregar_pasos(self, descripciones: list[str]) -> None:
        """Añade pasos pendientes al final, numerados a continuación de los existentes."""
        for descripcion in descripciones:
            self.pasos.append(PasoPlan(len(self.pasos) + 1, descripcion))

    def hechos(self) -> list[PasoPlan]:
        """Pasos ya ejecutados."""
        return [p for p in self.pasos if p.resultado is not None]

    def pendientes(self) -> list[PasoPlan]:
        """Pasos que faltan, en orden."""
        return [p for p in self.pasos if p.resultado is None]

    def siguiente(self) -> PasoPlan | None:
        """Primer paso pendiente, o None si el plan está completo."""
        pendientes = self.pendientes()
        return pendientes[0] if pendientes else None

    def reemplazar_pendientes(self, descripciones: list[str]) -> None:
        """Descarta los pasos pendientes y pone los nuevos en su lugar (lo hecho no se toca)."""
        self.pasos = self.hechos()
        self.agregar_pasos(descripciones)

    def texto_plan(self) -> str:
        """El plan como lista legible: ✓ hecho, · pendiente."""
        return "\n".join(
            f"  {'✓' if p.resultado is not None else '·'} {p.numero}. {p.descripcion}"
            for p in self.pasos
        )

    def hallazgos(self, max_caracteres: int | None = None) -> str:
        """Los resultados de los pasos hechos, opcionalmente recortados para ahorrar tokens."""
        bloques = []
        for p in self.hechos():
            resultado = p.resultado or ""
            if max_caracteres and len(resultado) > max_caracteres:
                resultado = resultado[:max_caracteres] + " …"
            bloques.append(f"Paso {p.numero} ({p.descripcion}):\n{resultado}")
        return "\n\n".join(bloques) or "(todavía no hay hallazgos)"
