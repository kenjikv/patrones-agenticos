# 01 · Tool Use (uso de herramientas)

El modelo decide qué función llamar y con qué argumentos; nuestro código la ejecuta y le devuelve el resultado.

## La idea

Un modelo de lenguaje no puede actuar en el mundo ni sabe qué pasa hoy: no conoce el pronóstico de mañana ni el tipo de cambio actual. Con Tool Use le describimos un conjunto de funciones (nombre, descripción y esquema JSON de los parámetros). Cuando el modelo necesita una, no la ejecuta: responde con un bloque `tool_use` que dice "llama a `consultar_clima` con `{"ciudad": "Cusco", "dias": 11}`" y se detiene con `stop_reason == "tool_use"`. Nuestro programa ejecuta la función, devuelve un bloque `tool_result` y vuelve a llamar al modelo. El ciclo se repite hasta que el modelo responde con texto. Es el mecanismo base sobre el que se montan los demás patrones del repositorio.

```mermaid
flowchart TD
    P[Pregunta del usuario] --> M[Llamar al modelo<br/>con el contrato de las herramientas]
    M --> D{stop_reason}
    D -- "tool_use" --> E[Ejecutar TODAS las llamadas del turno<br/>en nuestro código]
    E --> R[Devolver todos los tool_result<br/>en un solo mensaje user]
    R --> T{¿Quedan vueltas?}
    T -- sí --> M
    T -- no --> X[Mensaje de tope alcanzado]
    D -- "end_turn" --> F[Respuesta final en texto]
```

## Cuándo usarlo / cuándo no

Usarlo cuando:
- La respuesta necesita datos actuales o privados (APIs, bases de datos, archivos).
- Hay que hacer cuentas exactas o transformaciones deterministas que el modelo haría mal de memoria.
- El modelo tiene que actuar: enviar, guardar, reservar (con las salvaguardas del caso).

No usarlo cuando:
- El flujo es fijo y siempre llama a las mismas funciones en el mismo orden: llámalas tú y pásale los datos al modelo en el prompt.
- La pregunta se responde con conocimiento general y estable.
- Solo necesitas una salida con formato: para eso están las salidas estructuradas (`cliente.estructurado`).

## El caso de uso

Un **asistente de viaje** que responde con datos reales, usando servicios públicos sin llave:

| Herramienta | Servicio | Para qué |
|---|---|---|
| `consultar_clima(ciudad, dias)` | Open-Meteo (geocodificación + pronóstico) | Temperatura máxima, mínima y probabilidad de lluvia por día |
| `convertir_moneda(monto, de, a)` | open.er-api.com | Tipo de cambio del día (BOB, PEN, USD, EUR...) |
| `buscar_feriados(codigo_pais, anio)` | date.nager.at | Feriados nacionales de un país |
| `calcular(expresion)` | local, con `ast` (sin `eval`) | Cuentas exactas: el modelo no calcula de memoria |

La pregunta de la demo: *"Viajo de Santa Cruz de la Sierra a Cusco del 3 al 6 de diciembre con 2.500 bolivianos. ¿Qué clima me espera, cuánto es eso en soles y cuánto puedo gastar por día? ¿Cae algún feriado en Perú en esas fechas?"*. Provoca cuatro llamadas en paralelo en el primer turno y una más en el segundo (la división en soles, que depende de la conversión).

Las peticiones llevan `timeout` y un User-Agent genérico; no se envía ningún dato personal. Si la red falla o la ciudad no existe, la función lanza una excepción, el registro la convierte en un `tool_result` con `is_error: true` y el modelo lo lee y lo dice.

### El contrato de una herramienta: qué ve el modelo y qué ve nuestro código

Tomemos `consultar_clima`:

| | Qué ve el modelo | Qué ve nuestro código |
|---|---|---|
| Identidad | `"name": "consultar_clima"` | La función Python `consultar_clima(ciudad, dias)` |
| Cuándo usarla | `"description"`: "Pronóstico del tiempo real de una ciudad, día por día, desde hoy. Úsala siempre que pregunten por el clima: no lo supongas..." | Nada: el código no decide cuándo se llama |
| Argumentos | `input_schema`: `ciudad` (string), `dias` (integer, 1 a 16), ambos requeridos | Los recibe ya armados en `bloque.input` y los pasa con `funcion(**entrada)` |
| Ejecución | Nada: solo emite `{"type": "tool_use", "id": "toolu_...", "name": ..., "input": {...}}` | Geocodifica la ciudad, pide el pronóstico a Open-Meteo, filtra los campos |
| Resultado | Un `tool_result` con el mismo `id`: un JSON en texto (o un error con `is_error: true`) | El `dict` que devuelve la función, serializado por `Herramienta.ejecutar` |
| URLs, timeout, User-Agent | Nada | Todo |

