# 03 · ReAct (Reason + Act)

Un agente que alterna **Pensamiento -> Acción -> Observación** en un bucle hasta que sabe lo suficiente para responder.

## La idea

ReAct (Yao et al., 2022) no arma un plan por adelantado. En cada vuelta el modelo razona sobre lo que ya sabe, elige una acción (una herramienta), lee el resultado y con eso decide el siguiente paso. Una observación inesperada puede cambiar el rumbo de la investigación. Sirve para tareas exploratorias, donde el camino aparece a medida que se descubren datos. El código de este proyecto enseña el bucle: cómo se registra cada paso, cómo la observación vuelve al modelo, cuándo se detiene y qué pasa si se acaba el tope de pasos.

```mermaid
flowchart TD
    P[Pregunta del usuario] --> M[Modelo con herramientas]
    M --> T["💭 Pensamiento<br/>(bloques thinking)"]
    T --> D{¿Pide acciones?}
    D -- "sí: tool_use" --> A[🔧 Acción<br/>ejecutar herramienta]
    A --> O["👁 Observación<br/>(tool_result)"]
    O --> R[Registrar Paso en la bitácora]
    R --> L{¿Paso &lt; max_pasos?}
    L -- sí --> M
    L -- no --> C[Cierre sin herramientas<br/>a partir de la bitácora]
    D -- "no: end_turn" --> F[Respuesta final]
    C --> F2[Respuesta marcada como incompleta]
```

### Del artículo de 2022 a la API de hoy

En el artículo original, ReAct era un formato de prompt: el modelo escribía `Thought: ...` y `Action: buscar[...]`, el programa analizaba ese texto, ejecutaba la acción y pegaba `Observation: ...` al final del prompt. Hoy el mismo ciclo es parte de la API:

| ReAct (2022, texto)      | API de Claude (nativo)                                 | En este código                          |
|--------------------------|--------------------------------------------------------|-----------------------------------------|
| `Thought: ...`           | bloque `thinking` (resumen del razonamiento)           | `pensamientos_de(respuesta)`            |
| `Action: herramienta[x]` | bloque `tool_use` con nombre y argumentos JSON         | `llamadas_de(respuesta)`                |
| `Observation: ...`       | bloque `tool_result` que devuelve nuestro programa     | `registro.resolver(llamada)`            |
| `Finish[respuesta]`      | `stop_reason == "end_turn"` sin `tool_use`             | criterio de parada del bucle            |

Por eso aquí **no se le pide al modelo que escriba su razonamiento**: llega solo, en los bloques `thinking`, y además los argumentos de la acción llegan como JSON validado en lugar de texto que haya que analizar. Dos diferencias más con 2022: el modelo puede pedir varias acciones en el mismo paso (llamadas paralelas), y el resumen del pensamiento puede venir vacío en pasos triviales o en inglés aunque la conversación sea en español.

## Cuándo usarlo / cuándo no

Úsalo cuando:
- El camino no se conoce de antemano y depende de lo que se vaya encontrando (diagnóstico, investigación, depuración).
- Hay que combinar varias fuentes y cada dato sugiere cuál consultar después.
- Importa poder auditar por qué el agente llegó a su conclusión (la bitácora de pasos).

No lo uses cuando:
- Los pasos son fijos y conocidos: un flujo o una cadena de prompts es más barato y predecible.
- Basta una sola llamada a una herramienta (ver el proyecto 01).
- La tarea es larga y se beneficia de un plan explícito revisable (ver Plan-and-Execute, proyecto 05).

## El caso de uso: detective de incidentes

Una tienda en línea ficticia tiene cinco servicios (`web`, `carrito-api`, `pagos-api`, `inventario-api`, `base-datos`). Desde las 14:22 los clientes reportan que el pago tarda mucho o falla. El agente investiga con cinco herramientas de solo lectura sobre los datos de `datos/` y entrega causa raíz, evidencia, hipótesis descartadas y acción recomendada.

| Herramienta | Qué devuelve |
|---|---|
| `listar_servicios()` | servicios, qué hacen y de quién dependen |
| `ver_metricas(servicio, minutos)` | por minuto: latencia p95, % de errores 5xx, conexiones a BD, CPU |
| `buscar_logs(servicio, texto, limite)` | líneas de log que contienen un texto |
| `ver_despliegues(horas)` | despliegues recientes con sus cambios de configuración |
| `consultar_runbook(tema)` | el procedimiento de operación más relevante |

El incidente está diseñado para que no se resuelva con una sola consulta:

