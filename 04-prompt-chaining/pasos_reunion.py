"""Los eslabones del caso «de la reunión al seguimiento» y la cadena que los une.

Cada método hace una sola cosa fácil y lee del contexto solo lo que necesita:
la minuta sale de los hechos (no de la transcripción), el correo sale de la
minuta y la traducción sale del correo.
"""

from __future__ import annotations

import json
import re
from typing import Any

from cadena import Cadena, Compuerta, Contexto, Eslabon, Veredicto
from comun import Traza, texto_de
from modelos_reunion import HechosReunion

POR_DEFINIR = "por definir"

# Palabras muy frecuentes en español y raras en inglés: bastan para notar una traducción fallida.
PALABRAS_ESPANOL = {"de", "la", "que", "el", "los", "las", "para", "con", "por", "del", "una", "y"}
MAXIMO_ESPANOL = 0.10

TONOS = {
    "formal": "formal y profesional, tratando de usted",
    "cercano": "cercano y amable, tratando de tú, sin perder claridad",
}

PROMPT_EXTRAER = """Lee la transcripción de una reunión y extrae solo lo que de verdad se dijo.
- Decisiones: acuerdos explícitos del grupo. Una propuesta que nadie aceptó no es una decisión.
- Tareas: compromisos concretos. Pon responsable solo si alguien la asumió o se la asignaron;
  si no, null. Pon fecha límite solo si se dijo y es inequívoca; si no, null. No deduzcas nada.
- Dudas: cada fecha o responsable ambiguo, explicado en una frase.
- Temas abiertos: lo que se discutió sin cerrarse. Ignora la charla que no es de trabajo.
- Si no hubo decisiones ni tareas, deja esas listas vacías.

<transcripcion>
{transcripcion}
</transcripcion>"""

PROMPT_MINUTA = """Redacta en Markdown la minuta de una reunión usando SOLO los hechos de abajo.
No agregues tareas, fechas, responsables ni decisiones que no estén en ellos.
Secciones: título con el asunto, asistentes, decisiones, tabla de tareas
(tarea | responsable | fecha límite), temas abiertos y puntos por confirmar.
Omite las secciones vacías. Donde un dato diga «por definir», escríbelo así.
Devuelve solo la minuta.

<hechos>
{hechos}
</hechos>"""

PROMPT_CORREO = """Escribe el correo de seguimiento de una reunión a partir de su minuta.
Tono: {tono}.
- Empieza con una línea «Asunto: ...».
- Resume las decisiones, lista las tareas con responsable y fecha, y pide que se confirme
  todo lo que está «por definir».
- Menos de 200 palabras. No añadas nada que no esté en la minuta.
- Español de Latinoamérica: «ustedes», nunca «vosotros».
Devuelve solo el correo.

<minuta>
{minuta}
</minuta>"""

SISTEMA_TRADUCTOR = "Eres traductor profesional del español al inglés. Respondes siempre en inglés."

PROMPT_TRADUCIR = """Traduce al inglés el correo completo de abajo: asunto, saludo, listas y
despedida. Conserva el formato Markdown y los nombres propios. «por definir» se traduce «TBD».
Devuelve solo el correo en inglés.

<correo>
{correo}
</correo>"""

PROMPT_UN_SOLO = """Lee la transcripción de una reunión y entrega, en Markdown y en este orden:
1. Minuta: asunto, asistentes, decisiones, temas abiertos y puntos por confirmar.
2. Tabla de tareas (tarea | responsable | fecha límite). Si falta un responsable o una fecha,
   escribe «por definir»; no inventes.
3. Correo de seguimiento en español, tono {tono}, de menos de 200 palabras.
4. El mismo correo traducido al inglés.
Usa solo lo que se acordó en la reunión.

<transcripcion>
{transcripcion}
</transcripcion>"""


