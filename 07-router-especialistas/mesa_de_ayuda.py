"""La mesa de ayuda: clasificar -> derivar -> responder.

Es el patrón completo en un método: el enrutador elige, la mesa aplica el umbral
de confianza y el especialista elegido atiende con sus propias herramientas.
"""

from __future__ import annotations

from dataclasses import dataclass

from comun import Traza
from enrutador import Enrutador, Ruta
from especialista import Especialista

INDICACION_ACLARAR = (
    "La mesa de ayuda no pudo saber de qué trata el mensaje. No adivines: pide al cliente, "
    "en una o dos frases, que aclare si su consulta es sobre su factura, su conexión o su plan."
)


@dataclass
class Atencion:
    """Resultado de atender un mensaje: la ruta, quién respondió, qué dijo y cuánto costó."""

    mensaje: str
    ruta: Ruta
    especialista: str
    modelo: str
    respuesta: str
    aclaracion: bool  # True si se derivó a general por baja confianza
    llamadas: int
    costo_enrutador: float
    costo_total: float


class MesaDeAyuda:
    """Coordina al enrutador y a los especialistas para atender cada mensaje."""

    def __init__(self, enrutador: Enrutador, especialistas: dict[str, Especialista], traza: Traza) -> None:
        """Recibe el enrutador y los especialistas, que comparten un mismo cliente LLM."""
        self.enrutador = enrutador
        self.especialistas = especialistas
        self.traza = traza

    def atender(self, mensaje: str, id_cliente: str) -> Atencion:
        """Clasifica el mensaje, lo deriva al especialista adecuado y devuelve la atención."""
        uso = self.enrutador.cliente.uso  # contador compartido: sirve para medir cada paso
        llamadas_antes, costo_antes = uso.llamadas, uso.costo_usd
        self.traza.entrada(mensaje)

        # 1. Clasificar: una llamada barata con el modelo rápido.
        ruta = self.enrutador.clasificar(mensaje)
        costo_enrutador = uso.costo_usd - costo_antes
        self.traza.nota("Ruta:", f"{ruta.especialista} · confianza {ruta.confianza:.2f} · {ruta.motivo}")

        # 2. Derivar: con poca confianza no se adivina, se pide una aclaración.
        if self.enrutador.es_confiable(ruta):
            especialista, indicacion = self.especialistas[ruta.especialista], None
        else:
            especialista, indicacion = self.especialistas["general"], INDICACION_ACLARAR
            self.traza.nota(
                "Derivación:",
                f"confianza bajo el umbral {self.enrutador.umbral} -> general pide una aclaración",
                estilo="red",
            )
        self.traza.nota("Especialista:", f"{especialista.nombre} ({especialista.modelo})", estilo="cyan")

        # 3. Responder: el especialista usa sus propias herramientas.
        respuesta = especialista.atender(mensaje, id_cliente, indicacion)
        self.traza.respuesta(respuesta, titulo=f"Respuesta de {especialista.nombre}")

        return Atencion(
            mensaje=mensaje,
            ruta=ruta,
            especialista=especialista.nombre,
            modelo=especialista.modelo,
            respuesta=respuesta,
            aclaracion=indicacion is not None,
            llamadas=uso.llamadas - llamadas_antes,
            costo_enrutador=costo_enrutador,
            costo_total=uso.costo_usd - costo_antes,
        )
