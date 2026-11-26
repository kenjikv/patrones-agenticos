"""Un especialista: su propio prompt, sus propias herramientas y su propio modelo.

Cada especialista es un agente pequeño con un bucle de herramientas. Como solo
ve las herramientas de su área, su prompt puede ser corto y concreto.
"""

from __future__ import annotations

from typing import Any

from comun import RegistroHerramientas, Traza, llamadas_de, pensamientos_de, texto_de

MAX_PASOS = 6
MENSAJE_TOPE = (
    "No pude terminar de atender tu consulta. Un agente humano de FibraSur te contactará."
)


class Especialista:
    """Agente de un área (facturación, soporte, ventas o general)."""

    def __init__(
        self,
        nombre: str,
        descripcion: str,
        instrucciones: str,
        registro: RegistroHerramientas | None,
        modelo: str,
        cliente: Any,
        traza: Traza,
        esfuerzo: str | None = None,
        max_pasos: int = MAX_PASOS,
    ) -> None:
        """Guarda la configuración del especialista.

        `descripcion` la lee el enrutador para decidir; `instrucciones` es el
        prompt de sistema que lee el propio especialista al atender.
        """
        self.nombre = nombre
        self.descripcion = descripcion
        self.instrucciones = instrucciones
        self.registro = registro
        self.modelo = modelo
        self.cliente = cliente
        self.traza = traza
        self.esfuerzo = esfuerzo
        self.max_pasos = max_pasos

    def atender(self, mensaje: str, id_cliente: str, indicacion: str | None = None) -> str:
        """Responde un mensaje con un bucle de herramientas de a lo sumo `max_pasos` llamadas.

        Sin herramientas, el bucle termina en la primera vuelta: una sola llamada.
        `indicacion` es una orden extra de la mesa (por ejemplo, pedir una aclaración).
        Si se alcanza el tope, devuelve un mensaje de derivación a un humano.
        """
        sistema = f"{self.instrucciones}\n\nCliente identificado: {id_cliente}."
        if indicacion:
            sistema += f"\n\n{indicacion}"
        herramientas = self.registro.a_api() if self.registro else None
        mensajes: list[dict] = [{"role": "user", "content": mensaje}]

        for _ in range(self.max_pasos):
            respuesta = self.cliente.completar(
                mensajes,
                sistema=sistema,
                herramientas=herramientas,
                modelo=self.modelo,
                esfuerzo=self.esfuerzo,
            )
            for pensamiento in pensamientos_de(respuesta):
                self.traza.pensamiento(pensamiento)

            llamadas = llamadas_de(respuesta)
            if not llamadas:
                return texto_de(respuesta)

            # El modelo pidió herramientas: las ejecutamos y devolvemos todos
            # los resultados en un solo mensaje del usuario.
            mensajes.append({"role": "assistant", "content": respuesta.content})
            resultados = []
            for llamada in llamadas:
                self.traza.accion(llamada.name, llamada.input)
                resultado = self.registro.resolver(llamada)
                self.traza.observacion(resultado["content"], resultado.get("is_error", False))
                resultados.append(resultado)
            mensajes.append({"role": "user", "content": resultados})

        self.traza.nota("Tope:", f"{self.nombre} alcanzó {self.max_pasos} pasos.", estilo="red")
        return MENSAJE_TOPE
