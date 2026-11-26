"""Revisor de código en paralelo: demo del patrón Paralelización.

Uso:
    python main.py                      # revisa datos/cambio_pedidos.py en paralelo
    python main.py --secuencial         # las mismas llamadas, una tras otra
    python main.py --comparar           # corre ambos modos y muestra la aceleración
    python main.py --archivo datos/cambio_limpio.py
"""

import sys
from pathlib import Path

CARPETA = Path(__file__).resolve().parent
sys.path.insert(0, str(CARPETA.parent))   # raíz del repositorio -> `import comun`
sys.path.insert(0, str(CARPETA))          # módulos del proyecto

import argparse
import asyncio

from agregador import Agregador
from comun import ClienteLLM, Traza, cargar_config
from jurado import Jurado
from modelos_revision import Informe
from revisor_paralelo import RevisorParalelo
from revisores import PanelRevisores

ARCHIVO_POR_DEFECTO = CARPETA / "datos" / "cambio_pedidos.py"
SALIDA = CARPETA / "salidas" / "revision.md"


def mostrar_tiempos(traza: Traza, modo: str, informe: Informe) -> None:
    """Imprime el tiempo de reloj de una revisión frente a la suma de sus llamadas."""
    traza.nota(
        f"Tiempo ({modo}):",
        f"{informe.segundos_totales:.1f} s en total · revisores {informe.segundos_revisores:.1f} s · "
        f"jurado {informe.segundos_jurado:.1f} s · suma de las llamadas individuales "
        f"{informe.suma_individual:.1f} s",
        estilo="bold yellow",
    )


async def ejecutar(archivo: Path, secuencial: bool, comparar: bool) -> None:
    """Arma las piezas, corre la revisión en el modo pedido y guarda el informe."""
    traza = Traza()
    cliente = ClienteLLM(cargar_config(CARPETA))
    revisor = RevisorParalelo(
        panel=PanelRevisores.estandar(cliente, concurrencia=4),
        jurado=Jurado(cliente, jueces=3),
        agregador=Agregador(cliente),
        traza=traza,
    )
    codigo = archivo.read_text(encoding="utf-8")
    traza.titulo("Patrón Paralelización: revisor de código", f"{archivo.name} · {len(codigo.splitlines())} líneas")

    modos = [False, True] if comparar else [secuencial]
    informes: dict[bool, Informe] = {}
    for en_serie in modos:
        if comparar:
            traza.seccion("MODO " + ("EN SERIE" if en_serie else "EN PARALELO"))
        informes[en_serie] = await revisor.revisar(codigo, en_serie=en_serie, nombre=archivo.name)

    informe = informes[modos[0]]
    SALIDA.parent.mkdir(exist_ok=True)
    SALIDA.write_text(informe.markdown, encoding="utf-8")
    # En consola basta la cabecera: los hallazgos ya se vieron en la traza y están en el archivo.
    cabecera = informe.markdown.split("\n## Hallazgos")[0]
    traza.respuesta(cabecera, titulo=f"Informe (completo en {SALIDA.relative_to(CARPETA)})")

    traza.seccion("Velocidad")
    for en_serie, inf in informes.items():
        mostrar_tiempos(traza, "en serie" if en_serie else "en paralelo", inf)
    if comparar:
        paralelo, serie = informes[False].segundos_totales, informes[True].segundos_totales
        traza.nota("Aceleración:", f"{serie / paralelo:.1f}× ({serie:.1f} s en serie / {paralelo:.1f} s en paralelo)",
                   estilo="bold green")
        iguales = informes[False].veredicto.bloquear == informes[True].veredicto.bloquear
        traza.nota("Misma decisión en ambos modos:", "sí" if iguales else "no (los jueces no son deterministas)")
    traza.uso(cliente.uso)


def main() -> None:
    """Lee las opciones de la línea de comandos y lanza la revisión."""
    parser = argparse.ArgumentParser(description="Revisor de código en paralelo (seccionamiento + votación).")
    parser.add_argument("--archivo", type=Path, default=ARCHIVO_POR_DEFECTO, help="archivo a revisar")
    parser.add_argument("--secuencial", action="store_true", help="hace las mismas llamadas una tras otra")
    parser.add_argument("--comparar", action="store_true", help="corre en paralelo y en serie y compara")
    args = parser.parse_args()
    # Un solo asyncio.run: los semáforos se usan siempre dentro del mismo bucle de eventos.
    asyncio.run(ejecutar(args.archivo, args.secuencial, args.comparar))


if __name__ == "__main__":
    main()
