# 02 · Planning (planificación)

Antes de actuar, el modelo descompone un objetivo grande en un plan explícito: tareas pequeñas, con orden y dependencias, que se pueden leer, validar y corregir.

## La idea

El plan es un artefacto, no un pensamiento: un objeto `Plan` con tareas, duraciones, responsables, costos y dependencias. En este proyecto nadie ejecuta el plan; el producto es el plan (ejecutarlo es el proyecto 05, plan-and-execute). La lección central es que no se confía en el plan del modelo: un validador de código lo revisa con reglas deterministas (grafo sin ciclos, presupuesto, ruta crítica dentro del plazo, nadie con dos tareas a la vez) y, si encuentra problemas, se los devuelve al modelo para que replanifique. El cronograma (fechas, holguras, ruta crítica) tampoco lo calcula el modelo: lo calcula el código a partir del grafo.

```mermaid
flowchart LR
    E[Objetivo + restricciones] --> P[Planificador.proponer<br/>modelo]
    P --> V{ValidadorPlan.revisar<br/>código}
    V -- sin problemas --> OK[Plan válido + Cronograma]
    V -- problemas --> T{¿quedan revisiones?}
    T -- sí --> C[Planificador.corregir<br/>plan + problemas]
    C --> V
    T -- no --> M[Mejor plan, marcado<br/>como NO válido]
```

## Cuándo usarlo / cuándo no

- Úsalo cuando el objetivo tiene muchas partes con dependencias y conviene revisar el plan antes de gastar en ejecutarlo.
- Úsalo cuando las restricciones se pueden comprobar con código (sumas, grafos, fechas, asignaciones).
- Úsalo cuando el plan es el entregable: cronogramas, planes de estudio, itinerarios, planes de migración.
- No lo uses para tareas de un solo paso: planificar cuesta una llamada más y no aporta nada.
- No lo uses si el entorno cambia tanto que el plan queda viejo al primer paso; ahí conviene un bucle reactivo (proyecto 03, ReAct).
- No confíes en un plan que no puedes validar: si no hay reglas comprobables, al menos pide revisión humana.

## El caso de uso

Un planificador de proyectos. Entrada: un objetivo, un plazo en días, un presupuesto en bolivianos y el equipo con sus roles. Salida: un plan de trabajo validado, con tabla, ruta crítica y diagrama de Gantt en `salidas/plan.md`.

La demo planifica «Lanzar la tienda en línea de una cafetería de especialidad» en 30 días, con Bs 15.000 y tres personas: Ana (desarrollo), Luis (diseño y contenido) y Marta (operaciones y logística).

El prompt del planificador enumera casi todas las reglas, pero **a propósito no dice que una persona hace una sola tarea a la vez**: esa regla vive solo en el validador. Por eso el primer plan casi siempre pone a alguien en dos tareas paralelas y en clase se ve al modelo replanificar a partir de los errores que le devuelve el código.

## Arquitectura

| Archivo | Clase / función | Responsabilidad |
|---|---|---|
| `modelos_plan.py` | `Persona`, `Restricciones`, `Tarea`, `Plan` | Esquemas Pydantic: lo que el modelo devuelve y lo que el código valida. |
| `planificador.py` | `Planificador` | Pide al modelo un plan estructurado (`proponer`) o una versión corregida (`corregir`). |
| `validador_plan.py` | `ValidadorPlan` | Comprobaciones deterministas; devuelve los problemas como instrucciones accionables. |
| `cronograma.py` | `orden_topologico`, `Cronograma`, `PlanSinOrden` | Orden de Kahn, pasada hacia adelante y atrás, holguras, ruta crítica, tabla y Gantt. |
| `agente_planificador.py` | `AgentePlanificador`, `ResultadoPlanificacion` | El ciclo proponer, validar, corregir, con tope de revisiones. |
| `main.py` | `main` | Opciones de consola, tabla con `rich` y escritura de `salidas/plan.md`. |
| `datos/equipo.json` | | Equipo de la demo. |

