# 07 · Router & Specialists (enrutador y especialistas)

Un enrutador clasifica cada entrada y la deriva al especialista adecuado, que tiene su propio prompt, sus propias herramientas y su propio modelo.

## La idea

En lugar de un único agente que sabe de todo, se separan las responsabilidades. Una llamada barata (el **enrutador**) lee el mensaje y decide su categoría; después lo atiende un **especialista** con instrucciones cortas y solo las herramientas de su área. Como cada especialista es independiente, mejorar el prompt de facturación no cambia cómo responde soporte, y lo simple (saludos, cotizaciones) puede ir a un modelo rápido mientras lo que exige razonar sobre datos va al grande. Anthropic lo describe como *routing* en «Building effective agents». El enrutador es, en el fondo, un clasificador: se puede medir su exactitud con casos etiquetados. Si no está seguro, no adivina: deriva a un agente general que pide una aclaración.

```mermaid
flowchart TD
    M[Mensaje del cliente] --> E[Enrutador<br/>modelo rápido · salida estructurada]
    E --> R["Ruta(especialista, confianza, motivo)"]
    R --> U{confianza ≥ umbral?}
    U -- no --> G2[General<br/>pide una aclaración]
    U -- sí --> D{especialista}
    D -- facturacion --> F[Facturación · Sonnet<br/>consultar_facturas, registrar_reclamo]
    D -- soporte --> S[Soporte técnico · Sonnet<br/>diagnosticar_linea, agendar_visita]
    D -- ventas --> V[Ventas · Haiku<br/>listar_planes, cotizar_cambio_plan]
    D -- general --> G[General · Haiku<br/>sin herramientas]
    F & S & V & G & G2 --> A[Respuesta al cliente]
```

## Cuándo usarlo / cuándo no

Usarlo cuando:
- Las entradas caen en categorías claras que se atienden mejor por separado (consultas de facturación, fallas técnicas, ventas).
- Hay muchas herramientas y un solo prompt empieza a confundirse: cada especialista ve solo las suyas.
- Parte del tráfico es simple y se puede atender con un modelo barato.
- Quieres medir y mejorar la clasificación por su cuenta, como cualquier clasificador.

No usarlo cuando:
- Hay pocas herramientas y un solo tema: un agente con todas las herramientas basta (ver abajo).
- Las consultas mezclan varias áreas a la vez («me cobraron de más y además se me corta»): un enrutador de una sola etiqueta elige una y deja la otra sin atender.
- No puedes etiquetar casos para evaluar el enrutador: sin medición, sus errores pasan inadvertidos.

### ¿Por qué no un solo agente con todas las herramientas?

Un solo agente con las seis herramientas y un prompt que cubra todo **funciona** en un caso de este tamaño, y es lo primero que conviene probar. El enrutador gana cuando:

- Los prompts crecen: cada área tiene sus reglas (no agendar visita si hay una incidencia de zona; registrar el reclamo solo si el cobro coincide). Juntas en un prompt, se pisan entre sí; separadas, se ajustan y prueban una por una.
- Las herramientas se multiplican: con decenas, el modelo elige peor. Un especialista con dos se equivoca menos.
- El costo importa: con un solo agente todo va al modelo grande. Aquí ventas y general corren en Haiku.
- Hace falta medir: el enrutador se evalúa como clasificador (`evaluar_enrutador.py`), algo que en un agente único queda mezclado con todo lo demás.

El precio es **una llamada extra por mensaje**, al modelo rápido y con esfuerzo bajo. En la demo, las 5 llamadas del enrutador costaron $0.0005 USD, el 3 % del total.

## El caso de uso

La **mesa de ayuda de FibraSur**, un proveedor de internet ficticio. Los datos están en `datos/` (JSON escritos para el ejemplo, sin datos personales reales):

