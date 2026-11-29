"""
DAO de gestion de catalogos de la carta: Menu y CategoriaPlato (CRUD completo).
"""

import pyodbc
from config.conexion import obtener_cursor
from dao.errores_pg import traducir_error_pg


# ------------------------------------------------------------------
# Menus (Menu + EstadoMenu)
# ------------------------------------------------------------------
def listar_menus(rol: str = "operacion") -> list[dict]:
    """Lista todos los menus junto con su estado y cantidad de platos."""
    sql = """
        SELECT m.id_menu,
               m.nombre_menu,
               m.id_estado_menu,
               em.nombre_estado_menu,
               COUNT(p.id_plato) AS total_platos
        FROM Menu m
        JOIN EstadoMenu em ON em.id_estado_menu = m.id_estado_menu
        LEFT JOIN Plato p  ON p.id_menu = m.id_menu
        GROUP BY m.id_menu, m.nombre_menu, m.id_estado_menu, em.nombre_estado_menu
        ORDER BY m.id_menu ASC
    """
    try:
        with obtener_cursor(rol=rol, autocommit=True) as (_, cur):
            cur.execute(sql)
            columnas = [desc[0] for desc in cur.description]
            return [dict(zip(columnas, fila)) for fila in cur.fetchall()]
    except pyodbc.Error as exc:
        raise traducir_error_pg(exc) from exc


def listar_estados_menu(rol: str = "operacion") -> list[dict]:
    """Obtiene los posibles estados de un menu."""
    sql = "SELECT id_estado_menu, nombre_estado_menu FROM EstadoMenu ORDER BY id_estado_menu ASC"
    try:
        with obtener_cursor(rol=rol, autocommit=True) as (_, cur):
            cur.execute(sql)
            return [{"id": f[0], "nombre": f[1]} for f in cur.fetchall()]
    except pyodbc.Error as exc:
        raise traducir_error_pg(exc) from exc


def crear_menu(nombre_menu: str, id_estado_menu: int, rol: str = "operacion") -> int:
    """Crea un nuevo menu."""
    sql = "INSERT INTO Menu (nombre_menu, id_estado_menu) VALUES (?, ?)"
    try:
        with obtener_cursor(rol=rol, autocommit=True) as (_, cur):
            cur.execute(sql, (nombre_menu.strip(), id_estado_menu))
            return cur.rowcount
    except pyodbc.Error as exc:
        raise traducir_error_pg(exc) from exc


def actualizar_menu(id_menu: int, nombre_menu: str, id_estado_menu: int, rol: str = "operacion") -> int:
    """Actualiza el nombre y estado de un menu."""
    sql = """
        UPDATE Menu
        SET nombre_menu = ?,
            id_estado_menu = ?
        WHERE id_menu = ?
    """
    try:
        with obtener_cursor(rol=rol, autocommit=True) as (_, cur):
            cur.execute(sql, (nombre_menu.strip(), id_estado_menu, id_menu))
            return cur.rowcount
    except pyodbc.Error as exc:
        raise traducir_error_pg(exc) from exc


def eliminar_menu(id_menu: int, rol: str = "operacion") -> int:
    """Elimina un menu si no tiene platos asociados (ON DELETE RESTRICT)."""
    sql = "DELETE FROM Menu WHERE id_menu = ?"
    try:
        with obtener_cursor(rol=rol, autocommit=True) as (_, cur):
            cur.execute(sql, (id_menu,))
            return cur.rowcount
    except pyodbc.Error as exc:
        raise traducir_error_pg(exc) from exc


# ------------------------------------------------------------------
# Categorias de platos (CategoriaPlato)
# ------------------------------------------------------------------
def listar_categorias_plato(rol: str = "operacion") -> list[dict]:
    """Lista todas las categorias de platos y cuantos platos pertenecen a cada una."""
    sql = """
        SELECT c.id_categoria_plato,
               c.nombre_categoria_plato,
               c.descripcion_categoria_plato,
               COUNT(p.id_plato) AS total_platos
        FROM CategoriaPlato c
        LEFT JOIN Plato p ON p.id_categoria_plato = c.id_categoria_plato
        GROUP BY c.id_categoria_plato, c.nombre_categoria_plato, c.descripcion_categoria_plato
        ORDER BY c.id_categoria_plato ASC
    """
    try:
        with obtener_cursor(rol=rol, autocommit=True) as (_, cur):
            cur.execute(sql)
            columnas = [desc[0] for desc in cur.description]
            return [dict(zip(columnas, fila)) for fila in cur.fetchall()]
    except pyodbc.Error as exc:
        raise traducir_error_pg(exc) from exc


def crear_categoria_plato(
    nombre_categoria_plato: str,
    descripcion_categoria_plato: str,
    rol: str = "operacion",
) -> int:
    """Crea una nueva categoria de platos."""
    sql = """
        INSERT INTO CategoriaPlato (nombre_categoria_plato, descripcion_categoria_plato)
        VALUES (?, ?)
    """
    try:
        with obtener_cursor(rol=rol, autocommit=True) as (_, cur):
            cur.execute(
                sql,
                (nombre_categoria_plato.strip(), descripcion_categoria_plato.strip() or None),
            )
            return cur.rowcount
    except pyodbc.Error as exc:
        raise traducir_error_pg(exc) from exc


def actualizar_categoria_plato(
    id_categoria_plato: int,
    nombre_categoria_plato: str,
    descripcion_categoria_plato: str,
    rol: str = "operacion",
) -> int:
    """Actualiza una categoria de platos."""
    sql = """
        UPDATE CategoriaPlato
        SET nombre_categoria_plato = ?,
            descripcion_categoria_plato = ?
        WHERE id_categoria_plato = ?
    """
    try:
        with obtener_cursor(rol=rol, autocommit=True) as (_, cur):
            cur.execute(
                sql,
                (
                    nombre_categoria_plato.strip(),
                    descripcion_categoria_plato.strip() or None,
                    id_categoria_plato,
                ),
            )
            return cur.rowcount
    except pyodbc.Error as exc:
        raise traducir_error_pg(exc) from exc


def eliminar_categoria_plato(id_categoria_plato: int, rol: str = "operacion") -> int:
    """Elimina una categoria si no tiene platos asociados (ON DELETE RESTRICT)."""
    sql = "DELETE FROM CategoriaPlato WHERE id_categoria_plato = ?"
    try:
        with obtener_cursor(rol=rol, autocommit=True) as (_, cur):
            cur.execute(sql, (id_categoria_plato,))
            return cur.rowcount
    except pyodbc.Error as exc:
        raise traducir_error_pg(exc) from exc