```mermaid
classDiagram
    class AgentePlanificador {
        +max_revisiones: int
        +planificar(objetivo, restricciones) ResultadoPlanificacion
    }
    class Planificador {
        +proponer(objetivo, restricciones) Plan
        +corregir(plan, problemas, objetivo, restricciones) Plan
    }
    class ValidadorPlan {
        +revisar(plan) list~str~
    }
    class Cronograma {
        +inicio: dict
        +fin: dict
        +holgura: dict
        +ruta_critica: list
        +duracion_total: int
        +a_markdown(fecha_inicio) str
    }
    class Plan {
        +resumen: str
        +tareas: list~Tarea~
        +supuestos: list~str~
        +costo_total() float
    }
    class Tarea {
        +id, titulo, descripcion
        +duracion_dias: int
        +depende_de: list~str~
        +responsable: str
        +costo_bs: float
    }
    class Restricciones {
        +plazo_dias: int
        +presupuesto_bs: float
        +equipo: list~Persona~
    }
    class ResultadoPlanificacion {
        +plan: Plan
        +valido: bool
        +problemas: list~str~
        +revisiones: int
    }
    AgentePlanificador --> Planificador
    AgentePlanificador --> ValidadorPlan
    AgentePlanificador --> ResultadoPlanificacion
    ValidadorPlan --> Cronograma
    ValidadorPlan --> Restricciones
    Planificador --> Plan
    Cronograma --> Plan
    Plan *-- Tarea
```

Qué comprueba `ValidadorPlan.revisar`, en este orden:

1. Estructura: ids únicos, dependencias que existen, ninguna tarea que dependa de sí misma, sin ciclos. Si algo de esto falla, se detiene ahí, porque sin un grafo válido no hay cronograma.
2. Datos de cada tarea: responsable del equipo, duración de al menos 1 día, costo no negativo.
3. Costo total menor o igual al presupuesto.
4. Duración de la ruta crítica menor o igual al plazo.
5. Ninguna persona con dos tareas solapadas en el cronograma más temprano.

## Cómo ejecutarlo

Desde la raíz del repositorio, con la llave en `.env` (ver `.env.example`):

```bash
cd 02-planning
../.venv/bin/python main.py                                  # demo de la cafetería
../.venv/bin/python main.py --plazo 5 --presupuesto 1000     # obliga a replanificar por plazo y por solapamientos
../.venv/bin/python main.py --plazo 5 --presupuesto 1000 --revisiones 0   # muestra el plan NO válido al agotar el tope
../.venv/bin/python main.py --objetivo "Organizar un congreso de 200 personas" \
    --plazo 45 --presupuesto 40000 --equipo mi_equipo.json --inicio 2027-01-04
```

| Opción | Por defecto | Qué hace |
|---|---|---|
| `--objetivo` | la tienda de la cafetería | Qué se quiere lograr. |
| `--plazo` | 30 | Plazo en días corridos. |
| `--presupuesto` | 15000 | Presupuesto de gasto directo en Bs (el trabajo del equipo no se cobra). |
| `--equipo` | `datos/equipo.json` | JSON con una lista de `{"nombre": ..., "rol": ...}`. |
| `--revisiones` | 3 | Máximo de replanificaciones después de la propuesta inicial. |
| `--inicio` | hoy | Fecha de inicio para el diagrama de Gantt. |

Pruebas (sin red, con `ClienteGuion`), desde la raíz:

```bash
.venv/bin/python -m pytest 02-planning/pruebas -q
```

## Salida de ejemplo

Ejecución real de la demo por defecto (recortada). El primer plan pone a Luis y a Marta en dos tareas a la vez; el modelo agrega dependencias, el proyecto pasa de 21 a 25 días y sigue dentro del plazo:

