"""
DAO transaccional de reservas + mesas y regla de negocio de la Seccion B.2 (Requisito 9).

Cumple:
  - Regla que el esquema no alcanza a vigilar (Seccion B.2 del Avance 2):
      1) Si la reserva es para HOY, la mesa debe estar Disponible o Reservada
         (no Ocupada, Fuera de servicio ni En limpieza). Si es para un dia
         posterior, el estado actual de la mesa no cuenta.
      2) cantidad_personas de una reserva <= capacidad_mesa de la mesa.
      3) La reserva y su duracion deben terminar a mas tardar a las 22:00.
      4) Dos reservas Pendientes/Confirmadas de la misma mesa no pueden
         solaparse en el tiempo, usando duracion_horas de TipoReserva.
  - Transaccion que toca dos tablas (Reserva y Mesa) con autocommit=False:
      * Paso 1: INSERT INTO Reserva (...)
      * Paso 2: UPDATE Mesa SET id_estado_mesa = ... (solo si la reserva es para hoy;
        con forzar_fallo=True siempre se intenta, para mostrar el ROLLBACK)
      * COMMIT si ambos pasos salen bien; ROLLBACK si algo falla a la mitad.
  - Modo de demostracion "forzar_fallo=True": despues de insertar la reserva en el Paso 1,
    el Paso 2 intenta asignar un id_estado_mesa inexistente (9999), provocando una
    violacion real de llave foranea en PostgreSQL que dispara el ROLLBACK y deja
    los conteos intactos (nada queda a medias).
"""

from datetime import datetime, time, timedelta

import pyodbc
from config.conexion import obtener_cursor
from dao.errores_pg import ErrorNegocioBD, traducir_error_pg


ESTADO_MESA_INVALIDO_FALLO = 9999
HORA_CIERRE_RESTAURANTE = time(22, 0)
ESTADOS_MESA_RESERVABLES = {"disponible", "reservada"}
ESTADOS_RESERVA_ACTIVOS = ("Pendiente", "Confirmada")


def _mesa_es_reservable(nombre_estado: str) -> bool:
    """Solo admite mesas Disponibles o Reservadas (con horario libre)."""
    return str(nombre_estado or "").strip().casefold() in ESTADOS_MESA_RESERVABLES


def _validar_horario_servicio(fecha_hora_inicio: str, duracion_horas) -> tuple[datetime, datetime]:
    """Valida que la reserva y su duracion completa quepan antes del cierre (22:00)."""
    try:
        inicio = datetime.fromisoformat(str(fecha_hora_inicio).strip().replace(" ", "T", 1))
    except (TypeError, ValueError) as exc:
        raise ErrorNegocioBD(
            "REGLA_NEGOCIO",
            "La fecha y hora de la reserva no tienen un formato valido. Seleccione nuevamente el horario.",
        ) from exc

    if inicio.tzinfo is not None:
        raise ErrorNegocioBD(
            "REGLA_NEGOCIO",
            "La fecha de la reserva debe corresponder a la hora local del restaurante.",
        )

    fin = inicio + timedelta(hours=float(duracion_horas))

    excede_cierre = (
        inicio.time() >= HORA_CIERRE_RESTAURANTE
        or fin.date() != inicio.date()
        or fin.time() > HORA_CIERRE_RESTAURANTE
    )
    if excede_cierre:
        raise ErrorNegocioBD(
            "REGLA_NEGOCIO",
            f"El restaurante cierra a las {HORA_CIERRE_RESTAURANTE.strftime('%H:%M')}. "
            f"La reserva debe comenzar antes del cierre y terminar a mas tardar a las "
            f"{HORA_CIERRE_RESTAURANTE.strftime('%H:%M')}. "
            f"Con una duracion de {duracion_horas} hora(s), el horario solicitado no es valido.",
        )

    return inicio, fin


# Sentencias fijas (sin identificadores armados dinamicamente): solo el nombre viaja como parametro.
_SQL_ID_ESTADO_RESERVA = "SELECT id_estado_reserva FROM EstadoReserva WHERE nombre_estado_reserva = ?"
_SQL_ID_ESTADO_MESA = "SELECT id_estado_mesa FROM EstadoMesa WHERE nombre_estado_mesa = ?"


