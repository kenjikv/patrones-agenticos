"""Demo del patrón Plan-and-Execute: un investigador que consulta Wikipedia.

Uso:
    python main.py                       # pregunta de ejemplo (litio en el Cono Sur)
    python main.py "otra pregunta"       # cualquier pregunta de investigación
    python main.py --max-pasos 4 "..."   # cambia el tope de pasos ejecutados
"""

import argparse
import sys
from pathlib import Path

CARPETA = Path(__file__).resolve().parent
sys.path.insert(0, str(CARPETA.parent))  # raíz del repositorio -> `import comun`
sys.path.insert(0, str(CARPETA))  # módulos del proyecto


from agente_plan_ejecucion import AgentePlanEjecucion  # noqa: E402
from comun import ClienteLLM, Traza, cargar_config  # noqa: E402
from ejecutor import Ejecutor  # noqa: E402
from herramientas_wikipedia import crear_registro_wikipedia  # noqa: E402
from planificador_pasos import Planificador  # noqa: E402
from sintetizador import Sintetizador  # noqa: E402

PREGUNTA_DEMO = (
    "Compara el litio en Bolivia, Chile y Argentina: reservas o recursos, producción actual "
    "y modelo de explotación (estatal o privado). Termina con una tabla comparativa."
)


def main() -> None:
    """Arma los cuatro roles, resuelve la pregunta y guarda el informe en salidas/."""
    parser = argparse.ArgumentParser(description="Investigador Plan-and-Execute con Wikipedia.")
    parser.add_argument("pregunta", nargs="*", help="Pregunta de investigación.")
    parser.add_argument("--max-pasos", type=int, default=8, help="Tope de pasos ejecutados.")
    args = parser.parse_args()
    objetivo = " ".join(args.pregunta) or PREGUNTA_DEMO

    config = cargar_config(CARPETA)
    cliente = ClienteLLM(config)
    traza = Traza()
    registro = crear_registro_wikipedia()

    agente = AgentePlanEjecucion(
        planificador=Planificador(cliente, registro),  # modelo grande
        ejecutor=Ejecutor(cliente, registro, traza),  # modelo rápido + herramientas
        sintetizador=Sintetizador(cliente),  # modelo grande
        traza=traza,
        max_pasos_totales=args.max_pasos,
    )

    traza.titulo(
        "Plan-and-Execute · Investigador con Wikipedia",
        f"planifica {config.modelo} · ejecuta {config.modelo_rapido}",
    )
    traza.entrada(objetivo)
    informe = agente.resolver(objetivo)

    traza.nota("Plan final:", "\n" + agente.estado.texto_plan())
    traza.respuesta(informe, titulo="Informe")

    salida = CARPETA / "salidas" / "informe.md"
    salida.parent.mkdir(exist_ok=True)
    salida.write_text(informe + "\n", encoding="utf-8")
    traza.nota("Informe guardado en", str(salida.relative_to(CARPETA)))

    traza.seccion("Uso por modelo")
    for modelo, llamadas in cliente.uso.por_modelo.items():
        traza.nota(f"{modelo}:", f"{llamadas} llamadas")
    traza.uso(cliente.uso)


if __name__ == "__main__":
    main()
