"""Demo del patrón Planning: un planificador de proyectos que valida su propio plan.

    python main.py                                  # demo de la cafetería
    python main.py --plazo 12 --presupuesto 4000    # restricciones que obligan a replanificar
"""

import sys
from pathlib import Path

CARPETA = Path(__file__).resolve().parent
sys.path.insert(0, str(CARPETA.parent))  # raíz del repositorio -> `import comun`
sys.path.insert(0, str(CARPETA))  # módulos del proyecto

import argparse
import json
from datetime import date

from rich.table import Table

from agente_planificador import AgentePlanificador, ResultadoPlanificacion
from comun import ClienteLLM, Traza, cargar_config
from cronograma import Cronograma, PlanSinOrden
from modelos_plan import Persona, Restricciones, miles

OBJETIVO_DEMO = "Lanzar la tienda en línea de una cafetería de especialidad"
EQUIPO_DEMO = CARPETA / "datos" / "equipo.json"


def leer_argumentos() -> argparse.Namespace:
    """Opciones de la línea de comandos; sin argumentos corre la demo de la cafetería."""
    p = argparse.ArgumentParser(description="Planificador de proyectos (patrón Planning).")
    p.add_argument("--objetivo", default=OBJETIVO_DEMO, help="Qué se quiere lograr.")
    p.add_argument("--plazo", type=int, default=30, help="Plazo en días corridos.")
    p.add_argument("--presupuesto", type=float, default=15000, help="Presupuesto en Bs.")
    p.add_argument("--equipo", type=Path, default=EQUIPO_DEMO, help="JSON con [{nombre, rol}].")
    p.add_argument("--revisiones", type=int, default=3, help="Máximo de replanificaciones.")
    p.add_argument("--inicio", type=date.fromisoformat, default=date.today(),
                   help="Fecha de inicio para el diagrama de Gantt (AAAA-MM-DD).")
    return p.parse_args()


def tabla_del_plan(cronograma: Cronograma) -> Table:
    """Tabla de consola con el cronograma; las tareas críticas van en rojo."""
    tabla = Table(title="Plan de trabajo", show_lines=False)
    for columna in ("Id", "Tarea", "Responsable", "Depende de", "Días", "Inicio", "Fin", "Holgura", "Bs"):
        tabla.add_column(columna, justify="right" if columna in ("Días", "Holgura", "Bs") else "left")
    for id_tarea in cronograma.orden:
        t = cronograma.tareas[id_tarea]
        estilo = "bold red" if id_tarea in cronograma.ruta_critica else None
        tabla.add_row(
            t.id, t.titulo, t.responsable, ", ".join(t.depende_de) or "-", str(t.duracion_dias),
            f"día {cronograma.inicio[id_tarea] + 1}", f"día {cronograma.fin[id_tarea]}",
            str(cronograma.holgura[id_tarea]), miles(t.costo_bs), style=estilo,
        )
    return tabla


def documento(objetivo: str, restricciones: Restricciones, resultado: ResultadoPlanificacion,
              cronograma: Cronograma | None, inicio: date) -> str:
    """Arma `salidas/plan.md`: restricciones, estado de la validación, cronograma y supuestos."""
    plan = resultado.plan
    estado = "Válido: cumple todas las comprobaciones." if resultado.valido else (
        "**No válido.** Problemas pendientes:\n\n" + "\n".join(f"- {p}" for p in resultado.problemas))
    versiones = "\n".join(f"- Versión {i + 1}: {len(p)} problemas" for i, p in enumerate(resultado.historial))
    partes = [
        f"# Plan: {objetivo}", restricciones.a_texto(), f"## Resumen\n\n{plan.resumen}",
        f"## Validación\n\n{estado}\n\n{versiones}",
    ]
    if cronograma is not None:
        partes.append(f"## Cronograma\n\nDuración total: {cronograma.duracion_total} días · "
                      f"costo: Bs {miles(plan.costo_total())} · ruta crítica: "
                      f"{' → '.join(cronograma.ruta_critica)}\n\n{cronograma.a_markdown(inicio)}")
    detalle = "\n".join(f"- **{t.id} {t.titulo}**: {t.descripcion}" for t in plan.tareas)
    partes.append(f"## Tareas\n\n{detalle}")
    partes.append("## Supuestos\n\n" + "\n".join(f"- {s}" for s in plan.supuestos))
    return "\n\n".join(partes) + "\n"


def main() -> None:
    """Planifica el objetivo, muestra el plan y la ruta crítica, y guarda el documento."""
    args = leer_argumentos()
    equipo = [Persona(**p) for p in json.loads(args.equipo.read_text(encoding="utf-8"))]
    restricciones = Restricciones(plazo_dias=args.plazo, presupuesto_bs=args.presupuesto, equipo=equipo)

    traza = Traza()
    cliente = ClienteLLM(cargar_config(CARPETA))
    traza.titulo("Patrón Planning", "planificador de proyectos")
    traza.entrada(f"{args.objetivo}\n{restricciones.a_texto()}")

    agente = AgentePlanificador(cliente, traza, max_revisiones=args.revisiones)
    resultado = agente.planificar(args.objetivo, restricciones)

    traza.seccion("Resultado")
    try:
        cronograma = Cronograma(resultado.plan)
        traza.consola.print(tabla_del_plan(cronograma))
        traza.nota("Ruta crítica:", f"{' → '.join(cronograma.ruta_critica)} "
                   f"({cronograma.duracion_total} de {args.plazo} días)", "red")
    except PlanSinOrden as error:
        cronograma = None
        traza.nota("Sin cronograma:", str(error), "red")
    traza.nota("Costo:", f"Bs {miles(resultado.plan.costo_total())} de {miles(args.presupuesto)}")
    estado = "válido" if resultado.valido else f"NO válido ({len(resultado.problemas)} problemas pendientes)"
    traza.nota("Estado:", f"{estado} · replanificaciones: {resultado.revisiones}")

    salida = CARPETA / "salidas" / "plan.md"
    salida.parent.mkdir(exist_ok=True)
    salida.write_text(documento(args.objetivo, restricciones, resultado, cronograma, args.inicio), encoding="utf-8")
    traza.nota("Guardado:", str(salida.relative_to(CARPETA)))
    traza.uso(cliente.uso)


if __name__ == "__main__":
    main()
