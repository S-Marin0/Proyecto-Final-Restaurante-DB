"""
DAO de gestion de inventario: Ingrediente (CRUD) y MovimientoInventario (entradas/salidas).

Cumple:
  - CRUD completo sobre Ingrediente (INSERT, UPDATE, DELETE) con traduccion de errores.
  - Registro atomico (autocommit=False) de entradas (ENTRADA_COMPRA) y salidas
    (SALIDA_VENTA sin detalle asociado) sincronizando Ingrediente.stock_actual.
  - Si una salida dejaria stock_actual < 0, PostgreSQL dispara CHECK (23514)
    y el contexto transaccional ejecuta ROLLBACK automaticamente.
"""

from decimal import Decimal
import pyodbc
from config.conexion import obtener_cursor
from dao.errores_pg import ErrorNegocioBD, traducir_error_pg

UNIDADES_VALIDAS = ("g", "ml", "unidad")
TIPOS_MOVIMIENTO_VALIDOS = ("ENTRADA_COMPRA", "SALIDA_VENTA")


def listar_ingredientes(rol: str = "operacion") -> list[dict]:
    """Lista ingredientes con direccion postal estandarizada y zona interna."""
    sql = """
        SELECT i.id_ingrediente,
               i.nombre_ingrediente,
               i.unidad_medida,
               i.stock_actual,
               i.stock_minimo,
               i.precio_adicional,
               i.porcion_adicional,
               i.id_direccion,
               vd.activa AS direccion_activa,
               vd.direccion_estandarizada,
               i.zona_almacenamiento
        FROM Ingrediente i
        JOIN v_direccion_estandarizada vd
          ON vd.id_direccion = i.id_direccion
        ORDER BY i.id_ingrediente ASC
    """
    try:
        with obtener_cursor(rol=rol, autocommit=True) as (_, cur):
            cur.execute(sql)
            columnas = [desc[0] for desc in cur.description]
            return [dict(zip(columnas, fila)) for fila in cur.fetchall()]
    except pyodbc.Error as exc:
        raise traducir_error_pg(exc) from exc


def listar_direcciones(rol: str = "operacion") -> list[dict]:
    """Lista direcciones para el selector de ubicacion fisica del ingrediente."""
    sql = """
        SELECT id_direccion, activa, direccion_estandarizada
        FROM v_direccion_estandarizada
        ORDER BY id_direccion
    """
    try:
        with obtener_cursor(rol=rol, autocommit=True) as (_, cur):
            cur.execute(sql)
            columnas = [desc[0] for desc in cur.description]
            return [dict(zip(columnas, fila)) for fila in cur.fetchall()]
    except pyodbc.Error as exc:
        raise traducir_error_pg(exc) from exc


def listar_movimientos_recientes(limite: int = 20, rol: str = "operacion") -> list[dict]:
    """Lista los movimientos recientes de inventario con su ingrediente y pedido opcional."""
    sql = """
        SELECT m.id_movimiento,
               m.fecha_hora_movimiento,
               i.nombre_ingrediente,
               i.unidad_medida,
               m.tipo_movimiento,
               m.cantidad_movimiento,
               d.id_pedido
        FROM MovimientoInventario m
        JOIN Ingrediente i ON i.id_ingrediente = m.id_ingrediente
        LEFT JOIN DetallePedido d ON d.id_detalle = m.id_detalle
        ORDER BY m.fecha_hora_movimiento DESC, m.id_movimiento DESC
        LIMIT ?
    """
    try:
        with obtener_cursor(rol=rol, autocommit=True) as (_, cur):
            cur.execute(sql, (limite,))
            columnas = [desc[0] for desc in cur.description]
            return [dict(zip(columnas, fila)) for fila in cur.fetchall()]
    except pyodbc.Error as exc:
        raise traducir_error_pg(exc) from exc


def crear_ingrediente(
    nombre_ingrediente: str,
    unidad_medida: str,
    stock_inicial: Decimal,
    stock_minimo: Decimal,
    precio_adicional: Decimal,
    porcion_adicional: Decimal,
    id_direccion: int,
    zona_almacenamiento: str,
    rol: str = "operacion",
) -> int:
    """Crea ingrediente, direcciona su sede y registra stock inicial atomicamente."""
    if stock_inicial < 0:
        raise ErrorNegocioBD("CHECK", "El stock inicial no puede ser negativo.", sqlstate="23514")
    if porcion_adicional <= 0:
        raise ErrorNegocioBD("CHECK", "La porcion adicional debe ser mayor que cero.", sqlstate="23514")
    if id_direccion <= 0:
        raise ErrorNegocioBD("REGLA_NEGOCIO", "Seleccione una direccion valida.")

    sql_insert = """
        INSERT INTO Ingrediente (
            nombre_ingrediente, unidad_medida, stock_actual, stock_minimo,
            precio_adicional, porcion_adicional, id_direccion, zona_almacenamiento
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        RETURNING id_ingrediente
    """
    sql_mov = """
        INSERT INTO MovimientoInventario (
            id_ingrediente, id_detalle, tipo_movimiento, cantidad_movimiento
        )
        VALUES (?, NULL, 'ENTRADA_COMPRA', ?)
    """
    try:
        with obtener_cursor(rol=rol, autocommit=False) as (conn, cur):
            cur.execute(
                sql_insert,
                (
                    nombre_ingrediente.strip(), unidad_medida.strip(), stock_inicial,
                    stock_minimo, precio_adicional, porcion_adicional,
                    id_direccion, zona_almacenamiento.strip() or None,
                ),
            )
            fila = cur.fetchone()
            filas = cur.rowcount if cur.rowcount and cur.rowcount > 0 else 1
            if stock_inicial > 0 and fila:
                cur.execute(sql_mov, (fila[0], stock_inicial))
            conn.commit()
            return filas
    except pyodbc.Error as exc:
        raise traducir_error_pg(exc) from exc


