"""Agregador: junta lo que produjeron las llamadas paralelas y arma el informe.

La parte mecánica (unir, quitar duplicados, ordenar, contar) es código común y
corriente: es exacta y no cuesta tokens. Al modelo solo se le pide lo que el
código no sabe hacer bien: un resumen breve en lenguaje natural.
"""

from __future__ import annotations

import unicodedata
from typing import Any

from comun import texto_de
from modelos_revision import Hallazgo, ResultadoRevisor, Veredicto

ORDEN_SEVERIDAD = {"critica": 0, "alta": 1, "media": 2, "baja": 3}

PROMPT_RESUMEN = """Escribe en español un resumen de 3 o 4 frases para el autor de un cambio
de código: la decisión del jurado, los dos o tres problemas más graves y qué arreglar primero.
Sin títulos ni viñetas; tono directo y respetuoso."""


def _palabras(titulo: str) -> set[str]:
    """Palabras significativas de un título, sin tildes ni mayúsculas, para comparar títulos."""
    sin_tildes = unicodedata.normalize("NFKD", titulo).encode("ascii", "ignore").decode()
    return {p for p in sin_tildes.lower().replace("-", " ").split() if len(p) > 3}


def _es_duplicado(a: Hallazgo, b: Hallazgo) -> bool:
    """Dos hallazgos son el mismo si están en la misma línea y sus títulos comparten la mitad de las palabras."""
    if a.linea != b.linea:
        return False
    pa, pb = _palabras(a.titulo), _palabras(b.titulo)
    return bool(pa and pb) and len(pa & pb) / len(pa | pb) >= 0.5


class Agregador:
    """Combina los hallazgos de los revisores y redacta el informe final en Markdown."""

    def __init__(self, cliente: Any) -> None:
        self.cliente = cliente

    def combinar(self, resultados: list[ResultadoRevisor]) -> list[Hallazgo]:
        """Une los hallazgos de todos los revisores, quita duplicados evidentes y ordena por severidad."""
        todos = [h for r in resultados for h in r.hallazgos]
        # Se recorren de más a menos grave: si hay duplicado, sobrevive el más severo.
        todos.sort(key=lambda h: (ORDEN_SEVERIDAD[h.severidad], h.linea))
        unicos: list[Hallazgo] = []
        for hallazgo in todos:
            if not any(_es_duplicado(hallazgo, visto) for visto in unicos):
                unicos.append(hallazgo)
        return unicos

    async def redactar(
        self,
        hallazgos: list[Hallazgo],
        veredicto: Veredicto,
        resultados: list[ResultadoRevisor],
        nombre: str = "cambio",
    ) -> str:
        """Arma el informe Markdown: decisión, votos, estado de cada revisor, hallazgos y un resumen."""
        decision = "BLOQUEAR la fusión" if veredicto.bloquear else "Se puede FUSIONAR"
        listado = "\n".join(f"- {h.resumen()}" for h in hallazgos[:8]) or "- (sin hallazgos)"
        respuesta = await self.cliente.acompletar(
            f"Decisión: {decision}\nVotos: {veredicto.motivos}\nHallazgos:\n{listado}",
            sistema=PROMPT_RESUMEN,
            modelo=self.cliente.config.modelo_rapido,
            esfuerzo="low",
            max_tokens=2000,
        )

        lineas = [
            f"# Revisión de `{nombre}`",
            "",
            f"**Decisión: {decision}** "
            f"({veredicto.votos_a_favor} votos a favor de bloquear, {veredicto.votos_en_contra} en contra)",
            "",
            texto_de(respuesta),
            "",
            "## Votos del jurado",
            *(f"- {motivo}" for motivo in veredicto.motivos),
            *(f"- Juez sin voto (falló): {error}" for error in veredicto.errores),
            "",
            "## Revisores",
            "| Revisor | Estado | Hallazgos | Segundos |",
            "|---|---|---|---|",
        ]
        for r in resultados:
            estado = f"falló: {r.error}" if r.error else "ok"
            lineas.append(f"| {r.nombre} | {estado} | {len(r.hallazgos)} | {r.segundos:.1f} |")

        lineas += ["", f"## Hallazgos ({len(hallazgos)}, sin duplicados)", ""]
        lineas += ["| Línea | Severidad | Hallazgo | Sugerencia |", "|---|---|---|---|"]
        for h in hallazgos:
            celdas = [str(h.linea), h.severidad, f"**{h.titulo}**. {h.explicacion}", h.sugerencia]
            # Una barra o un salto de línea dentro de una celda romperían la tabla Markdown.
            lineas.append("| " + " | ".join(c.replace("|", "\\|").replace("\n", " ") for c in celdas) + " |")
        return "\n".join(lineas) + "\n"
