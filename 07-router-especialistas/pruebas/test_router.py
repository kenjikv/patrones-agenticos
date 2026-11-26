"""Pruebas sin red del enrutador, la mesa de ayuda y los especialistas de FibraSur."""

import json
from pathlib import Path

import pytest

from comun import Traza
from comun.pruebas import ClienteGuion, respuesta_herramienta, respuesta_texto
from enrutador import Enrutador
from equipo_fibrasur import BaseDatosFibraSur, crear_especialistas
from mesa_de_ayuda import INDICACION_ACLARAR, MesaDeAyuda

DATOS = Path(__file__).resolve().parent.parent / "datos"


@pytest.fixture
def bd(tmp_path: Path) -> BaseDatosFibraSur:
    return BaseDatosFibraSur(DATOS, tmp_path / "salidas")


def armar_mesa(cliente: ClienteGuion, bd: BaseDatosFibraSur) -> MesaDeAyuda:
    traza = Traza(activa=False)
    especialistas = crear_especialistas(cliente, cliente.config, traza, bd)
    catalogo = {n: e.descripcion for n, e in especialistas.items()}
    return MesaDeAyuda(Enrutador(cliente, catalogo, umbral=0.6), especialistas, traza)


# --- Base de datos ----------------------------------------------------- #
def test_facturas_muestran_el_cobro_duplicado(bd):
    noviembre = bd.consultar_facturas("C-1042")[0]
    conceptos = [c["concepto"] for c in noviembre["cargos"]]
    assert noviembre["mes"] == "2026-11"
    assert conceptos.count("Servicio Fibra 100 (noviembre)") == 2
    assert noviembre["total"] == 520


def test_reclamo_agrega_una_linea_en_salidas(bd):
    primero = bd.registrar_reclamo("C-1042", "2026-11", "Cargo duplicado de 250 Bs")
    segundo = bd.registrar_reclamo("C-1042", "2026-10", "Prueba")
    lineas = (bd.salidas / "reclamos.jsonl").read_text(encoding="utf-8").splitlines()
    assert (primero["numero_reclamo"], segundo["numero_reclamo"]) == ("RCL-0001", "RCL-0002")
    assert json.loads(lineas[0])["mes"] == "2026-11"


def test_reclamo_de_un_mes_sin_factura_falla(bd):
    with pytest.raises(ValueError, match="no tiene factura"):
        bd.registrar_reclamo("C-1042", "2025-01", "x")


def test_diagnostico_incluye_incidencias_de_la_zona(bd):
    norte = bd.diagnosticar_linea("C-1042")
    sur = bd.diagnosticar_linea("C-2077")
    assert norte["incidencias_activas"][0]["zona"] == "Norte"
    assert sur["incidencias_activas"] == []


def test_cotizacion_calcula_la_diferencia(bd):
    cotizacion = bd.cotizar_cambio_plan("C-1042", "fibra 300")
    assert cotizacion["diferencia_mensual"] == 140
    assert cotizacion["cargo_por_cambio"] == 0


# --- Enrutador y derivación -------------------------------------------- #
def test_enrutador_usa_el_modelo_rapido_y_lee_las_descripciones(bd):
    cliente = ClienteGuion([{"especialista": "ventas", "confianza": 0.9, "motivo": "cambio de plan"}])
    mesa = armar_mesa(cliente, bd)
    ruta = mesa.enrutador.clasificar("¿Cuánto cuesta el plan de 300?")
    llamada = cliente.llamadas[0]
    assert ruta.especialista == "ventas"
    assert llamada["modelo"] == "modelo-rapido-de-prueba"
    assert "cortes, lentitud" in llamada["sistema"]


def test_deriva_al_especialista_de_la_ruta(bd):
    cliente = ClienteGuion([
        {"especialista": "ventas", "confianza": 0.92, "motivo": "cambio de plan"},
        respuesta_texto("El plan Fibra 300 cuesta 390 Bs al mes."),
    ])
    atencion = armar_mesa(cliente, bd).atender("¿Cuánto cuesta el plan de 300?", "C-1042")
    assert atencion.especialista == "ventas"
    assert atencion.modelo == "modelo-rapido-de-prueba"
    assert not atencion.aclaracion
    assert atencion.llamadas == 2
    assert "listar_planes" in [h["name"] for h in cliente.llamadas[1]["herramientas"]]


def test_baja_confianza_va_a_general_y_pide_aclaracion(bd):
    cliente = ClienteGuion([
        {"especialista": "soporte", "confianza": 0.35, "motivo": "problema sin detalle"},
        respuesta_texto("¿Tu consulta es sobre tu factura, tu conexión o tu plan?"),
    ])
    atencion = armar_mesa(cliente, bd).atender("Tengo un problema", "C-1042")
    assert atencion.especialista == "general"
    assert atencion.aclaracion
    assert INDICACION_ACLARAR in cliente.llamadas[1]["sistema"]
    assert cliente.llamadas[1]["herramientas"] is None


# --- Especialista con herramientas ------------------------------------- #
def test_facturacion_consulta_y_registra_el_reclamo(bd):
    cliente = ClienteGuion([
        {"especialista": "facturacion", "confianza": 0.95, "motivo": "cobro duplicado"},
        respuesta_herramienta("consultar_facturas", {"id_cliente": "C-1042"}, "t1"),
        respuesta_herramienta("registrar_reclamo",
                              {"id_cliente": "C-1042", "mes": "2026-11", "motivo": "Cargo duplicado"}, "t2"),
        respuesta_texto("Registré el reclamo RCL-0001."),
    ])
    atencion = armar_mesa(cliente, bd).atender("Me cobraron dos veces", "C-1042")
    mensajes = cliente.llamadas[-1]["mensajes"]
    resultado_facturas = mensajes[2]["content"][0]
    assert atencion.especialista == "facturacion"
    assert resultado_facturas["tool_use_id"] == "t1" and "2026-11" in resultado_facturas["content"]
    assert (bd.salidas / "reclamos.jsonl").exists()
    assert atencion.respuesta == "Registré el reclamo RCL-0001."


def test_soporte_agenda_una_visita(bd):
    cliente = ClienteGuion([
        respuesta_herramienta("agendar_visita", {"id_cliente": "C-2077", "franja": "tarde (14:00-18:00)"}),
        respuesta_texto("Visita agendada."),
    ])
    soporte = crear_especialistas(cliente, cliente.config, Traza(activa=False), bd)["soporte"]
    soporte.atender("No tengo señal, vengan en la tarde", "C-2077")
    visita = json.loads((bd.salidas / "visitas.jsonl").read_text(encoding="utf-8"))
    assert visita["franja"] == "tarde (14:00-18:00)"


def test_el_bucle_respeta_el_tope_de_pasos(bd):
    cliente = ClienteGuion([respuesta_herramienta("diagnosticar_linea", {"id_cliente": "C-1042"})] * 6)
    soporte = crear_especialistas(cliente, cliente.config, Traza(activa=False), bd)["soporte"]
    respuesta = soporte.atender("Se corta", "C-1042")
    assert len(cliente.llamadas) == soporte.max_pasos
    assert "agente humano" in respuesta
