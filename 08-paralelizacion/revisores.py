"""Seccionamiento: cuatro revisores especializados que miran el mismo código a la vez.

Cada revisor atiende una sola cosa (seguridad, rendimiento, legibilidad o
pruebas). Como las cuatro revisiones no dependen entre sí, el panel las lanza
juntas con `asyncio.gather` y espera a que terminen todas.
"""

from __future__ import annotations

import asyncio
import time
from typing import Any

from modelos_revision import Hallazgos, ResultadoRevisor

PROMPT_REVISOR = """Eres un revisor de código Python especializado en {nombre}.
Tu foco: {enfoque}
Revisa SOLO ese aspecto; los demás los cubren otros revisores.
Recorre el archivo completo, función por función, antes de responder.
Por cada defecto indica la línea, la severidad, qué está mal y cómo corregirlo.
Trabajo defensivo: describe el defecto y su corrección, nunca escribas un exploit.
Reporta cada defecto real de tu área (hasta 5, de más a menos grave); si no hay
ninguno, devuelve la lista vacía. Severidad: critica (daño grave seguro), alta, media o baja."""

ENFOQUES: dict[str, str] = {
    "seguridad": "inyección (SQL u otra), secretos escritos en el código, entradas sin validar, "
    "datos sensibles expuestos.",
    "rendimiento": "consultas dentro de bucles (N+1), trabajo repetido, E/S innecesaria, "
    "estructuras de datos o algoritmos ineficientes.",
    "legibilidad": "nombres confusos, funciones largas con varias responsabilidades, "
    "manejo de errores que oculta fallos, comentarios que no coinciden con el código.",
    "pruebas": "lógica sin pruebas, casos límite mal resueltos o sin cubrir; propone la prueba "
    "concreta que falta (entrada y resultado esperado).",
}


def numerar_lineas(codigo: str) -> str:
    """Antepone el número de línea a cada línea, para que los hallazgos señalen dónde está el defecto."""
    return "\n".join(f"{i:>4} | {linea}" for i, linea in enumerate(codigo.splitlines(), 1))


class Revisor:
    """Un revisor especializado: una llamada al modelo con su propio prompt y foco."""

    def __init__(self, nombre: str, enfoque: str, cliente: Any) -> None:
        self.nombre = nombre
        self.enfoque = enfoque
        self.cliente = cliente

    async def revisar(self, codigo: str) -> ResultadoRevisor:
        """Revisa el código desde su especialidad y mide cuánto tardó.

        No atrapa excepciones: decidir qué hacer si falla es tarea del panel.
        """
        inicio = time.perf_counter()
        respuesta = await self.cliente.aestructurado(
            Hallazgos,
            f"Cambio a revisar (con números de línea):\n\n```python\n{numerar_lineas(codigo)}\n```",
            sistema=PROMPT_REVISOR.format(nombre=self.nombre, enfoque=self.enfoque),
            esfuerzo="low",
        )
        return ResultadoRevisor(self.nombre, respuesta.hallazgos, time.perf_counter() - inicio)


class PanelRevisores:
    """Lanza a todos los revisores en paralelo (o en fila, para comparar tiempos)."""

    def __init__(self, revisores: list[Revisor], concurrencia: int = 4) -> None:
        self.revisores = revisores
        # El semáforo limita cuántas llamadas hay en vuelo a la vez (cuotas de la API).
        self.limite = asyncio.Semaphore(concurrencia)

    @classmethod
    def estandar(cls, cliente: Any, concurrencia: int = 4) -> PanelRevisores:
        """Panel con los cuatro revisores del caso: seguridad, rendimiento, legibilidad y pruebas."""
        revisores = [Revisor(nombre, enfoque, cliente) for nombre, enfoque in ENFOQUES.items()]
        return cls(revisores, concurrencia)

    async def revisar(self, codigo: str) -> list[ResultadoRevisor]:
        """Corre todas las revisiones a la vez; el fallo de una no tumba a las demás."""

        async def con_limite(revisor: Revisor) -> ResultadoRevisor:
            async with self.limite:
                return await revisor.revisar(codigo)

        # return_exceptions=True: una excepción vuelve como valor en su posición
        # en vez de cancelar el gather completo.
        valores = await asyncio.gather(
            *(con_limite(r) for r in self.revisores), return_exceptions=True
        )
        return [_a_resultado(r, v) for r, v in zip(self.revisores, valores)]

    async def revisar_en_serie(self, codigo: str) -> list[ResultadoRevisor]:
        """Las mismas revisiones, una tras otra: sirve para medir cuánto se gana en paralelo."""
        resultados = []
        for revisor in self.revisores:
            try:
                valor: ResultadoRevisor | BaseException = await revisor.revisar(codigo)
            except Exception as error:
                valor = error
            resultados.append(_a_resultado(revisor, valor))
        return resultados


def _a_resultado(revisor: Revisor, valor: ResultadoRevisor | BaseException) -> ResultadoRevisor:
    """Convierte una excepción en un resultado vacío que dice qué revisor falló y por qué."""
    if isinstance(valor, BaseException):
        return ResultadoRevisor(revisor.nombre, error=f"{type(valor).__name__}: {valor}")
    return valor
