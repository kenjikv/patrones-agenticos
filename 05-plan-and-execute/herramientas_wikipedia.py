"""Herramientas del ejecutor: buscar y leer artículos de Wikipedia en español.

Usan la API pública de MediaWiki (sin llave). Si la red falla, la función lanza
una excepción y `RegistroHerramientas` la devuelve al modelo como error de
herramienta, para que decida si reintenta o sigue con otra fuente.
"""

from __future__ import annotations

import html
import re
import time
from functools import lru_cache

import requests

from comun import Herramienta, RegistroHerramientas

URL_API = "https://es.wikipedia.org/w/api.php"
CABECERAS = {"User-Agent": "patrones-agenticos/1.0 (material educativo)"}
TIEMPO_ESPERA = 15  # segundos
INTENTOS = 3  # Wikipedia responde 429 si las peticiones llegan muy seguidas

# Encabezados del texto plano de Wikipedia: "== Producción ==", "=== En Chile ===".
ENCABEZADO = re.compile(r"^(=+)\s*(.+?)\s*\1\s*$", re.MULTILINE)


def _consultar(parametros: dict) -> dict:
    """Hace una consulta GET a la API de Wikipedia y devuelve el JSON (reintenta si hay 429)."""
    for intento in range(1, INTENTOS + 1):
        respuesta = requests.get(
            URL_API,
            params={**parametros, "format": "json"},
            headers=CABECERAS,
            timeout=TIEMPO_ESPERA,
        )
        if respuesta.status_code != 429 or intento == INTENTOS:
            break
        # Demasiadas peticiones: esperar lo que pida el servidor (máximo 10 s) y reintentar.
        time.sleep(min(float(respuesta.headers.get("Retry-After", 3 * intento)), 10))
    respuesta.raise_for_status()
    return respuesta.json()


def buscar_wikipedia(consulta: str, limite: int = 5) -> str:
    """Busca artículos y devuelve sus títulos con un extracto corto, sin HTML."""
    datos = _consultar(
        {"action": "query", "list": "search", "srsearch": consulta, "srlimit": limite}
    )
    resultados = datos.get("query", {}).get("search", [])
    if not resultados:
        return f"Sin resultados para «{consulta}». Prueba con otras palabras."
    lineas = []
    for r in resultados:
        extracto = html.unescape(re.sub(r"<[^>]+>", "", r.get("snippet", "")))
        lineas.append(f"- {r['title']}: {extracto}")
    return "\n".join(lineas)


@lru_cache(maxsize=64)
def _descargar_articulo(titulo: str) -> tuple[str, str]:
    """Devuelve (título real, texto plano). Se guarda en memoria: leer otra sección
    del mismo artículo no vuelve a pedirlo a Wikipedia."""
    datos = _consultar(
        {"action": "query", "prop": "extracts", "explaintext": 1, "redirects": 1, "titles": titulo}
    )
    pagina = next(iter(datos["query"]["pages"].values()))
    if "missing" in pagina or not pagina.get("extract"):
        raise ValueError(f"No existe el artículo «{titulo}». Usa buscar_wikipedia primero.")
    return pagina["title"], pagina["extract"]


def leer_articulo(titulo: str, seccion: str = "", max_caracteres: int = 6000) -> str:
    """Devuelve el texto plano de un artículo, recortado.

    Sin `seccion` entrega el comienzo del artículo y la lista de secciones.
    Con `seccion` entrega esa sección (si un encabezado la contiene) o, si no
    hay encabezado así, los párrafos que mencionan esa palabra.
    """
    titulo_real, texto = _descargar_articulo(titulo)
    secciones = " | ".join(m.group(2) for m in ENCABEZADO.finditer(texto))
    if seccion:
        texto = _extraer_seccion(texto, seccion) or (
            f"No hay sección ni párrafos con «{seccion}». Secciones: {secciones}"
        )
    recorte = texto[:max_caracteres]
    if len(texto) > max_caracteres:
        recorte += "\n[…texto recortado; pide una sección concreta para leer otra parte]"
    return f"Artículo: {titulo_real}\nSecciones: {secciones}\n\n{recorte}"


def _extraer_seccion(texto: str, seccion: str) -> str:
    """Sección cuyo encabezado contiene `seccion` o, si no hay, párrafos que la mencionan."""
    buscado = seccion.lower()
    encabezados = list(ENCABEZADO.finditer(texto))
    for i, encabezado in enumerate(encabezados):
        if buscado in encabezado.group(2).lower():
            nivel = len(encabezado.group(1))
            # La sección termina en el siguiente encabezado del mismo nivel o superior.
            fin = next(
                (e.start() for e in encabezados[i + 1 :] if len(e.group(1)) <= nivel),
                len(texto),
            )
            return texto[encabezado.start() : fin].strip()
    parrafos = [p for p in texto.split("\n") if buscado in p.lower()]
    return "\n".join(parrafos)


def crear_registro_wikipedia() -> RegistroHerramientas:
    """Registro con las dos herramientas que usa el ejecutor."""
    return RegistroHerramientas(
        [
            Herramienta(
                nombre="buscar_wikipedia",
                descripcion=(
                    "Busca artículos en Wikipedia en español. Devuelve títulos y un extracto "
                    "corto de cada uno. Úsala para encontrar el título exacto antes de leer."
                ),
                funcion=buscar_wikipedia,
                parametros={
                    "consulta": {"type": "string", "description": "Palabras clave de búsqueda."},
                    "limite": {"type": "integer", "description": "Cuántos resultados (1-10)."},
                },
                requeridos=["consulta"],
            ),
            Herramienta(
                nombre="leer_articulo",
                descripcion=(
                    "Lee el texto de un artículo de Wikipedia en español por su título exacto. "
                    "Sin 'seccion' devuelve el comienzo y la lista de secciones; con 'seccion' "
                    "devuelve esa sección o los párrafos que contienen esa palabra."
                ),
                funcion=leer_articulo,
                parametros={
                    "titulo": {"type": "string", "description": "Título exacto del artículo."},
                    "seccion": {
                        "type": "string",
                        "description": "Nombre de sección o palabra clave (opcional).",
                    },
                    "max_caracteres": {
                        "type": "integer",
                        "description": "Máximo de caracteres a devolver (por defecto 6000).",
                    },
                },
                requeridos=["titulo"],
            ),
        ]
    )
