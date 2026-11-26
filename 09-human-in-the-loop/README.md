# 09 · Human in the Loop (humano en el circuito)

El agente trabaja solo hasta que una acción supera un umbral de riesgo; ahí se detiene, muestra lo que quiere hacer y espera que una persona la apruebe, la rechace o la corrija.

## La idea

Un agente que mueve dinero, borra datos o escribe a clientes no debería hacerlo sin control, pero pedir permiso para cada lectura cansa a quien aprueba y termina en aprobaciones automáticas. La salida es controlar **por riesgo**: cada llamada a herramienta pasa por una política escrita en código (no en el prompt) que la clasifica como *automática*, *notificar* o *aprobar*. Solo el último nivel detiene al agente. La pausa es **duradera**: el estado se guarda en disco y la decisión puede llegar horas después, en otro proceso. La decisión humana vuelve al modelo como resultado de la herramienta, así que un rechazo también es información, y todo queda en una bitácora de auditoría.

```mermaid
flowchart TD
    A[Reclamo del cliente] --> B[Modelo propone llamadas a herramientas]
    B -->|sin llamadas| Z[Resumen para el equipo]
    B --> C{PoliticaAprobacion.evaluar}
    C -->|automático| E[Ejecutar]
    C -->|notificar| N[Ejecutar y avisar]
    C -->|aprobar| P{¿Hay alguien para decidir?}
    P -->|no| G[(Guardar punto de control y terminar)]
    G -.->|horas después: --reanudar| H
    P -->|sí| H[Persona: aprobar / rechazar / editar]
    H -->|aprobar| E
    H -->|editar| E2[Ejecutar con la corrección y decirle al modelo qué cambió]
    H -->|rechazar| R[No ejecutar; el motivo vuelve al modelo]
    E --> T[tool_result]
    N --> T
    E2 --> T
    R --> T
    T --> L[(Auditoría)]
    T --> B
```

## Cuándo usarlo / cuándo no

Úsalo cuando:
- El agente puede hacer algo caro, irreversible o visible para terceros (pagos, borrados, publicaciones, correos masivos).
- Hay una regla de negocio clara para decidir qué es riesgoso (montos, tipos de acción, clientes).
- Necesitas responder después "quién autorizó esto".

No lo uses cuando:
- Todas las acciones son lecturas o se pueden deshacer sin costo: solo agregas espera.
- Pondrías aprobación en todo: la gente aprueba sin leer y el control desaparece.
- Nadie va a estar disponible para decidir a tiempo y no existe un resultado seguro por defecto.

## El caso de uso

Un agente de reembolsos de una tienda en línea ficticia (Casa Lúcuma). Los pedidos y la política de devoluciones están en `datos/`. El agente tiene cuatro herramientas y cada una tiene un nivel de riesgo fijo:

| Herramienta | Efecto | Nivel |
|---|---|---|
| `buscar_pedido(id_pedido)` | lectura | automático |
| `consultar_politica(tema)` | lectura | automático |
| `enviar_correo(id_pedido, asunto, cuerpo)` | efecto leve: escribe en `salidas/correos_enviados.md` | notificar |
| `emitir_reembolso(id_pedido, monto_bs, motivo)` hasta Bs 100 | mueve poco dinero: agrega una línea a `salidas/reembolsos.jsonl` | notificar |
| `emitir_reembolso(...)` por encima de Bs 100 | mueve dinero | **aprobar** |
| cualquier herramienta que la política no conozca | desconocido | **aprobar** |

Además, si una persona rechazó un reembolso de un pedido, cualquier nuevo intento de reembolso de ese pedido vuelve a aprobación aunque sea pequeño (así el agente no puede partir Bs 480 en cinco reembolsos de Bs 96). Y `emitir_reembolso` valida en código que el monto no supere el total del pedido: es una segunda barrera, independiente de la persona.

Tres reclamos de ejemplo muestran los tres comportamientos:

