"""La puerta humana: el lugar donde una persona aprueba, rechaza o corrige una acción.

El agente no sabe quién está al otro lado. Puede ser alguien en la consola
(`PuertaConsola`), una decisión fijada de antemano para demos y pruebas
(`PuertaFija`) o nadie todavía (`PuertaDiferida`): en ese caso el agente guarda
su estado en disco y termina, y la decisión llega horas después.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

from rich.console import Console
from rich.markup import escape
from rich.panel import Panel

TIPOS_DE_DECISION = ("aprobar", "rechazar", "editar")


@dataclass
class Llamada:
    """Una llamada a herramienta propuesta por el modelo, en forma simple y serializable."""

    id: str
    nombre: str
    entrada: dict[str, Any]

    @classmethod
    def de_bloque(cls, bloque: Any) -> "Llamada":
        """Convierte un bloque `tool_use` de la API en una `Llamada`."""
        return cls(id=bloque.id, nombre=bloque.name, entrada=dict(bloque.input))


@dataclass
class Decision:
    """Lo que decidió la persona. En `editar`, `cambios` trae solo los campos corregidos."""

    tipo: str
    motivo: str = ""
    cambios: dict[str, Any] = field(default_factory=dict)
    revisor: str = "anónimo"

    def __post_init__(self) -> None:
        if self.tipo not in TIPOS_DE_DECISION:
            raise ValueError(f"Decisión desconocida: {self.tipo!r}. Usa {TIPOS_DE_DECISION}.")

    @classmethod
    def desde_texto(cls, texto: str, motivo: str = "", revisor: str = "anónimo") -> "Decision":
        """Interpreta `aprobar`, `rechazar` o `editar:300` (nuevo monto en Bs)."""
        tipo, _, valor = texto.strip().partition(":")
        if tipo == "editar" and not valor:
            raise ValueError("Para editar indica el nuevo monto, por ejemplo editar:300.")
        cambios = {"monto_bs": float(valor)} if tipo == "editar" else {}
        return cls(tipo=tipo, motivo=motivo, cambios=cambios, revisor=revisor)


class PuertaHumana:
    """Interfaz común: recibe la acción propuesta y su contexto, devuelve la decisión."""

    def pedir(self, llamada: Llamada, contexto: dict[str, str]) -> Decision | None:
        """Devuelve la decisión, o `None` si nadie puede decidir ahora (pausa duradera)."""
        raise NotImplementedError


class PuertaConsola(PuertaHumana):
    """Muestra la acción en la terminal y espera que una persona escriba su decisión."""

    def __init__(self, revisor: str) -> None:
        self.revisor = revisor
        self.consola = Console()

    def pedir(self, llamada: Llamada, contexto: dict[str, str]) -> Decision:
        """Presenta la acción con su contexto y pregunta hasta obtener una respuesta válida.

        Si la entrada se cierra sin respuesta, rechaza: ante la duda, lo seguro es no actuar.
        """
        self.consola.print(panel_de_revision(llamada, contexto))
        try:
            while True:
                opcion = input("[a]probar / [r]echazar / [e]ditar monto > ").strip().lower()
                if opcion in ("a", "aprobar"):
                    return Decision("aprobar", revisor=self.revisor)
                if opcion in ("r", "rechazar"):
                    motivo = input("Motivo del rechazo > ").strip() or "sin motivo"
                    return Decision("rechazar", motivo=motivo, revisor=self.revisor)
                if opcion in ("e", "editar") and "monto_bs" in llamada.entrada:
                    monto = self._pedir_monto()
                    motivo = input("Motivo del cambio > ").strip() or "sin motivo"
                    return Decision("editar", motivo, {"monto_bs": monto}, self.revisor)
                self.consola.print("[red]Opción no válida.[/red]")
        except EOFError:
            return Decision("rechazar", "nadie respondió en la consola", revisor="rechazo por defecto")

    def _pedir_monto(self) -> float:
        """Pregunta el nuevo monto hasta recibir un número."""
        while True:
            try:
                return float(input("Nuevo monto en Bs > ").replace(",", "."))
            except ValueError:
                self.consola.print("[red]Escribe solo el número, por ejemplo 300.[/red]")


class PuertaFija(PuertaHumana):
    """Devuelve siempre la misma decisión. Sirve para `--decision` y para las pruebas."""

    def __init__(self, decision: Decision, mostrar: bool = False) -> None:
        self.decision = decision
        self.mostrar = mostrar  # en demos, imprime lo que habría visto la persona
        self.consultas: list[Llamada] = []

    def pedir(self, llamada: Llamada, contexto: dict[str, str]) -> Decision:
        """Registra que se le consultó y responde con la decisión fijada."""
        self.consultas.append(llamada)
        if self.mostrar:
            Console().print(panel_de_revision(llamada, contexto))
        return self.decision


class PuertaDiferida(PuertaHumana):
    """Nadie está disponible ahora: le indica al agente que guarde su estado y se detenga."""

    def pedir(self, llamada: Llamada, contexto: dict[str, str]) -> None:
        """Siempre `None`: la decisión llegará más tarde, en otro proceso."""
        return None


def panel_de_revision(llamada: Llamada, contexto: dict[str, str]) -> Panel:
    """Arma el panel que ve la persona: qué quiere hacer el agente y con qué datos."""
    argumentos = json.dumps(llamada.entrada, ensure_ascii=False, indent=2)
    partes = [f"[bold]Acción propuesta:[/bold] {llamada.nombre}\n{escape(argumentos)}"]
    for titulo, texto in contexto.items():  # escape: el texto no debe leerse como estilo de rich
        partes.append(f"[bold]{escape(titulo)}[/bold]\n[dim]{escape(texto)}[/dim]")
    return Panel("\n\n".join(partes), title="Se requiere aprobación humana", border_style="red")
