"""Pruebas sin red: Wikipedia simulada y el orquestador con ClienteGuion."""

from types import SimpleNamespace

import pytest
import requests

import herramientas_wikipedia as wiki
from agente_plan_ejecucion import AgentePlanEjecucion
from comun import Traza
from comun.pruebas import ClienteGuion, respuesta_herramienta, respuesta_texto
from ejecutor import Ejecutor
from estado_plan import EstadoPlan, PasoPlan
from planificador_pasos import Planificador
from sintetizador import Sintetizador

ARTICULO = (
    "El litio es un metal alcalino.\n\n"
    "== Producción ==\nChile produce mucho litio.\n\n"
    "=== En Bolivia ===\nBolivia produce poco.\n\n"
    "== Usos ==\nBaterías."
)


def simular_get(monkeypatch, datos):
    """Reemplaza requests.get por una función que devuelve `datos` y guarda los parámetros."""
    vistos = []

    def falso_get(url, params, headers, timeout):
        vistos.append(params)
        return SimpleNamespace(status_code=200, raise_for_status=lambda: None, json=lambda: datos)

    monkeypatch.setattr(wiki.requests, "get", falso_get)
    wiki._descargar_articulo.cache_clear()  # cada prueba parte sin artículos en memoria
    return vistos


def pagina(titulo, extracto):
    return {"query": {"pages": {"1": {"title": titulo, "extract": extracto}}}}


# ---------------------------------------------------------------- Wikipedia
def test_buscar_quita_html_y_lista_titulos(monkeypatch):
    datos = {"query": {"search": [{"title": "Litio", "snippet": 'el <span class="x">litio</span> &amp; más'}]}}
    vistos = simular_get(monkeypatch, datos)
    salida = wiki.buscar_wikipedia("litio", limite=3)
    assert salida == "- Litio: el litio & más"
    assert vistos[0]["srsearch"] == "litio" and vistos[0]["srlimit"] == 3


def test_leer_articulo_sin_seccion_recorta_y_lista_secciones(monkeypatch):
    simular_get(monkeypatch, pagina("Litio", ARTICULO))
    salida = wiki.leer_articulo("litio", max_caracteres=20)
    assert salida.startswith("Artículo: Litio\nSecciones: Producción | En Bolivia | Usos")
    assert "texto recortado" in salida


def test_leer_articulo_por_seccion_incluye_subsecciones(monkeypatch):
    simular_get(monkeypatch, pagina("Litio", ARTICULO))
    salida = wiki.leer_articulo("Litio", seccion="producción")
    assert "Chile produce" in salida and "Bolivia produce poco" in salida
    assert "Baterías" not in salida


def test_leer_articulo_por_palabra_clave_sin_encabezado(monkeypatch):
    vistos = simular_get(monkeypatch, pagina("Litio", ARTICULO))
    wiki.leer_articulo("Litio")
    salida = wiki.leer_articulo("Litio", seccion="baterías")
    assert salida.endswith("Baterías.")
    assert len(vistos) == 1  # la segunda lectura sale de la memoria, no de la red


def test_articulo_inexistente_es_error_de_herramienta(monkeypatch):
    simular_get(monkeypatch, {"query": {"pages": {"-1": {"title": "Nada", "missing": ""}}}})
    texto, es_error = wiki.crear_registro_wikipedia().ejecutar("leer_articulo", {"titulo": "Nada"})
    assert es_error and "No existe" in texto


def test_error_de_red_vuelve_como_error(monkeypatch):
    def sin_red(*args, **kwargs):
        raise requests.ConnectionError("sin conexión")

    monkeypatch.setattr(wiki.requests, "get", sin_red)
    texto, es_error = wiki.crear_registro_wikipedia().ejecutar("buscar_wikipedia", {"consulta": "x"})
    assert es_error and "ConnectionError" in texto


def test_reintenta_cuando_wikipedia_responde_429(monkeypatch):
    respuestas = [
        SimpleNamespace(status_code=429, headers={"Retry-After": "1"}),
        SimpleNamespace(status_code=200, raise_for_status=lambda: None, json=lambda: {"query": {"search": []}}),
    ]
    monkeypatch.setattr(wiki.requests, "get", lambda *a, **k: respuestas.pop(0))
    monkeypatch.setattr(wiki.time, "sleep", lambda segundos: None)
    assert wiki.buscar_wikipedia("nada").startswith("Sin resultados")
    assert not respuestas


# ---------------------------------------------------------------- Orquestador
def armar_agente(respuestas, registro=None, max_pasos=8):
    """Agente completo con un único ClienteGuion que responde por los cuatro roles."""
    cliente = ClienteGuion(respuestas)
    registro = registro or wiki.crear_registro_wikipedia()
    traza = Traza(activa=False)
    agente = AgentePlanEjecucion(
        Planificador(cliente, registro),
        Ejecutor(cliente, registro, traza),
        Sintetizador(cliente),
        traza,
        max_pasos_totales=max_pasos,
    )
    return agente, cliente


