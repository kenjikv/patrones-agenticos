"""Servicio de pedidos: formateo de montos para los correos de confirmación.

Cambio propuesto: una función pura para mostrar montos en bolivianos, con sus pruebas.
"""

from decimal import ROUND_HALF_UP, Decimal


def formatear_monto(monto: Decimal, moneda: str = "Bs") -> str:
    """Devuelve el monto con dos decimales y separador de miles: Decimal("1234.5") -> "Bs 1.234,50"."""
    redondeado = monto.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    signo = "-" if redondeado < 0 else ""
    entero, decimales = f"{abs(redondeado):.2f}".split(".")
    con_miles = f"{int(entero):,}".replace(",", ".")
    return f"{signo}{moneda} {con_miles},{decimales}"


def test_formatear_monto_con_miles() -> None:
    assert formatear_monto(Decimal("1234.5")) == "Bs 1.234,50"


def test_formatear_monto_redondea_mitad_hacia_arriba() -> None:
    assert formatear_monto(Decimal("0.005")) == "Bs 0,01"


def test_formatear_monto_negativo_y_cero() -> None:
    assert formatear_monto(Decimal("-15")) == "-Bs 15,00"
    assert formatear_monto(Decimal("0")) == "Bs 0,00"
