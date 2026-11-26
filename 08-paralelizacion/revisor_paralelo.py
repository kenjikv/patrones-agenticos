"""Orquestador del patrón Paralelización: seccionar -> votar -> agregar.

El flujo completo se lee de corrido en `RevisorParalelo.revisar`:
1. Seccionamiento: cuatro revisores especializados trabajan a la vez.
2. Votación: tres jueces independientes deciden si se bloquea la fusión.
3. Agregación: el código une los resultados y una llamada corta redacta el informe.
"""

from __future__ import annotations

import time


from agregador import Agregador
from comun import Traza
from jurado import Jurado
from modelos_revision import Informe
from revisores import PanelRevisores


class RevisorParalelo:
    """Revisa un cambio de código combinando seccionamiento y votación en paralelo."""

    def __init__(self, panel: PanelRevisores, jurado: Jurado, agregador: Agregador, traza: Traza) -> None:
        self.panel = panel
        self.jurado = jurado
        self.agregador = agregador
        self.traza = traza

    async def revisar(self, codigo: str, en_serie: bool = False, nombre: str = "cambio") -> Informe:
        """Ejecuta las tres etapas y devuelve el informe con los tiempos medidos.

        Con `en_serie=True` hace exactamente las mismas llamadas, pero una tras otra.
        """
        modo = "en serie" if en_serie else "en paralelo"
        inicio = time.perf_counter()

        # 1. Seccionamiento: cada revisor mira una sola cosa.
        self.traza.seccion(f"1. Seccionamiento: {len(self.panel.revisores)} revisores {modo}")
        t = time.perf_counter()
        if en_serie:
            resultados = await self.panel.revisar_en_serie(codigo)
        else:
            resultados = await self.panel.revisar(codigo)
        segundos_revisores = time.perf_counter() - t
        for r in resultados:
            if r.error:
                self.traza.observacion(f"Revisor {r.nombre} falló: {r.error}", es_error=True)
            else:
                self.traza.nota(f"Revisor {r.nombre}:", f"{len(r.hallazgos)} hallazgos en {r.segundos:.1f} s")
                for h in r.hallazgos:
                    self.traza.observacion(h.resumen(), limite=160)
        self.traza.nota(
            "Etapa:",
            f"{segundos_revisores:.1f} s de reloj; sumadas, las revisiones tardaron "
            f"{sum(r.segundos for r in resultados):.1f} s",
            estilo="yellow",
        )

        # Se combinan antes de votar para que los jueces vean la lista sin duplicados.
        hallazgos = self.agregador.combinar(resultados)
        self.traza.nota("Agregador:", f"{sum(len(r.hallazgos) for r in resultados)} hallazgos "
                        f"-> {len(hallazgos)} tras quitar duplicados")

        # 2. Votación: la misma pregunta a varios jueces independientes.
        self.traza.seccion(f"2. Votación: {self.jurado.jueces} jueces {modo}")
        t = time.perf_counter()
        veredicto = await self.jurado.votar(codigo, hallazgos, en_serie=en_serie)
        segundos_jurado = time.perf_counter() - t
        for motivo in veredicto.motivos:
            self.traza.nota("Voto:", motivo, estilo="magenta")
        for error in veredicto.errores:
            self.traza.observacion(f"Juez sin voto: {error}", es_error=True)
        decision = "BLOQUEAR" if veredicto.bloquear else "FUSIONAR"
        self.traza.nota(
            "Mayoría:",
            f"{decision} ({veredicto.votos_a_favor} a favor de bloquear, "
            f"{veredicto.votos_en_contra} en contra) en {segundos_jurado:.1f} s",
            estilo="bold yellow",
        )

        # 3. Agregación: el informe final.
        self.traza.seccion("3. Agregador: informe")
        markdown = await self.agregador.redactar(hallazgos, veredicto, resultados, nombre)
        return Informe(
            resultados=resultados,
            hallazgos=hallazgos,
            veredicto=veredicto,
            markdown=markdown,
            segundos_revisores=segundos_revisores,
            segundos_jurado=segundos_jurado,
            segundos_totales=time.perf_counter() - inicio,
        )
