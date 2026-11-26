"""Planificador y replanificador: el modelo grande piensa el camino completo."""

from __future__ import annotations

from typing import Any

from comun import RegistroHerramientas
from estado_plan import DecisionReplan, EstadoPlan, PlanPropuesto

PROMPT_PLAN = """Eres el planificador de un equipo de investigación. Escribe el plan completo \
para responder el objetivo: entre 3 y 6 pasos, en orden.
Cada paso lo hará solo un ejecutor más simple que solo tiene estas herramientas:
{catalogo}
Reglas para cada paso:
- Una tarea concreta que se resuelve leyendo Wikipedia en español (un subtema o un país).
- Di qué datos debe traer (cifras, años, actores).
- Todo paso debe requerir leer Wikipedia. No incluyas pasos de consolidar, comparar o \
redactar: eso lo hace el sintetizador al final con todos los hallazgos."""

PROMPT_REPLAN = """Eres el replanificador de un equipo de investigación. Tras cada paso \
revisas los hallazgos y decides:
- continuar: el plan sirve tal como está. Es lo normal; motivo de una frase y pasos_nuevos vacío.
- modificar: un hallazgo mostró un hueco o un paso pendiente ya no tiene sentido. \
pasos_nuevos reemplaza a TODOS los pendientes (incluye los que quieras conservar).
- terminar: los hallazgos ya bastan para responder el objetivo, aunque queden pasos.
No modifiques por detalles menores: cada paso extra cuesta tiempo y dinero."""


class Planificador:
    """Modelo grande que escribe el plan y lo revisa después de cada paso."""

    def __init__(self, cliente: Any, registro: RegistroHerramientas) -> None:
        self.cliente = cliente
        # El planificador no usa herramientas, pero debe saber cuáles tiene el ejecutor.
        self.catalogo = "\n".join(
            f"- {h['name']}: {h['description']}" for h in registro.a_api()
        )

    def planificar(self, objetivo: str) -> list[str]:
        """Devuelve la lista de pasos del plan inicial (como máximo 6)."""
        plan = self.cliente.estructurado(
            PlanPropuesto,
            f"Objetivo: {objetivo}",
            sistema=PROMPT_PLAN.format(catalogo=self.catalogo),
        )
        return plan.pasos[:6]

    def replanificar(self, estado: EstadoPlan, pasos_disponibles: int) -> DecisionReplan:
        """Mira el avance y decide si seguir, cambiar los pasos pendientes o terminar."""
        mensaje = (
            f"Objetivo: {estado.objetivo}\n\n"
            f"Plan (✓ = hecho, · = pendiente):\n{estado.texto_plan()}\n\n"
            f"Hallazgos:\n{estado.hallazgos()}\n\n"
            f"Pasos que todavía se pueden ejecutar: {pasos_disponibles}."
        )
        # Esfuerzo bajo: casi siempre la respuesta es "continuar".
        return self.cliente.estructurado(
            DecisionReplan, mensaje, sistema=PROMPT_REPLAN, esfuerzo="low"
        )
