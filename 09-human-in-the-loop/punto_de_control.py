"""Punto de control: guarda en disco una conversación detenida para retomarla después.

Es lo que vuelve duradera la pausa. El proceso puede terminar (o caerse) mientras
espera a la persona; al reanudar, el agente sigue exactamente donde quedó.

El detalle delicado: los bloques que devolvió el modelo (incluidos los `thinking`,
con su firma) deben volver a la API intactos. Por eso se guardan con
`model_dump(mode="json", exclude_none=True)` y se reenvían tal cual, como dicts.
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any

from puerta_humana import Llamada


def bloque_a_dict(bloque: Any) -> Any:
    """Convierte un bloque de contenido en un dict JSON sin perder campos."""
    if isinstance(bloque, dict):
        return bloque  # ya es serializable (tool_result o un bloque recargado)
    if hasattr(bloque, "model_dump"):
        return bloque.model_dump(mode="json", exclude_none=True)  # bloque real del SDK
    return dict(vars(bloque))  # bloque del doble de prueba (SimpleNamespace)


def mensajes_a_json(mensajes: list[dict]) -> list[dict]:
    """Serializa el historial completo, mensaje por mensaje y bloque por bloque."""
    serializados = []
    for mensaje in mensajes:
        contenido = mensaje["content"]
        if not isinstance(contenido, str):
            contenido = [bloque_a_dict(b) for b in contenido]
        serializados.append({"role": mensaje["role"], "content": contenido})
    return serializados


class PuntoDeControl:
    """Archivo JSON con todo lo necesario para continuar una conversación en pausa."""

    def __init__(self, ruta: str | Path) -> None:
        self.ruta = Path(ruta)

    def existe(self) -> bool:
        """Indica si hay una conversación esperando decisión."""
        return self.ruta.exists()

    def guardar(
        self,
        mensajes: list[dict],
        resultados_listos: list[dict],
        llamadas_pendientes: list[Llamada],
        contexto: dict[str, str],
    ) -> None:
        """Guarda el historial, los resultados ya obtenidos en este turno y lo pendiente.

        `resultados_listos` son los `tool_result` de las llamadas del mismo turno que
        ya se ejecutaron: al reanudar se envían junto con los demás en un solo mensaje.
        """
        estado = {
            "guardado_en": datetime.now().isoformat(timespec="seconds"),
            "mensajes": mensajes_a_json(mensajes),
            "resultados_listos": resultados_listos,
            "llamadas_pendientes": [vars(llamada) for llamada in llamadas_pendientes],
            "contexto": contexto,
        }
        self.ruta.parent.mkdir(parents=True, exist_ok=True)
        self.ruta.write_text(json.dumps(estado, ensure_ascii=False, indent=2), encoding="utf-8")

    def cargar(self) -> dict[str, Any]:
        """Lee el estado guardado y reconstruye las llamadas pendientes."""
        estado = json.loads(self.ruta.read_text(encoding="utf-8"))
        estado["llamadas_pendientes"] = [Llamada(**d) for d in estado["llamadas_pendientes"]]
        return estado

    def borrar(self) -> None:
        """Elimina el archivo una vez que la conversación siguió su curso."""
        self.ruta.unlink(missing_ok=True)
