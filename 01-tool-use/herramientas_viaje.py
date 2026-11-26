"""Las cuatro herramientas del asistente de viaje.

Cada herramienta tiene dos caras:

- La función de Python (abajo), que solo ejecuta nuestro código.
- El contrato que lee el modelo (en `crear_registro`): nombre, descripción y
  esquema JSON de los parámetros. Con eso, y nada más, el modelo decide cuándo
  llamarla y con qué argumentos.

Las tres primeras consultan servicios públicos sin llave. Si algo falla (red,
ciudad inexistente, moneda desconocida) la función lanza una excepción con un
mensaje claro; el registro la convierte en un `tool_result` con `is_error`.
"""

from __future__ import annotations

import ast
import operator
from typing import Any

import requests

from comun import Herramienta, RegistroHerramientas

# Nos identificamos de forma genérica y no enviamos ningún dato personal.
CABECERAS = {"User-Agent": "patrones-agenticos/1.0 (material educativo)"}
TIEMPO_LIMITE_S = 10

URL_GEOCODIFICACION = "https://geocoding-api.open-meteo.com/v1/search"
URL_PRONOSTICO = "https://api.open-meteo.com/v1/forecast"
URL_CAMBIO = "https://open.er-api.com/v6/latest/{de}"
URL_FERIADOS = "https://date.nager.at/api/v3/PublicHolidays/{anio}/{pais}"

MAX_DIAS_PRONOSTICO = 16  # Open-Meteo no pronostica más allá de 16 días.


def _obtener_json(url: str, parametros: dict | None = None) -> Any:
    """GET con tiempo límite y User-Agent; lanza excepción si la respuesta no es 2xx."""
    respuesta = requests.get(url, params=parametros, headers=CABECERAS, timeout=TIEMPO_LIMITE_S)
    respuesta.raise_for_status()
    return respuesta.json()


# ---------------------------------------------------------------------- #
# Funciones: lo que de verdad se ejecuta
# ---------------------------------------------------------------------- #
def consultar_clima(ciudad: str, dias: int) -> dict:
    """Pronóstico diario real de una ciudad para los próximos `dias` días (desde hoy)."""
    if not 1 <= dias <= MAX_DIAS_PRONOSTICO:
        raise ValueError(f"'dias' debe estar entre 1 y {MAX_DIAS_PRONOSTICO}; llegó {dias}.")

    lugares = _obtener_json(
        URL_GEOCODIFICACION, {"name": ciudad, "language": "es", "count": 1}
    ).get("results")
    if not lugares:
        raise ValueError(f"No encontré la ciudad '{ciudad}'. Prueba con otro nombre.")
    lugar = lugares[0]

    pronostico = _obtener_json(
        URL_PRONOSTICO,
        {
            "latitude": lugar["latitude"],
            "longitude": lugar["longitude"],
            "daily": "temperature_2m_max,temperature_2m_min,precipitation_probability_max",
            "timezone": "auto",
            "forecast_days": dias,
        },
    )["daily"]

    return {
        "ciudad": lugar["name"],
        "pais": lugar.get("country", ""),
        "altitud_m": lugar.get("elevation"),
        "dias": [
            {"fecha": fecha, "max_c": maxima, "min_c": minima, "prob_lluvia_pct": lluvia}
            for fecha, maxima, minima, lluvia in zip(
                pronostico["time"],
                pronostico["temperature_2m_max"],
                pronostico["temperature_2m_min"],
                pronostico["precipitation_probability_max"],
            )
        ],
    }


def convertir_moneda(monto: float, de: str, a: str) -> dict:
    """Convierte `monto` de la moneda `de` a la moneda `a` con el tipo de cambio del día."""
    de, a = de.upper(), a.upper()
    datos = _obtener_json(URL_CAMBIO.format(de=de))
    if datos.get("result") != "success":
        raise ValueError(f"No hay tipo de cambio para '{de}' ({datos.get('error-type', 'error')}).")
    if a not in datos["rates"]:
        raise ValueError(f"No hay tipo de cambio de {de} a '{a}'.")

    tasa = datos["rates"][a]
    return {
        "monto_original": monto,
        "de": de,
        "a": a,
        "tasa": tasa,
        "monto_convertido": round(monto * tasa, 2),
        "actualizado": datos.get("time_last_update_utc", ""),
    }


def buscar_feriados(codigo_pais: str, anio: int) -> list[dict]:
    """Feriados nacionales de un país (código ISO de dos letras) en un año."""
    feriados = _obtener_json(URL_FERIADOS.format(anio=anio, pais=codigo_pais.upper()))
    return [{"fecha": f["date"], "nombre": f["localName"]} for f in feriados]


