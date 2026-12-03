"""
DAO de gestion de facturas: lectura, emision (INSERT) y actualizacion (UPDATE).

Por regla de negocio ("las ventas son intocables", P18), rol_operacion no
tiene DELETE sobre Factura ni sobre Pedido.
"""

from decimal import Decimal
import pyodbc
from config.conexion import obtener_cursor
from dao.errores_pg import ErrorNegocioBD, traducir_error_pg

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
        WHERE vp.nombre_estado_pedido <> 'Cancelado'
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


def _validar_saldo_pedido(cur, id_pedido: int, monto_total: Decimal, excluir_factura: str | None = None) -> Decimal:
    """Un pedido puede facturarse en partes, pero la suma de sus facturas no puede
    superar su total. Devuelve el saldo pendiente ANTES de esta factura.

    Se llama con el pedido ya bloqueado (FOR UPDATE) para que dos cobros simultaneos
    no se pasen del total. PostgreSQL vuelve a vigilar la regla con el trigger
    trg_factura_saldo.
    """
    cur.execute(
        """
        SELECT vp.total_pedido,
               COALESCE((SELECT SUM(f.monto_total)
                         FROM Factura f
                         WHERE f.id_pedido = vp.id_pedido
                           AND (CAST(? AS TEXT) IS NULL OR f.numero_factura <> ?)), 0)
        FROM v_pedido_publico vp
        WHERE vp.id_pedido = ?
        """,
        (excluir_factura, excluir_factura, id_pedido),
    )
    fila = cur.fetchone()
    total, cobrado = Decimal(fila[0]), Decimal(fila[1])
    saldo = total - cobrado
    if saldo <= 0:
        raise ErrorNegocioBD(
            "REGLA_NEGOCIO",
            f"El pedido #{id_pedido} ya esta pagado en su totalidad "
            f"(facturado {cobrado} de {total}); no admite mas facturas.",
        )
    if monto_total > saldo:
        raise ErrorNegocioBD(
            "REGLA_NEGOCIO",
            f"La factura ({monto_total}) excede el saldo pendiente del pedido #{id_pedido}: "
            f"total {total}, ya facturado {cobrado}, saldo {saldo}.",
        )
    return saldo


