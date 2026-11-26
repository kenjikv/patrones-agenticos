"""Prompt Chaining: de la transcripción de una reunión a la minuta y el correo de seguimiento.

Uso:
    python main.py                                        # cadena completa sobre datos/reunion.txt
    python main.py --tono formal                          # mismo caso, correo formal
    python main.py --archivo datos/reunion_sin_acuerdos.txt   # la compuerta corta la cadena
    python main.py --un-solo-prompt                       # contraste: todo en una llamada
"""

import sys
from pathlib import Path

CARPETA = Path(__file__).resolve().parent
sys.path.insert(0, str(CARPETA.parent))   # raíz del repositorio -> `import comun`
sys.path.insert(0, str(CARPETA))          # módulos del proyecto

import argparse
import time

from rich.table import Table

from cadena import ResultadoCadena
from comun import ClienteLLM, Traza, cargar_config
from pasos_reunion import TONOS, construir_cadena, un_solo_prompt

SALIDAS = CARPETA / "salidas"
ARCHIVO_POR_DEFECTO = CARPETA / "datos" / "reunion.txt"


def leer_argumentos() -> argparse.Namespace:
    """Opciones de la línea de comandos."""
    parser = argparse.ArgumentParser(description="Prompt Chaining: de la reunión al seguimiento.")
    parser.add_argument("--archivo", type=Path, default=ARCHIVO_POR_DEFECTO,
                        help="Transcripción de la reunión (texto plano).")
    parser.add_argument("--tono", choices=list(TONOS), default="cercano",
                        help="Tono del correo de seguimiento.")
    parser.add_argument("--un-solo-prompt", action="store_true",
                        help="Hace todo en una sola llamada, para comparar con la cadena.")
    return parser.parse_args()


def leer_transcripcion(ruta: Path) -> str:
    """Lee el archivo, buscándolo también relativo a la carpeta del proyecto."""
    if not ruta.exists() and (CARPETA / ruta).exists():
        ruta = CARPETA / ruta
    return ruta.read_text(encoding="utf-8")


def correr_cadena(cliente: ClienteLLM, traza: Traza, transcripcion: str, tono: str) -> None:
    """Ejecuta la cadena, guarda cada resultado en salidas/ y muestra el resumen."""
    cadena = construir_cadena(cliente, tono, traza)
    resultado = cadena.ejecutar(transcripcion)
    guardados = guardar(resultado)
    mostrar_resumen(traza, resultado)

    if resultado.completada:
        traza.respuesta(resultado.contexto["redactar_correo"], "Correo de seguimiento (ES)")
        traza.respuesta(resultado.contexto["traducir_correo"], "Follow-up email (EN)")
    traza.nota("Guardado en salidas/:", ", ".join(guardados))


def guardar(resultado: ResultadoCadena) -> list[str]:
    """Escribe en salidas/ lo que haya producido cada eslabón y devuelve los nombres."""
    SALIDAS.mkdir(exist_ok=True)
    archivos = {
        "extraer_hechos": "hechos.json",
        "redactar_minuta": "minuta.md",
        "redactar_correo": "correo_es.md",
        "traducir_correo": "correo_en.md",
    }
    guardados = []
    for eslabon, nombre in archivos.items():
        if eslabon not in resultado.contexto:
            continue
        valor = resultado.contexto[eslabon]
        texto = valor.model_dump_json(indent=2) if hasattr(valor, "model_dump_json") else valor
        (SALIDAS / nombre).write_text(texto + "\n", encoding="utf-8")
        guardados.append(nombre)
    return guardados


def mostrar_resumen(traza: Traza, resultado: ResultadoCadena) -> None:
    """Tabla final: cada paso con su tipo, el modelo que lo hizo y los segundos que tardó."""
    traza.seccion("Resumen de la cadena")
    tabla = Table()
    for columna in ("Paso", "Tipo", "Modelo", "Segundos"):
        tabla.add_column(columna, justify="right" if columna == "Segundos" else "left")
    for registro in resultado.registros:
        tabla.add_row(registro.nombre, registro.tipo, registro.modelo, f"{registro.segundos:.2f}")
    tabla.add_row("[bold]total[/bold]", "", "", f"[bold]{resultado.segundos_totales:.2f}[/bold]")
    traza.consola.print(tabla)
    estado = "completa" if resultado.completada else "detenida por una compuerta"
    traza.nota("Cadena:", f"{estado} · {len(resultado.avisos)} avisos")


def correr_un_solo_prompt(cliente: ClienteLLM, traza: Traza, transcripcion: str, tono: str) -> None:
    """Contraste: una sola llamada hace todo; se guarda en salidas/un_solo_prompt.md."""
    traza.seccion("Una sola llamada: minuta + tareas + correo ES/EN")
    inicio = time.perf_counter()
    texto = un_solo_prompt(cliente, transcripcion, tono)
    segundos = time.perf_counter() - inicio
    SALIDAS.mkdir(exist_ok=True)
    (SALIDAS / "un_solo_prompt.md").write_text(texto + "\n", encoding="utf-8")
    traza.respuesta(texto, "Resultado de una sola llamada")
    traza.nota("Duración:", f"{segundos:.1f} s con {cliente.config.modelo}")
    traza.nota("Guardado en:", "salidas/un_solo_prompt.md")


def main() -> None:
    """Punto de entrada: corre la cadena (o la versión de una sola llamada) y muestra el uso."""
    argumentos = leer_argumentos()
    config = cargar_config(CARPETA)
    cliente = ClienteLLM(config)
    traza = Traza()
    transcripcion = leer_transcripcion(argumentos.archivo)

    modo = "una sola llamada" if argumentos.un_solo_prompt else "cadena de prompts"
    traza.titulo("Patrón 4 · Prompt Chaining", f"De la reunión al seguimiento · {modo}")
    traza.entrada(
        f"{argumentos.archivo.name} ({len(transcripcion.splitlines())} líneas), "
        f"correo en tono {argumentos.tono}"
    )

    if argumentos.un_solo_prompt:
        correr_un_solo_prompt(cliente, traza, transcripcion, argumentos.tono)
    else:
        correr_cadena(cliente, traza, transcripcion, argumentos.tono)
    traza.uso(cliente.uso)


if __name__ == "__main__":
    main()
