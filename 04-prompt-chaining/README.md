# 04 · Prompt Chaining (encadenamiento de prompts)

Una tarea se parte en una secuencia fija de llamadas al modelo: la salida de cada eslabón es la entrada del siguiente, y entre eslabones hay compuertas de código que verifican que todo va bien antes de seguir.

## La idea

En lugar de pedirle todo al modelo en un solo prompt, se descompone la tarea en pasos pequeños, cada uno fácil de hacer bien. El orden lo decide el programador, no el modelo: por eso Anthropic, en *Building effective agents*, lo clasifica como un **workflow** y no como un agente. Entre paso y paso se pueden poner **compuertas**: comprobaciones programáticas (sin modelo) que deciden si la cadena sigue, avisa o se detiene. Se cambia latencia y algo de costo por precisión y control: cada salida intermedia se puede inspeccionar, validar, guardar y probar por separado.

```mermaid
flowchart LR
    T[Transcripción] --> E1[1 · Extraer hechos<br/>Sonnet, salida estructurada]
    E1 --> C1{Compuerta<br/>¿hay decisiones<br/>o tareas?}
    C1 -- no --> FIN[Se detiene:<br/>nada que minutar]
    C1 -- sí, con avisos --> E2[2 · Redactar minuta<br/>solo desde los hechos]
    E2 --> E3[3 · Redactar correo<br/>con el tono pedido]
    E3 --> E4[4 · Traducir al inglés<br/>Haiku]
    E4 --> C2{Compuerta<br/>¿está en inglés?}
    C2 -- no --> FIN2[Se detiene:<br/>traducción fallida]
    C2 -- sí --> S[hechos.json · minuta.md<br/>correo_es.md · correo_en.md]
```

## Cuándo usarlo / cuándo no

Úsalo cuando:
- La tarea se descompone de forma natural en pasos fijos y conocidos de antemano.
- Quieres revisar o validar resultados intermedios (un JSON, una lista de tareas) antes de seguir.
- Un paso necesita el modelo grande y otro puede hacerlo el rápido y barato.
- Hay que impedir que algo de la entrada «se cuele» en la salida: cada eslabón ve solo lo que necesita.

No lo uses cuando:
- Una sola llamada ya da un resultado bueno y no necesitas los intermedios: la cadena cuesta más tiempo y tokens.
- Los pasos no se conocen de antemano o dependen de lo que vaya apareciendo: ahí conviene un agente (patrón ReAct o Planning).
- Los pasos son independientes entre sí: entonces se pueden correr en paralelo (patrón Parallelization).

## El caso de uso

**De la reunión al seguimiento.** La entrada es la transcripción desordenada de una reunión de equipo (`datos/reunion.txt`: 73 líneas con muletillas, fútbol, la cafetera rota, tres decisiones, tareas con y sin responsable y una fecha ambigua, «el viernes», sin aclarar si es el 4 o el 11). La salida es una minuta en Markdown, la lista de tareas y un correo de seguimiento en español y en inglés.

La cadena:

1. **Extraer hechos** (`estructurado`, Sonnet): decisiones, tareas (descripción, responsable, fecha límite o `null`), temas abiertos, dudas y asistentes.
2. **Compuerta `hay_acuerdos`** (código): si no hay decisiones ni tareas, la cadena se detiene. Si hay tareas sin responsable o sin fecha, no se inventan: el código las marca «por definir» y se avisa.
3. **Redactar la minuta** a partir **solo** de los hechos. El modelo de este paso nunca ve la transcripción, así que no puede colarse nada que no se acordó.
4. **Redactar el correo** a partir de la minuta, con `--tono formal|cercano`.
5. **Traducir el correo** al inglés con el modelo rápido.
6. **Compuerta `traduccion_en_ingles`** (código): cuenta palabras típicas del español y detiene la cadena si la traducción no lo es. Se añadió porque en una prueba real Haiku devolvió el correo casi sin traducir; la compuerta convierte ese fallo silencioso en un corte con motivo.

`datos/reunion_sin_acuerdos.txt` es una charla de cocina sin decisiones: sirve para ver a la primera compuerta cortar la cadena después de una sola llamada.

`--un-solo-prompt` hace todo (minuta, tareas, correo ES y EN) en **una** llamada y lo guarda en `salidas/un_solo_prompt.md`, para comparar con la cadena.

## Arquitectura

| Archivo | Clase / función | Responsabilidad |
|---|---|---|
| `cadena.py` | `Eslabon` | Un paso: nombre, función `contexto -> valor` y el modelo que usa (para el resumen). |
| | `Compuerta` | Un control de código: función `contexto -> Veredicto`. |
| | `Veredicto` | Si se sigue, los avisos y el motivo de un corte. |
| | `RegistroPaso` | Una fila del resumen: paso, tipo, modelo y segundos. |
| | `ResultadoCadena` | Contexto final, registros, avisos y si la cadena terminó. |
| | `Cadena` | Recorre los pasos en orden, guarda cada salida en el contexto, mide tiempos y se detiene si una compuerta lo pide. Es genérica: no sabe de reuniones. |
| `modelos_reunion.py` | `TareaAcordada` | Una tarea con responsable y fecha opcionales; sabe qué datos le faltan. |
| | `HechosReunion` | El contrato entre el primer eslabón y el resto. |
| `pasos_reunion.py` | `PasosReunion` | Los cuatro eslabones y las dos compuertas del caso; recibe el cliente por constructor. |
| | `construir_cadena` | Arma la cadena en el orden de arriba. |
| | `hechos_con_pendientes` | Marca con código «por definir» los responsables y fechas vacíos. |
| | `un_solo_prompt` | La versión de contraste: todo en una llamada. |
| `main.py` | | Opciones de consola, ejecución, guardado en `salidas/` y tabla de resumen. |

