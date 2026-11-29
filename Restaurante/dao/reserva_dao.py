"""
DAO transaccional de reservas + mesas y regla de negocio de la Seccion B.2 (Requisito 9).

Cumple:
  - Regla que el esquema no alcanza a vigilar (Seccion B.2 del Avance 2):
      1) cantidad_personas de una reserva <= capacidad_mesa de la mesa.
      2) Dos reservas activas (no canceladas) de la misma mesa no pueden
         solaparse en el tiempo, usando duracion_horas de TipoReserva.
  - Transaccion que toca dos tablas (Reserva y Mesa) con autocommit=False:
      * Paso 1: INSERT INTO Reserva (...)
      * Paso 2: UPDATE Mesa SET id_estado_mesa = ...
      * COMMIT si ambos pasos salen bien; ROLLBACK si algo falla a la mitad.
  - Modo de demostracion "forzar_fallo=True": despues de insertar la reserva en el Paso 1,
    el Paso 2 intenta asignar un id_estado_mesa inexistente (9999), provocando una
    violacion real de llave foranea en PostgreSQL que dispara el ROLLBACK y deja
    los conteos intactos (nada queda a medias).
"""

import pyodbc
from config.conexion import obtener_cursor
from dao.errores_pg import ErrorNegocioBD, traducir_error_pg


ESTADO_MESA_INVALIDO_FALLO = 9999


def _obtener_id_estado(cur, tabla: str, col_id: str, col_nombre: str, nombre: str) -> int:
    """Obtiene el id de un estado de catalogo por su nombre exacto."""
    cur.execute(
        f"SELECT {col_id} FROM {tabla} WHERE {col_nombre} = ?",
        (nombre,),
    )
    fila = cur.fetchone()
    if not fila:
        raise ErrorNegocioBD(
            "REGLA_NEGOCIO",
            f"No existe el estado '{nombre}' en el catalogo {tabla}.",
        )
    return fila[0]


def listar_reservas(rol: str = "operacion") -> list[dict]:
    """Lista las reservas registradas junto con cliente, mesa, tipo y estado."""
    sql = """
        SELECT r.id_reserva,
               r.fecha_hora_inicio,
               r.cantidad_personas,
               c.cedula_cliente,
               c.nombre_cliente,
               m.numero_mesa,
               m.capacidad_mesa,
               t.nombre_tipo,
               t.duracion_horas,
               er.nombre_estado_reserva
        FROM Reserva r
        JOIN Cliente       c  ON c.cedula_cliente    = r.cedula_cliente
        JOIN Mesa          m  ON m.id_mesa           = r.id_mesa
        JOIN TipoReserva   t  ON t.id_tipo_reserva   = r.id_tipo_reserva
        JOIN EstadoReserva er ON er.id_estado_reserva = r.id_estado_reserva
        ORDER BY r.fecha_hora_inicio DESC, r.id_reserva DESC
    """
    try:
        with obtener_cursor(rol=rol, autocommit=True) as (_, cur):
            cur.execute(sql)
            columnas = [desc[0] for desc in cur.description]
            return [dict(zip(columnas, fila)) for fila in cur.fetchall()]
    except pyodbc.Error as exc:
        raise traducir_error_pg(exc) from exc


def listar_catalogos_reserva(rol: str = "operacion") -> dict:
    """Obtiene clientes, mesas (con capacidad y estado actual) y tipos de reserva."""
    sql_clientes = """
        SELECT cedula_cliente, nombre_cliente
        FROM Cliente
        ORDER BY cedula_cliente ASC
    """
    sql_mesas = """
        SELECT m.id_mesa, m.numero_mesa, m.capacidad_mesa,
               m.id_estado_mesa, em.nombre_estado_mesa
        FROM Mesa m
        JOIN EstadoMesa em ON em.id_estado_mesa = m.id_estado_mesa
        ORDER BY m.numero_mesa ASC
    """
    sql_tipos = """
        SELECT id_tipo_reserva, nombre_tipo, duracion_horas, costo_adicional
        FROM TipoReserva
        ORDER BY id_tipo_reserva ASC
    """
    try:
        with obtener_cursor(rol=rol, autocommit=True) as (_, cur):
            cur.execute(sql_clientes)
            clientes = [{"cedula": f[0], "nombre": f[1]} for f in cur.fetchall()]

            cur.execute(sql_mesas)
            mesas = [
                {
                    "id_mesa": f[0],
                    "numero_mesa": f[1],
                    "capacidad_mesa": f[2],
                    "id_estado_mesa": f[3],
                    "nombre_estado_mesa": f[4],
                }
                for f in cur.fetchall()
            ]

            cur.execute(sql_tipos)
            tipos = [
                {
                    "id_tipo_reserva": f[0],
                    "nombre_tipo": f[1],
                    "duracion_horas": f[2],
                    "costo_adicional": f[3],
                }
                for f in cur.fetchall()
            ]
            return {"clientes": clientes, "mesas": mesas, "tipos": tipos}
    except pyodbc.Error as exc:
        raise traducir_error_pg(exc) from exc