| Archivo | Contenido |
|---|---|
| `clientes.json` | Tres clientes con plan, dirección, zona y estado de la línea. `C-1042` tiene la línea intermitente. |
| `facturas.json` | Facturas por mes con el detalle de cargos. La de noviembre de `C-1042` cobra el servicio dos veces. |
| `planes.json` | Cuatro planes (Fibra 50, 100, 300 y 600) con velocidad y precio. |
| `incidencias.json` | Incidencias de red por zona. La zona Norte tiene una falla activa en un nodo. |
| `casos_enrutador.json` | 16 mensajes con su ruta esperada, 7 de ellos marcados como difíciles. |

| Especialista | Modelo | Herramientas |
|---|---|---|
| `facturacion` | `config.modelo` (Sonnet) | `consultar_facturas(id_cliente)`, `registrar_reclamo(id_cliente, mes, motivo)` |
| `soporte` | `config.modelo` (Sonnet) | `diagnosticar_linea(id_cliente)`, `agendar_visita(id_cliente, franja)` |
| `ventas` | `config.modelo_rapido` (Haiku) | `listar_planes()`, `cotizar_cambio_plan(id_cliente, plan)` |
| `general` | `config.modelo_rapido` (Haiku) | ninguna: horarios, oficinas, saludos y pedidos de aclaración |

Las herramientas que "escriben" (reclamo y visita) solo agregan una línea a `salidas/reclamos.jsonl` o `salidas/visitas.jsonl`.

## Arquitectura

| Archivo | Clase / función | Responsabilidad |
|---|---|---|
| `enrutador.py` | `Ruta` | Esquema Pydantic de la decisión: `especialista` (Literal de 4 nombres), `confianza`, `motivo`. |
| | `Enrutador` | Clasifica un mensaje con una llamada `estructurado` al modelo rápido y aplica el umbral. |
| `especialista.py` | `Especialista` | Agente de un área: prompt, herramientas y modelo propios, con un bucle de herramientas con tope. |
| `equipo_fibrasur.py` | `BaseDatosFibraSur` | Lee los JSON y ofrece las seis operaciones que usan las herramientas. |
| | `crear_especialistas` | Arma los cuatro especialistas con sus descripciones, prompts, herramientas y modelos. |
| `mesa_de_ayuda.py` | `MesaDeAyuda` | El patrón en un método: clasificar -> derivar -> responder. |
| | `Atencion` | Resultado de un mensaje: ruta, especialista, modelo, respuesta, llamadas y costo. |
| `main.py` | | Demo: tanda de 5 mensajes o un mensaje suelto, tabla resumen y uso por modelo. |
| `evaluar_enrutador.py` | | Mide la exactitud del enrutador sobre `datos/casos_enrutador.json`. |

```mermaid
classDiagram
    class Ruta {
        especialista: Literal
        confianza: float
        motivo: str
    }
    class Enrutador {
        umbral: float
        modelo: str
        clasificar(mensaje) Ruta
        es_confiable(ruta) bool
    }
    class Especialista {
        nombre: str
        descripcion: str
        instrucciones: str
        modelo: str
        atender(mensaje, id_cliente, indicacion) str
    }
    class MesaDeAyuda {
        atender(mensaje, id_cliente) Atencion
    }
    class Atencion {
        ruta: Ruta
        especialista: str
        modelo: str
        respuesta: str
        aclaracion: bool
    }
    class BaseDatosFibraSur {
        consultar_facturas(id_cliente)
        registrar_reclamo(id_cliente, mes, motivo)
        diagnosticar_linea(id_cliente)
        agendar_visita(id_cliente, franja)
        listar_planes()
        cotizar_cambio_plan(id_cliente, plan)
    }
    MesaDeAyuda --> Enrutador
    MesaDeAyuda --> "4" Especialista
    MesaDeAyuda ..> Atencion
    Enrutador ..> Ruta
    Especialista --> RegistroHerramientas
    RegistroHerramientas ..> BaseDatosFibraSur
```

El enrutador no conoce a los especialistas: solo recibe un diccionario `nombre -> descripción`. La `descripcion` de cada especialista es lo que lee el enrutador para decidir; sus `instrucciones` son lo que lee el propio especialista al atender.

## Cómo ejecutarlo

