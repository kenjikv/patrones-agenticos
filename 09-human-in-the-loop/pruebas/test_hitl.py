"""Pruebas sin red del patrón Human in the Loop (cliente guionizado y puertas fijas)."""

import json
from datetime import date
from pathlib import Path

import pytest

from agente_reembolsos import AgenteReembolsos
from auditoria import Auditoria
from comun import Traza
from comun.pruebas import ClienteGuion, respuesta_herramienta, respuesta_herramientas, respuesta_texto
from herramientas_tienda import Tienda, crear_registro
from politica_aprobacion import Nivel, PoliticaAprobacion
from puerta_humana import Decision, PuertaDiferida, PuertaFija, PuertaHumana
from punto_de_control import PuntoDeControl

DATOS = Path(__file__).resolve().parent.parent / "datos"
HOY = date(2026, 11, 26)


class PuertaQueNoDebeUsarse(PuertaHumana):
    """Falla si el agente pide aprobación: sirve para probar los niveles sin pausa."""

    def pedir(self, llamada, contexto):
        raise AssertionError(f"No debía pedir aprobación para {llamada.nombre}.")


def armar(tmp_path, respuestas, puerta):
    """Agente completo con salidas en tmp_path y el cliente guionizado."""
    tienda = Tienda(DATOS, tmp_path, hoy=HOY)
    agente = AgenteReembolsos(
        cliente=ClienteGuion(respuestas),
        registro=crear_registro(tienda),
        politica=PoliticaAprobacion(umbral_bs=100),
        puerta=puerta,
        auditoria=Auditoria(tmp_path / "auditoria.jsonl"),
        traza=Traza(activa=False),
        punto_de_control=PuntoDeControl(tmp_path / "pendiente.checkpoint.json"),
    )
    return agente


def guion_p2031(monto=480):
    """El modelo busca, consulta, propone el reembolso, escribe al cliente y resume."""
    return [
        respuesta_herramienta("buscar_pedido", {"id_pedido": "P-2031"}, "t1"),
        respuesta_herramienta("consultar_politica", {"tema": "productos_danados"}, "t2"),
        respuesta_herramienta(
            "emitir_reembolso", {"id_pedido": "P-2031", "monto_bs": monto, "motivo": "Licuadora rota"}, "t3"
        ),
        respuesta_herramienta("enviar_correo", {"id_pedido": "P-2031", "asunto": "Su reclamo", "cuerpo": "..."}, "t4"),
        respuesta_texto("Caso cerrado."),
    ]


def reembolsos(tmp_path):
    ruta = tmp_path / "reembolsos.jsonl"
    return [json.loads(l) for l in ruta.read_text().splitlines()] if ruta.exists() else []


def resultado_de(agente, id_llamada):
    """Busca en el historial el tool_result que respondió a una llamada."""
    for mensaje in agente.mensajes:
        if mensaje["role"] == "user" and isinstance(mensaje["content"], list):
            for bloque in mensaje["content"]:
                if bloque.get("tool_use_id") == id_llamada:
                    return bloque
    raise AssertionError(f"No hay tool_result para {id_llamada}")


# ---------------------------------------------------------------------- #
# Política y validación
# ---------------------------------------------------------------------- #
def test_politica_por_niveles_de_riesgo():
    politica = PoliticaAprobacion(umbral_bs=100)
    assert politica.evaluar("buscar_pedido", {"id_pedido": "P-1"}) is Nivel.AUTOMATICO
    assert politica.evaluar("consultar_politica", {"tema": "plazos"}) is Nivel.AUTOMATICO
    assert politica.evaluar("enviar_correo", {}) is Nivel.NOTIFICAR
    assert politica.evaluar("emitir_reembolso", {"monto_bs": 100}) is Nivel.NOTIFICAR
    assert politica.evaluar("emitir_reembolso", {"monto_bs": 100.01}) is Nivel.APROBAR
    assert politica.evaluar("emitir_reembolso", {"monto_bs": "mucho"}) is Nivel.APROBAR
    assert politica.evaluar("borrar_cliente", {}) is Nivel.APROBAR  # desconocida: preguntar


