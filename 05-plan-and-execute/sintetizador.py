"""Sintetizador: arma el informe final solo con los hallazgos."""

from __future__ import annotations

from typing import Any

from comun import texto_de
from estado_plan import EstadoPlan

PROMPT_SINTESIS = """Redactas el informe final de una investigación. Usa solo los hallazgos \
que se te entregan, nunca tu conocimiento propio. Formato Markdown:
- Un título y un párrafo con la respuesta directa.
- El desarrollo que pida el objetivo (tablas incluidas, si las pide).
- Una sección «Qué no se pudo confirmar» con los datos que faltan o se contradicen, y las \
cifras que no son comparables (años o unidades distintas).
- Al final, «Fuentes»: los artículos que aparecen en los hallazgos, con su enlace tal cual.
Sé breve: menos de 500 palabras."""


class Sintetizador:
    """Modelo grande que convierte los hallazgos en un informe con fuentes."""

    def __init__(self, cliente: Any) -> None:
        self.cliente = cliente

    def redactar(self, estado: EstadoPlan) -> str:
        """Devuelve el informe en Markdown a partir del estado del plan."""
        sin_hacer = "\n".join(f"- {p.descripcion}" for p in estado.pendientes()) or "(ninguno)"
        mensaje = (
            f"Objetivo: {estado.objetivo}\n\n"
            f"Hallazgos:\n{estado.hallazgos()}\n\n"
            f"Pasos del plan que no se ejecutaron:\n{sin_hacer}"
        )
        return texto_de(self.cliente.completar(mensaje, sistema=PROMPT_SINTESIS))
