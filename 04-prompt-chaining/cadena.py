"""Cadena de prompts genérica: eslabones en orden fijo con compuertas entre ellos.

No sabe nada de reuniones. Recibe una lista de pasos y los recorre: cada eslabón
lee el contexto (las salidas anteriores) y deja la suya; cada compuerta revisa
el contexto con código y decide si la cadena sigue o se detiene.
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from typing import Any, Callable

from comun import Traza

Contexto = dict[str, Any]


@dataclass
class Veredicto:
    """Respuesta de una compuerta: si se sigue, avisos para el usuario y el motivo de un corte."""

    continuar: bool
    avisos: list[str] = field(default_factory=list)
    motivo: str = ""


@dataclass
class Eslabon:
    """Un paso de la cadena: una función que lee el contexto y devuelve un valor.

    `modelo` solo se usa para el resumen final (qué modelo hizo cada paso).
    """

    nombre: str
    funcion: Callable[[Contexto], Any]
    modelo: str = "sin modelo"


@dataclass
class Compuerta:
    """Control programático entre eslabones: no llama al modelo, solo verifica."""

    nombre: str
    verificar: Callable[[Contexto], Veredicto]


@dataclass
class RegistroPaso:
    """Una fila del resumen: qué paso corrió, de qué tipo, con qué modelo y cuánto tardó."""

    nombre: str
    tipo: str
    modelo: str
    segundos: float


@dataclass
class ResultadoCadena:
    """Todo lo que dejó una ejecución: el contexto, los tiempos, los avisos y si terminó."""

    completada: bool
    contexto: Contexto
    registros: list[RegistroPaso]
    avisos: list[str]
    motivo_corte: str = ""

    @property
    def segundos_totales(self) -> float:
        """Suma de la duración de todos los pasos."""
        return sum(r.segundos for r in self.registros)


class Cadena:
    """Recorre los pasos en orden; la salida de cada eslabón queda en el contexto con su nombre."""

    def __init__(self, pasos: list[Eslabon | Compuerta], traza: Traza) -> None:
        self.pasos = pasos
        self.traza = traza

    def ejecutar(self, entrada: Any) -> ResultadoCadena:
        """Corre la cadena completa sobre `entrada` y se detiene si una compuerta lo pide."""
        contexto: Contexto = {"entrada": entrada}
        registros: list[RegistroPaso] = []
        avisos: list[str] = []

        for numero, paso in enumerate(self.pasos, start=1):
            inicio = time.perf_counter()

            if isinstance(paso, Compuerta):
                self.traza.seccion(f"{numero}. Compuerta: {paso.nombre}")
                veredicto = paso.verificar(contexto)
                segundos = time.perf_counter() - inicio
                registros.append(RegistroPaso(paso.nombre, "compuerta", "código", segundos))
                for aviso in veredicto.avisos:
                    self.traza.nota("Aviso:", aviso, estilo="yellow")
                avisos.extend(veredicto.avisos)
                if not veredicto.continuar:
                    self.traza.nota("Cadena detenida:", veredicto.motivo, estilo="red")
                    return ResultadoCadena(False, contexto, registros, avisos, veredicto.motivo)
                self.traza.nota("Compuerta superada.", f"({segundos * 1000:.1f} ms)", estilo="green")
                continue

            self.traza.seccion(f"{numero}. Eslabón: {paso.nombre}")
            contexto[paso.nombre] = paso.funcion(contexto)
            segundos = time.perf_counter() - inicio
            registros.append(RegistroPaso(paso.nombre, "eslabón", paso.modelo, segundos))
            self.traza.observacion(_vista_previa(contexto[paso.nombre]), limite=400)
            self.traza.nota("Duración:", f"{segundos:.1f} s con {paso.modelo}", estilo="blue")

        return ResultadoCadena(True, contexto, registros, avisos)


def _vista_previa(valor: Any) -> str:
    """Texto corto para la traza: el valor tal cual, o su JSON si es un objeto Pydantic."""
    if hasattr(valor, "model_dump"):
        return json.dumps(valor.model_dump(), ensure_ascii=False)
    return str(valor)
