"""Agente ReAct: alterna Pensamiento -> Acción -> Observación hasta poder responder.

La versión de 2022 (Yao et al.) le pedía al modelo escribir "Thought:", "Action:"
y leía "Observation:" del texto. Hoy el ciclo es nativo de la API:

- Pensamiento  = bloques `thinking` (resumen del razonamiento del modelo).
- Acción       = bloques `tool_use` (qué herramienta y con qué argumentos).
- Observación  = bloques `tool_result` que devolvemos nosotros.

No hay plan fijo: cada observación entra al historial y el modelo decide con
ella el paso siguiente. El bucle de `investigar` es todo el patrón.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from comun import RegistroHerramientas, Traza, llamadas_de, pensamientos_de, texto_de

SISTEMA = """Eres el ingeniero de guardia de una tienda en línea e investigas un incidente de producción.
Solo puedes leer datos mediante las herramientas: métricas, logs, despliegues y runbooks. Trabaja en español.
Avanza de a poco: consulta, lee lo que observaste y decide la siguiente consulta a partir de eso.
No afirmes nada que no hayas visto en una observación. Si aparece una explicación alternativa, compruébala con datos antes de descartarla.
Cuando tengas la causa confirmada, responde sin usar más herramientas, en Markdown, con estas secciones:
## Causa raíz
## Evidencia (cada dato con la herramienta de la que salió)
## Hipótesis descartadas (y qué dato las descarta)
## Acción recomendada"""

SISTEMA_CIERRE = """Eres el ingeniero de guardia de una tienda en línea. La investigación de un incidente
se detuvo por alcanzar el tope de pasos. Con la bitácora que recibes (y nada más), escribe en Markdown:
## Lo que se sabe
## Hipótesis más probable (indica que no está confirmada si no lo está)
## Qué falta comprobar
No inventes datos que no aparezcan en la bitácora."""


@dataclass
class Paso:
    """Un ciclo ReAct: lo que el modelo pensó, las acciones que pidió y lo que observó."""

    numero: int
    pensamiento: str
    acciones: list[dict] = field(default_factory=list)  # {"herramienta": str, "entrada": dict}
    observaciones: list[dict] = field(default_factory=list)  # {"texto": str, "es_error": bool}

    def a_markdown(self) -> str:
        """Texto del paso para la bitácora (y para el cierre cuando se acaba el tope)."""
        partes = [f"### Paso {self.numero}", f"**Pensamiento:** {self.pensamiento or '(sin resumen)'}"]
        for accion, observacion in zip(self.acciones, self.observaciones):
            etiqueta = "Observación (error)" if observacion["es_error"] else "Observación"
            partes.append(f"**Acción:** `{accion['herramienta']}({accion['entrada']})`")
            partes.append(f"**{etiqueta}:**\n```\n{observacion['texto']}\n```")
        return "\n\n".join(partes)


@dataclass
class Resultado:
    """Lo que entrega una investigación: la respuesta, los pasos y si terminó por sí sola."""

    respuesta: str
    pasos: list[Paso]
    completa: bool


class AgenteReAct:
    """Investiga una pregunta en un bucle Pensamiento -> Acción -> Observación con tope de pasos."""

    def __init__(self, cliente: Any, registro: RegistroHerramientas, traza: Traza, max_pasos: int = 10) -> None:
        self.cliente = cliente
        self.registro = registro
        self.traza = traza
        self.max_pasos = max_pasos

    def investigar(self, pregunta: str) -> Resultado:
        """Corre el bucle ReAct hasta que el modelo responda o se alcance `max_pasos`."""
        self.traza.entrada(pregunta)
        mensajes: list[dict] = [{"role": "user", "content": pregunta}]
        pasos: list[Paso] = []

        for numero in range(1, self.max_pasos + 1):
            self.traza.seccion(f"Paso {numero}")
            respuesta = self.cliente.completar(mensajes, sistema=SISTEMA, herramientas=self.registro.a_api())
            # El historial solo crece: el turno del modelo va tal cual (con sus bloques thinking).
            mensajes.append({"role": "assistant", "content": respuesta.content})

            # 1. Pensamiento
            pensamiento = "\n".join(pensamientos_de(respuesta))
            self.traza.pensamiento(pensamiento)

            # Criterio de parada: el modelo ya no pide acciones, entonces esto es su respuesta.
            llamadas = llamadas_de(respuesta)
            if not llamadas:
                return Resultado(texto_de(respuesta), pasos, completa=True)

            # 2. Acción y 3. Observación (todas las del turno vuelven en un solo mensaje user)
            paso = Paso(numero, pensamiento)
            resultados = []
            for llamada in llamadas:
                self.traza.accion(llamada.name, llamada.input)
                bloque = self.registro.resolver(llamada)
                es_error = bloque.get("is_error", False)
                self.traza.observacion(bloque["content"], es_error)
                paso.acciones.append({"herramienta": llamada.name, "entrada": dict(llamada.input)})
                paso.observaciones.append({"texto": bloque["content"], "es_error": es_error})
                resultados.append(bloque)
            mensajes.append({"role": "user", "content": resultados})
            pasos.append(paso)

        # Tope alcanzado sin respuesta: cerrar con lo averiguado, sin más herramientas.
        return self._cerrar_incompleta(pregunta, pasos)

    def _cerrar_incompleta(self, pregunta: str, pasos: list[Paso]) -> Resultado:
        """Pide un resumen honesto a partir de la bitácora cuando el bucle llega al tope."""
        self.traza.seccion("Tope de pasos alcanzado")
        self.traza.nota("⏹", f"Se alcanzaron {self.max_pasos} pasos sin respuesta; se cierra con lo averiguado.", "red")
        bitacora = "\n\n".join(paso.a_markdown() for paso in pasos)
        mensaje = f"Pregunta original: {pregunta}\n\nBitácora de la investigación:\n\n{bitacora}"
        respuesta = self.cliente.completar(mensaje, sistema=SISTEMA_CIERRE, esfuerzo="low")
        aviso = f"> Investigación incompleta: se alcanzó el tope de {self.max_pasos} pasos.\n\n"
        return Resultado(aviso + texto_de(respuesta), pasos, completa=False)