Desde la raíz del repositorio, con la llave en `.env` (copia `.env.example`):

```bash
cd 07-router-especialistas
../.venv/bin/python main.py                                        # tanda de 5 mensajes de C-1042
../.venv/bin/python main.py "No tengo señal desde anoche" --cliente C-2077
../.venv/bin/python main.py "Tengo un problema" --umbral 0.2       # con umbral bajo, el enrutador adivina
../.venv/bin/python evaluar_enrutador.py                           # exactitud con umbral 0.6
../.venv/bin/python evaluar_enrutador.py --umbral 0.9
```

Opciones de `main.py`: `mensaje` (opcional; sin él corre la tanda), `--cliente` (`C-1042`, `C-2077` o `C-3310`; por defecto `C-1042`) y `--umbral` (por defecto 0.6).

Pruebas sin red (desde la raíz):

```bash
.venv/bin/python -m pytest 07-router-especialistas/pruebas -q
```

## Salida de ejemplo

Extracto real de `python main.py` (recortado):

```
Mensaje 1 de 5 ──────────────────────────────────────────
👤 Usuario: Este mes me cobraron dos veces el servicio
Ruta: facturacion · confianza 0.95 · cobro duplicado
Especialista: facturacion (claude-sonnet-5-5)
🔧 Acción: consultar_facturas {"id_cliente": "C-1042"}
👁  Observación: [{"id_cliente": "C-1042", "mes": "2026-11", "estado": "pendiente", "cargos": [...], "total": 520}, ...]
🔧 Acción: registrar_reclamo {"id_cliente": "C-1042", "mes": "2026-11", "motivo": "Cobro duplicado de Servicio
Fibra 100 (noviembre): aparece dos veces por Bs 250 cada uno. Total facturado Bs 520; debería ser Bs 270."}
👁  Observación: {"numero_reclamo": "RCL-0001", "estado": "registrado", "plazo_respuesta": "5 días hábiles"}
╭─────────────────────── Respuesta de facturacion ───────────────────────╮
│ Tiene razón: en la factura de noviembre 2026 el servicio Fibra 100     │
│ aparece dos veces, a Bs 250 cada uno. El total facturado es Bs 520, y  │
│ debería ser Bs 270 (Bs 250 del servicio y Bs 20 del alquiler).         │
│ Registré el reclamo RCL-0001 por el cobro duplicado de Bs 250.         │
╰────────────────────────────────────────────────────────────────────────╯
Mensaje 2 de 5 ──────────────────────────────────────────
👤 Usuario: Desde ayer el internet se corta cada 10 minutos
Ruta: soporte · confianza 0.95 · cortes intermitentes de internet
Especialista: soporte (claude-sonnet-5-5)
🔧 Acción: diagnosticar_linea {"id_cliente": "C-1042"}
╭───────────────────────── Respuesta de soporte ─────────────────────────╮
│ Hay una incidencia activa en su zona (Norte) que explica los cortes.   │
│ Es una falla en el nodo óptico N-3 [...]. La solución estimada es el   │
│ 27/11 a las 18:00. No agendo visita técnica, porque un técnico en su   │
│ domicilio no resolvería una falla del nodo.                            │
╰────────────────────────────────────────────────────────────────────────╯
[...]
Mensaje 5 de 5 ──────────────────────────────────────────
👤 Usuario: Tengo un problema
Ruta: general · confianza 0.30 · consulta sin tema definido
Derivación: confianza bajo el umbral 0.6 -> general pide una aclaración
Especialista: general (claude-haiku-5-5)
╭───────────────────────── Respuesta de general ─────────────────────────╮
│ Lamento que tengas un inconveniente. Para poder orientarte, ¿podrías   │
│ aclarar si tu consulta es sobre tu factura, tu conexión o tu plan?     │
╰────────────────────────────────────────────────────────────────────────╯
                       Resumen de la tanda
┏━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━┳━━━━━━━━━━━━━━━━━━━┳━━━━━━━━━━━┳━━━━━━━━━━━━━━━━━━━┳━━━━━━━━━━┳━━━━━━━━━━━┓
┃ Mensaje                      ┃ Ruta              ┃ Confianza ┃ Modelo            ┃ Llamadas ┃ Costo USD ┃
┡━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━╇━━━━━━━━━━━━━━━━━━━╇━━━━━━━━━━━╇━━━━━━━━━━━━━━━━━━━╇━━━━━━━━━━╇━━━━━━━━━━━┩
│ Este mes me cobraron dos...  │ facturacion       │ 0.95      │ claude-sonnet-5-5 │ 4        │ 0.0111    │
│ Desde ayer el internet se... │ soporte           │ 0.95      │ claude-sonnet-5-5 │ 3        │ 0.0066    │
│ ¿Cuánto me costaría subir... │ ventas            │ 0.95      │ claude-haiku-5-5  │ 3        │ 0.0004    │
│ ¿Hasta qué hora atienden...  │ general           │ 0.95      │ claude-haiku-5-5  │ 2        │ 0.0001    │
│ Tengo un problema            │ general (aclarar) │ 0.30      │ claude-haiku-5-5  │ 2        │ 0.0002    │
└──────────────────────────────┴───────────────────┴───────────┴───────────────────┴──────────┴───────────┘
Enrutador: 5 llamadas · $0.0005 USD (3% del costo total)
📊 14 llamadas al modelo · 12,009 tokens de entrada · 1,187 de salida · ≈ $0.0184 USD  (claude-haiku-5-5 ×9,
claude-sonnet-5-5 ×5)
```

