"""Demo del patrón ReAct: un detective de incidentes investiga una caída del checkout.

Uso:
    python main.py                         # demo por defecto
    python main.py "otra pregunta"         # tu propia pregunta sobre los mismos datos
    python main.py --max-pasos 3           # ver qué pasa al alcanzar el tope
"""

import sys
from pathlib import Path

CARPETA = Path(__file__).resolve().parent
sys.path.insert(0, str(CARPETA.parent))  # raíz del repositorio -> `import comun`
sys.path.insert(0, str(CARPETA))  # módulos del proyecto

import argparse

from rich.table import Table

from agente_react import AgenteReAct, Resultado
from comun import ClienteLLM, Traza, cargar_config
from fuente_incidente import FuenteIncidente, crear_registro

PREGUNTA_DEMO = (
    "Desde las 14:22 los clientes reportan que el pago tarda mucho o falla. "
    "Encuentra la causa raíz y propón la corrección."
)


def tabla_de_pasos(resultado: Resultado) -> Table:
    """Resumen de una línea por paso: qué herramientas usó y si alguna falló."""
    tabla = Table(title="Resumen de pasos", show_lines=False)
    tabla.add_column("Paso", justify="right")
    tabla.add_column("Acciones")
    tabla.add_column("Errores", justify="right")
    for paso in resultado.pasos:
        acciones = ", ".join(
            f"{a['herramienta']}({', '.join(str(v) for v in a['entrada'].values())})" for a in paso.acciones
        )
        errores = sum(o["es_error"] for o in paso.observaciones)
        tabla.add_row(str(paso.numero), acciones, str(errores))
    return tabla


def guardar_bitacora(pregunta: str, resultado: Resultado, ruta: Path) -> None:
    """Escribe en Markdown la pregunta, cada paso (pensamiento, acción, observación) y la respuesta."""
    ruta.parent.mkdir(exist_ok=True)
    estado = "completa" if resultado.completa else "incompleta (tope de pasos)"
    partes = [f"# Bitácora ReAct\n\n**Pregunta:** {pregunta}\n\n**Investigación:** {estado}"]
    partes += [paso.a_markdown() for paso in resultado.pasos]
    partes.append(f"## Respuesta final\n\n{resultado.respuesta}")
    ruta.write_text("\n\n".join(partes) + "\n", encoding="utf-8")


def main() -> None:
    """Arma fuente, herramientas y agente; investiga y muestra el resultado."""
    parser = argparse.ArgumentParser(description="Detective de incidentes con el patrón ReAct.")
    parser.add_argument("pregunta", nargs="?", default=PREGUNTA_DEMO, help="Qué investigar.")
    parser.add_argument("--max-pasos", type=int, default=10, help="Tope de ciclos ReAct (por defecto 10).")
    args = parser.parse_args()

    config = cargar_config(CARPETA)
    cliente = ClienteLLM(config)
    traza = Traza()
    fuente = FuenteIncidente(CARPETA / "datos")
    agente = AgenteReAct(cliente, crear_registro(fuente), traza, max_pasos=args.max_pasos)

    traza.titulo("Patrón ReAct · Detective de incidentes", f"modelo {config.modelo}")
    resultado = agente.investigar(args.pregunta)

    traza.respuesta(resultado.respuesta, "Diagnóstico" if resultado.completa else "Diagnóstico incompleto")
    traza.consola.print(tabla_de_pasos(resultado))
    traza.uso(cliente.uso)

    ruta = CARPETA / "salidas" / "bitacora.md"
    guardar_bitacora(args.pregunta, resultado, ruta)
    traza.nota("📝 Bitácora:", str(ruta.relative_to(CARPETA)))


if __name__ == "__main__":
    main()
