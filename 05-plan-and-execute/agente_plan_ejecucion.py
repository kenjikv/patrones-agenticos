"""Orquestador del patrón Plan-and-Execute.

planificar -> (ejecutar paso -> replanificar)* -> sintetizar
"""

from __future__ import annotations


from comun import Traza
from ejecutor import Ejecutor
from estado_plan import EstadoPlan
from planificador_pasos import Planificador
from sintetizador import Sintetizador


class AgentePlanEjecucion:
    """Une los cuatro roles y lleva el estado del plan de principio a fin."""

    def __init__(
        self,
        planificador: Planificador,
        ejecutor: Ejecutor,
        sintetizador: Sintetizador,
        traza: Traza,
        max_pasos_totales: int = 8,
    ) -> None:
        self.planificador = planificador
        self.ejecutor = ejecutor
        self.sintetizador = sintetizador
        self.traza = traza
        self.max_pasos_totales = max_pasos_totales
        self.estado: EstadoPlan | None = None  # queda disponible para mostrarlo al final

    def resolver(self, objetivo: str) -> str:
        """Planifica, ejecuta paso a paso revisando el plan y devuelve el informe final."""
        estado = EstadoPlan(objetivo)
        self.estado = estado

        # 1. Planificar: el modelo grande escribe el camino completo una sola vez.
        self.traza.seccion("Planificador")
        estado.agregar_pasos(self.planificador.planificar(objetivo))
        self.traza.nota("Plan inicial:", "\n" + estado.texto_plan())

        # 2. Ejecutar y replanificar, paso a paso.
        while (paso := estado.siguiente()) is not None:
            self.traza.seccion(f"Ejecutor · paso {paso.numero}: {paso.descripcion}")
            paso.resultado = self.ejecutor.ejecutar(paso, estado)
            self.traza.nota("Hallazgo:", paso.resultado, "green")

            disponibles = self.max_pasos_totales - len(estado.hechos())
            if disponibles <= 0:
                self.traza.nota(
                    "Tope:",
                    f"se ejecutaron {self.max_pasos_totales} pasos; "
                    "se sintetiza con lo obtenido.",
                    "red",
                )
                break

            decision = self.planificador.replanificar(estado, disponibles)
            etiqueta = f"Replanificador → {decision.accion}:"
            self.traza.nota(etiqueta, decision.motivo, "magenta")
            if decision.accion == "terminar":
                break
            if decision.accion == "modificar":
                estado.reemplazar_pendientes(decision.pasos_nuevos)
                self.traza.nota("Plan modificado:", "\n" + estado.texto_plan(), "magenta")

        # 3. Sintetizar: el informe sale solo de los hallazgos.
        self.traza.seccion("Sintetizador")
        return self.sintetizador.redactar(estado)
