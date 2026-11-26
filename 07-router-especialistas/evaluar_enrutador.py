"""Evalúa el enrutador como un clasificador: exactitud sobre casos etiquetados.

    python evaluar_enrutador.py              # umbral 0.6
    python evaluar_enrutador.py --umbral 0.8

Compara el destino efectivo (la ruta elegida, o general si la confianza no
alcanza el umbral) con la ruta esperada de `datos/casos_enrutador.json`.
"""

import argparse
import json
import sys
from pathlib import Path

CARPETA = Path(__file__).resolve().parent
sys.path.insert(0, str(CARPETA.parent))   # raíz del repositorio -> `import comun`
sys.path.insert(0, str(CARPETA))          # módulos del proyecto

from rich.table import Table  # noqa: E402

from comun import ClienteLLM, Traza, cargar_config  # noqa: E402
from enrutador import Enrutador  # noqa: E402
from equipo_fibrasur import BaseDatosFibraSur, crear_especialistas  # noqa: E402


def main() -> None:
    """Clasifica cada caso, imprime la tabla de resultados, la exactitud y los fallos."""
    parser = argparse.ArgumentParser(description="Exactitud del enrutador de FibraSur.")
    parser.add_argument("--umbral", type=float, default=0.6, help="Confianza mínima para derivar.")
    args = parser.parse_args()

    config = cargar_config(CARPETA)
    cliente = ClienteLLM(config)
    traza = Traza()
    bd = BaseDatosFibraSur(CARPETA / "datos", CARPETA / "salidas")
    catalogo = {n: e.descripcion for n, e in crear_especialistas(cliente, config, traza, bd).items()}
    enrutador = Enrutador(cliente, catalogo, umbral=args.umbral)
    casos = json.loads((CARPETA / "datos" / "casos_enrutador.json").read_text(encoding="utf-8"))

    traza.titulo(f"Evaluación del enrutador · {len(casos)} casos · {enrutador.modelo} · umbral {args.umbral}")
    tabla = Table()
    for columna in ("Mensaje", "Esperada", "Elegida", "Confianza", "Destino", "OK"):
        tabla.add_column(columna)

    fallos = []
    for caso in casos:
        ruta = enrutador.clasificar(caso["mensaje"])
        destino = ruta.especialista if enrutador.es_confiable(ruta) else "general"
        acierto = destino == caso["esperada"]
        if not acierto:
            fallos.append((caso, ruta, destino))
        tabla.add_row(caso["mensaje"], caso["esperada"], ruta.especialista, f"{ruta.confianza:.2f}",
                      destino, "sí" if acierto else "[red]NO[/red]")
    traza.consola.print(tabla)

    aciertos = len(casos) - len(fallos)
    traza.nota("Exactitud:", f"{aciertos}/{len(casos)} = {aciertos / len(casos):.0%}")
    for caso, ruta, destino in fallos:
        pista = f" (difícil: {caso['dificil']})" if "dificil" in caso else ""
        traza.nota("Fallo:", f"«{caso['mensaje']}» esperaba {caso['esperada']}, fue a {destino} "
                             f"· motivo: {ruta.motivo}{pista}", estilo="red")
    traza.uso(cliente.uso)


if __name__ == "__main__":
    main()