def actualizar_ingrediente(
    id_ingrediente: int,
    nombre_ingrediente: str,
    unidad_medida: str,
    stock_minimo: Decimal,
    precio_adicional: Decimal,
    porcion_adicional: Decimal,
    id_direccion: int,
    zona_almacenamiento: str,
    rol: str = "operacion",
) -> int:
    """Actualiza atributos descriptivos; el stock solo cambia por movimientos."""
    if porcion_adicional <= 0:
        raise ErrorNegocioBD("CHECK", "La porcion adicional debe ser mayor que cero.", sqlstate="23514")
    if id_direccion <= 0:
        raise ErrorNegocioBD("REGLA_NEGOCIO", "Seleccione una direccion valida.")

    sql = """
        UPDATE Ingrediente
        SET nombre_ingrediente = ?,
            unidad_medida = ?,
            stock_minimo = ?,
            precio_adicional = ?,
            porcion_adicional = ?,
            id_direccion = ?,
            zona_almacenamiento = ?
        WHERE id_ingrediente = ?
    """
    try:
        with obtener_cursor(rol=rol, autocommit=True) as (_, cur):
            cur.execute(
                sql,
                (
                    nombre_ingrediente.strip(), unidad_medida.strip(), stock_minimo,
                    precio_adicional, porcion_adicional, id_direccion,
                    zona_almacenamiento.strip() or None, id_ingrediente,
                ),
            )
            return cur.rowcount
    except pyodbc.Error as exc:
        raise traducir_error_pg(exc) from exc


def eliminar_ingrediente(id_ingrediente: int, rol: str = "operacion") -> int:
    """
    Elimina un ingrediente por id. Si tiene recetas, personalizaciones o movimientos
    asociados, PostgreSQL lo rechaza por ON DELETE RESTRICT (SQLSTATE 23503).
    """
    sql = "DELETE FROM Ingrediente WHERE id_ingrediente = ?"
    try:
        with obtener_cursor(rol=rol, autocommit=True) as (_, cur):
            cur.execute(sql, (id_ingrediente,))
            return cur.rowcount
    except pyodbc.Error as exc:
        raise traducir_error_pg(exc) from exc


def registrar_movimiento_stock(
    id_ingrediente: int,
    tipo_movimiento: str,
    cantidad: Decimal,
    rol: str = "operacion",
) -> dict:
    """
    Agrega o descuenta stock en una sola transaccion atomica:
      1) Bloquea la fila de Ingrediente con FOR UPDATE.
      2) Inserta el movimiento en MovimientoInventario (+cantidad o -cantidad).
      3) Actualiza Ingrediente.stock_actual (vigilado por CHECK stock_actual >= 0).
    """
    if tipo_movimiento not in TIPOS_MOVIMIENTO_VALIDOS:
        raise ErrorNegocioBD(
            "REGLA_NEGOCIO",
            "Tipo de movimiento invalido. Use entrada o salida.",
        )
    if cantidad <= 0:
        raise ErrorNegocioBD(
            "CHECK",
            "La cantidad del movimiento debe ser mayor que cero.",
            sqlstate="23514",
        )

    delta = cantidad if tipo_movimiento == "ENTRADA_COMPRA" else -cantidad

    sql_lock = """
        SELECT nombre_ingrediente, unidad_medida, stock_actual
        FROM Ingrediente
        WHERE id_ingrediente = ?
        FOR UPDATE
    """
    sql_mov = """
        INSERT INTO MovimientoInventario (
            id_ingrediente,
            id_detalle,
            tipo_movimiento,
            cantidad_movimiento
        )
        VALUES (?, NULL, ?, ?)
    """
    sql_upd = """
        UPDATE Ingrediente
        SET stock_actual = stock_actual + ?
        WHERE id_ingrediente = ?
        RETURNING stock_actual
    """
    try:
        with obtener_cursor(rol=rol, autocommit=False) as (conn, cur):
            cur.execute(sql_lock, (id_ingrediente,))
            ing = cur.fetchone()
            if not ing:
                raise ErrorNegocioBD(
                    "FOREIGN_KEY",
                    "El ingrediente seleccionado no existe en el inventario.",
                    sqlstate="23503",
                )

            nombre, unidad, stock_anterior = ing[0], ing[1], ing[2]
            cur.execute(sql_mov, (id_ingrediente, tipo_movimiento, delta))
            cur.execute(sql_upd, (delta, id_ingrediente))
            nuevo_stock = cur.fetchone()[0]
            conn.commit()
            return {
                "nombre_ingrediente": nombre,
                "unidad_medida": unidad,
                "stock_anterior": stock_anterior,
                "nuevo_stock": nuevo_stock,
                "delta": delta,
            }
    except pyodbc.Error as exc:
        raise traducir_error_pg(exc) from exc