```mermaid
classDiagram
    class Cadena {
        +pasos: list
        +traza: Traza
        +ejecutar(entrada) ResultadoCadena
    }
    class Eslabon {
        +nombre: str
        +funcion(contexto) Any
        +modelo: str
    }
    class Compuerta {
        +nombre: str
        +verificar(contexto) Veredicto
    }
    class Veredicto {
        +continuar: bool
        +avisos: list
        +motivo: str
    }
    class ResultadoCadena {
        +completada: bool
        +contexto: dict
        +registros: list
        +avisos: list
        +motivo_corte: str
        +segundos_totales: float
    }
    class RegistroPaso {
        +nombre: str
        +tipo: str
        +modelo: str
        +segundos: float
    }
    class PasosReunion {
        +cliente
        +tono: str
        +extraer_hechos(contexto) HechosReunion
        +hay_acuerdos(contexto) Veredicto
        +redactar_minuta(contexto) str
        +redactar_correo(contexto) str
        +traducir_correo(contexto) str
        +traduccion_en_ingles(contexto) Veredicto
    }
    class HechosReunion {
        +asunto: str
        +asistentes: list
        +decisiones: list
        +tareas: list
        +temas_abiertos: list
        +dudas: list
    }
    class TareaAcordada {
        +descripcion: str
        +responsable: str | None
        +fecha_limite: str | None
        +pendientes() list
    }
    Cadena o-- Eslabon
    Cadena o-- Compuerta
    Cadena ..> ResultadoCadena
    ResultadoCadena *-- RegistroPaso
    Compuerta ..> Veredicto
    PasosReunion ..> HechosReunion
    HechosReunion *-- TareaAcordada
```

## Cómo ejecutarlo

Desde la raíz del repositorio, con el entorno ya creado y la llave en `.env` (ver `.env.example`):

```bash
cd 04-prompt-chaining
../.venv/bin/python main.py                                          # cadena completa, tono cercano
../.venv/bin/python main.py --tono formal                            # correo de usted
../.venv/bin/python main.py --archivo datos/reunion_sin_acuerdos.txt # la compuerta corta la cadena
../.venv/bin/python main.py --un-solo-prompt                         # contraste: todo en una llamada
```

Resultados en `salidas/`: `hechos.json`, `minuta.md`, `correo_es.md`, `correo_en.md` (o `un_solo_prompt.md`). Si la cadena se corta, solo se escriben los archivos de los eslabones que llegaron a correr; los de una ejecución anterior no se borran.

Pruebas, sin red ni llave (desde la raíz):

```bash
.venv/bin/python -m pytest 04-prompt-chaining/pruebas -q
```

## Salida de ejemplo

Ejecución real con `claude-sonnet-5-5` y `claude-haiku-5-5` (recortada):

