"""Datos del incidente y las cinco herramientas de solo lectura del detective.

Todo sale de archivos en `datos/`: no hay red ni sistemas reales. Cada consulta
devuelve texto compacto, pensado para que el modelo lo lea sin ahogarse.
"""

from __future__ import annotations

import csv
import json
from datetime import datetime, timedelta
from pathlib import Path

from comun import Herramienta, RegistroHerramientas

# Hora "actual" de la simulación: los datos cubren de 13:45 a 14:44.
AHORA = datetime(2026, 11, 26, 14, 45)


class FuenteIncidente:
    """Carga métricas, logs, despliegues y runbooks de una carpeta y los consulta."""

    def __init__(self, carpeta_datos: str | Path) -> None:
        carpeta = Path(carpeta_datos)
        self.servicios: list[dict] = json.loads((carpeta / "servicios.json").read_text("utf-8"))
        self.despliegues: list[dict] = json.loads((carpeta / "despliegues.json").read_text("utf-8"))
        with open(carpeta / "metricas.csv", encoding="utf-8") as archivo:
            self.metricas: list[dict] = list(csv.DictReader(archivo))
        self.logs: dict[str, list[str]] = {
            ruta.stem: ruta.read_text("utf-8").splitlines()
            for ruta in sorted((carpeta / "logs").glob("*.log"))
        }
        self.runbooks: dict[str, str] = {
            ruta.stem: ruta.read_text("utf-8") for ruta in sorted((carpeta / "runbooks").glob("*.md"))
        }

    def _validar_servicio(self, servicio: str) -> None:
        """Lanza un error legible si el servicio no existe (el modelo lo verá como observación)."""
        nombres = [s["nombre"] for s in self.servicios]
        if servicio not in nombres:
            raise ValueError(f"servicio desconocido '{servicio}'. Servicios válidos: {', '.join(nombres)}")

    def listar_servicios(self) -> str:
        """Servicios de la tienda, qué hace cada uno y de cuáles depende."""
        lineas = []
        for s in self.servicios:
            dependencias = ", ".join(s["depende_de"]) or "ninguna"
            lineas.append(f"- {s['nombre']}: {s['descripcion']} Depende de: {dependencias}.")
        return "\n".join(lineas)

    def ver_metricas(self, servicio: str, minutos: int = 30) -> str:
        """Métricas por minuto de un servicio en los últimos `minutos` (máximo 60)."""
        self._validar_servicio(servicio)
        minutos = max(1, min(int(minutos), 60))
        desde = (AHORA - timedelta(minutes=minutos)).strftime("%H:%M")
        filas = [f for f in self.metricas if f["servicio"] == servicio and f["hora"] >= desde]
        lineas = [
            f"{servicio}, últimos {minutos} min (p95 en ms, error = % de 5xx, conex_bd = conexiones abiertas)",
            "hora   p95_ms  error%  conex_bd  cpu%",
        ]
        for f in filas:
            lineas.append(
                f"{f['hora']}  {f['latencia_p95_ms']:>6}  {f['tasa_error_pct']:>6}  "
                f"{f['conexiones_bd']:>8}  {f['cpu_pct']:>4}"
            )
        return "\n".join(lineas)

    def buscar_logs(self, servicio: str, texto: str = "", limite: int = 20) -> str:
        """Líneas de log de un servicio que contienen `texto` (las últimas, en orden cronológico)."""
        self._validar_servicio(servicio)
        coincidencias = [linea for linea in self.logs.get(servicio, []) if texto.lower() in linea.lower()]
        if not coincidencias:
            return f"Sin líneas en {servicio} que contengan '{texto}'."
        mostradas = coincidencias[-int(limite):]
        encabezado = f"{servicio}: {len(coincidencias)} líneas coinciden, se muestran las {len(mostradas)} más recientes"
        return "\n".join([encabezado, *mostradas])

    def ver_despliegues(self, horas: int = 6) -> str:
        """Despliegues de las últimas `horas`, con su resumen y cambios de configuración."""
        desde = AHORA - timedelta(hours=int(horas))
        recientes = [d for d in self.despliegues if datetime.fromisoformat(d["fecha"]) >= desde]
        if not recientes:
            return f"No hubo despliegues en las últimas {horas} horas."
        bloques = []
        for d in recientes:
            cambios = "\n".join(f"    · {c}" for c in d["cambios_config"]) or "    · sin cambios de configuración"
            bloques.append(
                f"{d['fecha']}  {d['servicio']} {d['version']} ({d['autor']}) estado: {d['estado']}\n"
                f"  {d['resumen']}\n  cambios de configuración:\n{cambios}"
            )
        return "\n".join(bloques)

    def consultar_runbook(self, tema: str) -> str:
        """Devuelve el runbook que mejor coincide con `tema` o la lista de runbooks disponibles."""
        palabras = [p for p in tema.lower().replace("-", " ").split() if len(p) > 2]

        def puntaje(nombre: str) -> int:
            texto = (nombre + " " + self.runbooks[nombre]).lower()
            return sum(texto.count(p) for p in palabras)

        mejor = max(self.runbooks, key=puntaje)
        if puntaje(mejor) == 0:
            return f"No hay runbook sobre '{tema}'. Disponibles: {', '.join(self.runbooks)}."
        return self.runbooks[mejor]


def crear_registro(fuente: FuenteIncidente) -> RegistroHerramientas:
    """Describe las cinco consultas de la fuente como herramientas para el modelo."""
    servicio = {"type": "string", "description": "Nombre exacto del servicio, p. ej. 'pagos-api'."}
    return RegistroHerramientas([
        Herramienta(
            "listar_servicios",
            "Lista los servicios de la tienda, qué hace cada uno y sus dependencias.",
            fuente.listar_servicios,
        ),
        Herramienta(
            "ver_metricas",
            "Métricas por minuto de un servicio: latencia p95, % de errores 5xx, conexiones a BD y CPU.",
            fuente.ver_metricas,
            parametros={
                "servicio": servicio,
                "minutos": {"type": "integer", "description": "Ventana hacia atrás desde ahora (1-60)."},
            },
            requeridos=["servicio"],
        ),
        Herramienta(
            "buscar_logs",
            "Busca en los logs de un servicio las líneas que contienen un texto (vacío = todas).",
            fuente.buscar_logs,
            parametros={
                "servicio": servicio,
                "texto": {"type": "string", "description": "Texto a buscar, sin distinguir mayúsculas."},
                "limite": {"type": "integer", "description": "Máximo de líneas a devolver (por defecto 20)."},
            },
            requeridos=["servicio"],
        ),
        Herramienta(
            "ver_despliegues",
            "Historial de despliegues recientes con resumen y cambios de configuración.",
            fuente.ver_despliegues,
            parametros={"horas": {"type": "integer", "description": "Cuántas horas hacia atrás mirar."}},
            requeridos=[],
        ),
        Herramienta(
            "consultar_runbook",
            "Busca el runbook (procedimiento de operación) más relevante para un tema.",
            fuente.consultar_runbook,
            parametros={"tema": {"type": "string", "description": "Tema o síntoma, p. ej. 'cpu alta'."}},
        ),
    ])