- **Causa real:** a las 14:20 se desplegó `pagos-api v2.8.1`, que renombró la variable `DB_POOL_SIZE` a `DB_POOL_MAX`. Producción sigue definiendo la antigua, así que el pool arranca con un valor por defecto de 5 conexiones en vez de 50. El diff del despliegue no muestra el número: hay que cruzarlo con el log de arranque (`maximo=5`) y con las métricas (conexiones planas en 5, latencia pegada al timeout de 5000 ms, base de datos sana).
- **Pistas falsas:** la tarea programada `sincronizar-catalogo` dispara la CPU de `inventario-api` y vuelve más lentas algunas consultas de la BD justo entre 14:15 y 14:38; `carrito-api v3.4.0` bajó su timeout hacia pagos a 5000 ms a las 13:50; y `web` tiene 404 ruidosos de bots y de campañas retiradas. Cada una se descarta con un dato concreto (por ejemplo, el fallo sigue después de que termina la tarea de inventario).

## Arquitectura

| Archivo | Clase / función | Responsabilidad |
|---|---|---|
| `fuente_incidente.py` | `FuenteIncidente` | Carga métricas, logs, despliegues y runbooks; expone las cinco consultas como texto compacto. |
| | `crear_registro(fuente)` | Describe esas consultas como herramientas (`RegistroHerramientas`). |
| `agente_react.py` | `Paso` | Un ciclo: pensamiento, acciones pedidas y observaciones recibidas; se convierte a Markdown. |
| | `Resultado` | Respuesta final, lista de pasos y si la investigación terminó por sí sola. |
| | `AgenteReAct` | El bucle ReAct con criterio de parada y tope de pasos; cierre honesto si se agota el tope. |
| `main.py` | `main`, `tabla_de_pasos`, `guardar_bitacora` | Demo: argumentos, traza, tabla resumen, uso y `salidas/bitacora.md`. |
| `pruebas/test_react.py` | | Pruebas sin red de la fuente y del bucle con `ClienteGuion`. |

```mermaid
classDiagram
    class FuenteIncidente {
        +listar_servicios() str
        +ver_metricas(servicio, minutos) str
        +buscar_logs(servicio, texto, limite) str
        +ver_despliegues(horas) str
        +consultar_runbook(tema) str
    }
    class AgenteReAct {
        +cliente
        +registro: RegistroHerramientas
        +traza: Traza
        +max_pasos: int
        +investigar(pregunta) Resultado
        -_cerrar_incompleta(pregunta, pasos) Resultado
    }
    class Paso {
        +numero: int
        +pensamiento: str
        +acciones: list
        +observaciones: list
        +a_markdown() str
    }
    class Resultado {
        +respuesta: str
        +pasos: list~Paso~
        +completa: bool
    }
    FuenteIncidente <.. RegistroHerramientas : crear_registro()
    AgenteReAct --> RegistroHerramientas : ejecuta acciones
    AgenteReAct --> ClienteLLM : piensa
    AgenteReAct ..> Resultado : devuelve
    Resultado o-- Paso
```

El bucle completo está en `AgenteReAct.investigar`: llamar al modelo, agregar su turno al historial tal cual, mostrar el pensamiento, parar si no pidió acciones, ejecutar cada acción, devolver todas las observaciones en un solo mensaje `user` y registrar el `Paso`. Los errores de herramienta (por ejemplo, un servicio que no existe) no rompen el bucle: vuelven como observación con `is_error: true` y el modelo corrige en el paso siguiente.

## Cómo ejecutarlo

Desde la raíz del repositorio, con la llave en `.env` (ver `.env.example`):

```bash
cd 03-react
../.venv/bin/python main.py                       # demo por defecto
../.venv/bin/python main.py "¿Por qué subió la CPU de inventario-api a las 14:15?"
../.venv/bin/python main.py --max-pasos 2         # ver el cierre cuando se agota el tope
```

Cada ejecución deja la bitácora completa (pensamiento, acción y observación de cada paso, más la respuesta) en `salidas/bitacora.md`.

Pruebas (sin red ni llave), desde la raíz:

```bash
.venv/bin/python -m pytest 03-react/pruebas -q
```

## Salida de ejemplo

Extracto real de `python main.py` (recortado). La demo hizo 4 llamadas al modelo, tardó menos de un minuto y costó cerca de 0,07 USD.

