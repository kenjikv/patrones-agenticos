"""Pruebas sin red del patrón Planning: validador, cronograma y ciclo proponer/corregir."""

import pytest

from agente_planificador import AgentePlanificador
from comun import Traza
from comun.pruebas import ClienteGuion
from cronograma import Cronograma, PlanSinOrden
from modelos_plan import Persona, Plan, Restricciones, Tarea
from validador_plan import ValidadorPlan

RESTRICCIONES = Restricciones(
    plazo_dias=10,
    presupuesto_bs=1000,
    equipo=[Persona(nombre="Ana", rol="desarrollo"), Persona(nombre="Luis", rol="diseño"),
            Persona(nombre="Marta", rol="logística")],
)


def tarea(id_, dias, deps=(), responsable="Ana", costo=100.0) -> Tarea:
    return Tarea(id=id_, titulo=f"Tarea {id_}", descripcion="-", duracion_dias=dias,
                 depende_de=list(deps), responsable=responsable, costo_bs=costo)


def plan_de(*tareas: Tarea) -> Plan:
    return Plan(resumen="Plan de prueba", tareas=list(tareas), supuestos=[])


def plan_valido() -> Plan:
    """Grafo conocido: T1(2) -> T2(3) -> T4(2) y T1 -> T3(1) -> T4. Ruta crítica T1, T2, T4 = 7 días."""
    return plan_de(
        tarea("T1", 2, responsable="Ana"),
        tarea("T2", 3, ["T1"], responsable="Luis"),
        tarea("T3", 1, ["T1"], responsable="Marta"),
        tarea("T4", 2, ["T2", "T3"], responsable="Ana"),
    )


# ---------------------------------------------------------------- cronograma
def test_cronograma_calcula_fechas_y_ruta_critica():
    c = Cronograma(plan_valido())
    assert c.inicio == {"T1": 0, "T2": 2, "T3": 2, "T4": 5}
    assert c.fin == {"T1": 2, "T2": 5, "T3": 3, "T4": 7}
    assert c.duracion_total == 7
    assert c.ruta_critica == ["T1", "T2", "T4"]
    assert c.holgura == {"T1": 0, "T2": 0, "T3": 2, "T4": 0}


def test_cronograma_rechaza_ciclos():
    with pytest.raises(PlanSinOrden):
        Cronograma(plan_de(tarea("T1", 1, ["T2"]), tarea("T2", 1, ["T1"])))


def test_markdown_incluye_tabla_y_gantt():
    from datetime import date

    md = Cronograma(plan_valido()).a_markdown(date(2026, 12, 1))
    assert "| T1 |" in md and "```mermaid" in md and "gantt" in md
    assert "crit, T2, 2026-12-03, 3d" in md


# ---------------------------------------------------------------- validador
def test_plan_valido_no_tiene_problemas():
    assert ValidadorPlan(RESTRICCIONES).revisar(plan_valido()) == []


def test_detecta_ciclo():
    plan = plan_de(tarea("T1", 1, ["T3"]), tarea("T2", 1, ["T1"]), tarea("T3", 1, ["T2"]))
    problemas = ValidadorPlan(RESTRICCIONES).revisar(plan)
    assert len(problemas) == 1 and "ciclo" in problemas[0]


def test_detecta_dependencia_inexistente():
    plan = plan_de(tarea("T1", 1), tarea("T2", 1, ["T9"]))
    assert ValidadorPlan(RESTRICCIONES).revisar(plan) == ["T2 depende de T9, que no existe en el plan."]


def test_detecta_ids_repetidos():
    problemas = ValidadorPlan(RESTRICCIONES).revisar(plan_de(tarea("T1", 1), tarea("T1", 2)))
    assert "Ids repetidos" in problemas[0]


def test_detecta_presupuesto_excedido():
    plan = plan_valido()
    plan.tareas[0].costo_bs = 900  # total = 900 + 300 = 1200 > 1000
    problemas = ValidadorPlan(RESTRICCIONES).revisar(plan)
    assert len(problemas) == 1 and "presupuesto" in problemas[0] and "T1" in problemas[0]


def test_detecta_plazo_excedido_y_nombra_la_ruta_critica():
    plan = plan_valido()
    plan.tareas[1].duracion_dias = 7  # T1(2) + T2(7) + T4(2) = 11 > 10
    problemas = ValidadorPlan(RESTRICCIONES).revisar(plan)
    assert len(problemas) == 1 and "11 días" in problemas[0] and "T1 → T2 → T4" in problemas[0]


def test_detecta_responsable_fuera_del_equipo():
    plan = plan_valido()
    plan.tareas[2].responsable = "Pedro"
    problemas = ValidadorPlan(RESTRICCIONES).revisar(plan)
    assert len(problemas) == 1 and "Pedro" in problemas[0]


def test_detecta_persona_con_dos_tareas_a_la_vez():
    plan = plan_valido()
    plan.tareas[2].responsable = "Luis"  # T2 (días 3-5) y T3 (día 3) son de Luis
    problemas = ValidadorPlan(RESTRICCIONES).revisar(plan)
    assert len(problemas) == 1 and "Luis tiene T2" in problemas[0]


# ---------------------------------------------------------------- ciclo del agente
def plan_que_falla() -> Plan:
    plan = plan_valido()
    plan.tareas[0].costo_bs = 5000
    return plan


def test_replanifica_cuando_el_primer_plan_falla():
    cliente = ClienteGuion([plan_que_falla().model_dump(), plan_valido().model_dump()])
    agente = AgentePlanificador(cliente, Traza(activa=False))

    resultado = agente.planificar("Objetivo de prueba", RESTRICCIONES)

    assert resultado.valido and resultado.problemas == [] and resultado.revisiones == 1
    assert [len(p) for p in resultado.historial] == [1, 0]
    # La segunda llamada es la corrección: lleva el plan anterior y el problema detectado.
    prompt_correccion = cliente.llamadas[1]["mensajes"]
    assert "presupuesto" in prompt_correccion and '"costo_bs": 5000.0' in prompt_correccion


def test_agota_revisiones_y_no_finge_que_es_valido():
    cliente = ClienteGuion([plan_que_falla().model_dump() for _ in range(3)])
    agente = AgentePlanificador(cliente, Traza(activa=False), max_revisiones=2)

    resultado = agente.planificar("Objetivo de prueba", RESTRICCIONES)

    assert not resultado.valido and resultado.problemas
    assert len(cliente.llamadas) == 3  # 1 propuesta + 2 correcciones
