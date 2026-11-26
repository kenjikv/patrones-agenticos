"""Agente de reembolsos con humano en el circuito (Human in the Loop).

El agente trabaja solo mientras las acciones son de poco riesgo. Cuando la
política dice APROBAR, se detiene y le pasa la decisión a una persona: aprobar,
rechazar (con motivo) o editar. Si nadie puede decidir ahora, guarda su estado
en disco y termina; otro proceso lo retoma después con `reanudar`.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

from auditoria import Auditoria
from comun import RegistroHerramientas, Traza, llamadas_de, pensamientos_de, resultado_herramienta, texto_de
from politica_aprobacion import Nivel, PoliticaAprobacion
from puerta_humana import Decision, Llamada, PuertaHumana
from punto_de_control import PuntoDeControl

SISTEMA = """Eres el agente de reembolsos de Casa Lúcuma, una tienda en línea (ficticia) de Bolivia.
Atiendes un reclamo por vez:
1. Busca el pedido y consulta la política de devoluciones antes de decidir.
2. Si el caso cumple la política, emite el reembolso que corresponda; si no, no lo emitas.
3. Envía un único correo al cliente con el resultado, solo cuando ya sepas cómo terminó el reembolso.
Algunas acciones las revisa una persona. Si una persona rechaza o corrige una acción, acátalo:
no la repitas ni la reemplaces por otra vía, y explícale al cliente lo que corresponde.
Tu última respuesta la lee el equipo, no el cliente: un resumen de dos o tres líneas con qué hiciste y por qué."""

RECHAZO = (
    "Una persona ({revisor}) RECHAZÓ esta acción y no se ejecutó. Motivo: {motivo}. "
    "No la intentes de nuevo ni por otra vía; informa al cliente lo que corresponda."
)


@dataclass
class Resultado:
    """Cómo terminó la atención: 'terminado', 'en_espera' (pausa duradera) o 'tope'."""

    estado: str
    respuesta: str
    pendiente: Llamada | None = None


class AgenteReembolsos:
    """Bucle de herramientas que consulta la política antes de cada acción."""

    def __init__(
        self,
        cliente: Any,
        registro: RegistroHerramientas,
        politica: PoliticaAprobacion,
        puerta: PuertaHumana,
        auditoria: Auditoria,
        traza: Traza,
        punto_de_control: PuntoDeControl | None = None,
        max_pasos: int = 10,
    ) -> None:
        self.cliente = cliente
        self.registro = registro
        self.politica = politica
        self.puerta = puerta
        self.auditoria = auditoria
        self.traza = traza
        self.punto_de_control = punto_de_control
        self.max_pasos = max_pasos
        self.mensajes: list[dict] = []
        # Lo que verá la persona al decidir: el reclamo y los datos que el agente leyó.
        self.contexto: dict[str, str] = {}

    # ------------------------------------------------------------------ #
    # Entradas públicas
    # ------------------------------------------------------------------ #
    def atender(self, mensaje: str) -> Resultado:
        """Atiende un reclamo nuevo desde cero."""
        self.traza.entrada(mensaje)
        self.mensajes = [{"role": "user", "content": mensaje}]
        self.contexto = {"Reclamo del cliente": mensaje}
        return self._bucle()

    def reanudar(self, decision: Decision | None = None) -> Resultado:
        """Retoma una conversación en pausa aplicando la decisión humana que faltaba.

        Si no se pasa `decision`, se la pide a la puerta (por ejemplo, por consola).
        """
        estado = self.punto_de_control.cargar()
        self.mensajes = estado["mensajes"]  # dicts guardados; vuelven a la API tal cual
        self.contexto = estado["contexto"]
        resultados = estado["resultados_listos"]
        primera, *resto = estado["llamadas_pendientes"]
        self.traza.nota("Reanudando:", f"conversación en pausa desde {estado['guardado_en']}")

        decision = decision or self.puerta.pedir(primera, self.contexto)
        if decision is None:
            return Resultado("en_espera", "La decisión humana sigue pendiente.", primera)
        resultados.append(self._aplicar_decision(primera, decision))
        en_espera = self._atender_llamadas(resto, resultados)
        if en_espera is not None:
            return en_espera

        self.punto_de_control.borrar()
        self.mensajes.append({"role": "user", "content": resultados})  # un solo mensaje
        return self._bucle()

    # ------------------------------------------------------------------ #
    # El patrón
    # ------------------------------------------------------------------ #
    def _bucle(self) -> Resultado:
        """Pide al modelo el siguiente paso hasta que responda sin herramientas."""
        for paso in range(1, self.max_pasos + 1):
            self.traza.seccion(f"Paso {paso}")
            respuesta = self.cliente.completar(
                self.mensajes, sistema=SISTEMA, herramientas=self.registro.a_api()
            )
            self.mensajes.append({"role": "assistant", "content": respuesta.content})
            pensamientos = pensamientos_de(respuesta)
            for pensamiento in pensamientos:
                self.traza.pensamiento(pensamiento)

            llamadas = [Llamada.de_bloque(b) for b in llamadas_de(respuesta)]
            if not llamadas:
                texto = texto_de(respuesta)
                self.traza.respuesta(texto, titulo="Resumen del agente para el equipo")
                return Resultado("terminado", texto)

            razones = "\n".join([*pensamientos, texto_de(respuesta)]).strip()
            self.contexto["Por qué lo propone el agente"] = razones or "(sin explicación)"
            resultados: list[dict] = []
            en_espera = self._atender_llamadas(llamadas, resultados)
            if en_espera is not None:
                return en_espera
            self.mensajes.append({"role": "user", "content": resultados})  # un solo mensaje

        aviso = f"Se alcanzó el tope de {self.max_pasos} pasos; el caso queda para revisión humana."
        self.traza.nota("Tope:", aviso, estilo="red")
        return Resultado("tope", aviso)

    def _atender_llamadas(self, llamadas: list[Llamada], resultados: list[dict]) -> Resultado | None:
        """Pasa cada llamada por la política. Devuelve un Resultado solo si hay que pausar."""
        for i, llamada in enumerate(llamadas):
            nivel = self.politica.evaluar(llamada.nombre, llamada.entrada)
            self.traza.accion(f"{llamada.nombre} · {nivel.value}", llamada.entrada)
            if nivel is not Nivel.APROBAR:
                resultados.append(self._ejecutar(llamada, nivel))
                continue
            decision = self.puerta.pedir(llamada, self.contexto)
            if decision is None:  # nadie puede decidir ahora: pausa duradera
                return self._pausar(llamadas[i:], resultados)
            resultados.append(self._aplicar_decision(llamada, decision))
        return None

    def _aplicar_decision(self, llamada: Llamada, decision: Decision) -> dict:
        """Aprobar ejecuta; editar ejecuta con la corrección; rechazar no ejecuta y explica."""
        self.auditoria.registrar("decision", {
            "herramienta": llamada.nombre, "argumentos": llamada.entrada, "decision": decision.tipo,
            "motivo": decision.motivo, "cambios": decision.cambios, "revisor": decision.revisor,
        })
        detalle = f" ({decision.motivo})" if decision.motivo else ""
        self.traza.nota("Decisión humana:", f"{decision.tipo} por {decision.revisor}{detalle}", "red")

        if decision.tipo == "rechazar":
            self.politica.recordar_rechazo(llamada.nombre, llamada.entrada)
            texto = RECHAZO.format(revisor=decision.revisor, motivo=decision.motivo or "sin motivo")
            self.traza.observacion(texto)
            return resultado_herramienta(llamada.id, texto)
        if decision.tipo == "editar":
            cambios = ", ".join(f"{k}: {llamada.entrada.get(k)} -> {v}" for k, v in decision.cambios.items())
            nota = (f"Una persona ({decision.revisor}) corrigió la acción antes de ejecutarla "
                    f"({cambios}). Motivo: {decision.motivo or 'sin motivo'}. Resultado: ")
            corregida = Llamada(llamada.id, llamada.nombre, {**llamada.entrada, **decision.cambios})
            return self._ejecutar(corregida, Nivel.APROBAR, nota, decision.revisor)
        return self._ejecutar(llamada, Nivel.APROBAR, f"Aprobado por {decision.revisor}. ", decision.revisor)

    def _ejecutar(
        self, llamada: Llamada, nivel: Nivel, nota: str = "", autorizado_por: str = "política"
    ) -> dict:
        """Ejecuta la herramienta, la registra en la auditoría y arma su `tool_result`."""
        texto, es_error = self.registro.ejecutar(llamada.nombre, llamada.entrada)
        self.traza.observacion(texto, es_error)
        if nivel is Nivel.NOTIFICAR:
            self.traza.nota("Aviso al equipo:", f"{llamada.nombre} se ejecutó sin pausa (nivel notificar).")
        if nivel is Nivel.AUTOMATICO and not es_error:
            self.contexto[f"{llamada.nombre} {json.dumps(llamada.entrada, ensure_ascii=False)}"] = texto
        self.auditoria.registrar("ejecutada", {
            "herramienta": llamada.nombre, "argumentos": llamada.entrada, "nivel": nivel.value,
            "autorizado_por": autorizado_por, "resultado": texto, "es_error": es_error,
        })
        return resultado_herramienta(llamada.id, nota + texto, es_error)

    def _pausar(self, pendientes: list[Llamada], resultados: list[dict]) -> Resultado:
        """Guarda el punto de control y devuelve un resultado 'en espera'."""
        if self.punto_de_control is None:
            raise RuntimeError("Para pausar hace falta un PuntoDeControl.")
        self.punto_de_control.guardar(self.mensajes, resultados, pendientes, self.contexto)
        primera = pendientes[0]
        self.auditoria.registrar("pausa", {
            "herramienta": primera.nombre, "argumentos": primera.entrada,
            "nivel": Nivel.APROBAR.value, "punto_de_control": str(self.punto_de_control.ruta),
        })
        self.traza.nota("En pausa:", f"{primera.nombre} espera aprobación; estado guardado en "
                        f"{self.punto_de_control.ruta}", "red")
        return Resultado("en_espera", f"{primera.nombre} espera una decisión humana.", primera)