def decision(accion, pasos_nuevos=()):
    return {"accion": accion, "motivo": "prueba", "pasos_nuevos": list(pasos_nuevos)}


def test_plan_de_dos_pasos_que_termina():
    agente, cliente = armar_agente(
        [
            {"pasos": ["Datos de Chile", "Datos de Bolivia"]},
            respuesta_texto("Chile produce mucho."),
            decision("continuar"),
            respuesta_texto("Bolivia produce poco."),
            decision("terminar"),
            respuesta_texto("# Informe"),
        ]
    )
    assert agente.resolver("Compara") == "# Informe"
    assert [p.resultado.split("\n")[0] for p in agente.estado.pasos] == [
        "Chile produce mucho.",
        "Bolivia produce poco.",
    ]
    # El ejecutor usa el modelo rápido; planificador y sintetizador, el grande (por defecto).
    ejecuciones = [c for c in cliente.llamadas if c["tipo"] == "completar" and c.get("herramientas")]
    assert all(c["modelo"] == "modelo-rapido-de-prueba" for c in ejecuciones)
    assert "Bolivia produce poco." in cliente.llamadas[-1]["mensajes"]


def test_replanificacion_que_agrega_un_paso():
    agente, _ = armar_agente(
        [
            {"pasos": ["Datos de Chile"]},
            respuesta_texto("Chile: falta Argentina."),
            decision("modificar", ["Datos de Argentina"]),
            respuesta_texto("Argentina: privado."),
            decision("continuar"),  # sin pasos pendientes: el bucle termina solo
            respuesta_texto("# Informe"),
        ]
    )
    agente.resolver("Compara")
    assert [(p.numero, p.descripcion) for p in agente.estado.pasos] == [
        (1, "Datos de Chile"),
        (2, "Datos de Argentina"),
    ]
    assert not agente.estado.pendientes()


def test_tope_de_pasos_corta_y_sintetiza():
    respuestas = [{"pasos": ["P1", "P2", "P3", "P4"]}]
    respuestas += [respuesta_texto("h1"), decision("continuar")]
    respuestas += [respuesta_texto("h2"), respuesta_texto("# Informe parcial")]
    agente, cliente = armar_agente(respuestas, max_pasos=2)
    assert agente.resolver("Objetivo") == "# Informe parcial"
    assert len(agente.estado.hechos()) == 2
    # El sintetizador recibe los pasos que no se ejecutaron para decir qué falta.
    assert "- P3" in cliente.llamadas[-1]["mensajes"]


def test_ejecutor_usa_herramientas_y_cita_articulos_leidos():
    registro = wiki.RegistroHerramientas(
        [wiki.Herramienta("leer_articulo", "lee", lambda titulo: f"Artículo: {titulo}\nTexto")]
    )
    agente, cliente = armar_agente(
        [
            {"pasos": ["Leer sobre el litio"]},
            respuesta_herramienta("leer_articulo", {"titulo": "Triángulo del Litio"}),
            respuesta_texto("El triángulo concentra más de la mitad de las reservas."),
            decision("terminar"),
            respuesta_texto("# Informe"),
        ],
        registro=registro,
    )
    agente.resolver("Objetivo")
    resultado = agente.estado.pasos[0].resultado
    assert "Fuentes: [Triángulo del Litio](https://es.wikipedia.org/wiki/Tri%C3%A1ngulo_del_Litio)" in resultado
    # El tool_result volvió al modelo en un mensaje user.
    segunda = cliente.llamadas[2]["mensajes"]
    assert segunda[-1]["content"][0]["type"] == "tool_result"


def test_ejecutor_respeta_el_tope_de_vueltas():
    registro = wiki.RegistroHerramientas(
        [wiki.Herramienta("leer_articulo", "lee", lambda titulo: f"Artículo: {titulo}")]
    )
    cliente = ClienteGuion([respuesta_herramienta("leer_articulo", {"titulo": "A"})] * 2)
    ejecutor = Ejecutor(cliente, registro, Traza(activa=False), max_vueltas=2)
    resultado = ejecutor.ejecutar(PasoPlan(1, "paso"), EstadoPlan("objetivo"))
    assert "tope de 2 vueltas" in resultado
    # Antes de la última vuelta se avisó al modelo que debía responder.
    primeros_resultados = cliente.llamadas[1]["mensajes"][2]["content"]
    assert primeros_resultados[-1]["text"].startswith("Es tu última vuelta")


if __name__ == "__main__":
    pytest.main([__file__, "-q"])
