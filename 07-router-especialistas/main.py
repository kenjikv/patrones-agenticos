"""Demo del patrón Router & Specialists: la mesa de ayuda de FibraSur.

    python main.py                                  # tanda de 5 mensajes de C-1042
    python main.py "mensaje" --cliente C-1042       # un solo mensaje
"""

import argparse
import sys
from pathlib import Path

CARPETA = Path(__file__).resolve().parent
sys.path.insert(0, str(CARPETA.parent))   # raíz del repositorio -> `import comun`
sys.path.insert(0, str(CARPETA))          # módulos del proyecto

from rich.table import Table  # noqa: E402

from comun import ClienteLLM, Traza, cargar_config  # noqa: E402
from enrutador import Enrutador  # noqa: E402
from equipo_fibrasur import BaseDatosFibraSur, crear_especialistas  # noqa: E402
from mesa_de_ayuda import Atencion, MesaDeAyuda  # noqa: E402

TANDA_DEMO = [
    "Este mes me cobraron dos veces el servicio",
    "Desde ayer el internet se corta cada 10 minutos",
    "¿Cuánto me costaría subir al plan de 300 megas?",
    "¿Hasta qué hora atienden los sábados?",
    "Tengo un problema",
]


def imprimir_resumen(traza: Traza, atenciones: list[Atencion]) -> None:
    """Tabla final: una fila por mensaje con ruta, confianza, modelo, llamadas y costo."""
    tabla = Table(title="Resumen de la tanda")
    for columna in ("Mensaje", "Ruta", "Confianza", "Modelo", "Llamadas", "Costo USD"):
        tabla.add_column(columna)
    for a in atenciones:
        ruta = "general (aclarar)" if a.aclaracion else a.especialista
        tabla.add_row(a.mensaje, ruta, f"{a.ruta.confianza:.2f}", a.modelo,
                      str(a.llamadas), f"{a.costo_total:.4f}")
    traza.consola.print(tabla)

    costo_enrutador = sum(a.costo_enrutador for a in atenciones)
    costo_total = sum(a.costo_total for a in atenciones) or 1.0
    traza.nota(
        "Enrutador:",
        f"{len(atenciones)} llamadas · ${costo_enrutador:.4f} USD "
        f"({costo_enrutador / costo_total:.0%} del costo total)",
    )


def main() -> None:
    """Arma la mesa de ayuda y atiende la tanda de demo o un mensaje suelto."""
    parser = argparse.ArgumentParser(description="Mesa de ayuda de FibraSur (enrutador y especialistas).")
    parser.add_argument("mensaje", nargs="?", help="Mensaje del cliente. Sin él, corre la tanda de demo.")
    parser.add_argument("--cliente", default="C-1042", help="Id del cliente (C-1042, C-2077 o C-3310).")
    parser.add_argument("--umbral", type=float, default=0.6, help="Confianza mínima para derivar.")
    args = parser.parse_args()

    config = cargar_config(CARPETA)
    cliente = ClienteLLM(config)
    traza = Traza()
    bd = BaseDatosFibraSur(CARPETA / "datos", CARPETA / "salidas")

    especialistas = crear_especialistas(cliente, config, traza, bd)
    catalogo = {nombre: e.descripcion for nombre, e in especialistas.items()}
    mesa = MesaDeAyuda(Enrutador(cliente, catalogo, umbral=args.umbral), especialistas, traza)

    mensajes = [args.mensaje] if args.mensaje else TANDA_DEMO
    traza.titulo("Router & Specialists · mesa de ayuda de FibraSur", f"cliente {args.cliente}")
    atenciones = []
    for i, mensaje in enumerate(mensajes, start=1):
        traza.seccion(f"Mensaje {i} de {len(mensajes)}")
        atenciones.append(mesa.atender(mensaje, args.cliente))

    traza.seccion("Resumen")
    imprimir_resumen(traza, atenciones)
    traza.uso(cliente.uso)


if __name__ == "__main__":
    main()