```text
👤 Usuario: Desde las 14:22 los clientes reportan que el pago tarda mucho o falla. Encuentra la causa raíz y propón la corrección.
Paso 1 ────────────────────────────────────────────
🔧 Acción: listar_servicios {}
🔧 Acción: ver_despliegues {"horas": 24}
👁  Observación: - web: Sitio público y checkout (Next.js). [...]   (la consola recorta; salidas/bitacora.md guarda todo)
Paso 2 ────────────────────────────────────────────
🔧 Acción: ver_metricas {"servicio": "pagos-api", "minutos": 60}
🔧 Acción: ver_metricas {"servicio": "base-datos", "minutos": 60}
🔧 Acción: buscar_logs {"servicio": "pagos-api", "texto": "error"}
👁  Observación: pagos-api: 23 líneas coinciden ... timeout esperando conexión del pool HikariPool-1 tras 5000 ms (activas=5, inactivas=0, en_espera=46)
Paso 3 ────────────────────────────────────────────
💭 Pensamiento: I'm checking the pool size setting first, looking through the config logs to see why it's at 5. A possible
alternative is a database spike between 14:15 and 14:38, which might be tied to the inventory batch job, so I'll check that quickly too.
🔧 Acción: buscar_logs {"servicio": "pagos-api", "texto": "pool", "limite": 50}
👁  Observación: ... 2026-11-26 14:20:44 INFO  HikariPool-1 iniciado: minimo=2 maximo=5 timeout_conexion=5000 ms ...
🔧 Acción: buscar_logs {"servicio": "inventario-api", "texto": "sincronizar"}
🔧 Acción: consultar_runbook {"tema": "pool de conexiones agotado"}
Paso 4 ────────────────────────────────────────────
💭 Pensamiento: The slowdown to the database lasted from 14:15 to 14:38, but the errors keep happening after 14:39, when the
database is healthy, so the database can't be the cause. The pool now has 5 connections instead of about 35, which points at
the rename from DB_POOL_SIZE to DB_POOL_MAX ...
╭──────────────────────────── Diagnóstico ────────────────────────────╮
│ Causa raíz                                                          │
│ El despliegue de pagos-api v2.8.1 (14:20) dejó el pool de           │
│ conexiones Hikari con un máximo de 5 conexiones. Antes de ese       │
│ despliegue el servicio usaba unas 33 a 40. [...]                    │
│ Hipótesis descartadas                                               │
│  • Sobrecarga de la BD por sincronizar-catalogo: [...] La tarea     │
│    terminó a las 14:38:50 y la BD se normalizó. Pagos-api siguió    │
│    con ~5000 ms y 33-39 % de errores después de esa hora.           │
│  • Cambios de carrito-api v3.4.0 (13:50): las métricas de pagos-api │
│    estaban normales hasta las 14:19. [...]                          │
│ Acción recomendada                                                  │
│  1 Mitigar ya: rollback de pagos-api a la versión anterior, o       │
│    definir DB_POOL_MAX en producción y reiniciar. [...]             │
╰─────────────────────────────────────────────────────────────────────╯
┃ Paso ┃ Acciones                                                                                          ┃ Errores ┃
│    1 │ listar_servicios(), ver_despliegues(24)                                                           │       0 │
│    2 │ ver_metricas(pagos-api, 60), ver_metricas(base-datos, 60), buscar_logs(pagos-api, error)          │       0 │
│    3 │ buscar_logs(pagos-api, pool, 50), buscar_logs(inventario-api, sincronizar), consultar_runbook(...) │       0 │
📊 4 llamadas al modelo · 19,058 tokens de entrada · 2,692 de salida · ≈ $0.0650 USD  (claude-sonnet-5-5 ×4)
```

Fíjate en el paso 3: no estaba planeado. Lo decidió la observación del paso 2 (conexiones planas en 5) y la sospecha de la BD lenta entre 14:15 y 14:38. Las ejecuciones varían: el modelo puede elegir otro orden o agrupar consultas de otra forma, pero debería llegar a la misma causa.

## Para experimentar

1. **Quita una fuente.** Comenta `ver_despliegues` en `crear_registro` y vuelve a correr: el agente encontrará el pool en 5 pero no podrá explicar por qué. Mira cómo cambian los pasos y si la respuesta lo admite.
2. **Achica el tope.** Corre con `--max-pasos 1` y `--max-pasos 2` y compara el cierre incompleto con la respuesta normal. ¿Qué dice que falta comprobar?
3. **Cambia el incidente.** Edita `datos/logs/inventario-api.log` y `datos/metricas.csv` para que la tarea de inventario no termine a las 14:38 sino que siga hasta las 14:44. ¿Sigue descartando esa hipótesis, y con qué argumento?
