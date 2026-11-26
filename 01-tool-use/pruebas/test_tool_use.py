"""Pruebas sin red del patrón Tool Use: herramientas con `requests.get` simulado y ciclo con ClienteGuion."""

from datetime import date

import pytest
import requests

import herramientas_viaje
from asistente_viaje import AsistenteViaje
from comun import RegistroHerramientas, Traza
from comun.pruebas import ClienteGuion, respuesta_herramienta, respuesta_herramientas, respuesta_texto
from herramientas_viaje import calcular, crear_registro

# --------------------------------------------------------------------- #
# Respuestas falsas de los servicios
# --------------------------------------------------------------------- #
GEOCODIFICACION = {
    "results": [
        {"name": "Cuzco", "country": "Perú", "latitude": -13.5, "longitude": -71.9, "elevation": 3312.0}
    ]
}
PRONOSTICO = {
    "daily": {
        "time": ["2026-12-03", "2026-12-04"],
        "temperature_2m_max": [19.2, 20.4],
        "temperature_2m_min": [9.9, 7.2],
        "precipitation_probability_max": [74, 80],
    }
}
CAMBIO = {"result": "success", "rates": {"BOB": 1, "PEN": 0.49}, "time_last_update_utc": "hoy"}
FERIADOS = [
    {"date": "2026-12-08", "localName": "Inmaculada Concepción"},
    {"date": "2026-12-25", "localName": "Navidad"},
]


class RespuestaFalsa:
    """Imita lo mínimo de `requests.Response` que usan las herramientas."""

    def __init__(self, datos, estado: int = 200) -> None:
        self.datos = datos
        self.estado = estado

    def raise_for_status(self) -> None:
        if self.estado >= 400:
            raise requests.HTTPError(f"{self.estado} Client Error")

    def json(self):
        return self.datos


@pytest.fixture
def red_falsa(monkeypatch):
    """Sustituye `requests.get` por respuestas según la URL; guarda cada petición."""
    peticiones = []

    def get_falso(url, params=None, headers=None, timeout=None):
        peticiones.append({"url": url, "params": params, "headers": headers, "timeout": timeout})
        if "geocoding" in url:
            nombre = params["name"]
            return RespuestaFalsa(GEOCODIFICACION if nombre == "Cusco" else {"generationtime_ms": 0.1})
        if "forecast" in url:
            return RespuestaFalsa(PRONOSTICO)
        if "er-api" in url:
            if url.endswith("/BOB"):
                return RespuestaFalsa(CAMBIO)
            return RespuestaFalsa({"result": "error", "error-type": "unsupported-code"})
        if "nager" in url:
            return RespuestaFalsa(FERIADOS)
        raise AssertionError(f"URL inesperada: {url}")

    monkeypatch.setattr(herramientas_viaje.requests, "get", get_falso)
    return peticiones


# --------------------------------------------------------------------- #
# Las herramientas por separado
# --------------------------------------------------------------------- #
def test_consultar_clima_arma_el_pronostico(red_falsa):
    clima = herramientas_viaje.consultar_clima("Cusco", 2)
    assert clima["ciudad"] == "Cuzco"
    assert clima["dias"][1] == {"fecha": "2026-12-04", "max_c": 20.4, "min_c": 7.2, "prob_lluvia_pct": 80}
    # Cada petición lleva tiempo límite y un User-Agent genérico.
    assert all(p["timeout"] and "patrones-agenticos" in p["headers"]["User-Agent"] for p in red_falsa)


def test_ciudad_inexistente_vuelve_como_error(red_falsa):
    texto, es_error = crear_registro().ejecutar("consultar_clima", {"ciudad": "Xyzzy", "dias": 3})
    assert es_error and "No encontré la ciudad 'Xyzzy'" in texto


def test_dias_fuera_de_rango_vuelve_como_error(red_falsa):
    _, es_error = crear_registro().ejecutar("consultar_clima", {"ciudad": "Cusco", "dias": 30})
    assert es_error


def test_convertir_moneda(red_falsa):
    conversion = herramientas_viaje.convertir_moneda(2500, "bob", "pen")
    assert conversion["tasa"] == 0.49
    assert conversion["monto_convertido"] == 1225.0


def test_moneda_desconocida_vuelve_como_error(red_falsa):
    texto, es_error = crear_registro().ejecutar("convertir_moneda", {"monto": 1, "de": "XXX", "a": "PEN"})
    assert es_error and "XXX" in texto


def test_buscar_feriados(red_falsa):
    feriados = herramientas_viaje.buscar_feriados("pe", 2026)
    assert feriados[0] == {"fecha": "2026-12-08", "nombre": "Inmaculada Concepción"}
    assert red_falsa[0]["url"].endswith("/2026/PE")


