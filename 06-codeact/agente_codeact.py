"""Agente CodeAct: actúa escribiendo código Python en lugar de llamar herramientas JSON.

Wang et al. (2024), «Executable Code Actions Elicit Better LLM Agents». El agente
tiene una sola herramienta, `ejecutar_python`. Cada acción es un bloque de código;
la observación es lo que imprimió o el traceback. Como el intérprete conserva las
variables, una acción puede apoyarse en lo que calcularon las anteriores.
"""

from __future__ import annotations

from typing import Any

from comun import Herramienta, Traza, llamadas_de, pensamientos_de, resultado_herramienta, texto_de
from interprete import Interprete, ResultadoEjecucion

SISTEMA = """Eres un analista de datos de una cadena de tiendas en Bolivia (montos en bolivianos, Bs).
Respondes preguntas de negocio escribiendo código Python que ejecutas con la herramienta ejecutar_python.
Antes de concluir, revisa los datos (tipos, nulos, valores raros) y decide cómo tratarlos.
Cada cifra de tu respuesta debe salir de una ejecución que hayas visto.
Prefiere pocas acciones que hagan mucho: un bloque puede encadenar varios pasos.
Escribe código legible (una instrucción por línea, nombres claros): una persona revisará cada acción.
Al terminar, responde en español y en Markdown: la conclusión con sus cifras clave,
cómo trataste los datos sucios y qué archivos guardaste."""

DESCRIPCION_HERRAMIENTA = """Ejecuta código Python en un intérprete persistente, como una celda de Jupyter.
- El estado persiste: variables, funciones e importaciones siguen disponibles en las llamadas siguientes.
- Ya están cargados: pd (pandas), np (numpy), plt (matplotlib, sin pantalla),
  cargar_ventas() -> DataFrame con datos/ventas.csv tal cual
  (columnas: fecha, sucursal, categoria, producto, cantidad, precio_unitario, vendedor),
  guardar_grafico(nombre) -> guarda la figura actual como PNG y la cierra.
- El directorio actual es la carpeta de salidas: guarda ahí tus archivos (por ejemplo con df.to_csv).
- Usa print() para ver resultados; si la última línea es una expresión, también se muestra su valor.
- Recibes lo impreso y, si algo falla, el traceback completo para que corrijas.
- Cada ejecución tiene un límite de {limite:g} s; si lo supera, el intérprete se reinicia y se pierde el estado.
- Las salidas muy largas se recortan: imprime resúmenes, no tablas enteras."""

AVISO_TOPE = "Se alcanzó el tope de {n} pasos sin una respuesta final. Revisa la traza o sube max_pasos."


class AgenteCodeAct:
    """Bucle CodeAct: el modelo escribe código, el intérprete lo ejecuta y la salida vuelve al modelo."""

    def __init__(self, cliente: Any, interprete: Interprete, traza: Traza, max_pasos: int = 8) -> None:
        self.cliente = cliente
        self.interprete = interprete
        self.traza = traza
        self.max_pasos = max_pasos
        self.acciones: list[tuple[str, ResultadoEjecucion]] = []
        # Usamos Herramienta solo para describirla a la API; la ejecución la hacemos
        # en el bucle porque la observación (salida o traceback) es el centro del patrón.
        self.herramienta = Herramienta(
            nombre="ejecutar_python",
            descripcion=DESCRIPCION_HERRAMIENTA.format(limite=interprete.tiempo_limite),
            funcion=interprete.ejecutar,
            parametros={"codigo": {"type": "string", "description": "Código Python a ejecutar."}},
        )

    def resolver(self, pregunta: str) -> str:
        """Responde `pregunta` alternando acciones de código y observaciones hasta concluir."""
        self.traza.entrada(pregunta)
        mensajes: list[dict] = [{"role": "user", "content": pregunta}]

        for paso in range(1, self.max_pasos + 1):
            self.traza.seccion(f"Paso {paso}")
            respuesta = self.cliente.completar(
                mensajes, sistema=SISTEMA, herramientas=[self.herramienta.a_api()]
            )
            mensajes.append({"role": "assistant", "content": respuesta.content})
            for pensamiento in pensamientos_de(respuesta):
                self.traza.pensamiento(pensamiento)

            llamadas = llamadas_de(respuesta)
            if not llamadas:  # sin código que ejecutar: es la respuesta final
                return texto_de(respuesta)

            resultados = []
            for llamada in llamadas:
                codigo = llamada.input.get("codigo", "")
                self.traza.accion("ejecutar_python")
                self.traza.codigo(codigo)

                resultado = self.interprete.ejecutar(codigo)
                self.acciones.append((codigo, resultado))
                observacion = resultado.observacion()
                self.traza.observacion(f"({resultado.duracion:.1f} s) {observacion}", es_error=not resultado.ok)
                # Un traceback no es una excepción del agente: es una observación más,
                # marcada como error para que el modelo lea qué falló y lo corrija.
                resultados.append(resultado_herramienta(llamada.id, observacion, es_error=not resultado.ok))

            mensajes.append({"role": "user", "content": resultados})

        return AVISO_TOPE.format(n=self.max_pasos)