# Operaciones permitidas en `calcular`: solo aritmética, nada de nombres ni llamadas.
_OPERADORES_BINARIOS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
    ast.Pow: operator.pow,
}
_OPERADORES_UNARIOS = {ast.UAdd: operator.pos, ast.USub: operator.neg}


def _evaluar(nodo: ast.AST) -> float:
    """Recorre el árbol de la expresión y rechaza todo lo que no sea aritmética."""
    if isinstance(nodo, ast.Constant) and type(nodo.value) in (int, float):
        return nodo.value
    if isinstance(nodo, ast.UnaryOp) and type(nodo.op) in _OPERADORES_UNARIOS:
        return _OPERADORES_UNARIOS[type(nodo.op)](_evaluar(nodo.operand))
    if isinstance(nodo, ast.BinOp) and type(nodo.op) in _OPERADORES_BINARIOS:
        izquierda, derecha = _evaluar(nodo.left), _evaluar(nodo.right)
        if isinstance(nodo.op, ast.Pow) and abs(derecha) > 100:
            raise ValueError("Exponente demasiado grande.")
        return _OPERADORES_BINARIOS[type(nodo.op)](izquierda, derecha)
    raise ValueError(f"Elemento no permitido en la expresión: {type(nodo).__name__}.")


def calcular(expresion: str) -> dict:
    """Evalúa una expresión aritmética de forma segura (sin `eval`)."""
    arbol = ast.parse(expresion, mode="eval")
    resultado = _evaluar(arbol.body)
    return {"expresion": expresion, "resultado": round(resultado, 6)}


# ---------------------------------------------------------------------- #
# Contratos: lo que lee el modelo
# ---------------------------------------------------------------------- #
def crear_registro() -> RegistroHerramientas:
    """Arma el catálogo de herramientas: para cada una, nombre + descripción + esquema + función."""
    return RegistroHerramientas(
        [
            Herramienta(
                nombre="consultar_clima",
                descripcion=(
                    "Pronóstico del tiempo real de una ciudad, día por día, desde hoy. "
                    "Úsala siempre que pregunten por el clima: no lo supongas. "
                    "Devuelve ciudad, país, altitud y, por día, fecha, temperatura máxima y "
                    "mínima (°C) y probabilidad máxima de lluvia (%). Para fechas futuras pide "
                    "los días suficientes para llegar a ellas (máximo 16) y usa solo esas fechas."
                ),
                funcion=consultar_clima,
                parametros={
                    "ciudad": {
                        "type": "string",
                        "description": "Nombre de la ciudad, por ejemplo 'Cusco' o 'La Paz'.",
                    },
                    "dias": {
                        "type": "integer",
                        "description": "Cuántos días de pronóstico contando desde hoy (1 a 16).",
                    },
                },
            ),
            Herramienta(
                nombre="convertir_moneda",
                descripcion=(
                    "Convierte un monto entre dos monedas con el tipo de cambio de hoy. "
                    "Úsala para cualquier conversión: no uses tasas de memoria. "
                    "Devuelve la tasa, el monto convertido (redondeado a 2 decimales) y la "
                    "fecha de actualización de la tasa."
                ),
                funcion=convertir_moneda,
                parametros={
                    "monto": {"type": "number", "description": "Cantidad a convertir."},
                    "de": {
                        "type": "string",
                        "description": "Código ISO 4217 de origen, por ejemplo 'BOB' o 'USD'.",
                    },
                    "a": {
                        "type": "string",
                        "description": "Código ISO 4217 de destino, por ejemplo 'PEN' o 'EUR'.",
                    },
                },
            ),
            Herramienta(
                nombre="buscar_feriados",
                descripcion=(
                    "Lista los feriados nacionales de un país en un año: fecha (AAAA-MM-DD) y "
                    "nombre local. Úsala para saber si un viaje coincide con un feriado; "
                    "compara tú las fechas con las del viaje."
                ),
                funcion=buscar_feriados,
                parametros={
                    "codigo_pais": {
                        "type": "string",
                        "description": "Código ISO 3166-1 de dos letras, por ejemplo 'PE' o 'BO'.",
                    },
                    "anio": {"type": "integer", "description": "Año, por ejemplo 2026."},
                },
            ),
            Herramienta(
                nombre="calcular",
                descripcion=(
                    "Evalúa una expresión aritmética y devuelve el resultado exacto. "
                    "Úsala para toda cuenta (repartos, promedios, restas de presupuesto) en "
                    "lugar de calcular de memoria. Admite números, + - * / // % ** y paréntesis."
                ),
                funcion=calcular,
                parametros={
                    "expresion": {
                        "type": "string",
                        "description": "Expresión, por ejemplo '(1500 - 320) / 4'.",
                    }
                },
            ),
        ]
    )
