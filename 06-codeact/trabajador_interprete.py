"""Proceso trabajador del intérprete: ejecuta el código del agente y devuelve lo que pasó.

No se importa desde el resto del proyecto: lo lanza `Interprete` como proceso hijo.
Habla por stdin/stdout con un mensaje JSON por línea:

    petición:  {"codigo": "print(1 + 1)"}
    respuesta: {"salida": "2\\n", "error": null}

El espacio de nombres vive mientras vive el proceso, así que las variables de una
acción siguen disponibles en la siguiente (como las celdas de un cuaderno Jupyter).
"""

from __future__ import annotations

import ast
import contextlib
import io
import json
import linecache
import os
import traceback
from pathlib import Path
from typing import Any

import matplotlib

matplotlib.use("Agg")  # sin ventana: los gráficos solo se guardan en archivos

import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

DATOS = Path(__file__).resolve().parent / "datos" / "ventas.csv"


# ---------------------------------------------------------------------- #
# Ayudas que el agente encuentra ya cargadas
# ---------------------------------------------------------------------- #
def cargar_ventas() -> pd.DataFrame:
    """Lee datos/ventas.csv tal como está (sin limpiar), con `fecha` como fecha."""
    return pd.read_csv(DATOS, parse_dates=["fecha"])


def guardar_grafico(nombre: str) -> str:
    """Guarda la figura actual como PNG en la carpeta de trabajo y la cierra."""
    ruta = Path(nombre if nombre.endswith(".png") else f"{nombre}.png")
    plt.savefig(ruta, dpi=120, bbox_inches="tight")
    plt.close("all")
    print(f"Gráfico guardado: {ruta}")
    return str(ruta)


def espacio_inicial() -> dict[str, Any]:
    """Variables globales con las que empieza cada sesión del intérprete."""
    return {
        "__name__": "__main__",
        "pd": pd,
        "np": np,
        "plt": plt,
        "cargar_ventas": cargar_ventas,
        "guardar_grafico": guardar_grafico,
    }


# ---------------------------------------------------------------------- #
# Ejecución de una acción
# ---------------------------------------------------------------------- #
def ejecutar(codigo: str, espacio: dict[str, Any], numero: int) -> dict[str, str | None]:
    """Ejecuta `codigo` en `espacio` y devuelve la salida impresa y el traceback (si falló).

    Si la última línea es una expresión, muestra su valor, como hace Jupyter.
    """
    nombre = f"<accion {numero}>"
    # Registrar el código en linecache hace que el traceback muestre la línea que falló.
    linecache.cache[nombre] = (len(codigo), None, codigo.splitlines(keepends=True), nombre)

    salida = io.StringIO()
    error = None
    with contextlib.redirect_stdout(salida), contextlib.redirect_stderr(salida):
        try:
            arbol = ast.parse(codigo, filename=nombre)
            ultima = None
            if arbol.body and isinstance(arbol.body[-1], ast.Expr):
                ultima = ast.Expression(arbol.body.pop().value)
            exec(compile(arbol, nombre, "exec"), espacio)
            if ultima is not None:
                valor = eval(compile(ultima, nombre, "eval"), espacio)
                if valor is not None:
                    print(repr(valor))
        except SyntaxError as exc:
            error = "".join(traceback.format_exception_only(type(exc), exc))
        except BaseException as exc:  # también SystemExit: un exit() no debe matar la sesión
            # tb_next salta el marco de esta función: el agente solo ve su propio código.
            error = "".join(traceback.format_exception(type(exc), exc, exc.__traceback__.tb_next))
    return {"salida": salida.getvalue(), "error": error}


def main() -> None:
    """Bucle del trabajador: lee una petición, la ejecuta y responde, hasta que se cierre stdin."""
    # El protocolo usa copias privadas de stdin/stdout; los descriptores 0 y 1 quedan
    # apuntando a /dev/null para que un input() o un os.system() del código generado
    # no se mezclen con los mensajes JSON.
    canal_entrada = os.fdopen(os.dup(0), "r", encoding="utf-8")
    canal_salida = os.fdopen(os.dup(1), "w", encoding="utf-8")
    nulo = os.open(os.devnull, os.O_RDWR)
    os.dup2(nulo, 0)
    os.dup2(nulo, 1)

    espacio = espacio_inicial()
    canal_salida.write(json.dumps({"listo": True}) + "\n")
    canal_salida.flush()

    numero = 0
    while linea := canal_entrada.readline():
        numero += 1
        peticion = json.loads(linea)
        respuesta = ejecutar(peticion["codigo"], espacio, numero)
        canal_salida.write(json.dumps(respuesta) + "\n")
        canal_salida.flush()


if __name__ == "__main__":
    main()
