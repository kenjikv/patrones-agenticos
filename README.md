# Patrones de diseño agénticos

Nueve patrones para construir agentes con modelos de lenguaje, cada uno en un proyecto pequeño,
ejecutable y con un caso de uso real. Python y el SDK oficial de Anthropic, **sin frameworks**: el
patrón se ve completo en el código.

Material de la clase magistral «Patrones de diseño agénticos».

## Los nueve patrones

| # | Patrón | La idea en una línea | Caso de uso del ejemplo |
|---|--------|----------------------|-------------------------|
| 01 | [Tool use](01-tool-use/) | El modelo pide una función; nuestro código la ejecuta. | Asistente de viaje con clima, cambio de moneda y feriados reales |
| 02 | [Planning](02-planning/) | Primero un plan explícito, validado con código. | Planificador de proyectos con plazo, presupuesto y equipo |
| 03 | [ReAct](03-react/) | Pensar, actuar, observar, y repetir. | Detective de incidentes de producción |
| 04 | [Prompt chaining](04-prompt-chaining/) | Una tarea grande en eslabones con compuertas. | De la transcripción de una reunión a la minuta y el correo |
| 05 | [Plan-and-Execute](05-plan-and-execute/) | Un modelo planifica; otro, más barato, ejecuta. | Investigador que arma un informe con Wikipedia |
| 06 | [CodeAct](06-codeact/) | El agente actúa escribiendo y ejecutando código. | Analista de datos de ventas con pandas |
| 07 | [Router y especialistas](07-router-especialistas/) | Clasificar primero; después, al experto. | Mesa de ayuda de un proveedor de internet |
| 08 | [Paralelización](08-paralelizacion/) | Varias llamadas a la vez y un agregador. | Revisor de código con cuatro revisores y un jurado |
| 09 | [Human in the loop](09-human-in-the-loop/) | El agente propone; una persona aprueba lo riesgoso. | Agente de reembolsos con aprobación y pausa duradera |

¿Quién decide el camino? En los *workflows* (04, 07, 08) lo decide el código; en los agentes
(03, 06) lo decide el modelo; 02 y 05 están en medio. Tool use (01) es la base de todos y Human in
the loop (09) es el freno que se le puede poner a cualquiera.

## Puesta en marcha

Requiere Python 3.10 o superior y una llave de la API de Anthropic.

```bash
git clone https://github.com/kenjikv/patrones-agenticos.git
cd patrones-agenticos
python3 -m venv .venv
source .venv/bin/activate        # en Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env             # y pega tu llave en ANTHROPIC_API_KEY
```

La llave puede ir en un solo `.env` en la raíz (sirve para los nueve proyectos) o en un `.env`
dentro de un proyecto, que tiene prioridad. Los `.env` están en `.gitignore`: no se suben.

## Cómo ejecutar un ejemplo

Cada proyecto se corre desde su carpeta y, sin argumentos, ejecuta una demostración completa:

```bash
cd 03-react
python main.py
```

En la consola se ve cada paso del agente (pensamiento, acción, observación) y, al final, cuántas
llamadas hizo y cuánto costó. Cada `README.md` explica el patrón, la arquitectura del ejemplo, las
opciones de `main.py` y una salida real.

Las pruebas no usan la red ni la llave:

```bash
python -m pytest
```

## Estructura

```
comun/                    piezas compartidas (no son un framework: son cinco archivos cortos)
  config.py               lee la llave y los modelos desde .env
  cliente.py              ClienteLLM: una sola forma de llamar a Claude
  herramientas.py         Herramienta y RegistroHerramientas
  traza.py                Traza: imprime los pasos del agente en consola
  pruebas.py              ClienteGuion: doble de prueba sin red
01-tool-use/ … 09-human-in-the-loop/
  README.md  main.py  módulos del patrón  datos/  pruebas/
docs/diagramas/           diagramas explorables de cada patrón (HTML)
```

## Modelos

| Variable | Valor por defecto | Para qué |
|----------|-------------------|----------|
| `MODELO` | `claude-sonnet-5-5` | El «cerebro»: razona, planifica y decide. |
| `MODELO_RAPIDO` | `claude-haiku-5-5` | Tareas simples: clasificar, traducir, ejecutar pasos. |
| `ESFUERZO` | `medium` | Cuánto razona el modelo (`low`, `medium`, `high`). |

Si un clasificador de seguridad declina una petición, el cliente pide al servidor que la reintente
en un modelo de respaldo (`USAR_FALLBACK=0` lo desactiva).

## Fuentes

- Yao et al. (2022). *ReAct: Synergizing Reasoning and Acting in Language Models*. arXiv:2210.03629.
- Wang et al. (2023). *Plan-and-Solve Prompting*. arXiv:2305.04091.
- Wang et al. (2024). *Executable Code Actions Elicit Better LLM Agents* (CodeAct). arXiv:2402.01030.
- Anthropic (2024). *Building effective agents*.
- Ng, A. (2024). *Agentic design patterns*. DeepLearning.AI.
- Gullí, A. (2025). *Agentic Design Patterns*. Springer.
