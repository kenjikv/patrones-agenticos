"""Pruebas sin red del detective ReAct: la fuente de datos y el bucle con ClienteGuion."""

from pathlib import Path

import pytest

from agente_react import AgenteReAct
from comun import Traza
from comun.pruebas import ClienteGuion, respuesta_herramienta, respuesta_herramientas, respuesta_texto
from fuente_incidente import FuenteIncidente, crear_registro

DATOS = Path(__file__).resolve().parent.parent / "datos"


@pytest.fixture
def fuente() -> FuenteIncidente:
    return FuenteIncidente(DATOS)


def crear_agente(cliente: ClienteGuion, fuente: FuenteIncidente, max_pasos: int = 10) -> AgenteReAct:
    return AgenteReAct(cliente, crear_registro(fuente), Traza(activa=False), max_pasos=max_pasos)


# ------------------------------------------------------------------ fuente de datos
def test_lista_los_cinco_servicios(fuente):
    texto = fuente.listar_servicios()
    for nombre in ("web", "carrito-api", "pagos-api", "inventario-api", "base-datos"):
        assert f"- {nombre}:" in texto


def test_metricas_respetan_la_ventana(fuente):
    texto = fuente.ver_metricas("pagos-api", minutos=10)
    filas = texto.splitlines()[2:]
    assert len(filas) == 10
    assert filas[0].startswith("14:35") and filas[-1].startswith("14:44")


def test_el_pool_de_pagos_queda_plano_en_cinco(fuente):
    filas = fuente.ver_metricas("pagos-api", minutos=20).splitlines()[2:]
    conexiones = {int(fila.split()[3]) for fila in filas}
    assert conexiones == {5}


def test_buscar_logs_filtra_y_limita(fuente):
    texto = fuente.buscar_logs("pagos-api", "timeout esperando", limite=3)
    lineas = texto.splitlines()
    assert "23 líneas coinciden" in lineas[0]
    assert len(lineas) == 4 and all("timeout esperando" in linea for linea in lineas[1:])


def test_despliegues_incluyen_el_cambio_de_configuracion(fuente):
    assert "DB_POOL_SIZE (renombrada DB_POOL_MAX)" in fuente.ver_despliegues(horas=1)
    assert "v1.12.0" not in fuente.ver_despliegues(horas=1)
    assert "v1.12.0" in fuente.ver_despliegues(horas=6)


def test_runbook_por_tema_y_tema_desconocido(fuente):
    assert "sincronizar-catalogo" in fuente.consultar_runbook("cpu alta en inventario")
    assert "Disponibles:" in fuente.consultar_runbook("certificados")


def test_servicio_desconocido_es_error_legible(fuente):
    texto, es_error = crear_registro(fuente).ejecutar("ver_metricas", {"servicio": "pagos"})
    assert es_error and "Servicios válidos" in texto


# ------------------------------------------------------------------ bucle ReAct
def test_termina_cuando_el_modelo_responde(fuente):
    cliente = ClienteGuion([
        respuesta_herramienta("ver_metricas", {"servicio": "pagos-api"}, "t1", pensamiento="Miro pagos."),
        respuesta_herramientas(
            [("buscar_logs", {"servicio": "pagos-api", "texto": "pool"}, "t2"),
             ("ver_despliegues", {"horas": 1}, "t3")],
            pensamiento="Las conexiones están planas en 5.",
        ),
        respuesta_texto("## Causa raíz\nPool de pagos-api en 5."),
    ])
    resultado = crear_agente(cliente, fuente).investigar("¿Qué pasa con los pagos?")

    assert resultado.completa
    assert resultado.respuesta.startswith("## Causa raíz")
    assert [p.numero for p in resultado.pasos] == [1, 2]
    assert resultado.pasos[0].pensamiento == "Miro pagos."
    assert [a["herramienta"] for a in resultado.pasos[1].acciones] == ["buscar_logs", "ver_despliegues"]
    # Las dos observaciones del paso 2 vuelven juntas en un solo mensaje user.
    # Historial: user, assistant, user, assistant, user (índice 4 = resultados del paso 2).
    observado = cliente.llamadas[-1]["mensajes"][4]
    assert observado["role"] == "user"
    assert [b["tool_use_id"] for b in observado["content"]] == ["t2", "t3"]


def test_alcanza_el_tope_y_cierra_sin_herramientas(fuente):
    cliente = ClienteGuion([
        respuesta_herramienta("listar_servicios", {}, "t1"),
        respuesta_herramienta("ver_metricas", {"servicio": "web"}, "t2"),
        respuesta_texto("## Lo que se sabe\nWeb devuelve 504."),
    ])
    resultado = crear_agente(cliente, fuente, max_pasos=2).investigar("¿Qué pasa?")

    assert not resultado.completa
    assert len(resultado.pasos) == 2
    assert "tope de 2 pasos" in resultado.respuesta
    cierre = cliente.llamadas[-1]
    assert "herramientas" not in cierre
    assert "Bitácora de la investigación" in cierre["mensajes"]


def test_error_de_herramienta_vuelve_como_observacion(fuente):
    cliente = ClienteGuion([
        respuesta_herramienta("ver_metricas", {"servicio": "pagos"}, "t1"),
        respuesta_herramienta("ver_metricas", {"servicio": "pagos-api"}, "t2"),
        respuesta_texto("Listo."),
    ])
    resultado = crear_agente(cliente, fuente).investigar("¿Qué pasa?")

    primera = resultado.pasos[0].observaciones[0]
    assert primera["es_error"] and "Servicios válidos" in primera["texto"]
    assert not resultado.pasos[1].observaciones[0]["es_error"]
    bloque = cliente.llamadas[1]["mensajes"][2]["content"][0]
    assert bloque["is_error"] is True and bloque["tool_use_id"] == "t1"
