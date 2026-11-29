"""
DAO de gestion de facturas: lectura, emision (INSERT) y actualizacion (UPDATE).

Por regla de negocio ("las ventas son intocables", P18), rol_operacion no
tiene DELETE sobre Factura ni sobre Pedido.
"""

from decimal import Decimal
import pyodbc
from config.conexion import obtener_cursor
from dao.errores_pg import traducir_error_pg

METODOS_PAGO = ("Efectivo", "Tarjeta", "Transferencia")


def listar_facturas(rol: str = "operacion") -> list[dict]:
    """Lista las facturas emitidas junto con la informacion del pedido asociado."""
    sql = """
        SELECT f.numero_factura,
               f.fecha_emision,
               f.monto_total,
               f.metodo_pago,
               f.id_pedido,
               vp.numero_mesa,
               vp.nombre_cliente,
               vp.nombre_estado_pedido,
               vp.total_pedido AS total_calculado_pedido
        FROM Factura f
        JOIN v_pedido_publico vp ON vp.id_pedido = f.id_pedido
        ORDER BY f.fecha_emision DESC, f.numero_factura DESC
    """
    try:
        with obtener_cursor(rol=rol, autocommit=True) as (_, cur):
            cur.execute(sql)
            columnas = [desc[0] for desc in cur.description]
            return [dict(zip(columnas, fila)) for fila in cur.fetchall()]
    except pyodbc.Error as exc:
        raise traducir_error_pg(exc) from exc


def listar_pedidos_facturacion(rol: str = "operacion") -> list[dict]:
    """Lista los pedidos disponibles para asociar a una factura, con su total calculado."""
    sql = """
        SELECT vp.id_pedido,
               vp.numero_mesa,
               vp.nombre_cliente,
               vp.nombre_estado_pedido,
               vp.total_pedido,
               (SELECT COUNT(*) FROM Factura f WHERE f.id_pedido = vp.id_pedido) AS facturas_emitidas
        FROM v_pedido_publico vp
        ORDER BY vp.id_pedido DESC
    """
    try:
        with obtener_cursor(rol=rol, autocommit=True) as (_, cur):
            cur.execute(sql)
            columnas = [desc[0] for desc in cur.description]
            return [dict(zip(columnas, fila)) for fila in cur.fetchall()]
    except pyodbc.Error as exc:
        raise traducir_error_pg(exc) from exc


def sugerir_numero_factura(rol: str = "operacion") -> str:
    """Genera un numero consecutivo sugerido con formato FAC-001-XXXX."""
    sql = """
        SELECT COALESCE(MAX(
            CASE
                WHEN numero_factura ~ '^FAC-001-[0-9]+$'
                THEN CAST(split_part(numero_factura, '-', 3) AS INT)
                ELSE 0
            END
        ), 0) + 1
        FROM Factura
    """
    try:
        with obtener_cursor(rol=rol, autocommit=True) as (_, cur):
            cur.execute(sql)
            siguiente = cur.fetchone()[0]
            return f"FAC-001-{siguiente:04d}"
    except pyodbc.Error as exc:
        raise traducir_error_pg(exc) from exc


def crear_factura(
    numero_factura: str,
    id_pedido: int,
    monto_total: Decimal,
    metodo_pago: str,
    marcar_pedido_pagado: bool = True,
    rol: str = "operacion",
) -> int:
    """
    Inserta una nueva factura en Factura. Si marcar_pedido_pagado=True,
    actualiza tambien el pedido al estado 'Pagado' dentro de la misma transaccion.
    """
    sql_insert = """
        INSERT INTO Factura (numero_factura, monto_total, metodo_pago, id_pedido)
        VALUES (?, ?, ?, ?)
    """
    sql_pagado = """
        UPDATE Pedido
        SET id_estado_pedido = COALESCE(
            (SELECT id_estado_pedido
             FROM EstadoPedido
             WHERE nombre_estado_pedido = 'Pagado'),
            id_estado_pedido
        )
        WHERE id_pedido = ?
    """
    try:
        with obtener_cursor(rol=rol, autocommit=False) as (conn, cur):
            cur.execute(
                sql_insert,
                (numero_factura.strip(), monto_total, metodo_pago.strip(), id_pedido),
            )
            filas = cur.rowcount
            if marcar_pedido_pagado:
                cur.execute(sql_pagado, (id_pedido,))
            conn.commit()
            return filas
    except pyodbc.Error as exc:
        raise traducir_error_pg(exc) from exc


def actualizar_factura(
    numero_factura: str,
    id_pedido: int,
    monto_total: Decimal,
    metodo_pago: str,
    rol: str = "operacion",
) -> int:
    """Actualiza el monto, metodo de pago o pedido asociado de una factura existente."""
    sql = """
        UPDATE Factura
        SET id_pedido = ?,
            monto_total = ?,
            metodo_pago = ?
        WHERE numero_factura = ?
    """
    try:
        with obtener_cursor(rol=rol, autocommit=True) as (_, cur):
            cur.execute(
                sql,
                (id_pedido, monto_total, metodo_pago.strip(), numero_factura.strip()),
            )
            return cur.rowcount
    except pyodbc.Error as exc:
        raise traducir_error_pg(exc) from exc
