"""Votación: varios jueces responden la misma pregunta por separado y decide la mayoría.

Todos los jueces reciben exactamente el mismo material y el mismo prompt. Lo
que los hace independientes es que cada uno es una llamada distinta que no ve
a las otras. El conteo lo hace el código, no el modelo.
"""

from __future__ import annotations

import asyncio
import time
from typing import Any

from modelos_revision import Hallazgo, Veredicto, Voto
from revisores import numerar_lineas

PREGUNTA = "¿Se debe bloquear la fusión de este cambio?"

PROMPT_JUEZ = """Eres juez en la revisión de un cambio de código antes de fusionarlo.
Bloquea si el cambio introduciría en producción un riesgo de seguridad, pérdida de datos
o un error de cálculo, o si su calidad haría difícil mantenerlo y probarlo.
No bloquees por detalles de estilo, mejoras opcionales o hallazgos menores.
Juzga el código tú mismo: los hallazgos de los revisores pueden exagerar o equivocarse."""


class Jurado:
    """Grupo de jueces independientes que votan si se bloquea la fusión."""

    def __init__(self, cliente: Any, jueces: int = 3, concurrencia: int = 3) -> None:
        self.cliente = cliente
        self.jueces = jueces
        self.limite = asyncio.Semaphore(concurrencia)

    async def votar(self, codigo: str, hallazgos: list[Hallazgo], en_serie: bool = False) -> Veredicto:
        """Hace la misma pregunta a cada juez y cuenta los votos por mayoría."""
        listado = "\n".join(f"- {h.resumen()}" for h in hallazgos) or "- (sin hallazgos)"
        material = (
            f"Cambio (con números de línea):\n\n```python\n{numerar_lineas(codigo)}\n```\n\n"
            f"Hallazgos de los revisores:\n{listado}\n\nPregunta: {PREGUNTA}"
        )

        if en_serie:
            valores = []
            for _ in range(self.jueces):
                try:
                    valores.append(await self._un_voto(material))
                except Exception as error:
                    valores.append(error)
        else:
            valores = await asyncio.gather(
                *(self._un_voto(material) for _ in range(self.jueces)), return_exceptions=True
            )
        return self.contar(valores)

    async def _un_voto(self, material: str) -> tuple[Voto, float]:
        """Pide un voto a un juez y mide cuánto tardó."""
        async with self.limite:
            inicio = time.perf_counter()
            voto = await self.cliente.aestructurado(
                Voto, material, sistema=PROMPT_JUEZ, modelo=self.cliente.config.modelo_rapido
            )
            return voto, time.perf_counter() - inicio

    @staticmethod
    def contar(valores: list[tuple[Voto, float] | BaseException]) -> Veredicto:
        """Cuenta la mayoría. Ante empate o si ningún juez respondió, se bloquea por prudencia."""
        votos = [v for v in valores if not isinstance(v, BaseException)]
        errores = [f"{type(v).__name__}: {v}" for v in valores if isinstance(v, BaseException)]
        a_favor = sum(1 for voto, _ in votos if voto.bloquear)
        en_contra = len(votos) - a_favor
        return Veredicto(
            bloquear=a_favor >= en_contra,
            votos_a_favor=a_favor,
            votos_en_contra=en_contra,
            motivos=[("Bloquear: " if voto.bloquear else "Fusionar: ") + voto.motivo for voto, _ in votos],
            segundos_por_juez=[segundos for _, segundos in votos],
            errores=errores,
        )
