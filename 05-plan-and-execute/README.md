# 05 · Plan-and-Execute (planificar y ejecutar)

Un modelo grande escribe primero el plan completo; un modelo más barato, con herramientas, ejecuta cada paso; tras cada paso el modelo grande revisa el plan, y al final se redacta la respuesta.

## La idea

El patrón separa **pensar el camino** de **recorrerlo**. El *planificador* (modelo grande) lee el objetivo y escribe de una vez todos los pasos. El *ejecutor* (modelo rápido) realiza un paso a la vez con herramientas y devuelve un hallazgo corto. Después de cada paso, el *replanificador* (el mismo modelo grande) decide si sigue el plan, si cambia los pasos que faltan o si ya hay suficiente. Al final, el *sintetizador* arma la respuesta usando solo los hallazgos. Viene de *Plan-and-Solve* (Wang et al., 2023) y de los agentes *plan-and-execute* de LangChain (2023).

Frente a **ReAct** (proyecto 03), donde el modelo grande decide un paso a la vez en cada vuelta, aquí el modelo grande piensa el camino entero una vez y el trabajo repetitivo lo hace el pequeño. Frente a **Planning** (proyecto 02), donde el producto es el plan, aquí el plan se ejecuta.

```mermaid
flowchart TD
    U[Objetivo] --> P[Planificador<br/>modelo grande]
    P -->|plan de 3-6 pasos| S{¿Quedan pasos<br/>y presupuesto?}
    S -->|sí| E[Ejecutor<br/>modelo rápido + Wikipedia]
    E -->|hallazgo + fuentes| R[Replanificador<br/>modelo grande]
    R -->|continuar| S
    R -->|modificar: reemplaza<br/>los pasos pendientes| S
    R -->|terminar| Z
    S -->|no| Z[Sintetizador<br/>modelo grande]
    Z --> I[Informe Markdown<br/>con fuentes]
```

## Cuándo usarlo / cuándo no

Úsalo cuando:
- La tarea tiene varias partes que se pueden anticipar (comparar países, cubrir subtemas, recorrer fuentes).
- Quieres gastar el modelo caro solo en decidir y el barato en el trabajo repetitivo.
- Necesitas mostrar el plan antes o durante la ejecución (auditoría, explicación al usuario).

No lo uses cuando:
- Cada paso depende tanto del anterior que no se puede planificar con antelación (ahí conviene ReAct).
- La tarea cabe en una o dos llamadas: el plan y la replanificación solo suman costo.
- El orden de los pasos es siempre el mismo (basta una cadena fija de prompts, proyecto 04).

## El caso de uso

**Investigador con Wikipedia.** Recibe una pregunta de investigación y entrega un informe breve con fuentes. El ejecutor tiene dos herramientas que usan la API pública de Wikipedia en español (sin llave):

- `buscar_wikipedia(consulta, limite=5)`: títulos y extractos sin HTML.
- `leer_articulo(titulo, seccion="", max_caracteres=6000)`: texto plano recortado. Sin `seccion` devuelve el comienzo y la lista de secciones; con `seccion` devuelve esa sección (con sus subsecciones) o, si ningún encabezado coincide, los párrafos que contienen esa palabra. Así el modelo puede llegar a «Producción» o «Depósitos» sin leer el artículo entero.

La demo compara el litio en Bolivia, Chile y Argentina (reservas o recursos, producción y modelo de explotación) y termina con una tabla.

## Arquitectura

| Archivo | Clase / función | Responsabilidad |
|---|---|---|
| `estado_plan.py` | `PlanPropuesto`, `DecisionReplan` | Esquemas Pydantic que devuelve el modelo grande (salidas estructuradas). |
| | `PasoPlan` | Un paso del plan y su resultado (vacío hasta que se ejecuta). |
| | `EstadoPlan` | Objetivo, pasos hechos y pendientes; reemplaza los pendientes al replanificar. |
| `planificador_pasos.py` | `Planificador` | Modelo grande: escribe el plan (`planificar`) y lo revisa tras cada paso (`replanificar`). |
| `ejecutor.py` | `Ejecutor` | Modelo rápido: mini bucle de herramientas para un paso; devuelve el hallazgo y los artículos leídos. |
| `sintetizador.py` | `Sintetizador` | Modelo grande: informe Markdown solo con los hallazgos, con «Qué no se pudo confirmar» y «Fuentes». |
| `agente_plan_ejecucion.py` | `AgentePlanEjecucion` | El flujo del patrón: planificar → (ejecutar → replanificar)* → sintetizar, con tope de pasos. |
| `herramientas_wikipedia.py` | `buscar_wikipedia`, `leer_articulo`, `crear_registro_wikipedia` | Herramientas del ejecutor sobre la API de Wikipedia (reintenta ante 429 y guarda en memoria los artículos ya descargados). |
| `main.py` | `main` | Arma los roles, corre la demo, guarda `salidas/informe.md` e imprime el uso por modelo. |

