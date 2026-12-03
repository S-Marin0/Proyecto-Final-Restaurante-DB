"""
DAO de gestion de mesas del salon: CRUD completo sobre Mesa.
"""

import pyodbc
from config.conexion import obtener_cursor
from dao.errores_pg import traducir_error_pg


def listar_mesas(rol: str = "operacion") -> list[dict]:
    """Lista todas las mesas con su estado y conteo de pedidos y reservas."""
    sql = """
        SELECT m.id_mesa,
               m.numero_mesa,
               m.capacidad_mesa,
               m.id_estado_mesa,
               em.nombre_estado_mesa,
               (SELECT COUNT(*) FROM Pedido p WHERE p.id_mesa = m.id_mesa) AS total_pedidos,
               (SELECT COUNT(*) FROM Reserva r WHERE r.id_mesa = m.id_mesa) AS total_reservas
        FROM Mesa m
        JOIN EstadoMesa em ON em.id_estado_mesa = m.id_estado_mesa
        ORDER BY m.numero_mesa ASC, m.id_mesa ASC
    """
    try:
        with obtener_cursor(rol=rol, autocommit=True) as (_, cur):
            cur.execute(sql)
            columnas = [desc[0] for desc in cur.description]
            return [dict(zip(columnas, fila)) for fila in cur.fetchall()]
    except pyodbc.Error as exc:
        raise traducir_error_pg(exc) from exc


def listar_estados_mesa(rol: str = "operacion") -> list[dict]:
    """Obtiene los estados posibles de una mesa."""
    sql = "SELECT id_estado_mesa, nombre_estado_mesa FROM EstadoMesa ORDER BY id_estado_mesa ASC"
    try:
        with obtener_cursor(rol=rol, autocommit=True) as (_, cur):
            cur.execute(sql)
            return [{"id": f[0], "nombre": f[1]} for f in cur.fetchall()]
    except pyodbc.Error as exc:
        raise traducir_error_pg(exc) from exc


def crear_mesa(
    numero_mesa: int,
    capacidad_mesa: int,
    id_estado_mesa: int,
    rol: str = "operacion",
) -> int:
    """Agrega una mesa al salon."""
    sql = """
        INSERT INTO Mesa (numero_mesa, capacidad_mesa, id_estado_mesa)
        VALUES (?, ?, ?)
    """
    try:
        with obtener_cursor(rol=rol, autocommit=True) as (_, cur):
            cur.execute(sql, (numero_mesa, capacidad_mesa, id_estado_mesa))
            return cur.rowcount
    except pyodbc.Error as exc:
        raise traducir_error_pg(exc) from exc


def actualizar_mesa(
    id_mesa: int,
    numero_mesa: int,
    capacidad_mesa: int,
    id_estado_mesa: int,
    rol: str = "operacion",
) -> int:
    """Actualiza numero, capacidad y estado de una mesa existente."""
    sql = """
        UPDATE Mesa
        SET numero_mesa = ?,
            capacidad_mesa = ?,
            id_estado_mesa = ?
        WHERE id_mesa = ?
    """
    try:
        with obtener_cursor(rol=rol, autocommit=True) as (_, cur):
            cur.execute(sql, (numero_mesa, capacidad_mesa, id_estado_mesa, id_mesa))
            return cur.rowcount
    except pyodbc.Error as exc:
        raise traducir_error_pg(exc) from exc


def eliminar_mesa(id_mesa: int, rol: str = "operacion") -> int:
    """
    Elimina una mesa por id. Si la mesa ya tiene pedidos o reservas asociadas,
    PostgreSQL lo rechaza por ON DELETE RESTRICT (SQLSTATE 23503).
    """
    sql = "DELETE FROM Mesa WHERE id_mesa = ?"
    try:
        with obtener_cursor(rol=rol, autocommit=True) as (_, cur):
            cur.execute(sql, (id_mesa,))
            return cur.rowcount
    except pyodbc.Error as exc:
        raise traducir_error_pg(exc) from exc


def cambiar_estado_mesa(id_mesa: int, id_estado_mesa: int, rol: str = "mesero") -> int:
    """Cambia SOLO el estado de la mesa (lo que puede hacer el mesero: UPDATE (id_estado_mesa))."""
    sql = "UPDATE Mesa SET id_estado_mesa = ? WHERE id_mesa = ?"
    try:
        with obtener_cursor(rol=rol, autocommit=True) as (_, cur):
            cur.execute(sql, (id_estado_mesa, id_mesa))
            return cur.rowcount
    except pyodbc.Error as exc:
        raise traducir_error_pg(exc) from exc