class PasosReunion:
    """Los cuatro eslabones y las dos compuertas del caso; reciben el cliente por constructor."""

    def __init__(self, cliente: Any, tono: str = "cercano") -> None:
        if tono not in TONOS:
            raise ValueError(f"Tono desconocido: {tono}. Opciones: {', '.join(TONOS)}.")
        self.cliente = cliente
        self.tono = tono
        self.modelo = cliente.config.modelo
        self.modelo_rapido = cliente.config.modelo_rapido

    def extraer_hechos(self, contexto: Contexto) -> HechosReunion:
        """Eslabón 1: convierte la transcripción en hechos estructurados (salida validada)."""
        prompt = PROMPT_EXTRAER.format(transcripcion=contexto["entrada"])
        return self.cliente.estructurado(HechosReunion, prompt, modelo=self.modelo)

    def hay_acuerdos(self, contexto: Contexto) -> Veredicto:
        """Compuerta: corta si no hubo decisiones ni tareas y avisa de los datos que faltan."""
        hechos: HechosReunion = contexto["extraer_hechos"]
        if not hechos.decisiones and not hechos.tareas:
            return Veredicto(
                continuar=False,
                motivo="La reunión no dejó decisiones ni tareas: no hay nada que minutar.",
            )
        avisos = [
            f"«{tarea.descripcion}»: {' y '.join(tarea.pendientes())} {POR_DEFINIR}."
            for tarea in hechos.tareas
            if tarea.pendientes()
        ]
        avisos += [f"Por confirmar: {duda}" for duda in hechos.dudas]
        return Veredicto(continuar=True, avisos=avisos)

    def redactar_minuta(self, contexto: Contexto) -> str:
        """Eslabón 2: redacta la minuta a partir SOLO de los hechos, con los vacíos marcados."""
        hechos = hechos_con_pendientes(contexto["extraer_hechos"])
        prompt = PROMPT_MINUTA.format(hechos=json.dumps(hechos, ensure_ascii=False, indent=2))
        return texto_de(self.cliente.completar(prompt, modelo=self.modelo, esfuerzo="low"))

    def redactar_correo(self, contexto: Contexto) -> str:
        """Eslabón 3: escribe el correo de seguimiento a partir de la minuta, con el tono pedido."""
        prompt = PROMPT_CORREO.format(tono=TONOS[self.tono], minuta=contexto["redactar_minuta"])
        return texto_de(self.cliente.completar(prompt, modelo=self.modelo, esfuerzo="low"))

    def traducir_correo(self, contexto: Contexto) -> str:
        """Eslabón 4: traduce el correo al inglés con el modelo rápido (tarea sencilla)."""
        prompt = PROMPT_TRADUCIR.format(correo=contexto["redactar_correo"])
        respuesta = self.cliente.completar(
            prompt, sistema=SISTEMA_TRADUCTOR, modelo=self.modelo_rapido, esfuerzo="low"
        )
        return texto_de(respuesta)

    def traduccion_en_ingles(self, contexto: Contexto) -> Veredicto:
        """Compuerta final: con una cuenta simple, comprueba que la traducción no siga en español."""
        palabras = re.findall(r"[a-záéíóúñü]+", contexto["traducir_correo"].lower())
        proporcion = sum(p in PALABRAS_ESPANOL for p in palabras) / max(len(palabras), 1)
        if proporcion > MAXIMO_ESPANOL:
            return Veredicto(
                continuar=False,
                motivo=f"La traducción sigue en español ({proporcion:.0%} de palabras típicas).",
            )
        return Veredicto(continuar=True)


def hechos_con_pendientes(hechos: HechosReunion) -> dict:
    """Copia de los hechos donde cada responsable o fecha vacía dice «por definir».

    Lo hace el código, no el modelo: así nadie «completa» un dato que no se acordó.
    """
    datos = hechos.model_dump()
    for tarea in datos["tareas"]:
        tarea["responsable"] = tarea["responsable"] or POR_DEFINIR
        tarea["fecha_limite"] = tarea["fecha_limite"] or POR_DEFINIR
    return datos


def construir_cadena(cliente: Any, tono: str, traza: Traza) -> Cadena:
    """Arma la cadena del caso: extraer, compuerta, minuta, correo, traducción y compuerta final."""
    pasos = PasosReunion(cliente, tono)
    return Cadena(
        [
            Eslabon("extraer_hechos", pasos.extraer_hechos, pasos.modelo),
            Compuerta("hay_acuerdos", pasos.hay_acuerdos),
            Eslabon("redactar_minuta", pasos.redactar_minuta, pasos.modelo),
            Eslabon("redactar_correo", pasos.redactar_correo, pasos.modelo),
            Eslabon("traducir_correo", pasos.traducir_correo, pasos.modelo_rapido),
            Compuerta("traduccion_en_ingles", pasos.traduccion_en_ingles),
        ],
        traza,
    )


def un_solo_prompt(cliente: Any, transcripcion: str, tono: str) -> str:
    """Contraste: minuta, tareas y correo ES/EN en UNA sola llamada, sin compuertas."""
    prompt = PROMPT_UN_SOLO.format(tono=TONOS[tono], transcripcion=transcripcion)
    return texto_de(cliente.completar(prompt, modelo=cliente.config.modelo))
