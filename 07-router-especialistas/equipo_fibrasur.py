"""El caso de uso: la mesa de ayuda de FibraSur, un proveedor de internet ficticio.

Aquí viven los datos (JSON locales), las funciones que usan los especialistas
como herramientas y la receta que arma los cuatro especialistas.
"""

from __future__ import annotations

import json
from datetime import date, timedelta
from pathlib import Path
from typing import Any

from comun import Herramienta, RegistroHerramientas, Traza
from especialista import Especialista

FRANJAS_VISITA = ["mañana (08:00-12:00)", "tarde (14:00-18:00)"]

# ---------------------------------------------------------------------- #
# Prompts de cada especialista
# ---------------------------------------------------------------------- #
FORMATO = """Afirma solo lo que confirmen tus herramientas.
Responde en español, en un máximo de 6 líneas, con montos en Bs."""

INSTRUCCIONES_FACTURACION = f"""Eres el especialista de facturación de FibraSur.
- Consulta siempre las facturas del cliente antes de responder; no supongas montos.
- Si hay un cobro duplicado o erróneo que coincide con lo que reporta el cliente,
  registra el reclamo y dale el número.
- Si no encuentras nada irregular, explica los cargos.
{FORMATO}"""

INSTRUCCIONES_SOPORTE = f"""Eres el especialista de soporte técnico de FibraSur.
- Empieza siempre con diagnosticar_linea.
- Si hay una incidencia activa en la zona del cliente, explícala con su hora estimada
  de solución y no agendes visita: un técnico en casa no la resolvería.
- Si la falla es solo de su línea, agenda una visita en la franja que pida el cliente;
  si no indicó franja, ofrécele las franjas sin agendar.
{FORMATO}"""

INSTRUCCIONES_VENTAS = f"""Eres el especialista de ventas de FibraSur.
- Usa listar_planes para conocer la oferta y cotizar_cambio_plan para dar el precio exacto.
- Solo cotiza: el cambio se confirma cuando el cliente responde «acepto».
{FORMATO}"""

INSTRUCCIONES_GENERAL = """Eres el agente de atención general de FibraSur. Contesta saludos y
preguntas simples sobre la empresa con estos datos:
- Atención al cliente: lunes a viernes de 08:00 a 20:00 y sábados de 09:00 a 13:00.
  Domingos y feriados, cerrado.
- Soporte técnico por chat: las 24 horas.
- Oficinas: Av. Los Pinos 450 (barrio Centro) y Calle Sauce 12 (barrio Norte).
- Medios de pago: app FibraSur, bancos y agentes autorizados.
No tienes acceso a facturas, diagnósticos ni planes del cliente.
Responde en español, en una a tres frases."""


# ---------------------------------------------------------------------- #
# Datos y operaciones
# ---------------------------------------------------------------------- #
class BaseDatosFibraSur:
    """Lee los JSON de `datos/` y ofrece las operaciones que usan las herramientas.

    Las operaciones que "escriben" (reclamo, visita) solo agregan una línea a un
    archivo de `salidas/`: nada sale de la computadora.
    """

    def __init__(self, carpeta_datos: Path, carpeta_salidas: Path) -> None:
        """Carga clientes, facturas, planes e incidencias en memoria."""
        self.clientes = {c["id"]: c for c in self._leer(carpeta_datos / "clientes.json")}
        self.facturas = self._leer(carpeta_datos / "facturas.json")
        self.planes = self._leer(carpeta_datos / "planes.json")
        self.incidencias = self._leer(carpeta_datos / "incidencias.json")
        self.salidas = carpeta_salidas

    @staticmethod
    def _leer(ruta: Path) -> Any:
        return json.loads(ruta.read_text(encoding="utf-8"))

    def cliente(self, id_cliente: str) -> dict:
        """Devuelve un cliente o falla con un mensaje que el modelo pueda leer."""
        if id_cliente not in self.clientes:
            raise ValueError(f"No existe el cliente {id_cliente}.")
        return self.clientes[id_cliente]

    def _agregar_linea(self, archivo: str, registro: dict) -> int:
        """Agrega un registro JSON a `salidas/archivo` y devuelve su número de línea."""
        self.salidas.mkdir(parents=True, exist_ok=True)
        ruta = self.salidas / archivo
        previas = ruta.read_text(encoding="utf-8").count("\n") if ruta.exists() else 0
        with ruta.open("a", encoding="utf-8") as f:
            f.write(json.dumps(registro, ensure_ascii=False) + "\n")
        return previas + 1

    # --- Facturación -------------------------------------------------- #
    def consultar_facturas(self, id_cliente: str) -> list[dict]:
        """Facturas del cliente con su total, de la más reciente a la más antigua."""
        self.cliente(id_cliente)
        propias = [f for f in self.facturas if f["id_cliente"] == id_cliente]
        return [
            {**f, "total": sum(c["monto"] for c in f["cargos"])}
            for f in sorted(propias, key=lambda f: f["mes"], reverse=True)
        ]

    def registrar_reclamo(self, id_cliente: str, mes: str, motivo: str) -> dict:
        """Registra un reclamo sobre la factura de un mes y devuelve su número."""
        self.cliente(id_cliente)
        if not any(f["id_cliente"] == id_cliente and f["mes"] == mes for f in self.facturas):
            raise ValueError(f"El cliente {id_cliente} no tiene factura del mes {mes}.")
        numero = self._agregar_linea(
            "reclamos.jsonl", {"id_cliente": id_cliente, "mes": mes, "motivo": motivo}
        )
        return {"numero_reclamo": f"RCL-{numero:04d}", "estado": "registrado",
                "plazo_respuesta": "5 días hábiles"}

    # --- Soporte técnico ---------------------------------------------- #
    def diagnosticar_linea(self, id_cliente: str) -> dict:
        """Estado de la línea del cliente y las incidencias activas de su zona."""
        cliente = self.cliente(id_cliente)
        activas = [
            i for i in self.incidencias if i["zona"] == cliente["zona"] and i["estado"] == "activa"
        ]
        return {"zona": cliente["zona"], "linea": cliente["linea"], "incidencias_activas": activas,
                "franjas_visita": FRANJAS_VISITA}

    def agendar_visita(self, id_cliente: str, franja: str) -> dict:
        """Agenda una visita técnica para el próximo día hábil en la franja pedida."""
        cliente = self.cliente(id_cliente)
        dia = date.today() + timedelta(days=1)
        while dia.weekday() >= 5:  # sábado o domingo
            dia += timedelta(days=1)
        numero = self._agregar_linea(
            "visitas.jsonl",
            {"id_cliente": id_cliente, "fecha": dia.isoformat(), "franja": franja,
             "direccion": cliente["direccion"]},
        )
        return {"numero_visita": f"VIS-{numero:04d}", "fecha": dia.isoformat(), "franja": franja}

    # --- Ventas ------------------------------------------------------- #
    def listar_planes(self) -> list[dict]:
        """Catálogo de planes con velocidad y precio mensual."""
        return self.planes

    def cotizar_cambio_plan(self, id_cliente: str, plan: str) -> dict:
        """Compara el plan actual del cliente con otro y calcula la diferencia mensual."""
        cliente = self.cliente(id_cliente)
        por_nombre = {p["nombre"].lower(): p for p in self.planes}
        if plan.lower() not in por_nombre:
            raise ValueError(f"No existe el plan '{plan}'. Planes: {', '.join(p['nombre'] for p in self.planes)}.")
        actual, nuevo = por_nombre[cliente["plan"].lower()], por_nombre[plan.lower()]
        diferencia = nuevo["precio_mensual"] - actual["precio_mensual"]
        return {
            "plan_actual": actual,
            "plan_nuevo": nuevo,
            "diferencia_mensual": diferencia,
            "cargo_por_cambio": 0 if diferencia >= 0 else 30,
            "aplica_desde": "el próximo ciclo de facturación",
        }