```text
Versión 1: propuesta inicial ──────────────────────────────────────────
📋 Plan: 14 tareas · Bs 11.900 · duración 21 días
⚠️  Observación (error): Luis tiene T5 (días 5-9) y T6 (días 5-8) al mismo tiempo: haz que
una dependa de la otra o asigna una a otra persona.
⚠️  Observación (error): Marta tiene T7 (días 5-10) y T8 (días 4-6) al mismo tiempo: haz que
una dependa de la otra o asigna una a otra persona.
Versión 2: replanificación con 2 problemas ────────────────────────────
📋 Plan: 14 tareas · Bs 11.900 · duración 25 días
✅ Validación: el plan cumple todas las comprobaciones.
Resultado ─────────────────────────────────────────────────────────────
┃ Id  ┃ Tarea                           ┃ Responsable ┃ Depende de  ┃ Días ┃ Inicio ┃ Fin    ┃ Holgura ┃    Bs ┃
│ T1  │ Definir catálogo y precios      │ Marta       │ -           │    3 │ día 1  │ día 3  │       1 │     0 │
│ T3  │ Definir identidad visual web    │ Luis        │ -           │    4 │ día 1  │ día 4  │       0 │     0 │
│ T5  │ Sesión de fotos de productos    │ Luis        │ T1, T3      │    5 │ día 5  │ día 9  │       0 │ 1.500 │
│ T6  │ Redactar fichas de producto     │ Luis        │ T1, T3, T5  │    4 │ día 10 │ día 13 │       0 │     0 │
│ T7  │ Comprar empaques y etiquetas    │ Marta       │ T1, T3, T8  │    6 │ día 7  │ día 12 │       6 │ 4.200 │
│ ...                                                                                                           │
│ T14 │ Lanzamiento y primeros envíos   │ Luis        │ T12, T13    │    2 │ día 24 │ día 25 │       0 │     0 │
Ruta crítica: T3 → T5 → T6 → T9 → T10 → T11 → T13 → T14 (25 de 30 días)
Costo: Bs 11.900 de 15.000
Estado: válido · replanificaciones: 1
📊 2 llamadas al modelo · 5,765 tokens de entrada · 4,873 de salida · ≈ $0.0603 USD
```

Con `--plazo 5 --presupuesto 1000` el primer plan además se pasa del plazo, y la retroalimentación obliga a acortar la ruta crítica y a la vez separar tareas de la misma persona:

```text
📋 Plan: 13 tareas · Bs 1.000 · duración 6 días
⚠️  Observación (error): El proyecto dura 6 días y el plazo es 5. La ruta crítica es
T1 → T4 → T9 → T12 → T13: acorta esas tareas o haz que alguna no dependa de otra.
⚠️  Observación (error): Luis tiene T4 (días 2-3) y T5 (días 2-3) al mismo tiempo: ...
⚠️  Observación (error): Marta tiene T7 (días 2-3) y T8 (días 2-3) al mismo tiempo: ...
⚠️  Observación (error): Ana tiene T9 (días 4-4) y T10 (días 4-4) al mismo tiempo: ...
Versión 2: replanificación con 4 problemas ────────────────────────────
📋 Plan: 11 tareas · Bs 1.000 · duración 5 días
✅ Validación: el plan cumple todas las comprobaciones.
```

`salidas/plan.md` contiene el resumen, el historial de validación, la tabla del cronograma, un diagrama `gantt` de Mermaid (una sección por persona, tareas críticas en rojo), el detalle de cada tarea y los supuestos.

## Para experimentar

1. Agrega al prompt `SISTEMA` de `planificador.py` la regla «una persona hace una sola tarea a la vez». Observa que el primer plan suele pasar sin correcciones: ¿qué conviene poner en el prompt y qué basta con validar?
2. Agrega una comprobación nueva al validador, por ejemplo «ninguna persona trabaja más de 15 días en total» o «la última tarea debe ser el lanzamiento», y mira cómo el modelo replanifica con ese mensaje.
3. Haz que el planificador use el modelo rápido (en `planificador.py`, pasa `modelo=self.cliente.config.modelo_rapido` a `estructurado`) y compara cuántas revisiones necesita: el validador es lo que permite usar un modelo más barato sin perder confianza en el resultado.