| Pedido | Situación | Qué pasa |
|---|---|---|
| P-2031 | licuadora de Bs 480 rota, entregada hace 6 días | propone reembolso de Bs 480 y **se detiene** a esperar la decisión |
| P-1877 | vasos de Bs 60 rotos, entregados hace 4 días | reembolsa Bs 60 sin pausa y deja aviso (notificar) |
| P-1502 | plancha de Bs 320, entregada hace 57 días | niega el reembolso por plazo y ofrece la garantía, sin llegar a pedir aprobación |

## Arquitectura

| Archivo | Clase | Responsabilidad |
|---|---|---|
| `politica_aprobacion.py` | `Nivel`, `PoliticaAprobacion` | Clasifica cada llamada en automático, notificar o aprobar con reglas fijas, sin modelo. |
| `puerta_humana.py` | `Llamada`, `Decision` | La acción propuesta y lo que decidió la persona (aprobar, rechazar, editar). |
| | `PuertaHumana` | Interfaz: recibe acción y contexto, devuelve la decisión o `None` si nadie puede decidir ahora. |
| | `PuertaConsola` | Pregunta en la terminal; si la entrada se cierra sin respuesta, rechaza. |
| | `PuertaFija` | Devuelve una decisión fijada (opción `--decision` y pruebas). |
| | `PuertaDiferida` | Nadie disponible: provoca la pausa duradera. |
| `punto_de_control.py` | `PuntoDeControl` | Guarda y carga en JSON el historial y las llamadas pendientes. |
| `auditoria.py` | `Auditoria` | Bitácora JSONL de solo agregar: qué se hizo, con qué nivel y quién lo autorizó. |
| `herramientas_tienda.py` | `Tienda` | Lee pedidos y política; simula correos y reembolsos en `salidas/`. |
| `agente_reembolsos.py` | `AgenteReembolsos`, `Resultado` | El bucle del patrón: pregunta a la política antes de cada acción y aplica la decisión humana. |
| `main.py` | | Arma las piezas según las opciones de la línea de comandos. |

```mermaid
classDiagram
    class AgenteReembolsos {
        +atender(mensaje) Resultado
        +reanudar(decision) Resultado
        -_bucle() Resultado
        -_atender_llamadas(llamadas, resultados)
        -_aplicar_decision(llamada, decision)
        -_pausar(pendientes, resultados)
    }
    class PoliticaAprobacion {
        +umbral_bs
        +evaluar(nombre, entrada) Nivel
        +recordar_rechazo(nombre, entrada)
    }
    class Nivel {
        <<enumeration>>
        AUTOMATICO
        NOTIFICAR
        APROBAR
    }
    class PuertaHumana {
        +pedir(llamada, contexto) Decision
    }
    class PuertaConsola
    class PuertaFija
    class PuertaDiferida
    class Decision {
        +tipo
        +motivo
        +cambios
        +revisor
    }
    class PuntoDeControl {
        +guardar(mensajes, resultados_listos, llamadas_pendientes, contexto)
        +cargar() dict
        +borrar()
    }
    class Auditoria {
        +registrar(evento, datos)
        +leer() list
    }
    class Tienda {
        +buscar_pedido(id_pedido)
        +consultar_politica(tema)
        +enviar_correo(id_pedido, asunto, cuerpo)
        +emitir_reembolso(id_pedido, monto_bs, motivo)
    }
    AgenteReembolsos --> PoliticaAprobacion
    AgenteReembolsos --> PuertaHumana
    AgenteReembolsos --> PuntoDeControl
    AgenteReembolsos --> Auditoria
    AgenteReembolsos --> Tienda : vía RegistroHerramientas
    PoliticaAprobacion --> Nivel
    PuertaHumana <|-- PuertaConsola
    PuertaHumana <|-- PuertaFija
    PuertaHumana <|-- PuertaDiferida
    PuertaHumana --> Decision
```

### El detalle delicado: reanudar en otro proceso