```mermaid
classDiagram
    class AgentePlanEjecucion {
        +max_pasos_totales: int
        +estado: EstadoPlan
        +resolver(objetivo) str
    }
    class Planificador {
        +planificar(objetivo) list~str~
        +replanificar(estado, pasos_disponibles) DecisionReplan
    }
    class Ejecutor {
        +max_vueltas: int
        +ejecutar(paso, estado) str
    }
    class Sintetizador {
        +redactar(estado) str
    }
    class EstadoPlan {
        +objetivo: str
        +pasos: list~PasoPlan~
        +agregar_pasos(descripciones)
        +siguiente() PasoPlan
        +reemplazar_pendientes(descripciones)
        +hallazgos() str
    }
    class PasoPlan {
        +numero: int
        +descripcion: str
        +resultado: str
    }
    class DecisionReplan {
        +accion: continuar|modificar|terminar
        +motivo: str
        +pasos_nuevos: list~str~
    }
    class RegistroHerramientas
    AgentePlanEjecucion --> Planificador
    AgentePlanEjecucion --> Ejecutor
    AgentePlanEjecucion --> Sintetizador
    AgentePlanEjecucion --> EstadoPlan
    EstadoPlan *-- PasoPlan
    Planificador ..> DecisionReplan
    Ejecutor --> RegistroHerramientas
```

Detalles que conviene mirar en el código:

- El planificador no usa herramientas, pero recibe sus nombres y descripciones para escribir pasos que el ejecutor pueda cumplir.
- El replanificador se llama con `esfuerzo="low"` y su prompt dice que «continuar» es lo normal: si el plan va bien, cuesta poco.
- «Modificar» reemplaza **todos** los pasos pendientes; lo ya hecho no se toca y los pasos nuevos se numeran a continuación.
- Las fuentes no las escribe el modelo: el ejecutor anota el título real de cada artículo que leyó sin error y arma el enlace. Así el informe solo cita artículos que existen.
- Hay dos topes: `max_vueltas` (6) por paso en el ejecutor, que en la penúltima vuelta le pide responder ya; y `max_pasos_totales` (8) en el orquestador, que corta y sintetiza con lo obtenido, pasando al sintetizador los pasos no ejecutados.

## Cómo ejecutarlo

Desde la raíz del repositorio, con la llave en `.env` (ver `.env.example`):

```bash
cd 05-plan-and-execute
../.venv/bin/python main.py                                  # demo del litio
../.venv/bin/python main.py "¿Cómo se formó el salar de Uyuni y qué recursos tiene?"
../.venv/bin/python main.py --max-pasos 3 "Historia del ferrocarril en Bolivia"
```

El informe queda en `salidas/informe.md`. La demo tarda alrededor de un minuto y cuesta unos 7 centavos de dólar.

Pruebas (sin red: Wikipedia simulada y `ClienteGuion` en lugar del modelo):

```bash
.venv/bin/python -m pytest 05-plan-and-execute/pruebas -q      # desde la raíz
```

## Salida de ejemplo

Extracto real de una ejecución (recortado):

