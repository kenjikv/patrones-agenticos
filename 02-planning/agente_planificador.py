"""Agente planificador: el ciclo proponer -> validar -> corregir del patrón Planning.

Nadie ejecuta el plan: el producto es el plan mismo. Lo que hace al agente
confiable es que cada versión pasa por un validador de código antes de darse
por buena, y que los errores vuelven al modelo para que replanifique.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from comun import Traza
from cronograma import Cronograma, PlanSinOrden
from modelos_plan import Plan, Restricciones, miles
from planificador import Planificador
from validador_plan import ValidadorPlan


@dataclass
class ResultadoPlanificacion:
    """Lo que entrega el agente: el mejor plan, si es válido y lo que costó llegar a él."""

    plan: Plan
    valido: bool
    problemas: list[str]
    revisiones: int
    historial: list[list[str]] = field(default_factory=list)  # problemas de cada versión


class AgentePlanificador:
    """Produce un plan validado, replanificando hasta `max_revisiones` veces si hace falta."""

    def __init__(self, cliente: Any, traza: Traza, max_revisiones: int = 3) -> None:
        self.planificador = Planificador(cliente)
        self.traza = traza
        self.max_revisiones = max_revisiones

    def planificar(self, objetivo: str, restricciones: Restricciones) -> ResultadoPlanificacion:
        """Propone un plan, lo valida y lo corrige con los problemas hasta que pase o se agote el tope."""
        validador = ValidadorPlan(restricciones)
        historial: list[list[str]] = []
        mejor: tuple[Plan, list[str]] | None = None

        self.traza.seccion("Versión 1: propuesta inicial")
        plan = self.planificador.proponer(objetivo, restricciones)

        for revision in range(self.max_revisiones + 1):
            self._mostrar(plan)
            problemas = validador.revisar(plan)
            historial.append(problemas)
            if mejor is None or len(problemas) < len(mejor[1]):
                mejor = (plan, problemas)

            if not problemas:
                self.traza.nota("✅ Validación:", "el plan cumple todas las comprobaciones.", "green")
                return ResultadoPlanificacion(plan, True, [], revision, historial)

            for problema in problemas:
                self.traza.observacion(problema, es_error=True)
            if revision == self.max_revisiones:
                break

            self.traza.seccion(f"Versión {revision + 2}: replanificación con {len(problemas)} problemas")
            plan = self.planificador.corregir(plan, problemas, objetivo, restricciones)

        # Tope alcanzado: se entrega el plan con menos problemas, sin presentarlo como válido.
        plan, problemas = mejor
        self.traza.nota(
            "⛔ Tope de revisiones:",
            f"se entrega la versión con menos problemas ({len(problemas)} pendientes).",
            "red",
        )
        return ResultadoPlanificacion(plan, False, problemas, self.max_revisiones, historial)

    def _mostrar(self, plan: Plan) -> None:
        """Resume en la traza la versión recibida: tareas, costo y duración calculada."""
        try:
            duracion = f"{Cronograma(plan).duracion_total} días"
        except PlanSinOrden:
            duracion = "no calculable (dependencias rotas)"
        self.traza.nota(
            "📋 Plan:",
            f"{len(plan.tareas)} tareas · Bs {miles(plan.costo_total())} · duración {duracion}",
        )
        self.traza.accion("validar_plan", [t.id for t in plan.tareas])
