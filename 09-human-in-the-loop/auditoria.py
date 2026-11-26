"""Bitácora de auditoría: qué hizo el agente, con qué nivel de riesgo y quién lo autorizó."""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any


class Auditoria:
    """Agrega una línea JSON por evento a un archivo que nunca se reescribe."""

    def __init__(self, ruta_jsonl: str | Path) -> None:
        self.ruta = Path(ruta_jsonl)

    def registrar(self, evento: str, datos: dict[str, Any]) -> None:
        """Anota un evento (por ejemplo 'ejecutada', 'pausa' o 'decision') con fecha y hora."""
        linea = {"fecha_hora": datetime.now().isoformat(timespec="seconds"), "evento": evento}
        linea.update(datos)
        self.ruta.parent.mkdir(parents=True, exist_ok=True)
        with self.ruta.open("a", encoding="utf-8") as archivo:
            archivo.write(json.dumps(linea, ensure_ascii=False) + "\n")

    def leer(self) -> list[dict[str, Any]]:
        """Devuelve todos los eventos registrados, en orden."""
        if not self.ruta.exists():
            return []
        lineas = self.ruta.read_text(encoding="utf-8").splitlines()
        return [json.loads(linea) for linea in lineas if linea.strip()]
