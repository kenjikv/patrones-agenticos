"""El ciclo de Tool Use: el modelo pide, nuestro código ejecuta, el modelo responde.

    pregunta -> modelo -> tool_use -> ejecutar -> tool_result -> modelo -> ... -> texto

El modelo nunca ejecuta nada por su cuenta: solo devuelve bloques `tool_use`
con el nombre de la herramienta y los argumentos. `AsistenteViaje` los ejecuta,
devuelve los resultados y vuelve a llamar al modelo hasta que conteste con texto.
"""

from __future__ import annotations

from datetime import date
from typing import Any

from comun import RegistroHerramientas, Traza, llamadas_de, pensamientos_de, texto_de

PROMPT_SISTEMA = """Eres un asistente de viaje. Hoy es {hoy}.
Responde en español, de forma breve y concreta.
Para clima, tipos de cambio, feriados y cuentas usa las herramientas: no inventes datos
ni hagas cálculos de memoria. Si varias consultas no dependen entre sí, pídelas en el mismo turno.
Si una herramienta falla, o no tienes herramienta para un dato actual, dilo con claridad
y no lo inventes."""

MENSAJE_TOPE = (
    "No pude terminar la respuesta en {n} vueltas con las herramientas. "
    "Prueba con una pregunta más acotada."
)

DIAS_SEMANA = ("lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo")


class AsistenteViaje:
    """Responde preguntas de viaje llamando a herramientas reales cuando las necesita."""

    def __init__(
        self,
        cliente: Any,
        registro: RegistroHerramientas,
        traza: Traza,
        max_vueltas: int = 6,
        hoy: date | None = None,
    ) -> None:
        self.cliente = cliente
        self.registro = registro
        self.traza = traza
        self.max_vueltas = max_vueltas
        hoy = hoy or date.today()
        # El modelo no sabe qué día es: se lo decimos para que calcule los días de viaje.
        self.sistema = PROMPT_SISTEMA.format(hoy=f"{DIAS_SEMANA[hoy.weekday()]} {hoy.isoformat()}")

    def responder(self, pregunta: str) -> str:
        """Ejecuta el ciclo completo de Tool Use y devuelve la respuesta final en texto."""
        self.traza.entrada(pregunta)
        mensajes: list[dict] = [{"role": "user", "content": pregunta}]
        herramientas = self.registro.a_api()  # el contrato: lo único que el modelo ve

        for vuelta in range(1, self.max_vueltas + 1):
            self.traza.seccion(f"Vuelta {vuelta}: llamada al modelo")
            respuesta = self.cliente.completar(
                mensajes, sistema=self.sistema, herramientas=herramientas
            )
            for pensamiento in pensamientos_de(respuesta):
                self.traza.pensamiento(pensamiento)

            # Historial solo de agregar: el turno del modelo va tal cual (con thinking).
            mensajes.append({"role": "assistant", "content": respuesta.content})

            if respuesta.stop_reason != "tool_use":
                return texto_de(respuesta)

            # El modelo pidió herramientas: ejecutamos TODAS las de este turno...
            llamadas = llamadas_de(respuesta)
            if texto_de(respuesta):
                self.traza.nota("Modelo:", texto_de(respuesta))
            if len(llamadas) > 1:
                self.traza.nota("En paralelo:", f"{len(llamadas)} llamadas en el mismo turno")
            resultados = [self._ejecutar(llamada) for llamada in llamadas]

            # ...y devolvemos todos los resultados juntos, en un solo mensaje `user`.
            mensajes.append({"role": "user", "content": resultados})

        self.traza.nota("Tope alcanzado:", f"{self.max_vueltas} vueltas sin respuesta final", "red")
        return MENSAJE_TOPE.format(n=self.max_vueltas)

    def _ejecutar(self, llamada: Any) -> dict:
        """Ejecuta un `tool_use`, lo muestra en la traza y devuelve su `tool_result`."""
        self.traza.accion(llamada.name, llamada.input)
        resultado = self.registro.resolver(llamada)
        self.traza.observacion(resultado["content"], resultado.get("is_error", False))
        return resultado
