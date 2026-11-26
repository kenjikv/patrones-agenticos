"""Intérprete de Python para el agente: un proceso aparte que vive toda la sesión.

El agente CodeAct actúa escribiendo código; alguien tiene que ejecutarlo. Aquí lo
hace un proceso hijo (`trabajador_interprete.py`) con su propia carpeta de trabajo
y un tiempo límite por ejecución. Que sea un solo proceso persistente es lo que
permite que las variables de una acción sigan vivas en la siguiente.

Ojo: un proceso aparte NO es una caja fuerte. Lee la sección «Seguridad» del README.
"""

from __future__ import annotations

import json
import os
import queue
import subprocess
import sys
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import IO

TRABAJADOR = Path(__file__).resolve().parent / "trabajador_interprete.py"
TIEMPO_ARRANQUE = 60.0  # importar pandas y matplotlib la primera vez puede tardar
PALABRAS_SECRETAS = ("KEY", "TOKEN", "SECRET", "PASSWORD")


@dataclass
class ResultadoEjecucion:
    """Lo que pasó al ejecutar una acción de código: la observación del agente."""

    salida: str
    error: str | None
    duracion: float
    reiniciado: bool = False

    @property
    def ok(self) -> bool:
        """True si el código terminó sin lanzar una excepción."""
        return self.error is None

    def observacion(self) -> str:
        """Texto que recibe el modelo: lo impreso, el traceback y avisos útiles."""
        partes = [texto for texto in (self.salida, self.error) if texto]
        if not partes:
            partes.append("(El código se ejecutó sin imprimir nada. Usa print() para ver resultados.)")
        return "\n".join(partes).strip()


class Interprete:
    """Ejecuta código Python en un proceso hijo persistente, con tiempo límite."""

    def __init__(
        self, carpeta_trabajo: str | Path, tiempo_limite: float = 30.0, limite_salida: int = 4000
    ) -> None:
        self.carpeta_trabajo = Path(carpeta_trabajo)
        self.carpeta_trabajo.mkdir(parents=True, exist_ok=True)
        self.tiempo_limite = tiempo_limite
        self.limite_salida = limite_salida
        self._proceso: subprocess.Popen[str]
        self._respuestas: queue.Queue[dict | None]
        self._arrancar()

    # ------------------------------------------------------------------ #
    # API pública
    # ------------------------------------------------------------------ #
    def ejecutar(self, codigo: str) -> ResultadoEjecucion:
        """Ejecuta `codigo` en la sesión actual y devuelve salida, error y duración.

        Si supera el tiempo límite, mata el proceso, arranca uno nuevo y lo dice en
        el error: el estado anterior se pierde y el agente tiene que saberlo.
        """
        inicio = time.monotonic()
        self._proceso.stdin.write(json.dumps({"codigo": codigo}) + "\n")
        self._proceso.stdin.flush()
        try:
            respuesta = self._respuestas.get(timeout=self.tiempo_limite)
        except queue.Empty:
            self._reiniciar()
            aviso = (
                f"TimeoutError: la ejecución superó el límite de {self.tiempo_limite:g} s. "
                "El intérprete se reinició y se perdieron todas las variables: "
                "vuelve a cargar los datos antes de seguir."
            )
            return ResultadoEjecucion("", aviso, time.monotonic() - inicio, reiniciado=True)

        if respuesta is None:  # el proceso murió (os._exit, falta de memoria...)
            self._reiniciar()
            aviso = (
                "El proceso del intérprete terminó de forma inesperada y se reinició: "
                "se perdieron todas las variables."
            )
            return ResultadoEjecucion("", aviso, time.monotonic() - inicio, reiniciado=True)

        error = respuesta["error"]
        return ResultadoEjecucion(
            salida=self._recortar(respuesta["salida"]),
            error=self._recortar(error) if error else None,
            duracion=time.monotonic() - inicio,
        )

    def cerrar(self) -> None:
        """Termina el proceso hijo (cerrar su stdin hace que salga de su bucle)."""
        if self._proceso.poll() is None:
            self._proceso.stdin.close()
            try:
                self._proceso.wait(timeout=3)
            except subprocess.TimeoutExpired:
                self._proceso.kill()
                self._proceso.wait()

    def __enter__(self) -> Interprete:
        return self

    def __exit__(self, *_: object) -> None:
        self.cerrar()

    # ------------------------------------------------------------------ #
    # Ciclo de vida del proceso hijo
    # ------------------------------------------------------------------ #
    def _arrancar(self) -> None:
        """Lanza el trabajador en la carpeta de trabajo y espera a que diga «listo»."""
        # Higiene, no aislamiento: el código generado no hereda llaves por el entorno.
        entorno = {k: v for k, v in os.environ.items() if not any(p in k.upper() for p in PALABRAS_SECRETAS)}
        entorno["MPLBACKEND"] = "Agg"
        self._proceso = subprocess.Popen(
            [sys.executable, "-u", str(TRABAJADOR)],
            cwd=self.carpeta_trabajo,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            env=entorno,
        )
        # Un hilo lee las respuestas y las deja en una cola; así podemos esperar
        # con tiempo límite sin bloquearnos para siempre si el código se cuelga.
        self._respuestas = queue.Queue()
        threading.Thread(
            target=self._leer_respuestas, args=(self._proceso.stdout, self._respuestas), daemon=True
        ).start()
        if self._respuestas.get(timeout=TIEMPO_ARRANQUE) is None:
            raise RuntimeError("El trabajador del intérprete no pudo arrancar (revisa la consola).")

    def _reiniciar(self) -> None:
        """Mata el proceso actual (y con él su estado) y arranca uno limpio."""
        self._proceso.kill()
        self._proceso.wait()
        self._arrancar()

    @staticmethod
    def _leer_respuestas(flujo: IO[str], cola: queue.Queue) -> None:
        """Pasa cada línea JSON del trabajador a la cola; None significa que terminó."""
        for linea in flujo:
            cola.put(json.loads(linea))
        cola.put(None)

    def _recortar(self, texto: str) -> str:
        """Deja el principio y el final de una salida muy larga para no inundar el contexto."""
        if len(texto) <= self.limite_salida:
            return texto
        mitad = self.limite_salida // 2
        omitidos = len(texto) - 2 * mitad
        return f"{texto[:mitad]}\n[... {omitidos} caracteres omitidos ...]\n{texto[-mitad:]}"