def test_tras_un_rechazo_un_monto_pequeno_tambien_se_revisa():
    politica = PoliticaAprobacion(umbral_bs=100)
    politica.recordar_rechazo("emitir_reembolso", {"id_pedido": "P-2031", "monto_bs": 480})
    assert politica.evaluar("emitir_reembolso", {"id_pedido": "P-2031", "monto_bs": 90}) is Nivel.APROBAR
    assert politica.evaluar("emitir_reembolso", {"id_pedido": "P-1877", "monto_bs": 60}) is Nivel.NOTIFICAR


def test_el_reembolso_valida_el_monto_en_codigo(tmp_path):
    registro = crear_registro(Tienda(DATOS, tmp_path, hoy=HOY))
    texto, es_error = registro.ejecutar(
        "emitir_reembolso", {"id_pedido": "P-1877", "monto_bs": 600, "motivo": "x"}
    )
    assert es_error and "supera el total" in texto
    _, es_error = registro.ejecutar("emitir_reembolso", {"id_pedido": "P-1877", "monto_bs": 0, "motivo": "x"})
    assert es_error
    assert reembolsos(tmp_path) == []


def test_buscar_pedido_calcula_los_dias_desde_la_entrega(tmp_path):
    tienda = Tienda(DATOS, tmp_path, hoy=HOY)
    assert tienda.buscar_pedido("P-2031")["dias_desde_entrega"] == 6
    assert tienda.buscar_pedido("P-1502")["dias_desde_entrega"] > 30


# ---------------------------------------------------------------------- #
# Flujo con la puerta humana
# ---------------------------------------------------------------------- #
def test_aprobar_ejecuta_el_reembolso(tmp_path):
    puerta = PuertaFija(Decision("aprobar", revisor="Ana"))
    resultado = armar(tmp_path, guion_p2031(), puerta).atender("reclamo")
    assert resultado.estado == "terminado"
    assert [c.nombre for c in puerta.consultas] == ["emitir_reembolso"]  # solo lo riesgoso
    assert reembolsos(tmp_path)[0]["monto_bs"] == 480
    decisiones = [e for e in Auditoria(tmp_path / "auditoria.jsonl").leer() if e["evento"] == "decision"]
    assert decisiones[0]["revisor"] == "Ana" and decisiones[0]["decision"] == "aprobar"


def test_rechazar_no_escribe_y_avisa_al_modelo(tmp_path):
    puerta = PuertaFija(Decision("rechazar", motivo="Falta la foto", revisor="Ana"))
    agente = armar(tmp_path, guion_p2031(), puerta)
    agente.atender("reclamo")
    assert reembolsos(tmp_path) == []
    assert not (tmp_path / "reembolsos.jsonl").exists()
    devuelto = resultado_de(agente, "t3")
    assert "RECHAZÓ" in devuelto["content"] and "Falta la foto" in devuelto["content"]


def test_editar_ejecuta_con_el_monto_corregido(tmp_path):
    puerta = PuertaFija(Decision("editar", motivo="Parcial", cambios={"monto_bs": 300.0}, revisor="Ana"))
    agente = armar(tmp_path, guion_p2031(), puerta)
    agente.atender("reclamo")
    assert reembolsos(tmp_path)[0]["monto_bs"] == 300.0
    assert "480 -> 300.0" in resultado_de(agente, "t3")["content"]


def test_monto_pequeno_notifica_sin_pedir_aprobacion(tmp_path):
    guion = [
        respuesta_herramienta("emitir_reembolso", {"id_pedido": "P-1877", "monto_bs": 60, "motivo": "Rotos"}, "t1"),
        respuesta_texto("Listo."),
    ]
    resultado = armar(tmp_path, guion, PuertaQueNoDebeUsarse()).atender("reclamo")
    assert resultado.estado == "terminado"
    assert reembolsos(tmp_path)[0]["monto_bs"] == 60
    niveles = [e["nivel"] for e in Auditoria(tmp_path / "auditoria.jsonl").leer()]
    assert niveles == ["notificar"]