# ---------------------------------------------------------------------- #
# El equipo: cuatro especialistas con prompt, herramientas y modelo propios
# ---------------------------------------------------------------------- #
ID_CLIENTE = {"id_cliente": {"type": "string", "description": "Id del cliente, por ejemplo C-1042."}}


def crear_especialistas(cliente: Any, config: Any, traza: Traza, bd: BaseDatosFibraSur) -> dict[str, Especialista]:
    """Arma los cuatro especialistas de FibraSur, listos para que el enrutador los elija."""
    facturacion = RegistroHerramientas([
        Herramienta("consultar_facturas", "Facturas del cliente con el detalle de cargos y el total.",
                    bd.consultar_facturas, ID_CLIENTE),
        Herramienta("registrar_reclamo", "Registra un reclamo sobre la factura de un mes.",
                    bd.registrar_reclamo,
                    {**ID_CLIENTE,
                     "mes": {"type": "string", "description": "Mes de la factura, formato AAAA-MM."},
                     "motivo": {"type": "string", "description": "Qué está mal, con el monto."}}),
    ])
    soporte = RegistroHerramientas([
        Herramienta("diagnosticar_linea", "Estado de la línea del cliente e incidencias activas en su zona.",
                    bd.diagnosticar_linea, ID_CLIENTE),
        Herramienta("agendar_visita", "Agenda una visita técnica al domicilio para el próximo día hábil.",
                    bd.agendar_visita,
                    {**ID_CLIENTE, "franja": {"type": "string", "enum": FRANJAS_VISITA}}),
    ])
    ventas = RegistroHerramientas([
        Herramienta("listar_planes", "Catálogo de planes con velocidad y precio mensual.", bd.listar_planes),
        Herramienta("cotizar_cambio_plan", "Cotiza el cambio del plan actual del cliente a otro plan.",
                    bd.cotizar_cambio_plan,
                    {**ID_CLIENTE, "plan": {"type": "string", "description": "Nombre exacto, por ejemplo Fibra 300."}}),
    ])

    # Lo que razona sobre datos va al modelo grande; lo simple, al rápido.
    return {
        "facturacion": Especialista(
            "facturacion", "cobros, facturas, pagos no reflejados y reclamos por montos.",
            INSTRUCCIONES_FACTURACION, facturacion, config.modelo, cliente, traza),
        "soporte": Especialista(
            "soporte", "cortes, lentitud, módem o wifi que fallan, visitas técnicas.",
            INSTRUCCIONES_SOPORTE, soporte, config.modelo, cliente, traza),
        "ventas": Especialista(
            "ventas", "planes, precios de la oferta, cambios de plan y contrataciones.",
            INSTRUCCIONES_VENTAS, ventas, config.modelo_rapido, cliente, traza, esfuerzo="low"),
        "general": Especialista(
            "general", "saludos, horarios, oficinas, medios de pago y preguntas simples sobre la empresa.",
            INSTRUCCIONES_GENERAL, None, config.modelo_rapido, cliente, traza, esfuerzo="low"),
    }
