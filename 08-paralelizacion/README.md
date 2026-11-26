# 08 · Paralelización (Parallelization)

Varias llamadas al modelo corren a la vez y un agregador combina sus resultados.

## La idea

Cuando una tarea se puede partir en piezas que no dependen entre sí, no hay por qué hacerlas en fila.
El patrón tiene dos variantes (Anthropic, *Building effective agents*):

- **Seccionamiento**: la tarea se divide en subtareas independientes, cada una con su propio foco, y se
  ejecutan en paralelo. Gana en velocidad y en calidad, porque cada llamada atiende una sola cosa.
- **Votación**: la misma pregunta se hace varias veces por separado y se decide por mayoría. Gana en
  confianza para decisiones delicadas.

El costo en tokens es igual o mayor que en secuencia: lo que se compra es tiempo y fiabilidad.

```mermaid
flowchart LR
    C[Cambio de código] --> S1[Revisor de seguridad]
    C --> S2[Revisor de rendimiento]
    C --> S3[Revisor de legibilidad]
    C --> S4[Revisor de pruebas]
    S1 & S2 & S3 & S4 --> A1[Agregador: unir, quitar duplicados, ordenar]
    A1 --> J1[Juez 1]
    A1 --> J2[Juez 2]
    A1 --> J3[Juez 3]
    J1 & J2 & J3 --> M[Mayoría contada en código]
    M --> R[Informe Markdown]
```

## Cuándo usarlo / cuándo no

Úsalo cuando:
- la tarea tiene aspectos independientes que se benefician de prompts especializados (revisión de código,
  evaluación de un texto con varios criterios, extracción de campos distintos);
- importa la latencia y las subtareas tardan parecido;
- una decisión es delicada y conviene no depender de una sola respuesta (moderación, aprobar o bloquear).

No lo uses cuando:
- cada paso necesita el resultado del anterior (eso es encadenamiento de prompts);
- el presupuesto de tokens es más estricto que el de tiempo;
- la API impone un límite de concurrencia bajo: el semáforo evita errores, pero se pierde la ganancia;
- la decisión es tan simple que tres votos dan siempre lo mismo que uno.

## El caso de uso

Un **revisor de código en paralelo** que decide si un cambio puede fusionarse.

- `datos/cambio_pedidos.py`: servicio de pedidos con seis defectos sembrados (consulta SQL armada con
  f-string desde una entrada del formulario, consulta dentro de un bucle (N+1), contraseña y token en el
  código, una función larga con nombres crípticos, excepciones tragadas con `except: pass` y un cálculo de
  envío gratis con `>` donde la regla dice "desde 100 Bs", sin pruebas).
- `datos/cambio_limpio.py`: un cambio pequeño y correcto, con sus pruebas, para comprobar que el jurado
  no bloquea todo.

Flujo: cuatro revisores especializados trabajan a la vez y devuelven `Hallazgos` estructurados; el código
los une, quita duplicados y ordena por severidad; tres jueces independientes responden `Voto` a
"¿Se debe bloquear la fusión de este cambio?"; el código cuenta la mayoría; una llamada corta redacta el
resumen y se guarda `salidas/revision.md`. Si un revisor o un juez falla, la revisión sigue y el informe
dice cuál falló.

**Modelos.** Los revisores usan el modelo grande (`claude-sonnet-5-5`, `esfuerzo="low"`): encontrar
defectos en 100 líneas exige criterio. Los jueces usan el rápido (`claude-haiku-5-5`): la pregunta es
binaria y llega con los hallazgos ya hechos; en las pruebas reales votó con sensatez en ambos archivos
(3-0 bloquear el defectuoso, 3-0 fusionar el limpio, con motivos concretos). El resumen final también
usa el rápido.

**Empate.** Si un juez falla y quedan 1-1, o si ninguno responde, se bloquea: en una puerta de fusión
la duda cuesta menos que un defecto en producción.

## Arquitectura

| Archivo | Clase / función | Responsabilidad |
|---|---|---|
| `modelos_revision.py` | `Hallazgo`, `Hallazgos`, `Voto` | Esquemas Pydantic de salida estructurada. |
| | `ResultadoRevisor`, `Veredicto`, `Informe` | Dataclasses que llena el código (resultado, decisión, tiempos). |
| `revisores.py` | `Revisor` | Una llamada al modelo con el prompt de una especialidad; mide su duración. |
| | `PanelRevisores` | Lanza a los revisores con `asyncio.gather` + `Semaphore` (o en fila) y convierte fallos en resultados. |
| `jurado.py` | `Jurado` | Hace la misma pregunta a N jueces independientes y cuenta la mayoría en código. |
| `agregador.py` | `Agregador` | Une hallazgos, quita duplicados evidentes, ordena por severidad y arma el informe. |
| `revisor_paralelo.py` | `RevisorParalelo` | Orquesta seccionar -> votar -> agregar en un solo método y mide cada etapa. |
| `main.py` | `ejecutar`, `main` | Línea de comandos, comparación de tiempos y guardado del informe. |

```mermaid
classDiagram
    class Revisor {
        +nombre: str
        +enfoque: str
        +revisar(codigo) ResultadoRevisor
    }
    class PanelRevisores {
        +revisores: list~Revisor~
        +estandar(cliente, concurrencia) PanelRevisores
        +revisar(codigo) list~ResultadoRevisor~
        +revisar_en_serie(codigo) list~ResultadoRevisor~
    }
    class Jurado {
        +jueces: int
        +votar(codigo, hallazgos, en_serie) Veredicto
        +contar(valores) Veredicto
    }
    class Agregador {
        +combinar(resultados) list~Hallazgo~
        +redactar(hallazgos, veredicto, resultados, nombre) str
    }
    class RevisorParalelo {
        +revisar(codigo, en_serie, nombre) Informe
    }
    class Informe {
        +segundos_totales: float
        +suma_individual: float
    }
    RevisorParalelo --> PanelRevisores
    RevisorParalelo --> Jurado
    RevisorParalelo --> Agregador
    PanelRevisores o-- Revisor
    RevisorParalelo ..> Informe
```

