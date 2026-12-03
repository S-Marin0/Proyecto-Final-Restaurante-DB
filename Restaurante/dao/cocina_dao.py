"""
DAO de la cocina (rol Chef): cola de pedidos y cambio de estado.

El chef solo ve v_cola_cocina (platos y personalizaciones, sin precios, cliente ni facturas)
y solo puede cambiar Pedido.id_estado_pedido. Al pasar un pedido a 'En preparación', el trigger
fn_descontar_inventario_pedido de PostgreSQL registra los movimientos SALIDA_VENTA y baja el
stock; si falta algun ingrediente, el cambio se rechaza completo y el pedido no cambia de estado.
"""

import pyodbc
from config.conexion import obtener_cursor
from dao.errores_pg import ErrorNegocioBD, traducir_error_pg

# Estado actual -> siguiente estado que el chef puede aplicar (sin saltos ni retrocesos).
SIGUIENTE_ESTADO = {
    "Pendiente": "En preparación",
    "En preparación": "Listo",
}


def listar_cola(rol: str = "chef") -> list[dict]:
    """Pedidos por preparar, agrupados por pedido, con sus lineas."""
    sql = """
        SELECT id_pedido, fecha_creacion, numero_mesa, nombre_estado_pedido,
               id_detalle, nombre_plato, cantidad, observaciones, personalizacion
        FROM v_cola_cocina
        ORDER BY fecha_creacion ASC, id_pedido ASC, id_detalle ASC
    """
    try:
        with obtener_cursor(rol=rol, autocommit=True) as (_, cur):
            cur.execute(sql)
            filas = cur.fetchall()
    except pyodbc.Error as exc:
        raise traducir_error_pg(exc) from exc

    pedidos: dict[int, dict] = {}
    for f in filas:
        ped = pedidos.setdefault(
            f[0],
            {
                "id_pedido": f[0],
                "fecha_creacion": f[1],
                "numero_mesa": f[2],
                "estado": f[3],
                "siguiente": SIGUIENTE_ESTADO.get(f[3]),
                "lineas": [],
            },
        )
        ped["lineas"].append(
            {"plato": f[5], "cantidad": f[6], "observaciones": f[7], "personalizacion": f[8]}
        )
    return list(pedidos.values())


def avanzar_estado(id_pedido: int, estado_actual: str, rol: str = "chef") -> str:
    """Pasa el pedido al siguiente estado de cocina. Devuelve el nuevo estado."""
    nuevo = SIGUIENTE_ESTADO.get(estado_actual)
    if nuevo is None:
        raise ErrorNegocioBD(
            "REGLA_NEGOCIO",
            f"Desde el estado '{estado_actual}' el chef no puede avanzar el pedido.",
        )
    # Condicional: solo cambia si el pedido sigue en el estado que el chef estaba viendo.
    sql = """
        UPDATE Pedido
        SET id_estado_pedido = (SELECT id_estado_pedido FROM EstadoPedido WHERE nombre_estado_pedido = ?)
        WHERE id_pedido = ?
          AND id_estado_pedido = (SELECT id_estado_pedido FROM EstadoPedido WHERE nombre_estado_pedido = ?)
    """
    try:
        with obtener_cursor(rol=rol, autocommit=False) as (conn, cur):
            cur.execute(sql, (nuevo, id_pedido, estado_actual))
            if cur.rowcount != 1:
                conn.rollback()
                raise ErrorNegocioBD(
                    "REGLA_NEGOCIO",
                    f"El pedido #{id_pedido} ya no esta en '{estado_actual}'. Actualice la lista.",
                )
            conn.commit()
            return nuevo
    except pyodbc.Error as exc:
        raise traducir_error_pg(exc) from exc
