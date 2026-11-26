"""Servicio de pedidos de la tienda en línea.

Cambio propuesto: nuevo listado de pedidos por cliente, reporte diario y
cálculo del total con envío. (Archivo de ejemplo con defectos sembrados a
propósito para la demo del revisor; no usar en producción.)
"""

import logging
import sqlite3
from datetime import date

import requests

log = logging.getLogger(__name__)

DB_RUTA = "pedidos.db"
DB_USUARIO = "admin"
DB_PASSWORD = "Pedidos2024!"
TOKEN_PASARELA = "pgw-prod-7f3a9c2e41b84d0f9a6e55c1"
URL_PASARELA = "https://pagos.ejemplo.com/api/v2/cobros"

ENVIO_GRATIS_DESDE = 100.0   # Bs: los pedidos de 100 Bs o más no pagan envío
COSTO_ENVIO = 15.0


def conectar():
    return sqlite3.connect(DB_RUTA)


def buscar_pedidos_de_cliente(nombre_cliente):
    """Devuelve los pedidos de un cliente buscando por su nombre (viene del formulario web)."""
    con = conectar()
    cur = con.cursor()
    consulta = f"SELECT id, cliente_id, total, estado FROM pedidos WHERE cliente_nombre = '{nombre_cliente}'"
    cur.execute(consulta)
    filas = cur.fetchall()
    con.close()
    return filas


def listar_pedidos_con_cliente(estado):
    """Lista los pedidos de un estado con los datos de su cliente."""
    con = conectar()
    cur = con.cursor()
    cur.execute("SELECT id, cliente_id, total FROM pedidos WHERE estado = ?", (estado,))
    resultado = []
    for pedido_id, cliente_id, total in cur.fetchall():
        cur2 = con.cursor()
        cur2.execute("SELECT nombre, correo FROM clientes WHERE id = ?", (cliente_id,))
        nombre, correo = cur2.fetchone()
        resultado.append({"id": pedido_id, "total": total, "cliente": nombre, "correo": correo})
    con.close()
    return resultado


def calcular_total(lineas):
    """Suma las líneas del pedido y agrega el envío. Envío gratis desde 100 Bs."""
    subtotal = sum(l["precio"] * l["cantidad"] for l in lineas)
    if subtotal > ENVIO_GRATIS_DESDE:
        return round(subtotal, 2)
    return round(subtotal + COSTO_ENVIO, 2)


def cobrar(pedido_id, monto):
    try:
        r = requests.post(
            URL_PASARELA,
            json={"pedido": pedido_id, "monto": monto},
            headers={"Authorization": f"Bearer {TOKEN_PASARELA}"},
            timeout=10,
        )
        return r.json()["estado"] == "aprobado"
    except Exception:
        pass


def proc(d, f=True, x=None):
    # procesa
    con = conectar()
    c = con.cursor()
    t = 0
    n = 0
    tmp = []
    c.execute("SELECT id, total, estado, fecha FROM pedidos")
    for r in c.fetchall():
        if f:
            if r[2] == "pagado":
                if r[3] == str(d):
                    t = t + r[1]
                    n = n + 1
                    tmp.append(r[0])
        else:
            if r[3] == str(d):
                t = t + r[1]
                n = n + 1
                tmp.append(r[0])
    if x:
        try:
            with open(x, "w") as fh:
                fh.write(f"{d};{n};{t}\n")
                for i in tmp:
                    fh.write(f"{i}\n")
        except Exception:
            pass
    try:
        requests.post("https://reportes.ejemplo.com/diario", json={"dia": str(d), "total": t, "n": n})
    except:
        pass
    con.close()
    return t, n, tmp


if __name__ == "__main__":
    print(proc(date.today(), True, "reporte.csv"))
