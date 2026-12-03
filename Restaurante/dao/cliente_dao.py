"""
DAO de clientes y reservas hechas por el propio cliente.

- Mesero / Administrador: registran clientes nuevos con INSERT directo (el mesero solo tiene
  INSERT de columnas basicas sobre Cliente; no edita ni borra).
- Cliente (rol_consulta): NO tiene permisos de escritura. Reserva ejecutando la funcion
  fn_reservar_como_cliente de PostgreSQL (SECURITY DEFINER), que registra al cliente nuevo y crea
  la reserva en una sola transaccion, eligiendo la mesa y aplicando todas las reglas.
"""

from datetime import datetime

import pyodbc
from config.conexion import obtener_cursor
from dao.errores_pg import ErrorNegocioBD, traducir_error_pg


def _regla(mensaje: str) -> ErrorNegocioBD:
    return ErrorNegocioBD("REGLA_NEGOCIO", mensaje)


def crear_cliente(cedula: str, nombre: str, telefono: str | None, email: str | None, rol: str = "mesero") -> str:
    """Registra un cliente nuevo (estado 'Nuevo'). Devuelve su cedula."""
    cedula, nombre = (cedula or "").strip(), (nombre or "").strip()
    if not cedula or len(cedula) > 20:
        raise _regla("Indique una cedula valida (maximo 20 caracteres).")
    if not nombre or len(nombre) > 100:
        raise _regla("Indique el nombre del cliente (maximo 100 caracteres).")
    sql = """
        INSERT INTO Cliente (cedula_cliente, nombre_cliente, telefono, email, id_estado_cliente)
        VALUES (?, ?, ?, ?, (SELECT id_estado_cliente FROM EstadoCliente WHERE nombre_estado_cliente = 'Nuevo'))
    """
    try:
        with obtener_cursor(rol=rol, autocommit=False) as (conn, cur):
            cur.execute(sql, (cedula, nombre, (telefono or "").strip() or None, (email or "").strip() or None))
            conn.commit()
            return cedula
    except pyodbc.Error as exc:
        raise traducir_error_pg(exc) from exc


def tipos_reserva(rol: str = "consulta") -> list[dict]:
    """Tipos de reserva para el formulario (via funcion: el cliente no lee la tabla)."""
    try:
        with obtener_cursor(rol=rol, autocommit=True) as (_, cur):
            cur.execute("SELECT out_id_tipo, out_nombre, out_duracion, out_costo FROM fn_tipos_reserva_publicos()")
            return [{"id": f[0], "nombre": f[1], "duracion": f[2], "costo": f[3]} for f in cur.fetchall()]
    except pyodbc.Error as exc:
        raise traducir_error_pg(exc) from exc


def reservar_como_cliente(
    cedula: str,
    nombre: str,
    telefono: str | None,
    email: str | None,
    fecha_hora: datetime,
    personas: int,
    id_tipo_reserva: int,
    rol: str = "consulta",
) -> dict:
    """Llama a fn_reservar_como_cliente. Devuelve {'id_reserva', 'numero_mesa'}."""
    sql = """
        SELECT out_id_reserva, out_numero_mesa
        FROM fn_reservar_como_cliente(?, ?, ?, ?, CAST(? AS TIMESTAMP), ?, ?)
    """
    try:
        with obtener_cursor(rol=rol, autocommit=False) as (conn, cur):
            cur.execute(
                sql,
                (cedula, nombre, telefono, email, fecha_hora.strftime("%Y-%m-%d %H:%M:%S"), personas, id_tipo_reserva),
            )
            fila = cur.fetchone()
            conn.commit()
            return {"id_reserva": fila[0], "numero_mesa": fila[1]}
    except pyodbc.Error as exc:
        raise traducir_error_pg(exc) from exc
