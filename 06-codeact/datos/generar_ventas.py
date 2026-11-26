"""Genera `ventas.csv`: seis meses de ventas de una cadena de tiendas en Bolivia.

Es reproducible (semilla fija) y siembra patrones para que el agente los descubra:

- Cochabamba crece fuerte en el segundo trimestre, impulsada por dos productos
  (el monitor y la cafetera), que no pertenecen a la misma categoría.
- La categoría Ropa cae mes a mes en todas las sucursales.
- Hay filas sucias: devoluciones con cantidad negativa y un precio nulo.

Uso:  python datos/generar_ventas.py
"""

from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

SEMILLA = 2026
DESTINO = Path(__file__).resolve().parent / "ventas.csv"

CATALOGO: dict[str, list[tuple[str, float]]] = {
    "Electrónica": [("Laptop Vértice 14", 5200.0), ("Monitor Nítido 27", 1850.0), ("Audífonos Pulso", 320.0)],
    "Hogar": [("Licuadora Turbo", 480.0), ("Cafetera Andina", 650.0), ("Juego de sartenes", 390.0)],
    "Ropa": [("Chamarra de plumas", 720.0), ("Zapatillas Trekking", 560.0), ("Polera de algodón", 95.0)],
    "Librería": [("Mochila escolar", 210.0), ("Calculadora científica", 140.0), ("Cuaderno universitario", 18.0)],
}

VENDEDORES = {
    "Santa Cruz": ["Ana Rojas", "Luis Justiniano", "Carla Suárez"],
    "La Paz": ["Jorge Mamani", "Rosa Quispe", "Diego Villca"],
    "Cochabamba": ["Lucía Fernández", "Marco Rocha"],
    "Tarija": ["Sofía Aramayo", "Pablo Vaca"],
}

# Ventas base por mes en cada sucursal: (filas en enero, cambio de filas por mes).
FILAS_POR_MES = {
    "Santa Cruz": (78, 0),
    "La Paz": (68, 1),
    "Cochabamba": (52, 0),
    "Tarija": (40, -1),
}

# Patrón 1: filas extra en Cochabamba de abril a junio, solo de dos productos.
IMPULSO_COCHABAMBA = {"Monitor Nítido 27": 14, "Cafetera Andina": 16}

# Patrón 2: peso relativo de cada categoría; Ropa pierde 22 % de peso cada mes.
PESO_CATEGORIA = {"Electrónica": 1.0, "Hogar": 1.0, "Ropa": 1.3, "Librería": 1.0}
CAIDA_ROPA_MENSUAL = 0.22


def dia_al_azar(rng: np.random.Generator, mes: int) -> date:
    """Un día cualquiera del mes indicado de 2026."""
    inicio = date(2026, mes, 1)
    fin = date(2026, mes + 1, 1) if mes < 12 else date(2027, 1, 1)
    return inicio + timedelta(days=int(rng.integers(0, (fin - inicio).days)))


def cantidad_al_azar(rng: np.random.Generator, precio: float) -> int:
    """Los productos caros se venden de a pocos; los baratos, de a varios."""
    if precio >= 1000:
        return int(rng.integers(1, 3))
    if precio >= 100:
        return int(rng.integers(1, 5))
    return int(rng.integers(2, 21))


def fila(rng: np.random.Generator, mes: int, sucursal: str, categoria: str, producto: str, precio: float) -> dict:
    """Una venta con precio redondeado a 0,50 Bs y una pequeña variación por descuentos."""
    precio_final = round(precio * rng.uniform(0.95, 1.0) * 2) / 2
    return {
        "fecha": dia_al_azar(rng, mes).isoformat(),
        "sucursal": sucursal,
        "categoria": categoria,
        "producto": producto,
        "cantidad": cantidad_al_azar(rng, precio),
        "precio_unitario": precio_final,
        "vendedor": str(rng.choice(VENDEDORES[sucursal])),
    }


def generar() -> pd.DataFrame:
    """Arma el DataFrame completo, con los patrones y las filas sucias."""
    rng = np.random.default_rng(SEMILLA)
    categorias = list(CATALOGO)
    filas: list[dict] = []

    for mes in range(1, 7):
        pesos = np.array([PESO_CATEGORIA[c] for c in categorias])
        pesos[categorias.index("Ropa")] *= (1 - CAIDA_ROPA_MENSUAL) ** (mes - 1)
        pesos = pesos / pesos.sum()

        for sucursal, (base, cambio) in FILAS_POR_MES.items():
            n = base + cambio * (mes - 1) + int(rng.integers(-3, 4))
            for _ in range(n):
                categoria = str(rng.choice(categorias, p=pesos))
                producto, precio = CATALOGO[categoria][int(rng.integers(0, 3))]
                filas.append(fila(rng, mes, sucursal, categoria, producto, precio))

        if mes >= 4:
            for producto, extra in IMPULSO_COCHABAMBA.items():
                categoria = next(c for c, items in CATALOGO.items() if producto in dict(items))
                for _ in range(extra):
                    filas.append(fila(rng, mes, "Cochabamba", categoria, producto, dict(CATALOGO[categoria])[producto]))

    ventas = pd.DataFrame(filas)

    # Filas sucias 1: devoluciones (copias de ventas reales con cantidad negativa).
    devueltas = ventas.sample(n=9, random_state=SEMILLA).copy()
    devueltas["cantidad"] = -devueltas["cantidad"].clip(upper=2)
    ventas = pd.concat([ventas, devueltas], ignore_index=True)

    # Filas sucias 2: un precio que no se registró.
    candidata = ventas[(ventas["sucursal"] == "Cochabamba") & (ventas["producto"] == "Monitor Nítido 27")].index[-1]
    ventas.loc[candidata, "precio_unitario"] = np.nan

    return ventas.sort_values(["fecha", "sucursal"], kind="stable").reset_index(drop=True)


if __name__ == "__main__":
    tabla = generar()
    tabla.to_csv(DESTINO, index=False)
    print(f"{len(tabla)} filas escritas en {DESTINO}")