El historial incluye los bloques que devolvió el modelo, también los `thinking` con su firma, y la API exige recibirlos intactos. `PuntoDeControl` serializa cada bloque con `bloque.model_dump(mode="json", exclude_none=True)` y, al reanudar, el agente reenvía esos dicts tal cual. Si en un mismo turno el modelo pidió varias herramientas y una necesita aprobación, se guardan los resultados de las que ya corrieron (`resultados_listos`) y las que faltan (`llamadas_pendientes`); al reanudar, todos los `tool_result` del turno salen en un solo mensaje `user`.

## Cómo ejecutarlo

```bash
cp .env.example .env          # y pega tu ANTHROPIC_API_KEY (o usa el .env de la raíz)
cd 09-human-in-the-loop

python main.py                                            # P-2031; pregunta por consola
python main.py --decision aprobar                          # responde sin teclado
python main.py --decision rechazar --motivo "Falta la foto del daño"
python main.py --decision editar:300 --motivo "Reembolso parcial acordado"
python main.py --pedido P-1877                             # monto pequeño: notifica, no se detiene
python main.py --pedido P-1502                             # fuera de plazo: no pide aprobación
python main.py --mensaje "Mi pedido P-2031 llegó sin la tapa de la jarra..."   # reclamo libre

# Pausa duradera: el primer proceso termina; el segundo retoma la conversación
python main.py --pausar
python main.py --reanudar --decision aprobar               # o rechazar / editar:300, o sin --decision para preguntar
```

Opciones: `--pedido {P-2031,P-1877,P-1502}`, `--mensaje TEXTO`, `--decision aprobar|rechazar|editar:MONTO`, `--motivo TEXTO`, `--revisor NOMBRE` (queda en la auditoría), `--pausar`, `--reanudar`. La fecha de la demo está fija en `main.py` (`FECHA_DEMO`) para que los plazos den lo mismo cualquier día.

Lo que queda en `salidas/`: `reembolsos.jsonl`, `correos_enviados.md`, `auditoria.jsonl` y, mientras hay una decisión pendiente, `pendiente.checkpoint.json`.

Pruebas (sin red, con `ClienteGuion` y `PuertaFija`), desde la raíz del repositorio:

```bash
.venv/bin/python -m pytest 09-human-in-the-loop/pruebas -q
```

## Salida de ejemplo

Ejecución real contra la API, en dos procesos. Primero `python main.py --pausar` (recortado):

```text
👤 Usuario: Mi pedido P-2031 llegó con la licuadora rota. Quiero que me devuelvan mi dinero.
Paso 1 ──────────────────────────────────────────────────────────────
🔧 Acción: buscar_pedido · automático {"id_pedido": "P-2031"}
👁  Observación: {"id": "P-2031", "cliente": {"nombre": "Mariela Quispe Rojas", ...},
"total_bs": 480, "fecha_entrega": "2026-11-20", "estado": "entregado", "dias_desde_entrega": 6}
🔧 Acción: consultar_politica · automático {"tema": "todo"}
👁  Observación: PLAZOS: El cliente puede pedir la devolución de su dinero hasta 30 días ...
Paso 2 ──────────────────────────────────────────────────────────────
🔧 Acción: emitir_reembolso · aprobar {"id_pedido": "P-2031", "monto_bs": 480, "motivo": "Licuadora
llegó rota, reclamo dentro del plazo de 30 días"}
En pausa: emitir_reembolso espera aprobación; estado guardado en .../salidas/pendiente.checkpoint.json
╭──────────────────── Se requiere aprobación humana ─────────────────────╮
│ Acción propuesta: emitir_reembolso                                     │
│ { "id_pedido": "P-2031", "monto_bs": 480, ... }                        │
│ Reclamo del cliente                                                    │
│ Mi pedido P-2031 llegó con la licuadora rota. ...                      │
│ Por qué lo propone el agente                                           │
│ Cumple: 6 días, producto roto. Reembolso completo.                     │
│ buscar_pedido {"id_pedido": "P-2031"}  ...                             │
│ consultar_politica {"tema": "todo"}  ...                               │
╰────────────────────────────────────────────────────────────────────────╯
El proceso termina aquí; la conversación quedó guardada.
📊 2 llamadas al modelo · 3,399 tokens de entrada · 264 de salida · ≈ $0.0094 USD
```