La columna "Llamadas" incluye la del enrutador. Los dos mensajes que van a Sonnet suman el 96 % del costo; los otros tres, con el enrutador incluido, cuestan menos de una décima de centavo.

### Evaluación del enrutador

Resultado real de `python evaluar_enrutador.py` con Haiku (16 casos, unos 25 s y $0.0017 USD):

| Umbral | Exactitud | Fallos |
|---|---|---|
| 0.6 | 16/16 = 100 % | ninguno |
| 0.9 | 10/16 = 62 % | 6 casos con la categoría bien elegida y confianza entre 0.80 y 0.85, que el umbral mandó a general |

Con 0.9, cinco de los seis fallos fueron mensajes marcados como difíciles («Me cobraron la visita del técnico pero el técnico nunca vino», «Quiero un plan más barato porque la factura me sale muy cara»...); el sexto fue «¿El plan de 600 megas incluye router nuevo?». La confianza que declara el modelo sí baja en los casos difíciles, así que el umbral es una perilla real: más alto, menos errores de derivación y más pedidos de aclaración. Que con 0.6 salga 100 % no prueba que el enrutador sea perfecto; dice que 16 casos son pocos. Con tráfico real, el conjunto debería crecer con los mensajes que fallen.

## Para experimentar

1. **Agrega un caso que confunda al enrutador** en `datos/casos_enrutador.json` (por ejemplo «me cobraron de más y además se me corta») y mira qué elige. Luego mejora la `descripcion` del especialista en `equipo_fibrasur.py` y vuelve a correr `evaluar_enrutador.py`: es lo que se hace con cualquier clasificador.
2. **Mueve el umbral** con `--umbral 0.2` y `--umbral 0.9`, en `main.py` y en `evaluar_enrutador.py`. Observa cuántos mensajes terminan pidiendo aclaración y cuántos se derivan mal.
3. **Cambia de modelo a un especialista**: pon `config.modelo_rapido` en facturación y compara la respuesta al cobro duplicado y el costo de la tabla resumen. O al revés: pasa el enrutador a `config.modelo` y mira cuánto sube el costo sin que mejore la exactitud.
4. **Quítale al modelo la decisión de quién es el cliente.** Hoy el `id_cliente` es un argumento que el modelo escribe en cada herramienta: nada en el código le impide consultar la factura de otro cliente; solo se lo pide el prompt. En un sistema real ese dato sale de la sesión y lo fija el código. Saca `id_cliente` del esquema de las herramientas y fíjalo con `functools.partial` al atender cada mensaje.