```text
Planificador ──────────────────────────────────────────────────────────────
Plan inicial:
  · 1. Buscar y leer en Wikipedia el artículo sobre el litio en Bolivia (...): anotar recursos
       estimados en toneladas, producción actual, YLB, años clave y acuerdos con empresas extranjeras.
  · 2. Buscar y leer en Wikipedia sobre el litio en Chile (Salar de Atacama, SQM, Albemarle, Codelco) ...
  · 3. Buscar y leer en Wikipedia sobre el litio en Argentina (Hombre Muerto, Olaroz, Cauchari) ...
  · 4. Buscar y leer el artículo general sobre el litio o el 'triángulo del litio' para obtener
       cifras de contexto comparables entre los tres países ...
Ejecutor · paso 1: Buscar y leer en Wikipedia el artículo sobre el litio en Bolivia ... ───
🔧 Acción: buscar_wikipedia {"consulta": "litio Bolivia Salar de Uyuni", "limite": 5}
🔧 Acción: leer_articulo {"titulo": "Salar de Uyuni"}
🔧 Acción: leer_articulo {"titulo": "Yacimientos de Litio Bolivianos"}
💭 Pensamiento: I still need the Bolivia tonnage figure (...). I'll check the "Influencia económica" section next
🔧 Acción: leer_articulo {"titulo": "Salar de Uyuni", "seccion": "Influencia económica"}
Hallazgo: - Recursos: según un informe del Servicio Geológico de EE. UU., el Salar de Uyuni tiene unos
21 millones de toneladas de litio (...)
- Producción: YLB produjo 540 t en 2021, 480 t en 2022 y 600 t en 2023 (...)
Fuentes: [Salar de Uyuni](https://es.wikipedia.org/wiki/Salar_de_Uyuni); [Yacimientos de Litio Bolivianos](...)
Replanificador → continuar: El hallazgo de Bolivia es completo y los pasos pendientes sobre Chile,
Argentina y el contexto global siguen siendo necesarios para la comparación.
...
Replanificador → terminar: Los cuatro pasos aportan recursos, producción y modelo de explotación de los
tres países, con salvedades sobre años y datos faltantes, y ya bastan para elaborar la tabla comparativa.
Sintetizador ──────────────────────────────────────────────────────────────

| | Bolivia | Chile | Argentina |
|---|---|---|---|
| Recursos/reservas (sin año) | 21 Mt | 10 Mt | 19 Mt |
| Producción | 600 t (2023) | 140.000 t (2022) | 33.000 t (2023) |
| Ranking mundial | No indicado | 2.º | 4.º |
| Modelo | Estatal (YLB) | Concesiones y contratos con privados; Codelco-SQM con mayoría estatal | Provincial, con inversión privada |

Uso por modelo ────────────────────────────────────────────────────────────
claude-sonnet-5-5: 6 llamadas
claude-haiku-5-5: 14 llamadas
📊 20 llamadas al modelo · 85,180 tokens de entrada · 6,708 de salida · ≈ $0.0694 USD
```

En otra ejecución el replanificador cambió el plan dos veces:

```text
Replanificador → modificar: El paso 2 ya cubrió buena parte del modelo chileno (DL 2.886, no concesible,
Codelco-SQM hasta 2060), así que el paso 3 es redundante; falta cerrar el hueco de cifras en toneladas
con una fuente complementaria, y cubrir Argentina.
Plan modificado:
  ✓ 1. ... Bolivia ...
  ✓ 2. ... Chile ...
  · 3. Buscar y leer en Wikipedia sobre el litio en Argentina ...
  · 4. Leer en Wikipedia sobre el modelo de explotación en Argentina ...
  · 5. Buscar en Wikipedia (artículo Litio, sección de reservas y producción mundial) cifras en
       toneladas de reservas y producción por país ...
```

El plan y el informe cambian de una ejecución a otra; lo estable es la forma: plan inicial, un hallazgo con fuentes por paso, una decisión con motivo tras cada paso y un informe que separa lo confirmado de lo que no.

## Para experimentar

1. **Sin replanificación.** En `AgentePlanEjecucion.resolver`, reemplaza la llamada a `replanificar` por `decision = DecisionReplan(accion="continuar", motivo="sin revisar", pasos_nuevos=[])` (importa `DecisionReplan` de `estado_plan`). Compara el costo y la calidad: ¿se pierden los huecos que el replanificador cerraba?
2. **Ejecutor grande.** En `Ejecutor.ejecutar`, cambia `self.cliente.config.modelo_rapido` por `self.cliente.config.modelo`. Mira en «Uso por modelo» cuánto sube el costo y si los hallazgos mejoran.
3. **Presupuesto corto.** Corre `main.py --max-pasos 2` y lee la sección «Qué no se pudo confirmar» del informe: el sintetizador recibe los pasos que quedaron sin ejecutar y debería declararlos.
