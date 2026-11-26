"""Demo de CodeAct: un analista de datos que responde preguntas escribiendo pandas.

Uso:
    python main.py                       # pregunta de la demo
    python main.py "otra pregunta"       # tu propia pregunta sobre datos/ventas.csv
    python main.py --max-pasos 12 "..."  # más pasos para preguntas largas
"""

import sys
from pathlib import Path

CARPETA = Path(__file__).resolve().parent
sys.path.insert(0, str(CARPETA.parent))  # raíz del repositorio -> `import comun`
sys.path.insert(0, str(CARPETA))  # módulos del proyecto

import argparse  # noqa: E402
import time  # noqa: E402

from agente_codeact import AgenteCodeAct  # noqa: E402
from comun import ClienteLLM, Traza, cargar_config  # noqa: E402
from interprete import Interprete  # noqa: E402

PREGUNTA_DEMO = (
    "¿Qué sucursal creció más en ventas entre el primer y el segundo trimestre de 2026 "
    "y qué productos explican ese crecimiento? Genera un gráfico de barras y guarda el resultado."
)
SALIDAS = CARPETA / "salidas"
DATOS = CARPETA / "datos" / "ventas.csv"


def main() -> None:
    """Corre el agente sobre una pregunta y muestra respuesta, archivos generados y costo."""
    parser = argparse.ArgumentParser(description="Analista de datos con el patrón CodeAct.")
    parser.add_argument("pregunta", nargs="?", default=PREGUNTA_DEMO, help="pregunta de negocio")
    parser.add_argument("--max-pasos", type=int, default=8, help="tope de pasos del bucle")
    args = parser.parse_args()

    if not DATOS.exists():
        raise SystemExit("Falta datos/ventas.csv. Genéralo con: python datos/generar_ventas.py")

    config = cargar_config(CARPETA)
    cliente = ClienteLLM(config)
    traza = Traza()
    traza.titulo("CodeAct · Analista de datos", f"modelo: {config.modelo}")

    inicio = time.time()
    with Interprete(SALIDAS) as interprete:
        agente = AgenteCodeAct(cliente, interprete, traza, max_pasos=args.max_pasos)
        respuesta = agente.resolver(args.pregunta)

    traza.respuesta(respuesta)
    nuevos = sorted(p.name for p in SALIDAS.iterdir() if p.is_file() and p.stat().st_mtime >= inicio)
    traza.nota("Archivos generados en salidas/:", ", ".join(nuevos) or "ninguno")
    traza.nota("Acciones de código:", str(len(agente.acciones)))
    traza.uso(cliente.uso)


if __name__ == "__main__":
    main()