## Cómo ejecutarlo

Desde la raíz del repositorio, con la llave en `.env` (ver `.env.example`):

```bash
cd 08-paralelizacion
../.venv/bin/python main.py                                  # revisa datos/cambio_pedidos.py en paralelo
../.venv/bin/python main.py --secuencial                     # las mismas llamadas, una tras otra
../.venv/bin/python main.py --comparar                       # ambos modos y la aceleración
../.venv/bin/python main.py --archivo datos/cambio_limpio.py # revisa otro archivo
```

El informe completo queda en `salidas/revision.md`. Pruebas (sin red), desde la raíz:

```bash
.venv/bin/python -m pytest 08-paralelizacion/pruebas -q
```

Las pruebas cubren la mayoría del jurado (2-1, 3-0 y empate por un juez caído), la eliminación de
duplicados y el orden por severidad, el flujo completo con `ClienteGuion(responder=...)`, un revisor que
lanza una excepción (en paralelo y en serie) y que el panel realmente corre en paralelo: con un cliente
falso que tarda 0,2 s por llamada, cuatro revisores terminan en menos de 0,4 s, en serie tardan 0,8 s o
más, y con `concurrencia=2` el semáforo los deja en unos 0,4 s.

## Salida de ejemplo

`main.py --comparar` sobre `cambio_pedidos.py` (recortado):

```text
MODO EN PARALELO ─────────────────────────────────────────────
1. Seccionamiento: 4 revisores en paralelo ───────────────────
Revisor seguridad: 5 hallazgos en 5.9 s
👁  Observación: L34 (critica) Inyección SQL por concatenación en consulta: El nombre del cliente, que viene
del formulario web, se inserta directamente en el SQL con f-string, …
👁  Observación: L19 (critica) Token de pasarela de pago en el código: …
👁  Observación: L18 (alta) Credenciales de base de datos escritas en código: …
Revisor rendimiento: 5 hallazgos en 6.4 s
Revisor legibilidad: 5 hallazgos en 7.7 s
Revisor pruebas: 5 hallazgos en 7.8 s
Etapa: 7.8 s de reloj; sumadas, las revisiones tardaron 27.8 s
2. Votación: 3 jueces en paralelo ────────────────────────────
Voto: Bloquear: El cambio introduce una inyección SQL en buscar_pedidos_de_cliente (L34) alimentada por el
formulario web, además de credenciales y token de producción escritos en el código fuente (L18-L19).
Mayoría: BLOQUEAR (3 a favor de bloquear, 0 en contra) en 1.8 s
MODO EN SERIE ────────────────────────────────────────────────
…
Etapa: 26.6 s de reloj; sumadas, las revisiones tardaron 26.6 s
Mayoría: BLOQUEAR (3 a favor de bloquear, 0 en contra) en 4.6 s
Velocidad ────────────────────────────────────────────────────
Tiempo (en paralelo): 11.6 s en total · revisores 7.8 s · jurado 1.8 s · suma de las llamadas individuales 32.9 s
Tiempo (en serie): 33.3 s en total · revisores 26.6 s · jurado 4.6 s · suma de las llamadas individuales 31.3 s
Aceleración: 2.9× (33.3 s en serie / 11.6 s en paralelo)
Misma decisión en ambos modos: sí
📊 16 llamadas al modelo · 51,869 tokens de entrada · 8,099 de salida · ≈ $0.1198 USD
```

En paralelo, la etapa de revisores tarda lo que el revisor más lento (7,8 s) y no la suma (27,8 s). La
redacción final es una sola llamada y cuesta lo mismo en ambos modos, por eso la aceleración total
(2,9×) es menor que la de la etapa (3,4×). Los tokens son los mismos: solo cambia el tiempo.

Con `--archivo datos/cambio_limpio.py`: cero hallazgos de seguridad, rendimiento y legibilidad, una
sugerencia menor de pruebas, y `FUSIONAR (0 a favor de bloquear, 3 en contra)` en 8,3 s y unos 2 centavos.
Una ejecución por defecto cuesta unos 5 centavos y tarda entre 10 y 15 s.

## Para experimentar

1. Cambia los jueces al modelo grande (en `Jurado._un_voto`, quita `modelo=...`) y en `main.py` usa `Jurado(cliente, jueces=5, concurrencia=5)`:
   compara el tiempo del jurado y si los motivos cambian. Prueba también con un cambio dudoso (por ejemplo,
   solo la función `proc`), donde los votos sí pueden dividirse.
2. Simula una API caída: en `Revisor.revisar`, lanza `RuntimeError` cuando `self.nombre == "pruebas"` y
   mira cómo el informe lo marca como fallido sin perder el resto. Luego quita `return_exceptions=True`
   del `gather` para ver qué pasa sin él.
3. Los duplicados se detectan por misma línea y títulos parecidos, así que hallazgos iguales en líneas
   vecinas (por ejemplo, el `except: pass` de `cobrar` visto por legibilidad y por pruebas) sobreviven.
   Prueba una tolerancia de ±2 líneas o pide al modelo rápido que agrupe duplicados y compara precisión
   y costo.
