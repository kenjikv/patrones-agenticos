"""Hace importables `comun` (raíz del repositorio) y los módulos de este proyecto."""

import sys
from pathlib import Path

CARPETA = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(CARPETA.parent))
sys.path.insert(0, str(CARPETA))
