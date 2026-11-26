"""El enrutador: una llamada barata que clasifica el mensaje y elige especialista.

No responde al cliente ni usa herramientas; solo decide a quién derivar. Por eso
puede ir en el modelo rápido y se puede evaluar como cualquier clasificador.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

# Los nombres válidos de especialista. Al ser un Literal, la API de salidas
# estructuradas garantiza que el enrutador elige uno de estos y nada más.
NombreEspecialista = Literal["facturacion", "soporte", "ventas", "general"]

SISTEMA_ENRUTADOR = """Eres el enrutador de la mesa de ayuda de FibraSur, un proveedor de internet.
Lee el mensaje del cliente y elige el especialista que debe atenderlo. No respondas al cliente.

Especialistas:
{catalogo}

Reglas:
- motivo: la categoría detectada en pocas palabras (por ejemplo «cobro duplicado»).
- confianza: número entre 0 y 1. Usa menos de 0,5 si el mensaje no dice de qué trata
  (por ejemplo «tengo un problema» o «ayuda»).
- Elige general para saludos y preguntas sobre la empresa, no como comodín."""


class Ruta(BaseModel):
    """Decisión del enrutador: a quién derivar, con cuánta seguridad y por qué."""

    especialista: NombreEspecialista
    confianza: float = Field(description="Entre 0 y 1: qué tan claro es el tema del mensaje.")
    motivo: str = Field(description="Categoría detectada en pocas palabras.")


class Enrutador:
    """Clasifica cada mensaje con el modelo rápido leyendo las descripciones de los especialistas."""

    def __init__(
        self,
        cliente: Any,
        especialistas_disponibles: dict[str, str],
        umbral: float = 0.6,
    ) -> None:
        """Recibe el cliente LLM, el catálogo nombre -> descripción y el umbral de confianza."""
        self.cliente = cliente
        self.umbral = umbral
        self.modelo = cliente.config.modelo_rapido
        catalogo = "\n".join(f"- {nombre}: {desc}" for nombre, desc in especialistas_disponibles.items())
        self.sistema = SISTEMA_ENRUTADOR.format(catalogo=catalogo)

    def clasificar(self, mensaje: str) -> Ruta:
        """Devuelve la ruta elegida para un mensaje (una sola llamada estructurada)."""
        return self.cliente.estructurado(
            Ruta,
            f"Mensaje del cliente:\n{mensaje}",
            sistema=self.sistema,
            modelo=self.modelo,
            esfuerzo="low",
        )

    def es_confiable(self, ruta: Ruta) -> bool:
        """Dice si la confianza alcanza el umbral; si no, la mesa no debe adivinar."""
        return ruta.confianza >= self.umbral