def test_tope_de_pasos(tmp_path):
    guion = [respuesta_herramienta("buscar_pedido", {"id_pedido": "P-2031"}, f"t{i}") for i in range(3)]
    agente = armar(tmp_path, guion, PuertaQueNoDebeUsarse())
    agente.max_pasos = 3
    assert agente.atender("reclamo").estado == "tope"


# ---------------------------------------------------------------------- #
# Pausa duradera
# ---------------------------------------------------------------------- #
def test_punto_de_control_guarda_y_carga(tmp_path):
    from puerta_humana import Llamada

    punto = PuntoDeControl(tmp_path / "p.json")
    asistente = respuesta_herramienta("emitir_reembolso", {"monto_bs": 480}, "t9", pensamiento="Corresponde.")
    mensajes = [{"role": "user", "content": "hola"}, {"role": "assistant", "content": asistente.content}]
    punto.guardar(mensajes, [], [Llamada("t9", "emitir_reembolso", {"monto_bs": 480})], {"Reclamo": "hola"})

    estado = punto.cargar()
    assert estado["mensajes"][1]["content"][0] == {"type": "thinking", "thinking": "Corresponde."}
    assert estado["llamadas_pendientes"][0].entrada == {"monto_bs": 480}
    punto.borrar()
    assert not punto.existe()


def test_pausar_en_un_proceso_y_reanudar_en_otro(tmp_path):
    # Un solo turno con tres llamadas: la del medio necesita aprobación.
    turno = respuesta_herramientas([
        ("buscar_pedido", {"id_pedido": "P-2031"}, "a1"),
        ("emitir_reembolso", {"id_pedido": "P-2031", "monto_bs": 480, "motivo": "Rota"}, "a2"),
        ("consultar_politica", {"tema": "reembolsos"}, "a3"),
    ])
    primero = armar(tmp_path, [turno], PuertaDiferida())
    pausa = primero.atender("reclamo")
    assert pausa.estado == "en_espera" and pausa.pendiente.nombre == "emitir_reembolso"
    assert reembolsos(tmp_path) == []

    # "Otro proceso": agente nuevo, cliente nuevo, nada en memoria salvo el archivo.
    segundo = armar(tmp_path, [respuesta_texto("Reembolso hecho.")], PuertaDiferida())
    final = segundo.reanudar(Decision("aprobar", revisor="Ana"))
    assert final.estado == "terminado"
    assert reembolsos(tmp_path)[0]["monto_bs"] == 480
    ultimo_user = segundo.mensajes[-2]
    assert [b["tool_use_id"] for b in ultimo_user["content"]] == ["a1", "a2", "a3"]  # un solo mensaje
    assert not segundo.punto_de_control.existe()


def test_reanudar_sin_decision_sigue_en_espera(tmp_path):
    turno = respuesta_herramienta("emitir_reembolso", {"id_pedido": "P-2031", "monto_bs": 480, "motivo": "x"}, "b1")
    armar(tmp_path, [turno], PuertaDiferida()).atender("reclamo")
    segundo = armar(tmp_path, [], PuertaDiferida())
    assert segundo.reanudar().estado == "en_espera"
    assert segundo.punto_de_control.existe()


def test_decision_desde_texto():
    assert Decision.desde_texto("editar:300").cambios == {"monto_bs": 300.0}
    with pytest.raises(ValueError):
        Decision.desde_texto("quizas")
    with pytest.raises(ValueError):
        Decision.desde_texto("editar")


def test_consola_sin_respuesta_rechaza_por_defecto(monkeypatch):
    from puerta_humana import Llamada, PuertaConsola

    def sin_entrada(_):
        raise EOFError

    monkeypatch.setattr("builtins.input", sin_entrada)
    decision = PuertaConsola("Ana").pedir(Llamada("t1", "emitir_reembolso", {"monto_bs": 480}), {})
    assert decision.tipo == "rechazar"
