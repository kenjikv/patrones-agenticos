"""Demo del patrón Human in the Loop: un agente de reembolsos que pide permiso por riesgo.

Ejemplos:
    python main.py                                  # pregunta por consola
    python main.py --decision rechazar --motivo "Falta la foto del daño"
    python main.py --decision editar:300 --motivo "Reembolso parcial acordado"
    python main.py --pedido P-1877                  # monto pequeño: notifica, no se detiene
    python main.py --pedido P-1502                  # fuera de plazo: no llega a pedir aprobación
    python main.py --pausar                         # se detiene, guarda el estado y termina
    python main.py --reanudar --decision aprobar    # otro proceso lo retoma
"""

import argparse
import sys
from datetime import date
from pathlib import Path

CARPETA = Path(__file__).resolve().parent
sys.path.insert(0, str(CARPETA.parent))  # raíz del repositorio -> `import comun`
sys.path.insert(0, str(CARPETA))  # módulos del proyecto

from rich.console import Console  # noqa: E402

from agente_reembolsos import AgenteReembolsos, Resultado  # noqa: E402
from auditoria import Auditoria  # noqa: E402
from comun import ClienteLLM, Traza, cargar_config  # noqa: E402
from herramientas_tienda import Tienda, crear_registro  # noqa: E402
from politica_aprobacion import PoliticaAprobacion  # noqa: E402
from puerta_humana import (  # noqa: E402
    Decision,
    PuertaConsola,
    PuertaDiferida,
    PuertaFija,
    PuertaHumana,
    panel_de_revision,
)
from punto_de_control import PuntoDeControl  # noqa: E402

SALIDAS = CARPETA / "salidas"
# Fecha fija de la demo, para que los plazos den lo mismo cualquier día que se ejecute.
FECHA_DEMO = date(2026, 11, 26)
UMBRAL_BS = 100

RECLAMOS = {
    "P-2031": "Mi pedido P-2031 llegó con la licuadora rota. Quiero que me devuelvan mi dinero.",
    "P-1877": "Mi pedido P-1877 llegó con los vasos rotos. Quiero que me devuelvan mi dinero.",
    "P-1502": "La plancha de mi pedido P-1502 dejó de calentar. Quiero que me devuelvan mi dinero.",
}


def leer_argumentos() -> argparse.Namespace:
    """Opciones de la línea de comandos."""
    p = argparse.ArgumentParser(description="Agente de reembolsos con humano en el circuito.")
    p.add_argument("--pedido", choices=RECLAMOS, default="P-2031", help="reclamo de ejemplo")
    p.add_argument("--mensaje", help="reclamo libre (reemplaza al del pedido elegido)")
    p.add_argument("--decision", help="aprobar | rechazar | editar:MONTO (responde sin teclado)")
    p.add_argument("--motivo", default="", help="motivo del rechazo o de la edición")
    p.add_argument("--revisor", default="supervisora de turno", help="quién decide (auditoría)")
    modo = p.add_mutually_exclusive_group()
    modo.add_argument("--pausar", action="store_true", help="guarda el estado y termina")
    modo.add_argument("--reanudar", action="store_true", help="continúa una conversación en pausa")
    args = p.parse_args()
    if args.pausar and args.decision:
        p.error("--pausar no lleva --decision: la decisión se da al reanudar.")
    return args


def elegir_puerta(args: argparse.Namespace) -> PuertaHumana:
    """Quién decide: una decisión fija, nadie por ahora (pausa) o una persona en consola."""
    if args.decision:
        decision = Decision.desde_texto(args.decision, args.motivo, f"{args.revisor} (--decision)")
        return PuertaFija(decision, mostrar=True)
    if args.pausar:
        return PuertaDiferida()
    return PuertaConsola(args.revisor)


def informar(resultado: Resultado, agente: AgenteReembolsos, consola: Console) -> None:
    """Explica cómo terminó la ejecución y dónde quedaron los archivos."""
    if resultado.estado == "en_espera":
        consola.print(panel_de_revision(resultado.pendiente, agente.contexto))
        consola.print(
            "[bold]El proceso termina aquí; la conversación quedó guardada.[/bold]\n"
            "Para decidir más tarde:  python main.py --reanudar --decision aprobar\n"
            "                         python main.py --reanudar --decision rechazar --motivo \"...\"\n"
            "                         python main.py --reanudar --decision editar:300 --motivo \"...\"\n"
            "                         python main.py --reanudar        (pregunta por consola)"
        )
    consola.print(f"[dim]Archivos en {SALIDAS}: reembolsos.jsonl, correos_enviados.md, auditoria.jsonl[/dim]")


def main() -> None:
    """Arma las piezas, atiende (o reanuda) un reclamo y muestra el resultado."""
    args = leer_argumentos()
    config = cargar_config(CARPETA)
    cliente = ClienteLLM(config)
    traza = Traza()
    consola = Console()
    punto = PuntoDeControl(SALIDAS / "pendiente.checkpoint.json")

    tienda = Tienda(CARPETA / "datos", SALIDAS, hoy=FECHA_DEMO)
    agente = AgenteReembolsos(
        cliente=cliente,
        registro=crear_registro(tienda),
        politica=PoliticaAprobacion(umbral_bs=UMBRAL_BS),
        puerta=elegir_puerta(args),
        auditoria=Auditoria(SALIDAS / "auditoria.jsonl"),
        traza=traza,
        punto_de_control=punto,
    )

    traza.titulo("Patrón 9 · Human in the Loop · agente de reembolsos (tienda ficticia)")
    if args.reanudar:
        if not punto.existe():
            raise SystemExit("No hay ninguna conversación en pausa. Primero: python main.py --pausar")
        resultado = agente.reanudar()
    else:
        if args.pausar and punto.existe():
            consola.print("[yellow]Había una conversación en pausa; se reemplaza por la nueva.[/yellow]")
        resultado = agente.atender(args.mensaje or RECLAMOS[args.pedido])

    informar(resultado, agente, consola)
    traza.uso(cliente.uso)


if __name__ == "__main__":
    main()