def crear_factura(
    numero_factura: str,
    id_pedido: int,
    monto_total: Decimal,
    metodo_pago: str,
    marcar_pedido_pagado: bool = True,
    rol: str = "operacion",
) -> int:
    """Emite una factura solo para pedidos no cancelados y sin pasarse del saldo.

    Un pedido puede facturarse en varias partes; queda Pagado cuando las facturas suman su total.
    """
    numero_factura = str(numero_factura or "").strip()
    metodo_pago = str(metodo_pago or "").strip()

    if not numero_factura:
        raise ErrorNegocioBD("NOT_NULL", "El numero de factura es obligatorio.")
    if metodo_pago not in METODOS_PAGO:
        raise ErrorNegocioBD(
            "REGLA_NEGOCIO",
            "El metodo de pago debe ser Efectivo, Tarjeta o Transferencia.",
        )
    if monto_total is None or monto_total < 0:
        raise ErrorNegocioBD("CHECK", "El monto de la factura no puede ser negativo.", sqlstate="23514")

    sql_bloquear_pedido = """
        SELECT p.id_pedido, ep.nombre_estado_pedido
        FROM Pedido p
        JOIN EstadoPedido ep ON ep.id_estado_pedido = p.id_estado_pedido
        WHERE p.id_pedido = ?
        FOR UPDATE OF p
    """
    sql_id_estado_pagado = """
        SELECT id_estado_pedido
        FROM EstadoPedido
        WHERE nombre_estado_pedido = 'Pagado'
    """
    sql_insert = """
        INSERT INTO Factura (numero_factura, monto_total, metodo_pago, id_pedido)
        VALUES (?, ?, ?, ?)
    """
    sql_pagado = """
        UPDATE Pedido
        SET id_estado_pedido = ?
        WHERE id_pedido = ?
    """

    try:
        with obtener_cursor(rol=rol, autocommit=False) as (conn, cur):
            # Bloquear el pedido para que su estado no cambie entre la validacion y el pago.
            cur.execute(sql_bloquear_pedido, (id_pedido,))
            pedido = cur.fetchone()

            if not pedido:
                raise ErrorNegocioBD(
                    "FOREIGN_KEY",
                    f"El pedido #{id_pedido} no existe; no se puede emitir la factura.",
                    sqlstate="23503",
                )

            estado_pedido = str(pedido[1]).strip()
            if estado_pedido.casefold() == "cancelado":
                raise ErrorNegocioBD(
                    "REGLA_NEGOCIO",
                    f"No se puede emitir ni pagar una factura para el pedido #{id_pedido} "
                    "porque su estado es 'Cancelado'.",
                )

            # Pagos en partes: no se puede facturar mas que el saldo del pedido.
            saldo_antes = _validar_saldo_pedido(cur, id_pedido, monto_total)
            # El pedido solo pasa a Pagado cuando esta factura cubre todo el saldo.
            cubre_el_saldo = monto_total == saldo_antes

            id_estado_pagado = None
            if marcar_pedido_pagado and cubre_el_saldo:
                cur.execute(sql_id_estado_pagado)
                fila_estado = cur.fetchone()
                if not fila_estado:
                    raise ErrorNegocioBD(
                        "REGLA_NEGOCIO",
                        "No existe el estado 'Pagado' en el catalogo EstadoPedido.",
                    )
                id_estado_pagado = fila_estado[0]

            cur.execute(
                sql_insert,
                (numero_factura, monto_total, metodo_pago, id_pedido),
            )
            filas = cur.rowcount

            if marcar_pedido_pagado and cubre_el_saldo:
                cur.execute(sql_pagado, (id_estado_pagado, id_pedido))
                if cur.rowcount != 1:
                    raise ErrorNegocioBD(
                        "REGLA_NEGOCIO",
                        f"No fue posible actualizar el estado del pedido #{id_pedido}; se cancelo la emision.",
                    )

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
    """Actualiza una factura solo si el pedido de destino no esta cancelado."""
    numero_factura = str(numero_factura or "").strip()
    metodo_pago = str(metodo_pago or "").strip()

    if not numero_factura:
        raise ErrorNegocioBD("NOT_NULL", "El numero de factura es obligatorio.")
    if metodo_pago not in METODOS_PAGO:
        raise ErrorNegocioBD(
            "REGLA_NEGOCIO",
            "El metodo de pago debe ser Efectivo, Tarjeta o Transferencia.",
        )
    if monto_total is None or monto_total < 0:
        raise ErrorNegocioBD("CHECK", "El monto de la factura no puede ser negativo.", sqlstate="23514")

    try:
        with obtener_cursor(rol=rol, autocommit=False) as (conn, cur):
            # Bloquear primero la factura que se va a editar.
            cur.execute(
                "SELECT numero_factura FROM Factura WHERE numero_factura = ? FOR UPDATE",
                (numero_factura,),
            )
            if not cur.fetchone():
                conn.rollback()
                return 0

            # Bloquear el pedido destino y consultar su estado real.
            cur.execute(
                """
                SELECT p.id_pedido, ep.nombre_estado_pedido
                FROM Pedido p
                JOIN EstadoPedido ep ON ep.id_estado_pedido = p.id_estado_pedido
                WHERE p.id_pedido = ?
                FOR UPDATE OF p
                """,
                (id_pedido,),
            )
            pedido = cur.fetchone()
            if not pedido:
                raise ErrorNegocioBD(
                    "FOREIGN_KEY",
                    f"El pedido #{id_pedido} no existe; no se puede asociar a la factura.",
                    sqlstate="23503",
                )

            estado_pedido = str(pedido[1]).strip()
            if estado_pedido.casefold() == "cancelado":
                raise ErrorNegocioBD(
                    "REGLA_NEGOCIO",
                    f"No se puede asociar ni modificar la factura con el pedido #{id_pedido} "
                    "porque su estado es 'Cancelado'.",
                )

            # La factura editada no cuenta como ya facturada: se compara contra las demas.
            _validar_saldo_pedido(cur, id_pedido, monto_total, excluir_factura=numero_factura)

            cur.execute(
                """
                UPDATE Factura
                SET id_pedido = ?, monto_total = ?, metodo_pago = ?
                WHERE numero_factura = ?
                """,
                (id_pedido, monto_total, metodo_pago, numero_factura),
            )
            filas = cur.rowcount
            conn.commit()
            return filas
    except pyodbc.Error as exc:
        raise traducir_error_pg(exc) from exc