El modelo nunca ve el código de la función, solo el contrato. Puedes ver el JSON exacto que recibe con `python main.py --contrato`.

### Por qué la descripción importa tanto como el código

La descripción es el único lugar donde le explicas al modelo **cuándo** usar la herramienta y **qué** va a recibir. Una función perfecta con una descripción vaga se usa mal o no se usa: si `consultar_clima` no dijera que el pronóstico empieza *hoy* y llega a 16 días, el modelo no sabría que para el 6 de diciembre tiene que pedir 11 días (en la demo lo calcula a partir de la fecha que le damos en el prompt de sistema). Si `calcular` no dijera "úsala para toda cuenta en lugar de calcular de memoria", el modelo haría la división él mismo. Las descripciones de este proyecto siguen la misma forma: qué hace, cuándo usarla y qué devuelve. Lo mismo vale para la descripción de cada parámetro (`"Código ISO 4217, por ejemplo 'BOB'"` evita que el modelo mande `"bolivianos"`).

## Arquitectura

| Archivo | Clase / función | Responsabilidad |
|---|---|---|
| `herramientas_viaje.py` | `consultar_clima`, `convertir_moneda`, `buscar_feriados`, `calcular` | Las funciones que de verdad se ejecutan |
| `herramientas_viaje.py` | `crear_registro()` | Une cada función con su contrato (nombre, descripción, esquema) en un `RegistroHerramientas` |
| `asistente_viaje.py` | `AsistenteViaje` | El ciclo de Tool Use: llamar al modelo, ejecutar las llamadas, devolver los resultados, repetir |
| `main.py` | `main()` | Lee argumentos, arma las piezas, imprime la respuesta y el costo |
| `comun/herramientas.py` | `Herramienta`, `RegistroHerramientas` | Base común: formato de la API, ejecución y conversión de errores |
| `pruebas/test_tool_use.py` | | Pruebas sin red: herramientas con `requests.get` simulado y ciclo con `ClienteGuion` |

```mermaid
classDiagram
    class AsistenteViaje {
        +cliente
        +registro: RegistroHerramientas
        +traza: Traza
        +max_vueltas: int
        +sistema: str
        +responder(pregunta) str
        -_ejecutar(llamada) dict
    }
    class RegistroHerramientas {
        +a_api() list
        +ejecutar(nombre, entrada) tuple
        +resolver(llamada) dict
        +nombres() list
    }
    class Herramienta {
        +nombre: str
        +descripcion: str
        +parametros: dict
        +funcion: Callable
        +a_api() dict
        +ejecutar(entrada) str
    }
    class ClienteLLM {
        +completar(mensajes, sistema, herramientas) Message
        +uso: Uso
    }
    class Traza
    AsistenteViaje --> ClienteLLM : llama al modelo
    AsistenteViaje --> RegistroHerramientas : ejecuta tool_use
    AsistenteViaje --> Traza : muestra cada paso
    RegistroHerramientas o-- Herramienta : 4 herramientas de viaje
```

El ciclo completo está en `AsistenteViaje.responder` y se lee de corrido:

1. Llamar al modelo con el historial y el contrato de las herramientas.
2. Agregar su turno al historial tal cual (incluye los bloques `thinking`, que deben volver intactos).
3. Si `stop_reason != "tool_use"`, devolver el texto: terminó.
4. Si no, ejecutar **todas** las llamadas del turno y devolver **todos** los `tool_result` en un solo mensaje `user`.
5. Repetir, hasta `max_vueltas` (6 por defecto). Si se alcanza el tope, el asistente lo dice en vez de quedarse en un bucle.

## Cómo ejecutarlo

Desde la raíz del repositorio, con la llave en `.env` (ver `.env.example`):

```bash
cd 01-tool-use
../.venv/bin/python main.py                                    # demo: viaje a Cusco
../.venv/bin/python main.py "¿Llueve mañana en La Paz?"        # otra pregunta
../.venv/bin/python main.py --sin-herramientas                 # misma pregunta, sin herramientas
../.venv/bin/python main.py --contrato                         # muestra el JSON que recibe el modelo
```

Pruebas (sin red ni llave), desde la raíz:

```bash
.venv/bin/python -m pytest 01-tool-use/pruebas -q
```

## Salida de ejemplo

Ejecución real del 26 de noviembre de 2026 (recortada):