def _leer_estado_control(cur, id_mesa: int) -> dict:
    """Lee total de reservas y estado actual de la mesa para comparar ANTES y DESPUES."""
    cur.execute("SELECT COUNT(*) FROM Reserva")
    total_reservas = cur.fetchone()[0]

    cur.execute(
        """
        SELECT m.numero_mesa, m.capacidad_mesa, em.nombre_estado_mesa
        FROM Mesa m
        JOIN EstadoMesa em ON em.id_estado_mesa = m.id_estado_mesa
        WHERE m.id_mesa = ?
        """,
        (id_mesa,),
    )
    fila_mesa = cur.fetchone()
    if not fila_mesa:
        return {
            "total_reservas": total_reservas,
            "numero_mesa": None,
            "capacidad_mesa": None,
            "estado_mesa": None,
        }
    return {
        "total_reservas": total_reservas,
        "numero_mesa": fila_mesa[0],
        "capacidad_mesa": fila_mesa[1],
        "estado_mesa": fila_mesa[2],
    }




def registrar_reserva_transaccion(
    cedula_cliente: str,
    id_mesa: int,
    id_tipo_reserva: int,
    fecha_hora_inicio: str,
    cantidad_personas: int,
    forzar_fallo: bool = False,
    rol: str = "operacion",
) -> dict:

    """
    Ejecuta en una sola transaccion:
      0) Bloquea la mesa para evitar reservas simultaneas.
      1) Valida capacidad y no solapamiento.
      2) INSERT INTO Reserva.
      3) UPDATE Mesa SET id_estado_mesa = 3.
      4) COMMIT si todo sale bien; ROLLBACK si algo falla.
    """

    sql_bloquear_mesa = """
        SELECT id_mesa
        FROM Mesa
        WHERE id_mesa = ?
        FOR UPDATE
    """

    sql_tipo = """
        SELECT nombre_tipo, duracion_horas
        FROM TipoReserva
        WHERE id_tipo_reserva = ?
    """

    sql_solapamiento = """
        SELECT r.id_reserva,
               r.fecha_hora_inicio,
               t.nombre_tipo,
               t.duracion_horas
        FROM Reserva r
        JOIN TipoReserva t
            ON t.id_tipo_reserva = r.id_tipo_reserva
        WHERE r.id_mesa = ?
          AND r.id_estado_reserva <> ?
          AND r.fecha_hora_inicio <
              CAST(? AS TIMESTAMP) +
              CAST(? AS NUMERIC) * INTERVAL '1 hour'
          AND CAST(? AS TIMESTAMP) <
              r.fecha_hora_inicio +
              t.duracion_horas * INTERVAL '1 hour'
        ORDER BY r.fecha_hora_inicio ASC
        LIMIT 1
    """

    sql_insert_reserva = """
        INSERT INTO Reserva (
            fecha_hora_inicio,
            cantidad_personas,
            cedula_cliente,
            id_mesa,
            id_tipo_reserva,
            id_estado_reserva
        )
        VALUES (
            CAST(? AS TIMESTAMP), ?, ?, ?, ?, ?
        )
    """

    sql_update_mesa = """
        UPDATE Mesa
        SET id_estado_mesa = ?
        WHERE id_mesa = ?
    """

    try:
        with obtener_cursor(rol=rol, autocommit=False) as (conn, cur):

            # --------------------------------------------------
            # PASO 0: BLOQUEAR LA MESA
            # --------------------------------------------------
            cur.execute(sql_bloquear_mesa, (id_mesa,))
            mesa_bloqueada = cur.fetchone()

            antes = _leer_estado_control(cur, id_mesa)

            if not mesa_bloqueada or antes["numero_mesa"] is None:
                raise ErrorNegocioBD(
                    "FOREIGN_KEY",
                    "La mesa seleccionada no existe.",
                    sqlstate="23503"
                )

            # --------------------------------------------------
            # VALIDAR CANTIDAD DE PERSONAS
            # --------------------------------------------------
            if cantidad_personas <= 0:
                raise ErrorNegocioBD(
                    "CHECK",
                    "La cantidad de personas debe ser mayor que cero.",
                    sqlstate="23514"
                )

            if cantidad_personas > antes["capacidad_mesa"]:
                raise ErrorNegocioBD(
                    "REGLA_NEGOCIO",
                    f"La mesa {antes['numero_mesa']} tiene capacidad "
                    f"para {antes['capacidad_mesa']} personas."
                )

            # --------------------------------------------------
            # OBTENER DURACION DEL TIPO DE RESERVA
            # --------------------------------------------------
            cur.execute(sql_tipo, (id_tipo_reserva,))
            fila_tipo = cur.fetchone()

            if not fila_tipo:
                raise ErrorNegocioBD(
                    "FOREIGN_KEY",
                    "El tipo de reserva seleccionado no existe.",
                    sqlstate="23503"
                )

            nombre_tipo, duracion_horas = fila_tipo[0], fila_tipo[1]

            # --------------------------------------------------
            # OBTENER IDS DE ESTADOS POR NOMBRE
            # --------------------------------------------------
            id_estado_reserva_pendiente = _obtener_id_estado(
                cur, "EstadoReserva", "id_estado_reserva", "nombre_estado_reserva", "Pendiente"
            )
            id_estado_reserva_cancelada = _obtener_id_estado(
                cur, "EstadoReserva", "id_estado_reserva", "nombre_estado_reserva", "Cancelada"
            )
            id_estado_mesa_reservada = _obtener_id_estado(
                cur, "EstadoMesa", "id_estado_mesa", "nombre_estado_mesa", "Reservada"
            )

            # --------------------------------------------------
            # VALIDAR SOLAPAMIENTO
            # --------------------------------------------------
            cur.execute(
                sql_solapamiento,
                (
                    id_mesa,
                    id_estado_reserva_cancelada,
                    fecha_hora_inicio,
                    duracion_horas,
                    fecha_hora_inicio,
                ),
            )

            conflicto = cur.fetchone()

            if conflicto:
                raise ErrorNegocioBD(
                    "REGLA_NEGOCIO",
                    f"La mesa {antes['numero_mesa']} ya tiene la "
                    f"reserva #{conflicto[0]} ({conflicto[2]}, "
                    f"{conflicto[3]} h) iniciando el {conflicto[1]}. "
                    f"El horario solicitado se cruza con esa reserva."
                )

            # --------------------------------------------------
            # PASO 1: INSERTAR RESERVA
            # --------------------------------------------------
            cur.execute(
                sql_insert_reserva,
                (
                    fecha_hora_inicio,
                    cantidad_personas,
                    cedula_cliente,
                    id_mesa,
                    id_tipo_reserva,
                    id_estado_reserva_pendiente,
                ),
            )

            filas_reserva = cur.rowcount

            # --------------------------------------------------
            # PASO 2: ACTUALIZAR MESA
            # --------------------------------------------------
            estado_destino = (
                ESTADO_MESA_INVALIDO_FALLO
                if forzar_fallo
                else id_estado_mesa_reservada
            )

            try:
                cur.execute(
                    sql_update_mesa,
                    (estado_destino, id_mesa)
                )

                filas_mesa = cur.rowcount

            except pyodbc.Error as exc_paso2:

                conn.rollback()

                despues_rollback = _leer_estado_control(cur, id_mesa)
                error_traducido = traducir_error_pg(exc_paso2)

                return {
                    "resultado": "ROLLBACK",
                    "mensaje": (
                        f"Paso 1 ejecutado (INSERT en Reserva: "
                        f"{filas_reserva} fila), pero el Paso 2 "
                        f"(UPDATE en Mesa) fallo: {error_traducido}. "
                        "Se ejecuto ROLLBACK: la reserva se deshizo."
                    ),
                    "filas_reserva": filas_reserva,
                    "filas_mesa": 0,
                    "nombre_tipo": nombre_tipo,
                    "duracion_horas": duracion_horas,
                    "antes": antes,
                    "despues": despues_rollback,
                }

            # --------------------------------------------------
            # PASO 3: CONFIRMAR TRANSACCION
            # --------------------------------------------------
            conn.commit()

            despues_commit = _leer_estado_control(cur, id_mesa)

            return {
                "resultado": "COMMIT",
                "mensaje": (
                    f"Transaccion confirmada: se inserto "
                    f"{filas_reserva} reserva ({nombre_tipo}, "
                    f"{duracion_horas} h) y se actualizo "
                    f"{filas_mesa} mesa."
                ),
                "filas_reserva": filas_reserva,
                "filas_mesa": filas_mesa,
                "nombre_tipo": nombre_tipo,
                "duracion_horas": duracion_horas,
                "antes": antes,
                "despues": despues_commit,
            }

    except pyodbc.Error as exc:
        raise traducir_error_pg(exc) from exc