```text
1. Eslabón: extraer_hechos ─────────────────────────────────────────
👁  Observación: {"asunto": "Cierre de la versión 2.0 de la app de Café Altura: ...",
"asistentes": ["Lucía", "Martín", "Diego", "Sofía", "Valeria"], "decisiones": ["No lanzar la
versión 2.0 hasta que el bug del doble cobro esté arreglado.", "El modo oscuro se pasa a la
versión 2.1.", ...
Duración: 6.5 s con claude-sonnet-5-5
2. Compuerta: hay_acuerdos ─────────────────────────────────────────
Aviso: «Arreglar el bug del doble cobro en pagos»: fecha límite por definir.
Aviso: «Armar el plan de pruebas de la beta»: fecha límite por definir.
Aviso: «Escribir a los cincuenta clientes para invitarlos a la beta»: responsable por definir.
Aviso: Por confirmar: La fecha de Martín para el arreglo del doble cobro es ambigua: dijo
'el viernes' y no aclaró si es el 4 o el 11 de diciembre, y dijo que depende de lo de la pasarela.
Compuerta superada. (0.2 ms)
...
Resumen de la cadena ───────────────────────────────────────────────
┏━━━━━━━━━━━━━━━━━━━━━━┳━━━━━━━━━━━┳━━━━━━━━━━━━━━━━━━━┳━━━━━━━━━━┓
┃ Paso                 ┃ Tipo      ┃ Modelo            ┃ Segundos ┃
┡━━━━━━━━━━━━━━━━━━━━━━╇━━━━━━━━━━━╇━━━━━━━━━━━━━━━━━━━╇━━━━━━━━━━┩
│ extraer_hechos       │ eslabón   │ claude-sonnet-5-5 │     6.54 │
│ hay_acuerdos         │ compuerta │ código            │     0.00 │
│ redactar_minuta      │ eslabón   │ claude-sonnet-5-5 │     4.23 │
│ redactar_correo      │ eslabón   │ claude-sonnet-5-5 │     4.28 │
│ traducir_correo      │ eslabón   │ claude-haiku-5-5  │     2.17 │
│ traduccion_en_ingles │ compuerta │ código            │     0.00 │
│ total                │           │                   │    17.22 │
└──────────────────────┴───────────┴───────────────────┴──────────┘
╭──────────────── Correo de seguimiento (ES) ────────────────╮
│ Asunto: Seguimiento de la reunión: cierre de la versión 2.0 de la app
│ Hola a todos:
│ Gracias por la reunión. Les resumo lo que acordamos.
│ Decisiones
│  • No lanzamos la versión 2.0 hasta que el bug del doble cobro esté arreglado.
│  • El modo oscuro pasa a la versión 2.1.
│  • Haremos una beta cerrada con cincuenta clientes frecuentes, que arranca el lunes 14 de diciembre.
│ Tareas
│  • Sofía: terminar las pantallas del programa de puntos, a más tardar el miércoles 9 de diciembre.
│  • Martín: arreglar el bug del doble cobro (fecha por definir).
│  • Por definir: escribir a los cincuenta clientes para invitarlos, antes del 10 de diciembre.
│ ...
│ Por confirmar ¿Nos ayudan a cerrar esto?
│  • Martín: ¿el arreglo queda para el viernes 4 o el 11 de diciembre?
│ ...
📊 4 llamadas al modelo · 6,704 tokens de entrada · 2,783 de salida · ≈ $0.0355 USD
```

Con la charla sin acuerdos, la cadena se detiene tras la primera llamada:

```text
1. Eslabón: extraer_hechos ─────────────────────────────────────────
👁  Observación: {"asunto": "Charla informal en la cocina (sin tema de trabajo)", "asistentes":
["Andrés", "Camila", "Jorge"], "decisiones": [], "tareas": [], "temas_abiertos": [], "dudas": []}
2. Compuerta: hay_acuerdos ─────────────────────────────────────────
Cadena detenida: La reunión no dejó decisiones ni tareas: no hay nada que minutar.
Guardado en salidas/: hechos.json
📊 1 llamadas al modelo · 2,148 tokens de entrada · 86 de salida · ≈ $0.0052 USD
```

### Cadena frente a una sola llamada

Con estos mismos datos, medido en ejecuciones reales:

| | Cadena | Una sola llamada |
|---|---|---|
| Reunión normal | 4 llamadas, ~17 s, ≈ $0.036 | 1 llamada, ~10 s, ≈ $0.021 |
| Charla sin acuerdos | 1 llamada, se detiene, ≈ $0.005 | 1 llamada, ≈ $0.012, escribe igual minuta y correo |

Hay que decirlo con honestidad: para una reunión de este tamaño, **una sola llamada a Sonnet da un resultado muy bueno**, más rápido y más barato. Tampoco inventó nada con la charla sin acuerdos: lo explicó y propuso un correo «neutro». Si lo que necesitas es un texto para leer y corregir a mano, una llamada basta.

La cadena gana en **control**, no necesariamente en prosa:
- `hechos.json` es un resultado intermedio validado que el código puede revisar, guardar o mandar a otro sistema (un gestor de tareas, por ejemplo).
- Las reglas importantes («no inventes responsables», «no sigas si no hubo acuerdos», «la traducción tiene que estar en inglés») las cumple el código en las compuertas, no la buena voluntad del modelo. En la llamada única, la decisión de no redactar queda dentro del texto y ningún programa puede leerla con seguridad.
- Cada eslabón ve solo lo que necesita: la minuta no puede citar algo de la transcripción que no pasó por los hechos.
- Cada paso puede usar el modelo adecuado (aquí, Haiku para traducir) y probarse por separado.
- La cadena no elimina la variación del modelo: entre ejecuciones, la extracción a veces cuenta «por ahora no habrá versión para iPad» como decisión y otras como tema abierto. Lo que cambia es que esa variación queda a la vista en `hechos.json`, donde se puede revisar, en vez de quedar mezclada en la prosa final.

## Para experimentar

1. **Quita la primera compuerta** (borra la línea `Compuerta("hay_acuerdos", ...)` en `construir_cadena`) y corre `--archivo datos/reunion_sin_acuerdos.txt`: mira qué minuta y qué correo redacta el modelo cuando no hay nada que minutar, y cuánto cuesta.
2. **Pásale la transcripción a la minuta**: en `redactar_minuta`, añade `contexto["entrada"]` al prompt y compara la minuta con la de antes. ¿Aparecen el fútbol, la torta de cumpleaños o tareas que nadie asumió?
3. **Añade un eslabón** `resumen_para_whatsapp` después de la minuta (tres líneas, con el modelo rápido) y una compuerta que verifique con código que no pase de 300 caracteres.
