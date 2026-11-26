"""Validador: revisa el plan con reglas deterministas, sin preguntarle nada al modelo.

La lección del patrón: el plan del modelo no se acepta por confianza. Cada
problema se redacta como una instrucción concreta porque vuelve al modelo
para que replanifique.
"""

from __future__ import annotations

from collections import Counter

from cronograma import Cronograma, PlanSinOrden, orden_topologico
from modelos_plan import Plan, Restricciones, miles


class ValidadorPlan:
    """Comprueba que un plan sea coherente y quepa en las restricciones del proyecto."""

    def __init__(self, restricciones: Restricciones) -> None:
        self.restricciones = restricciones

    def revisar(self, plan: Plan) -> list[str]:
        """Devuelve la lista de problemas del plan; una lista vacía significa plan válido."""
        problemas = self._estructura(plan)
        if problemas:
            # Sin un grafo bien formado no se puede calcular el cronograma.
            return problemas
        problemas += self._datos_de_tareas(plan)
        problemas += self._presupuesto(plan)
        cronograma = Cronograma(plan)
        problemas += self._plazo(cronograma)
        problemas += self._solapamientos(cronograma)
        return problemas

    def _estructura(self, plan: Plan) -> list[str]:
        """Ids únicos, dependencias que existen y ausencia de ciclos."""
        if not plan.tareas:
            return ["El plan no tiene tareas."]
        problemas = []
        repetidos = [i for i, n in Counter(t.id for t in plan.tareas).items() if n > 1]
        if repetidos:
            problemas.append(f"Ids repetidos: {', '.join(repetidos)}. Cada tarea necesita un id único.")
        ids = {t.id for t in plan.tareas}
        for tarea in plan.tareas:
            for dep in tarea.depende_de:
                if dep == tarea.id:
                    problemas.append(f"{tarea.id} depende de sí misma.")
                elif dep not in ids:
                    problemas.append(f"{tarea.id} depende de {dep}, que no existe en el plan.")
        if not problemas:
            try:
                orden_topologico(plan.tareas)
            except PlanSinOrden as error:
                problemas.append(f"{error} Rompe el ciclo quitando alguna dependencia.")
        return problemas

    def _datos_de_tareas(self, plan: Plan) -> list[str]:
        """Responsables que pertenecen al equipo, duraciones positivas y costos no negativos."""
        equipo = self.restricciones.nombres()
        problemas = []
        for t in plan.tareas:
            if t.responsable not in equipo:
                problemas.append(
                    f"{t.id} está asignada a '{t.responsable}', que no es del equipo "
                    f"({', '.join(equipo)})."
                )
            if t.duracion_dias < 1:
                problemas.append(f"{t.id} dura {t.duracion_dias} días; debe durar al menos 1.")
            if t.costo_bs < 0:
                problemas.append(f"{t.id} tiene un costo negativo (Bs {miles(t.costo_bs)}).")
        return problemas

    def _presupuesto(self, plan: Plan) -> list[str]:
        """El costo total no puede superar el presupuesto."""
        total, tope = plan.costo_total(), self.restricciones.presupuesto_bs
        if total <= tope:
            return []
        caras = sorted(plan.tareas, key=lambda t: t.costo_bs, reverse=True)[:3]
        detalle = ", ".join(f"{t.id} (Bs {miles(t.costo_bs)})" for t in caras)
        return [
            f"El costo total es Bs {miles(total)} y el presupuesto es Bs {miles(tope)}: "
            f"se excede en Bs {miles(total - tope)}. Las tareas más caras son {detalle}."
        ]

    def _plazo(self, cronograma: Cronograma) -> list[str]:
        """La ruta crítica (la cadena más larga de dependencias) debe caber en el plazo."""
        plazo = self.restricciones.plazo_dias
        if cronograma.duracion_total <= plazo:
            return []
        ruta = " → ".join(cronograma.ruta_critica)
        return [
            f"El proyecto dura {cronograma.duracion_total} días y el plazo es {plazo}. "
            f"La ruta crítica es {ruta}: acorta esas tareas o haz que alguna no dependa de otra."
        ]

    def _solapamientos(self, cronograma: Cronograma) -> list[str]:
        """Una persona no puede tener dos tareas a la vez en el cronograma más temprano."""
        problemas = []
        tareas = cronograma.plan.tareas
        for i, a in enumerate(tareas):
            for b in tareas[i + 1 :]:
                if a.responsable != b.responsable:
                    continue
                ini_a, fin_a = cronograma.inicio[a.id], cronograma.fin[a.id]
                ini_b, fin_b = cronograma.inicio[b.id], cronograma.fin[b.id]
                if ini_a < fin_b and ini_b < fin_a:
                    problemas.append(
                        f"{a.responsable} tiene {a.id} (días {ini_a + 1}-{fin_a}) y {b.id} "
                        f"(días {ini_b + 1}-{fin_b}) al mismo tiempo: haz que una dependa "
                        f"de la otra o asigna una a otra persona."
                    )
        return problemas
