"""Política de aprobación: decide, con código y sin modelo, cuánto riesgo tiene cada acción.

Es la pieza central del patrón. Vive fuera del modelo: el agente propone acciones,
pero no puede saltarse ni "convencer" a esta clase, porque no hay prompt de por medio.
"""

from __future__ import annotations

from enum import Enum


class Nivel(Enum):
    """Los tres niveles de control. Solo el último detiene al agente."""

    AUTOMATICO = "automático"  # se ejecuta sin avisar (lecturas)
    NOTIFICAR = "notificar"  # se ejecuta y queda registrado para que alguien lo vea
    APROBAR = "aprobar"  # el agente se detiene hasta que una persona decida


HERRAMIENTAS_DE_LECTURA = {"buscar_pedido", "consultar_politica"}


class PoliticaAprobacion:
    """Asigna un nivel de riesgo a cada llamada a herramienta según reglas fijas."""

    def __init__(self, umbral_bs: float = 100.0) -> None:
        self.umbral_bs = umbral_bs
        # Pedidos cuyo reembolso ya rechazó una persona: cualquier nuevo intento
        # vuelve a revisión, aunque sea pequeño (evita "partir" el monto en trozos).
        self._pedidos_rechazados: set[str] = set()

    def evaluar(self, nombre_herramienta: str, entrada: dict) -> Nivel:
        """Devuelve el nivel de control que corresponde a esta llamada."""
        if nombre_herramienta in HERRAMIENTAS_DE_LECTURA:
            return Nivel.AUTOMATICO
        if nombre_herramienta == "enviar_correo":
            return Nivel.NOTIFICAR
        if nombre_herramienta == "emitir_reembolso":
            if entrada.get("id_pedido") in self._pedidos_rechazados:
                return Nivel.APROBAR
            monto = entrada.get("monto_bs")
            if not isinstance(monto, (int, float)) or monto > self.umbral_bs:
                return Nivel.APROBAR
            return Nivel.NOTIFICAR
        # Herramienta que la política no conoce: lo seguro es preguntar.
        return Nivel.APROBAR

    def recordar_rechazo(self, nombre_herramienta: str, entrada: dict) -> None:
        """Anota un rechazo humano para que el agente no lo esquive con otro intento."""
        if nombre_herramienta == "emitir_reembolso":
            self._pedidos_rechazados.add(str(entrada.get("id_pedido")))
