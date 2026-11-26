"""Cronograma: convierte el grafo de tareas en fechas, holguras y ruta crítica.

Es aritmética pura sobre el plan (método de la ruta crítica). No llama al
modelo: el modelo propone las tareas, el código calcula cuánto dura todo.
"""

from __future__ import annotations

from datetime import date, timedelta

from modelos_plan import Plan, Tarea, miles


class PlanSinOrden(ValueError):
    """El grafo de dependencias no admite un orden: hay un ciclo o una dependencia inexistente."""


def orden_topologico(tareas: list[Tarea]) -> list[str]:
    """Ordena los ids para que cada tarea vaya después de sus dependencias (algoritmo de Kahn).

    Si queda alguna tarea sin poder ordenarse es porque forma parte de un ciclo.
    Las dependencias a ids que no existen se ignoran aquí (las reporta el validador).
    """
    ids = {tarea.id for tarea in tareas}
    pendientes = {t.id: {d for d in t.depende_de if d in ids} for t in tareas}
    listas = [id_tarea for id_tarea, deps in pendientes.items() if not deps]
    orden: list[str] = []
    while listas:
        actual = listas.pop(0)
        orden.append(actual)
        for id_tarea, deps in pendientes.items():
            if actual in deps:
                deps.discard(actual)
                if not deps:
                    listas.append(id_tarea)
    if len(orden) < len(pendientes):
        atrapadas = ", ".join(sorted(set(pendientes) - set(orden)))
        raise PlanSinOrden(f"Hay un ciclo de dependencias entre: {atrapadas}.")
    return orden


class Cronograma:
    """Calcula inicio y fin más temprano de cada tarea, su holgura y la ruta crítica.

    Supone que todo arranca lo antes posible: una tarea empieza el día en que
    termina la última de sus dependencias. Los días se cuentan desde 0.
    """

    def __init__(self, plan: Plan) -> None:
        self.plan = plan
        self.tareas = {tarea.id: tarea for tarea in plan.tareas}
        faltantes = [d for t in plan.tareas for d in t.depende_de if d not in self.tareas]
        if faltantes:
            raise PlanSinOrden(f"Dependencias que no existen: {', '.join(faltantes)}.")
        self.orden = orden_topologico(plan.tareas)
        self.inicio, self.fin = self._pasada_adelante()
        self.duracion_total = max(self.fin.values(), default=0)
        self.holgura = self._pasada_atras()
        self.ruta_critica = self._ruta_critica()

    def _pasada_adelante(self) -> tuple[dict[str, int], dict[str, int]]:
        """Recorre el orden topológico: inicio = el mayor fin de las dependencias."""
        inicio: dict[str, int] = {}
        fin: dict[str, int] = {}
        for id_tarea in self.orden:
            tarea = self.tareas[id_tarea]
            inicio[id_tarea] = max((fin[d] for d in tarea.depende_de), default=0)
            fin[id_tarea] = inicio[id_tarea] + tarea.duracion_dias
        return inicio, fin

    def _pasada_atras(self) -> dict[str, int]:
        """Recorre el orden al revés: cuánto puede retrasarse cada tarea sin mover el final."""
        fin_tardio = {id_tarea: self.duracion_total for id_tarea in self.orden}
        for id_tarea in reversed(self.orden):
            tarea = self.tareas[id_tarea]
            inicio_tardio = fin_tardio[id_tarea] - tarea.duracion_dias
            for dep in tarea.depende_de:
                fin_tardio[dep] = min(fin_tardio[dep], inicio_tardio)
        return {i: fin_tardio[i] - self.fin[i] for i in self.orden}

    def _ruta_critica(self) -> list[str]:
        """Desde la tarea que termina última, retrocede por la dependencia que fijó cada inicio."""
        if not self.orden:
            return []
        actual = max(self.orden, key=lambda i: self.fin[i])
        ruta = [actual]
        while self.inicio[actual] > 0:
            actual = next(
                d for d in self.tareas[actual].depende_de if self.fin[d] == self.inicio[actual]
            )
            ruta.append(actual)
        return list(reversed(ruta))

    def a_markdown(self, fecha_inicio: date) -> str:
        """Tabla del cronograma y diagrama `gantt` de Mermaid, listos para un archivo .md."""
        filas = [
            "| Id | Tarea | Responsable | Depende de | Días | Inicio | Fin | Holgura | Costo (Bs) |",
            "|---|---|---|---|---|---|---|---|---|",
        ]
        for id_tarea in self.orden:
            t = self.tareas[id_tarea]
            critica = " **(crítica)**" if id_tarea in self.ruta_critica else ""
            filas.append(
                f"| {t.id} | {t.titulo}{critica} | {t.responsable} | "
                f"{', '.join(t.depende_de) or '-'} | {t.duracion_dias} | "
                f"día {self.inicio[id_tarea] + 1} | día {self.fin[id_tarea]} | "
                f"{self.holgura[id_tarea]} | {miles(t.costo_bs)} |"
            )
        gantt = ["```mermaid", "gantt", "    dateFormat YYYY-MM-DD", "    axisFormat %d/%m"]
        for persona in dict.fromkeys(t.responsable for t in self.plan.tareas):
            gantt.append(f"    section {persona}")
            for id_tarea in self.orden:
                t = self.tareas[id_tarea]
                if t.responsable != persona:
                    continue
                dia = fecha_inicio + timedelta(days=self.inicio[id_tarea])
                marca = "crit, " if id_tarea in self.ruta_critica else ""
                titulo = t.titulo.replace(":", " ").replace(";", " ").replace("#", "")
                gantt.append(f"    {titulo} :{marca}{t.id}, {dia.isoformat()}, {t.duracion_dias}d")
        gantt.append("```")
        return "\n".join(filas) + "\n\n" + "\n".join(gantt)
