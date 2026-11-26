"""Ejecutor: el modelo rápido realiza un paso del plan con herramientas."""

from __future__ import annotations

from typing import Any
from urllib.parse import quote


from comun import RegistroHerramientas, Traza, llamadas_de, pensamientos_de, texto_de
from estado_plan import EstadoPlan, PasoPlan

PROMPT_EJECUTOR = """Eres el ejecutor de un equipo de investigación. Haz solo el paso que se \
te asigna, con las herramientas de Wikipedia en español: busca el artículo, léelo y extrae \
los datos. Los artículos largos llegan recortados: si el comienzo no trae el dato, mira la \
lista de secciones y pide la que corresponda (por ejemplo «Producción» o «Depósitos»).
Responde con un hallazgo breve (máximo 120 palabras): datos concretos, cifras con su año y \
unidad, y de qué artículo sale cada dato. Si Wikipedia no trae un dato, dilo. No agregues \
nada que no hayas leído ni escribas una lista de fuentes: el programa la agrega."""

AVISO_ULTIMA_VUELTA = "Es tu última vuelta: responde ya con el hallazgo, sin usar herramientas."


class Ejecutor:
    """Mini bucle de herramientas para un solo paso; devuelve un hallazgo con sus fuentes."""

    def __init__(
        self, cliente: Any, registro: RegistroHerramientas, traza: Traza, max_vueltas: int = 6
    ) -> None:
        self.cliente = cliente
        self.registro = registro
        self.traza = traza
        self.max_vueltas = max_vueltas

    def ejecutar(self, paso: PasoPlan, estado: EstadoPlan) -> str:
        """Realiza el paso y devuelve el hallazgo seguido de los artículos leídos."""
        tarea = (
            f"Objetivo general: {estado.objetivo}\n\n"
            f"Lo que ya se sabe (resumen):\n{estado.hallazgos(max_caracteres=400)}\n\n"
            f"Tu paso: {paso.descripcion}"
        )
        mensajes: list[dict] = [{"role": "user", "content": tarea}]
        fuentes: list[str] = []

        for vuelta in range(1, self.max_vueltas + 1):
            respuesta = self.cliente.completar(
                mensajes,
                sistema=PROMPT_EJECUTOR,
                herramientas=self.registro.a_api(),
                modelo=self.cliente.config.modelo_rapido,
                esfuerzo="low",
            )
            for pensamiento in pensamientos_de(respuesta):
                self.traza.pensamiento(pensamiento)

            llamadas = llamadas_de(respuesta)
            if not llamadas:  # el ejecutor ya tiene su hallazgo
                return self._con_fuentes(texto_de(respuesta), fuentes)

            mensajes.append({"role": "assistant", "content": respuesta.content})
            resultados: list[dict] = []
            for llamada in llamadas:
                self.traza.accion(llamada.name, llamada.input)
                bloque = self.registro.resolver(llamada)
                es_error = bloque.get("is_error", False)
                self.traza.observacion(bloque["content"], es_error, limite=300)
                if llamada.name == "leer_articulo" and not es_error:
                    # La primera línea trae el título real (ya resuelta la redirección).
                    titulo = bloque["content"].split("\n", 1)[0].removeprefix("Artículo: ")
                    if titulo not in fuentes:
                        fuentes.append(titulo)
                resultados.append(bloque)
            if vuelta == self.max_vueltas - 1:
                resultados.append({"type": "text", "text": AVISO_ULTIMA_VUELTA})
            mensajes.append({"role": "user", "content": resultados})

        # Tope alcanzado: se devuelve lo que haya, sin inventar un hallazgo.
        return self._con_fuentes(
            f"El paso no terminó dentro del tope de {self.max_vueltas} vueltas.", fuentes
        )

    @staticmethod
    def _con_fuentes(hallazgo: str, fuentes: list[str]) -> str:
        """Agrega al hallazgo los artículos leídos, con su enlace."""
        if not fuentes:
            return f"{hallazgo}\nFuentes: (no se leyó ningún artículo)"
        enlaces = "; ".join(
            f"[{t}](https://es.wikipedia.org/wiki/{quote(t.replace(' ', '_'))})" for t in fuentes
        )
        return f"{hallazgo}\nFuentes: {enlaces}"