Después, en otro proceso, `python main.py --reanudar --decision rechazar --motivo "Pedir foto del daño antes de reembolsar"`:

```text
Reanudando: conversación en pausa desde 2026-11-26T13:21:07
Decisión humana: rechazar por supervisora de turno (--decision) (Pedir foto del daño antes de reembolsar)
👁  Observación: Una persona (supervisora de turno (--decision)) RECHAZÓ esta acción y no se ejecutó.
Motivo: Pedir foto del daño antes de reembolsar. No la intentes de nuevo ni por otra vía; ...
Paso 1 ──────────────────────────────────────────────────────────────
🔧 Acción: enviar_correo · notificar {"id_pedido": "P-2031", "asunto": "Tu reclamo del pedido
P-2031: necesitamos una foto", "cuerpo": "Hola Mariela: ... Para continuar con el reembolso,
necesitamos que nos respondas a este correo con una foto del daño en el producto. ..."}
👁  Observación: Correo enviado a mariela.quispe@correo.ejemplo.
Aviso al equipo: enviar_correo se ejecutó sin pausa (nivel notificar).
Paso 2 ──────────────────────────────────────────────────────────────
╭─────────────── Resumen del agente para el equipo ───────────────╮
│ El reembolso de Bs 480 del pedido P-2031 no se emitió. El pedido │
│ cumple la política ... Una supervisora rechazó la acción y pidió │
│ una foto del daño antes de reembolsar, y no lo reintenté por     │
│ otra vía. Le envié un correo a Mariela Quispe pidiéndole la foto.│
╰──────────────────────────────────────────────────────────────────╯
📊 2 llamadas al modelo · 4,994 tokens de entrada · 518 de salida · ≈ $0.0152 USD
```

`salidas/reembolsos.jsonl` no se creó; en `salidas/auditoria.jsonl` quedan las lecturas automáticas, la pausa, la decisión con su revisor y motivo, y el correo.

## Cómo sería en producción

- **Cola de aprobaciones** en lugar de un archivo: cada punto de control es una fila en una base de datos con estado (pendiente, aprobada, rechazada, vencida), y un trabajador reanuda la conversación cuando cambia.
- **Notificación** por chat o correo a quien aprueba, con botones de aprobar / rechazar / editar que escriben la decisión en la cola. La persona ve el mismo contexto que el panel de la consola.
- **Expiración con resultado seguro por defecto**: si nadie decide en, por ejemplo, 24 horas, la acción se rechaza sola con el motivo "venció el plazo de aprobación" y el agente le explica al cliente que su caso pasa a un agente humano.
- La política y los umbrales viven en configuración versionada y la auditoría en un almacén de solo agregar; quien aprueba se identifica con su cuenta, no con un texto libre.

## Para experimentar

1. Cambia `UMBRAL_BS` en `main.py` a 500 y corre `python main.py`: el reembolso de Bs 480 pasa a *notificar* y el agente ya no se detiene. Piensa qué umbral elegirías y por qué.
2. Corre `python main.py`, rechaza el reembolso y escribe como motivo "solo podemos devolver menos de Bs 100". Si el agente propone un monto menor, la política vuelve a pedirte aprobación porque recuerda el rechazo dentro de la conversación. Quita la llamada a `recordar_rechazo` en `AgenteReembolsos._aplicar_decision` y compara.
3. Agrega una herramienta `cancelar_pedido` en `herramientas_tienda.py` sin tocar la política: como la política no la conoce, cae en *aprobar*. Luego decide su nivel y agrégala a `PoliticaAprobacion.evaluar`.