def test_fallo_de_red_vuelve_como_error(monkeypatch):
    def sin_red(*args, **kwargs):
        raise requests.ConnectionError("sin conexión")

    monkeypatch.setattr(herramientas_viaje.requests, "get", sin_red)
    texto, es_error = crear_registro().ejecutar("buscar_feriados", {"codigo_pais": "PE", "anio": 2026})
    assert es_error and "ConnectionError" in texto


@pytest.mark.parametrize(
    "expresion, esperado",
    [("2500 / 4", 625), ("(1 + 2) * 3", 9), ("-2 ** 2", -4), ("10 % 3", 1), ("1225.5 / 4", 306.375)],
)
def test_calcular_expresiones_validas(expresion, esperado):
    assert calcular(expresion)["resultado"] == esperado


@pytest.mark.parametrize(
    "expresion",
    ["__import__('os').system('ls')", "a + 1", "2 ** 1000", "1 / 0", "2 +", "True + 1"],
)
def test_calcular_rechaza_lo_que_no_es_aritmetica(expresion):
    _, es_error = crear_registro().ejecutar("calcular", {"expresion": expresion})
    assert es_error


def test_contrato_de_las_herramientas():
    definiciones = {d["name"]: d for d in crear_registro().a_api()}
    assert set(definiciones) == {"consultar_clima", "convertir_moneda", "buscar_feriados", "calcular"}
    clima = definiciones["consultar_clima"]
    assert clima["description"]  # la descripción es parte del contrato
    assert clima["input_schema"]["required"] == ["ciudad", "dias"]
    assert clima["input_schema"]["properties"]["dias"]["type"] == "integer"


# --------------------------------------------------------------------- #
# El ciclo completo
# --------------------------------------------------------------------- #
def crear_asistente(cliente, registro=None, max_vueltas=6):
    """Asistente con traza apagada y fecha fija."""
    return AsistenteViaje(
        cliente, registro or crear_registro(), Traza(activa=False), max_vueltas, hoy=date(2026, 11, 26)
    )


def test_ciclo_con_llamadas_paralelas(red_falsa):
    cliente = ClienteGuion(
        [
            respuesta_herramientas(
                [
                    ("consultar_clima", {"ciudad": "Cusco", "dias": 11}, "toolu_1"),
                    ("convertir_moneda", {"monto": 2500, "de": "BOB", "a": "PEN"}, "toolu_2"),
                ]
            ),
            respuesta_herramienta("calcular", {"expresion": "1225 / 4"}, "toolu_3"),
            respuesta_texto("Unos 306 soles por día."),
        ]
    )
    respuesta = crear_asistente(cliente).responder("¿Cuánto puedo gastar por día?")

    assert respuesta == "Unos 306 soles por día."
    assert len(cliente.llamadas) == 3
    mensajes = cliente.llamadas[-1]["mensajes"]
    # user, assistant (2 tool_use), user (2 tool_result), assistant, user, assistant
    assert [m["role"] for m in mensajes] == ["user", "assistant", "user", "assistant", "user", "assistant"]
    resultados = mensajes[2]["content"]
    assert [r["tool_use_id"] for r in resultados] == ["toolu_1", "toolu_2"]  # ambos en un solo mensaje
    assert '"monto_convertido": 1225.0' in resultados[1]["content"]
    assert '"resultado": 306.25' in mensajes[4]["content"][0]["content"]
    # Cada llamada lleva el contrato de las cuatro herramientas y la fecha de hoy.
    assert len(cliente.llamadas[0]["herramientas"]) == 4
    assert "2026-11-26" in cliente.llamadas[0]["sistema"]


def test_error_de_herramienta_llega_al_modelo(red_falsa):
    cliente = ClienteGuion(
        [
            respuesta_herramienta("consultar_clima", {"ciudad": "Xyzzy", "dias": 3}, "toolu_1"),
            respuesta_texto("No encontré esa ciudad."),
        ]
    )
    respuesta = crear_asistente(cliente).responder("¿Clima en Xyzzy?")

    resultado = cliente.llamadas[-1]["mensajes"][2]["content"][0]
    assert resultado["is_error"] is True and resultado["tool_use_id"] == "toolu_1"
    assert respuesta == "No encontré esa ciudad."


def test_tope_de_vueltas():
    cliente = ClienteGuion([respuesta_herramienta("calcular", {"expresion": "1 + 1"}) for _ in range(2)])
    respuesta = crear_asistente(cliente, max_vueltas=2).responder("Suma sin parar")
    assert "2 vueltas" in respuesta
    assert len(cliente.llamadas) == 2


def test_sin_herramientas_no_envia_contrato():
    cliente = ClienteGuion([respuesta_texto("No tengo datos actuales del clima.")])
    respuesta = crear_asistente(cliente, registro=RegistroHerramientas([])).responder("¿Clima en Cusco?")
    assert cliente.llamadas[0]["herramientas"] == []
    assert "No tengo datos" in respuesta
