# 06 · CodeAct: el agente actúa escribiendo código

En lugar de pedir una herramienta JSON por cada acción, el agente escribe un bloque de Python, un intérprete lo ejecuta y la salida (o el traceback) es su observación.

## La idea

CodeAct (Wang et al., 2024, *Executable Code Actions Elicit Better LLM Agents*) cambia la unidad de acción: ya no es "llama a `filtrar` con estos argumentos", sino "ejecuta este código". Un solo bloque puede encadenar muchas operaciones con variables, bucles y condicionales. El intérprete conserva el estado, así que la acción 3 usa lo que calculó la acción 1. Si el código falla, el agente lee el traceback y se corrige solo. En sus benchmarks, el artículo reporta hasta 20 puntos más de tasa de éxito y hasta 30 % menos acciones que con acciones JSON. El precio es que hay que ejecutar código generado por un modelo, y eso exige aislamiento (ver [Seguridad](#seguridad)).

```mermaid
flowchart LR
    P([Pregunta]) --> M[Modelo]
    M -- "tool_use: ejecutar_python(código)" --> I[Intérprete<br/>proceso hijo persistente]
    I -- "salida o traceback" --> M
    M -- "sin código: respuesta" --> R([Respuesta final])
    I -. lee .-> D[(datos/ventas.csv)]
    I -. escribe .-> S[(salidas/)]
```

## Cuándo usarlo / cuándo no

Úsalo cuando:
- La tarea es de cálculo, datos o transformación, y una biblioteca (pandas, numpy) ya resuelve las operaciones.
- Los pasos dependen unos de otros y conviene guardar resultados intermedios en variables.
- No puedes prever todas las operaciones como herramientas cerradas.
- Quieres que el agente se autodepure leyendo errores reales.

No lo uses cuando:
- No puedes aislar la ejecución como corresponde (contenedor, sin red, sin secretos).
- Las acciones tienen efectos en el mundo (pagar, enviar correos, borrar registros): ahí quieres herramientas estrechas, con validación y aprobación.
- La tarea es una consulta simple que resuelve una sola herramienta JSON.
- Necesitas auditar cada acción con un esquema fijo de entradas.

## El caso de uso

Un **analista de datos** responde preguntas de negocio sobre `datos/ventas.csv`: 1.523 ventas de una cadena de tiendas en Bolivia (enero a junio de 2026). Las columnas son `fecha`, `sucursal` (Santa Cruz, La Paz, Cochabamba, Tarija), `categoria`, `producto`, `cantidad`, `precio_unitario` y `vendedor`.

El archivo lo genera `datos/generar_ventas.py` con semilla fija y trae patrones sembrados para que el agente los descubra:

- **Cochabamba crece fuerte en el segundo trimestre**, impulsada por dos productos de categorías distintas (Monitor Nítido 27 y Cafetera Andina).
- **La categoría Ropa cae** mes a mes en todas las sucursales.
- **Filas sucias**: 9 devoluciones con cantidad negativa y un precio nulo. El agente tiene que mirar los datos antes de concluir.

Pregunta de la demo: *«¿Qué sucursal creció más en ventas entre el primer y el segundo trimestre de 2026 y qué productos explican ese crecimiento? Genera un gráfico de barras y guarda el resultado.»*

Respuesta correcta, calculada aparte sin pandas (ventas netas = cantidad × precio, con las devoluciones restando y el precio nulo imputado con la mediana del producto): Cochabamba pasa de Bs 257.818,5 a Bs 452.183,0 (+Bs 194.364,5, +75,4 %). Monitor Nítido 27 aporta +Bs 124.662,5 y Cafetera Andina +Bs 74.108,5. Si se excluyen las devoluciones, Cochabamba sigue primera con +75,9 %.

## Arquitectura

| Archivo | Clase o función | Responsabilidad |
|---|---|---|
| `agente_codeact.py` | `AgenteCodeAct` | Bucle del patrón: pide código al modelo, lo ejecuta y devuelve la observación hasta que el modelo responde sin código o se llega a `max_pasos`. |
| `interprete.py` | `Interprete` | Lanza y vigila el proceso hijo: envía código, espera con tiempo límite, reinicia si se cuelga o muere y recorta salidas largas. |
| `interprete.py` | `ResultadoEjecucion` | Lo que pasó en una ejecución (salida, error, duración, si hubo reinicio) y el texto de observación para el modelo. |
| `trabajador_interprete.py` | `ejecutar`, `main` | Proceso hijo: ejecuta cada bloque en un espacio de nombres persistente y responde con un JSON por línea. |
| `trabajador_interprete.py` | `cargar_ventas`, `guardar_grafico` | Ayudas que el agente encuentra ya cargadas, junto con `pd`, `np` y `plt`. |
| `datos/generar_ventas.py` | `generar` | Genera `ventas.csv` de forma reproducible con los patrones sembrados. |
| `main.py` | `main` | Corre la demo, lista los archivos generados en `salidas/` e imprime respuesta, acciones y costo. |

```mermaid
classDiagram
    class AgenteCodeAct {
        +cliente
        +interprete
        +traza
        +max_pasos
        +acciones
        +resolver(pregunta) str
    }
    class Interprete {
        +carpeta_trabajo
        +tiempo_limite
        +limite_salida
        +ejecutar(codigo) ResultadoEjecucion
        +cerrar()
        -_arrancar()
        -_reiniciar()
    }
    class ResultadoEjecucion {
        +salida
        +error
        +duracion
        +reiniciado
        +ok
        +observacion() str
    }
    class trabajador_interprete {
        <<proceso hijo>>
        +cargar_ventas() DataFrame
        +guardar_grafico(nombre) str
        +ejecutar(codigo, espacio, numero) dict
    }
    AgenteCodeAct --> ClienteLLM : completar()
    AgenteCodeAct --> Interprete : ejecutar()
    Interprete --> ResultadoEjecucion : crea
    Interprete ..> trabajador_interprete : stdin/stdout, un JSON por línea
```

Detalles del intérprete que vale la pena leer en el código:

- **Un solo proceso para toda la sesión.** Así las variables persisten. Si una ejecución supera `tiempo_limite`, el proceso se mata y se arranca otro; la observación lo dice ("se perdieron todas las variables") para que el agente recargue los datos.
- **Un hilo lector y una cola.** Esperar la respuesta con `cola.get(timeout=...)` es lo que permite cortar un código colgado sin bloquear al agente. Funciona igual en Linux, macOS y Windows.
- **El protocolo va por descriptores privados.** El trabajador duplica stdin/stdout para hablar con el padre y apunta los descriptores 0 y 1 a `/dev/null`, así un `os.system("echo hola")` no corrompe los mensajes JSON.
- **Tracebacks útiles.** El código se registra en `linecache` con el nombre `<accion N>`, de modo que el traceback muestra la línea que falló. Como en Jupyter, si la última línea es una expresión se imprime su valor.

## Cómo ejecutarlo

Desde la raíz del repositorio, con el entorno ya creado (`python -m venv .venv && .venv/bin/pip install -r requirements.txt`) y la llave en `.env` (copia `.env.example`):

```bash
cd 06-codeact
../.venv/bin/python main.py                                   # demo
../.venv/bin/python main.py "¿Qué categoría cayó y desde qué mes?"
../.venv/bin/python main.py --max-pasos 12 "¿Qué vendedor de La Paz vende más Electrónica?"
../.venv/bin/python datos/generar_ventas.py                   # regenera el CSV (mismo resultado)
```

Los gráficos y tablas quedan en `06-codeact/salidas/`.

Pruebas (sin red; usan el intérprete de verdad y `ClienteGuion` para el bucle), desde la raíz:

```bash
.venv/bin/python -m pytest 06-codeact/pruebas -q
```

## Salida de ejemplo

Ejecución real contra `claude-sonnet-5-5` (recortada):

```text
Paso 1 ──────────────────────────────────────────
🔧 Acción: ejecutar_python
df=cargar_ventas()
print(df.shape);print(df.dtypes);print(df.isna().sum());print(df.describe(include='all').T.to_string())
for c in ['sucursal','categoria','vendedor']:print(df[c].value_counts(dropna=False).to_string())
👁  Observación: (0.0 s) (1523, 7) ... precio_unitario    1 ...
Paso 2 ──────────────────────────────────────────
🔧 Acción: ejecutar_python
print((df.cantidad<=0).sum(), df[df.cantidad<=0].head().to_string())
print(df[df.precio_unitario.isna()].to_string())
print(df.duplicated().sum())
print(df.groupby('producto').precio_unitario.describe().to_string())
👁  Observación: (0.0 s) 9  fecha  sucursal ... cantidad -2 ...
Paso 3 ──────────────────────────────────────────
💭 Pensamiento: I'm weighing whether negative values are real returns to keep as net sales, and leaning
toward treating them as devoluciones netted out, with a sensitivity check that excludes them. For the
null prices, I'm settling on imputing the product's median rather than dropping the row.
🔧 Acción: ejecutar_python
d=df.copy()
d['precio_unitario']=d.precio_unitario.fillna(d.groupby('producto').precio_unitario.transform('median'))
d['venta']=d.cantidad*d.precio_unitario
d['trim']=np.where(d.fecha.dt.month<=3,'Q1','Q2')
def crec(d):
    s=d.pivot_table(index='sucursal',columns='trim',values='venta',aggfunc='sum')
    s['dif']=s.Q2-s.Q1; s['pct']=s.dif/s.Q1*100
    return s.sort_values('dif',ascending=False)
s=crec(d);print(s.round(1))
print(crec(d[d.cantidad>0]).round(1))
top=s.index[0]
p=d[d.sucursal==top].pivot_table(index='producto',columns='trim',values='venta',aggfunc='sum').fillna(0)
...
plt.tight_layout();guardar_grafico('crecimiento_sucursal')
s.round(1).to_csv('crecimiento_sucursales.csv');p.round(1).to_csv(f'productos_{top}.csv')
👁  Observación: (0.3 s) trim              Q1        Q2       dif   pct
Cochabamba  257818.5  452183.0  194364.5  75.4
La Paz      322258.5  369518.5   47260.0  14.7
Santa Cruz  364650.0  356564.5   -8085.5  -2.2
Tarija      175866.0  151716.5  -24149.5 -13.7 ...
Paso 4 ──────────────────────────────────────────
╭──────────────────────── Respuesta final ────────────────────────╮
│ Cochabamba fue la sucursal que más creció entre el Q1 y el Q2   │
│ de 2026. Pasó de Bs 257.819 a Bs 452.183, es decir +Bs 194.365  │
│ (+75,4 %).                                                      │
│  • Monitor Nítido 27: +124.663, el 64 % del aumento.            │
│  • Cafetera Andina: +74.109, el 38 % del aumento.               │
│ Tratamiento de datos                                            │
│  • Cantidades negativas (9 filas): las interpreté como          │
│    devoluciones y las mantuve para calcular ventas netas. Si se │
│    excluyen, Cochabamba sigue primera con +75,9 %.              │
│  • Precio nulo (1 fila): imputé la mediana de ese producto.     │
│ Archivos guardados: crecimiento_sucursal.png,                   │
│ crecimiento_sucursales.csv, productos_Cochabamba.csv            │
╰─────────────────────────────────────────────────────────────────╯
Archivos generados en salidas/: crecimiento_sucursal.png, crecimiento_sucursales.csv, productos_Cochabamba.csv
Acciones de código: 3
📊 4 llamadas al modelo · 11,163 tokens de entrada · 2,110 de salida · ≈ $0.0434 USD  (claude-sonnet-5-5 ×4)
```

Las cifras coinciden con el cálculo independiente de la sección anterior. La ejecución tardó unos 18 segundos. El resumen del pensamiento llega a veces en inglés: lo genera la API y no lo controlamos.

## CodeAct frente a herramientas JSON

La misma pregunta, con un agente de herramientas JSON clásico (`describir_tabla`, `filtrar_filas`, `agregar`, `crear_grafico_barras`, `guardar_csv`...), necesita al menos estas llamadas:

1. `describir_tabla()` para conocer columnas y tipos.
2. `contar_nulos()` para encontrar el precio vacío.
3. `filtrar_filas(condicion="cantidad < 0")` para ver las devoluciones.
4. `filtrar_filas(condicion="precio_unitario es nulo")` para ver qué fila es.
5. `estadisticas_precio(producto="Monitor Nítido 27")` para decidir con qué imputar. Esto solo funciona si alguien previó esa herramienta.
6. `agregar(medida="ventas", por="sucursal", trimestre=1)`.
7. `agregar(medida="ventas", por="sucursal", trimestre=2)`.
8. `calcular_variacion(antes=..., despues=...)`, o el modelo resta de memoria, con riesgo de error aritmético.
9. `agregar(medida="ventas", por="producto", sucursal="Cochabamba", trimestre=1)`.
10. `agregar(medida="ventas", por="producto", sucursal="Cochabamba", trimestre=2)`.
11. `calcular_variacion(...)` por producto, y luego los porcentajes de aporte.
12. `crear_grafico_barras(datos=..., titulo=...)`, copiando las cifras como argumentos.
13. `guardar_csv(tabla="sucursales")`.
14. `guardar_csv(tabla="productos_cochabamba")`.
15. a 18. Repetir 6 a 11 sin devoluciones para comprobar que la conclusión no cambia.

Algunas llamadas pueden ir en paralelo, pero las dependientes no. Para mirar los productos primero hay que saber qué sucursal ganó. Además, cada tabla intermedia pasa por el contexto del modelo.

Con CodeAct, la demo lo resolvió en **3 acciones de código y 4 llamadas al modelo**:

1. Explorar los datos.
2. Inspeccionar las filas sucias.
3. Hacer el análisis completo: imputación, dos variantes, aportes por producto, gráfico y dos CSV.

La tercera acción reemplaza a unas 13 llamadas JSON. Además, la decisión de imputar con la mediana por producto no necesitó ninguna herramienta prevista de antemano.

## Seguridad

**El aislamiento de este ejemplo NO es una caja fuerte.** Hace lo justo para una clase:

- El código corre en un **proceso aparte**, así que un cuelgue o un `exit()` no tumba al agente.
- Cada ejecución tiene un **tiempo límite**. Si se supera, se mata el proceso y se arranca otro limpio.
- La **carpeta de trabajo** es `salidas/`.
- El proceso hijo no hereda variables de entorno cuyo nombre contenga `KEY`, `TOKEN`, `SECRET` o `PASSWORD`. Es higiene, no protección.

Lo que **no** impide:

- El código corre con **tu usuario y tus permisos**. Puede leer cualquier archivo que tú puedas leer, incluido el `.env` de la raíz con tu llave: la carpeta de trabajo no es una jaula y `open("../../.env")` funciona.
- Puede **usar la red**, borrar o modificar archivos y lanzar otros procesos.
- **No limita memoria, CPU ni número de procesos.** El tiempo límite no frena una asignación gigante ni una bomba de procesos.

Tampoco filtramos palabras como `os`, `subprocess` u `open`. Esos filtros dan una falsa sensación de seguridad: se esquivan con `getattr`, `importlib`, `__builtins__` o una cadena en base64.

En producción, el código generado se ejecuta en un entorno que se puede dar por comprometido:

- **Contenedor o microVM** (Docker con gVisor, Firecracker, Kata) creado para la sesión y destruido al terminar.
- **Sin red**, o con salida solo a una lista explícita de destinos.
- **Usuario sin privilegios**: no root y sin capacidades extra (`--cap-drop=ALL`, `no-new-privileges`).
- **Límites de CPU, memoria, procesos y disco** (cgroups: `--cpus`, `--memory`, `--pids-limit`), además del tiempo límite.
- **Sistema de archivos efímero**: raíz de solo lectura, los datos montados en solo lectura y una carpeta temporal de escritura que se descarta.
- **Ningún secreto dentro del entorno.** Las llamadas autenticadas se hacen fuera, desde el agente.
- **Registro de cada bloque ejecutado**, para auditar después.

Otra opción es un servicio de sandbox gestionado, como la herramienta de ejecución de código del servidor de Anthropic. Aquí no la usamos porque el objetivo es ver el intérprete por dentro.

## Para experimentar

1. **Quita la persistencia.** En `AgenteCodeAct.resolver`, crea un `Interprete` nuevo para cada acción (y ciérralo después). Verás `NameError: name 'df' is not defined` en la segunda acción y al agente recargando los datos cada vez: más código, más tokens.
2. **Fuerza el tiempo límite.** En `main.py`, usa `Interprete(SALIDAS, tiempo_limite=2)` y pregunta algo caro: *«Con un bucle de Python puro, simula 100 millones de ventas aleatorias y estima la venta media por sucursal»*. Observa cómo el agente lee el aviso de reinicio, recarga los datos y cambia a una versión vectorizada o más chica.
3. **Ensucia más los datos.** En `generar_ventas.py`, escribe algunos precios como texto con coma decimal (`"1.850,50"`) y regenera el CSV. La columna dejará de ser numérica: mira si el agente lo detecta al explorar o si se entera por el traceback de la multiplicación, y cómo lo corrige.
4. **Pon límites de recursos (Linux y macOS).** En `Interprete._arrancar`, pasa a `subprocess.Popen` un `preexec_fn` que llame a `resource.setrlimit(resource.RLIMIT_AS, ...)` y prueba qué observa el agente cuando se queda sin memoria. Sigue sin ser una caja fuerte, pero es un paso hacia ella.
