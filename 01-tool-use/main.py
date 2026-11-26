"""Demo del patrón Tool Use: un asistente de viaje con datos reales.

    python main.py                         # pregunta de ejemplo, con herramientas
    python main.py "¿Llueve en La Paz?"    # otra pregunta
    python main.py --sin-herramientas      # la misma pregunta, sin herramientas (contraste)
    python main.py --contrato              # muestra antes el JSON que recibe el modelo
"""

import sys
from pathlib import Path

CARPETA = Path(__file__).resolve().parent
sys.path.insert(0, str(CARPETA.parent))  # raíz del repositorio -> `import comun`
sys.path.insert(0, str(CARPETA))  # módulos del proyecto

import argparse
import json

from asistente_viaje import AsistenteViaje
from comun import ClienteLLM, RegistroHerramientas, Traza, cargar_config
from herramientas_viaje import crear_registro

PREGUNTA_DEMO = (
    "Viajo de Santa Cruz de la Sierra a Cusco del 3 al 6 de diciembre con 2.500 bolivianos. "
    "¿Qué clima me espera, cuánto es eso en soles y cuánto puedo gastar por día? "
    "¿Cae algún feriado en Perú en esas fechas?"
)


def leer_argumentos() -> argparse.Namespace:
    """Opciones de la línea de comandos."""
    analizador = argparse.ArgumentParser(description="Asistente de viaje con Tool Use.")
    analizador.add_argument("pregunta", nargs="?", default=PREGUNTA_DEMO, help="Pregunta de viaje.")
    analizador.add_argument(
        "--sin-herramientas",
        action="store_true",
        help="Responde sin herramientas, para comparar con la versión que sí las usa.",
    )
    analizador.add_argument(
        "--contrato",
        action="store_true",
        help="Imprime las definiciones de herramientas tal como las recibe el modelo.",
    )
    return analizador.parse_args()


def main() -> None:
    """Arma cliente, herramientas y asistente; responde la pregunta y muestra el costo."""
    argumentos = leer_argumentos()
    config = cargar_config(CARPETA)
    cliente = ClienteLLM(config)
    traza = Traza()

    registro = RegistroHerramientas([]) if argumentos.sin_herramientas else crear_registro()
    modo = "sin herramientas" if argumentos.sin_herramientas else ", ".join(registro.nombres())
    traza.titulo("Patrón 1 · Tool Use: asistente de viaje", config.modelo)
    traza.nota("Herramientas:", modo)

    if argumentos.contrato:
        traza.seccion("Contrato: lo que el modelo ve de cada herramienta")
        traza.codigo(json.dumps(registro.a_api(), ensure_ascii=False, indent=2), "json")

    asistente = AsistenteViaje(cliente, registro, traza)
    respuesta = asistente.responder(argumentos.pregunta)

    traza.respuesta(respuesta)
    traza.uso(cliente.uso)


if __name__ == "__main__":
    main()