```text
Vuelta 1: llamada al modelo ────────────────────────────────────────────
💭 Pensamiento: I need the Cusco weather for the 11 days from today, 11-26,
through December 6. I'm also converting 2500 BOB to PEN and checking Peru's 2026
holidays. [...] so I'll call the four independent lookups now.
En paralelo: 4 llamadas en el mismo turno
🔧 Acción: consultar_clima {"ciudad": "Cusco", "dias": 11}
👁  Observación: {"ciudad": "Cuzco", "pais": "Perú", "altitud_m": 3312.0, "dias":
[{"fecha": "2026-11-26", "max_c": 23.4, "min_c": 9.2, "prob_lluvia_pct": 98}, …
🔧 Acción: convertir_moneda {"monto": 2500, "de": "BOB", "a": "PEN"}
👁  Observación: {"monto_original": 2500, "de": "BOB", "a": "PEN", "tasa":
0.294966, "monto_convertido": 737.41, "actualizado": "Thu, 26 Nov 2026 00:02:31 +0000"}
🔧 Acción: buscar_feriados {"codigo_pais": "PE", "anio": 2026}
👁  Observación: [{"fecha": "2026-01-01", "nombre": "Año Nuevo"}, …
🔧 Acción: calcular {"expresion": "2500 / 4"}
👁  Observación: {"expresion": "2500 / 4", "resultado": 625.0}
Vuelta 2: llamada al modelo ────────────────────────────────────────────
🔧 Acción: calcular {"expresion": "737.41 / 4"}
👁  Observación: {"expresion": "737.41 / 4", "resultado": 184.3525}
Vuelta 3: llamada al modelo ────────────────────────────────────────────
╭─────────────────────────── Respuesta final ───────────────────────────╮
│ Clima en Cusco (3–6 dic, a 3.312 m de altitud):                       │
│  • 3 dic: 10–19,5 °C, lluvia 74 %                                     │
│  • 4 dic: 7,5–20,6 °C, lluvia 80 %                                    │
│  • 5 dic: 7,4–19,9 °C, lluvia 74 %                                    │
│  • 6 dic: 8,9–20,2 °C, lluvia 70 %                                    │
│ Va a hacer fresco, sobre todo en las noches, y es muy probable que    │
│ llueva. Lleva impermeable y abrigo.                                   │
│ Presupuesto: 2.500 BOB equivalen a unos 737,41 PEN (tasa 0,294966,    │
│ actualizada hoy). Cuento 4 días, del 3 al 6:                          │
│  • Por día: 625 BOB, es decir unos 184,35 PEN.                        │
│ Feriados en Perú: ninguno cae del 3 al 6 de diciembre. Los más        │
│ cercanos son el 8 de diciembre (Inmaculada Concepción) y el 9 de      │
│ diciembre (Batalla de Ayacucho), justo después de tu viaje.           │
╰───────────────────────────────────────────────────────────────────────╯
📊 3 llamadas al modelo · 8,526 tokens de entrada · 872 de salida · ≈ $0.0258 USD
```

El resumen del pensamiento llega en inglés: lo genera la API y no lo controla el prompt.

Con `--sin-herramientas` el mismo modelo admite que no puede dar el pronóstico ni el tipo de cambio:

```text
│ No tengo acceso a las herramientas de clima, tipo de cambio, feriados ni     │
│ cálculo en este momento, así que no puedo darte cifras exactas ni            │
│ verificadas.                                                                 │
│  • Bolivianos a soles: no puedo consultar el tipo de cambio actual ni hacer  │
│    la conversión sin la herramienta. [...]                                   │
```

Y con una ciudad inexistente el error vuelve al modelo como `tool_result` y este lo dice:

```text
🔧 Acción: consultar_clima {"ciudad": "Villa Inventada del Norte Xyz", "dias": 3}
⚠️  Observación (error): Error al ejecutar consultar_clima: ValueError: No
encontré la ciudad 'Villa Inventada del Norte Xyz'. Prueba con otro nombre.
Vuelta 2: llamada al modelo ──────────────────────────────────────────────
│ No pude obtener el pronóstico porque la herramienta no encontró «Villa       │
│ Inventada del Norte Xyz». No voy a inventar datos del clima. [...]           │
```

## Para experimentar

1. **Estropea una descripción.** Cambia la de `calcular` por `"Calcula."` y vuelve a correr la demo: ¿sigue usándola para dividir el presupuesto o hace la cuenta de memoria?
2. **Quita la fecha del prompt de sistema** (en `AsistenteViaje.__init__`). Sin saber qué día es hoy, ¿cuántos días de pronóstico pide el modelo para llegar al 6 de diciembre?
3. **Agrega una herramienta.** Por ejemplo `hora_local(ciudad)` con la zona horaria que ya devuelve la geocodificación de Open-Meteo. Solo tienes que escribir la función y añadir una `Herramienta` en `crear_registro`: el ciclo no cambia.
