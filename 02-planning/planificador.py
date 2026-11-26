"""Planificador: la parte del patrón que sí usa el modelo.

Dos operaciones: proponer un plan desde cero y corregir un plan a partir de
la lista de problemas que encontró el validador. Ambas piden la respuesta
como un objeto `Plan` (salidas estructuradas), nunca como texto libre.

A propósito, SISTEMA no dice que una persona hace una sola tarea a la vez:
esa regla vive solo en el validador, para que en clase se vea al modelo
corregir el plan a partir de la retroalimentación del código.
"""

from __future__ import annotations

from typing import Any

from modelos_plan import Plan, Restricciones

SISTEMA = """Eres un jefe de proyectos con experiencia. Descompones objetivos grandes en planes \
de trabajo concretos, que otra persona pueda seguir sin preguntarte nada.

Reglas del plan:
- Entre 8 y 14 tareas pequeñas, de 1 a 7 días cada una, con ids T1, T2, T3...
- depende_de lista los ids de las tareas que deben terminar antes de empezar esta. Sin ciclos.
- Cada tarea tiene un único responsable, con el nombre exacto de una persona del equipo.
- costo_bs es el gasto directo en bolivianos (servicios, compras, publicidad). El trabajo del \
equipo no se cobra.
- La suma de costos no supera el presupuesto y la cadena más larga de dependencias cabe en el plazo.
- En supuestos anota lo que das por hecho (por ejemplo, proveedores o decisiones ya tomadas)."""

PROMPT_PROPONER = """Objetivo: {objetivo}

Restricciones:
{restricciones}

Propón el plan de trabajo."""

PROMPT_CORREGIR = """Objetivo: {objetivo}

Restricciones:
{restricciones}

Este es tu plan anterior:
```json
{plan}
```

Una revisión automática encontró estos problemas:
{problemas}

Devuelve el plan completo corregido. Resuelve todos los problemas sin crear otros nuevos y \
cambia solo lo necesario."""


class Planificador:
    """Le pide al modelo un plan estructurado, o una versión corregida de uno anterior."""

    def __init__(self, cliente: Any) -> None:
        self.cliente = cliente

    def proponer(self, objetivo: str, restricciones: Restricciones) -> Plan:
        """Descompone el objetivo en tareas con dependencias, responsables, duraciones y costos."""
        prompt = PROMPT_PROPONER.format(objetivo=objetivo, restricciones=restricciones.a_texto())
        return self.cliente.estructurado(Plan, prompt, sistema=SISTEMA)

    def corregir(
        self, plan: Plan, problemas: list[str], objetivo: str, restricciones: Restricciones
    ) -> Plan:
        """Replanifica: devuelve el plan completo con los problemas detectados resueltos."""
        prompt = PROMPT_CORREGIR.format(
            objetivo=objetivo,
            restricciones=restricciones.a_texto(),
            plan=plan.model_dump_json(indent=2),
            problemas="\n".join(f"- {p}" for p in problemas),
        )
        return self.cliente.estructurado(Plan, prompt, sistema=SISTEMA)
