"""Herramientas de la tienda (ficticia): leer pedidos y política, escribir correos y reembolsos.

Nada sale de la computadora: el "correo" y el "reembolso" solo agregan líneas a
archivos de `salidas/`. Aun así, `emitir_reembolso` valida el monto en código:
es una segunda barrera, independiente de la aprobación humana.
"""

from __future__ import annotations

import json
from datetime import date, datetime
from pathlib import Path
from typing import Any

from comun import Herramienta, RegistroHerramientas


class Tienda:
    """Datos de pedidos y política (lectura) y registros de correos y reembolsos (escritura)."""

    def __init__(
        self, carpeta_datos: str | Path, carpeta_salidas: str | Path, hoy: date | None = None
    ) -> None:
        carpeta_datos = Path(carpeta_datos)
        self.pedidos: dict[str, dict] = json.loads(
            (carpeta_datos / "pedidos.json").read_text(encoding="utf-8")
        )
        self.politica: dict[str, str] = json.loads(
            (carpeta_datos / "politica_devoluciones.json").read_text(encoding="utf-8")
        )
        self.salidas = Path(carpeta_salidas)
        self.hoy = hoy or date.today()

    def _pedido(self, id_pedido: str) -> dict:
        """Devuelve el pedido o lanza un error que el modelo podrá leer."""
        if id_pedido not in self.pedidos:
            raise ValueError(f"No existe el pedido {id_pedido}.")
        return self.pedidos[id_pedido]

    def buscar_pedido(self, id_pedido: str) -> dict[str, Any]:
        """Datos del pedido y los días transcurridos desde la entrega (el modelo no calcula fechas)."""
        pedido = dict(self._pedido(id_pedido))
        entrega = date.fromisoformat(pedido["fecha_entrega"])
        pedido["dias_desde_entrega"] = (self.hoy - entrega).days
        return pedido

    def consultar_politica(self, tema: str) -> str:
        """Texto de la política de devoluciones sobre un tema, o la política completa."""
        if tema in self.politica:
            return self.politica[tema]
        return "\n".join(f"{clave.upper()}: {texto}" for clave, texto in self.politica.items())

    def enviar_correo(self, id_pedido: str, asunto: str, cuerpo: str) -> str:
        """Simula el envío: agrega el correo a `salidas/correos_enviados.md`."""
        cliente = self._pedido(id_pedido)["cliente"]
        momento = datetime.now().isoformat(timespec="seconds")
        texto = f"## {asunto}\n\nPara: {cliente['correo']} · Pedido {id_pedido} · {momento}\n\n{cuerpo}\n\n---\n\n"
        self._agregar("correos_enviados.md", texto)
        return f"Correo enviado a {cliente['correo']}."

    def emitir_reembolso(self, id_pedido: str, monto_bs: float, motivo: str) -> str:
        """Simula el reembolso: agrega una línea a `salidas/reembolsos.jsonl` tras validar el monto."""
        total = self._pedido(id_pedido)["total_bs"]
        if monto_bs <= 0:
            raise ValueError("El monto debe ser mayor que cero.")
        if monto_bs > total:
            raise ValueError(f"El monto (Bs {monto_bs}) supera el total del pedido (Bs {total}).")
        registro = {
            "fecha_hora": datetime.now().isoformat(timespec="seconds"),
            "id_pedido": id_pedido,
            "monto_bs": monto_bs,
            "motivo": motivo,
        }
        self._agregar("reembolsos.jsonl", json.dumps(registro, ensure_ascii=False) + "\n")
        return f"Reembolso de Bs {monto_bs:g} emitido para {id_pedido}; se acredita en 3 a 5 días hábiles."

    def _agregar(self, nombre_archivo: str, texto: str) -> None:
        """Agrega texto al final de un archivo de `salidas/`."""
        self.salidas.mkdir(parents=True, exist_ok=True)
        with (self.salidas / nombre_archivo).open("a", encoding="utf-8") as archivo:
            archivo.write(texto)


def crear_registro(tienda: Tienda) -> RegistroHerramientas:
    """Describe las cuatro herramientas para el modelo y las conecta con la tienda."""
    id_pedido = {"type": "string", "description": "Código del pedido, por ejemplo P-2031."}
    return RegistroHerramientas([
        Herramienta(
            "buscar_pedido",
            "Devuelve cliente, productos, total en Bs, fecha de entrega y días desde la entrega.",
            tienda.buscar_pedido,
            {"id_pedido": id_pedido},
        ),
        Herramienta(
            "consultar_politica",
            "Devuelve la política de devoluciones de la tienda sobre un tema.",
            tienda.consultar_politica,
            {"tema": {
                "type": "string",
                "enum": [*tienda.politica, "todo"],
                "description": "Tema de la política; 'todo' devuelve la política completa.",
            }},
        ),
        Herramienta(
            "enviar_correo",
            "Envía un correo al cliente del pedido.",
            tienda.enviar_correo,
            {
                "id_pedido": id_pedido,
                "asunto": {"type": "string"},
                "cuerpo": {"type": "string", "description": "Texto del correo, en español."},
            },
        ),
        Herramienta(
            "emitir_reembolso",
            "Devuelve dinero al cliente por el medio de pago original. Los montos altos "
            "los revisa una persona antes de ejecutarse.",
            tienda.emitir_reembolso,
            {
                "id_pedido": id_pedido,
                "monto_bs": {"type": "number", "description": "Monto a devolver, en bolivianos."},
                "motivo": {"type": "string", "description": "Razón del reembolso, en una frase."},
            },
        ),
    ])