def _obtener_id_estado(cur, sql_fija: str, nombre: str) -> int:
    """Obtiene el id de un estado de catalogo por su nombre exacto."""
    cur.execute(sql_fija, (nombre,))
    fila = cur.fetchone()
    if not fila:
        raise ErrorNegocioBD(
            "REGLA_NEGOCIO",
            f"No existe el estado '{nombre}' en el catalogo.",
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
                    "reservable": _mesa_es_reservable(f[4]),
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
      1) Valida estado de la mesa, capacidad, horario de cierre y no solapamiento.
      2) INSERT INTO Reserva.
      3) UPDATE Mesa SET id_estado_mesa = Reservada (solo si la reserva es para hoy).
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
        JOIN EstadoReserva er
            ON er.id_estado_reserva = r.id_estado_reserva
        WHERE r.id_mesa = ?
          AND er.nombre_estado_reserva IN (?, ?)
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

    # "Hoy" se mide en hora de Bogota (el servidor de Neon trabaja en UTC).
    sql_es_hoy = """
        SELECT CAST(CAST(? AS TIMESTAMP) AS DATE) <= (NOW() AT TIME ZONE 'America/Bogota')::date
    """

    sql_update_mesa = """
        UPDATE Mesa
        SET id_estado_mesa = ?
        WHERE id_mesa = ?
    """

    try:
        with obtener_cursor(rol=rol, autocommit=False) as (conn, cur):

            # --------------------------------------------------
            # PASO 0: ADQUIRIR BLOQUEO LOGICO Y LUEGO BLOQUEAR LA MESA
            # El mismo orden lo utiliza el trigger de PostgreSQL; evita carreras
            # entre la aplicacion y clientes que inserten directamente en Reserva.
            # --------------------------------------------------
            cur.execute("SELECT pg_advisory_xact_lock(53001, ?)", (id_mesa,))
            cur.execute(sql_bloquear_mesa, (id_mesa,))
            mesa_bloqueada = cur.fetchone()

            antes = _leer_estado_control(cur, id_mesa)

            if not mesa_bloqueada or antes["numero_mesa"] is None:
                raise ErrorNegocioBD(
                    "FOREIGN_KEY",
                    "La mesa seleccionada no existe.",
                    sqlstate="23503"
                )

            # El estado de la mesa describe el momento actual: solo bloquea reservas de hoy.
            cur.execute(sql_es_hoy, (fecha_hora_inicio,))
            reserva_es_hoy = bool(cur.fetchone()[0])

            estado_actual = str(antes["estado_mesa"] or "").strip()
            if reserva_es_hoy and not _mesa_es_reservable(estado_actual):
                raise ErrorNegocioBD(
                    "REGLA_NEGOCIO",
                    f"La mesa {antes['numero_mesa']} no se puede reservar hoy porque su estado actual es "
                    f"'{estado_actual}'. Para hoy solo se permiten mesas 'Disponible' o 'Reservada'; "
                    "para otra fecha no importa el estado actual.",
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
            # VALIDAR HORARIO DE OPERACION (CIERRE A LAS 22:00)
            # --------------------------------------------------
            _validar_horario_servicio(
                fecha_hora_inicio,
                duracion_horas,
            )

            # --------------------------------------------------
            # OBTENER IDS DE ESTADOS POR NOMBRE
            # --------------------------------------------------
            id_estado_reserva_pendiente = _obtener_id_estado(
                cur, _SQL_ID_ESTADO_RESERVA, "Pendiente"
            )
            id_estado_mesa_reservada = _obtener_id_estado(
                cur, _SQL_ID_ESTADO_MESA, "Reservada"
            )

            # --------------------------------------------------
            # VALIDAR SOLAPAMIENTO
            # --------------------------------------------------
            cur.execute(
                sql_solapamiento,
                (
                    id_mesa,
                    ESTADOS_RESERVA_ACTIVOS[0],
                    ESTADOS_RESERVA_ACTIVOS[1],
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
                if reserva_es_hoy or forzar_fallo:
                    cur.execute(
                        sql_update_mesa,
                        (estado_destino, id_mesa)
                    )
                    filas_mesa = cur.rowcount
                else:
                    # Reserva para otro dia: la mesa sigue libre hoy, no se marca Reservada.
                    filas_mesa = 0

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
                    + ("" if filas_mesa else
                       " La reserva es para otro dia, asi que la mesa no se marco como Reservada hoy.")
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


def listar_reservas_cliente(cedula_cliente: str, rol: str = "consulta") -> list[dict]:
    """Reservas de UN cliente (rol Cliente). Lee solo v_reserva_publica y filtra por cedula.

    No hay login: la cedula es el filtro. El usuario de base de datos es compartido, asi que el
    filtro lo aplica la aplicacion con un parametro (nunca concatenando texto), y la vista no
    expone telefono, email ni datos de otros clientes.
    """
    sql = """
        SELECT id_reserva, fecha_hora_inicio, fecha_hora_fin, cantidad_personas,
               numero_mesa, nombre_tipo, nombre_estado_reserva
        FROM v_reserva_publica
        WHERE cedula_cliente = ?
        ORDER BY fecha_hora_inicio DESC
    """
    try:
        with obtener_cursor(rol=rol, autocommit=True) as (_, cur):
            cur.execute(sql, (str(cedula_cliente).strip(),))
            columnas = [desc[0] for desc in cur.description]
            return [dict(zip(columnas, fila)) for fila in cur.fetchall()]
    except pyodbc.Error as exc:
        raise traducir_error_pg(exc) from exc