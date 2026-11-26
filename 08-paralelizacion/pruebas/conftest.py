"""Hace importables `comun` y los módulos del proyecto desde las pruebas."""

import sys
from pathlib import Path

CARPETA = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(CARPETA.parent))   # raíz del repositorio -> `import comun`
sys.path.insert(0, str(CARPETA))          # módulos del proyecto
