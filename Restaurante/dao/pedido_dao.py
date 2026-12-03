"""
DAO de pedidos (rol Mesero / Administrador): tomar pedidos desde la aplicacion.

Flujo: crear pedido (Pendiente, mesa pasa a Ocupada) -> agregar lineas de plato con su
personalizacion (AGREGAR / QUITAR ingrediente) -> la cocina lo pasa a 'En preparacion' (ahi un
trigger descuenta el inventario) -> el mesero lo cobra en Facturas.

Los precios se copian al vender (precio_unitario y precio_ajuste son "fotos" historicas):
  precio_ajuste = Ingrediente.precio_adicional * cantidad_adicional / porcion_adicional
"""

from decimal import Decimal, ROUND_HALF_UP

import pyodbc
from config.conexion import obtener_cursor
from dao.errores_pg import ErrorNegocioBD, traducir_error_pg


def _regla(mensaje: str) -> ErrorNegocioBD:
    return ErrorNegocioBD("REGLA_NEGOCIO", mensaje)


def listar_pedidos(rol: str = "mesero", limite: int = 30) -> list[dict]:
    sql = """
        SELECT id_pedido, fecha_creacion, numero_mesa, nombre_estado_pedido,
               mesero, nombre_cliente, total_pedido
        FROM v_pedido_publico
        ORDER BY id_pedido DESC
        LIMIT ?
    """
    try:
        with obtener_cursor(rol=rol, autocommit=True) as (_, cur):
            cur.execute(sql, (limite,))
            return [
                {"id_pedido": f[0], "fecha": f[1], "mesa": f[2], "estado": f[3],
                 "mesero": f[4], "cliente": f[5], "total": f[6]}
                for f in cur.fetchall()
            ]
    except pyodbc.Error as exc:
        raise traducir_error_pg(exc) from exc


def datos_formulario(rol: str = "mesero") -> dict:
    """Listas para los desplegables de 'nuevo pedido' y 'agregar plato'."""
    try:
        with obtener_cursor(rol=rol, autocommit=True) as (_, cur):
            cur.execute(
                """SELECT m.id_mesa, m.numero_mesa, m.capacidad_mesa, em.nombre_estado_mesa
                   FROM Mesa m JOIN EstadoMesa em ON em.id_estado_mesa = m.id_estado_mesa
                   WHERE em.nombre_estado_mesa <> 'Fuera de servicio'
                   ORDER BY m.numero_mesa"""
            )
            mesas = [{"id": f[0], "numero": f[1], "capacidad": f[2], "estado": f[3]} for f in cur.fetchall()]
            cur.execute("SELECT cedula_cliente, nombre_cliente FROM Cliente ORDER BY nombre_cliente")
            clientes = [{"cedula": f[0], "nombre": f[1]} for f in cur.fetchall()]
            cur.execute("SELECT cedula, nombre_empleado FROM Empleado ORDER BY nombre_empleado")
            empleados = [{"cedula": f[0], "nombre": f[1]} for f in cur.fetchall()]
            cur.execute(
                """SELECT p.id_plato, p.nombre_plato, p.precio_base, p.es_personalizable
                   FROM Plato p JOIN EstadoPlato ep ON ep.id_estado_plato = p.id_estado_plato
                   WHERE ep.nombre_estado_plato IN ('Disponible', 'De temporada')
                   ORDER BY p.nombre_plato"""
            )
            platos = [{"id": f[0], "nombre": f[1], "precio": f[2], "personalizable": f[3]} for f in cur.fetchall()]
            cur.execute(
                """SELECT id_ingrediente, nombre_ingrediente, unidad_medida, porcion_adicional, precio_adicional
                   FROM Ingrediente ORDER BY nombre_ingrediente"""
            )
            ingredientes = [
                {"id": f[0], "nombre": f[1], "unidad": f[2], "porcion": f[3], "precio": f[4]}
                for f in cur.fetchall()
            ]
            cur.execute("SELECT id_plato, id_ingrediente FROM Receta")
            receta: dict[int, list[int]] = {}
            for f in cur.fetchall():
                receta.setdefault(f[0], []).append(f[1])
            return {"mesas": mesas, "clientes": clientes, "empleados": empleados,
                    "platos": platos, "ingredientes": ingredientes, "receta": receta}
    except pyodbc.Error as exc:
        raise traducir_error_pg(exc) from exc


# Reglas del caso de negocio que el esquema no vigila (Avance 2, seccion B.2); las valida la aplicacion.
_SQL_MESAS_NO_OCUPADAS = """SELECT COUNT(*) FROM Mesa m
       JOIN EstadoMesa em ON em.id_estado_mesa = m.id_estado_mesa
       WHERE em.nombre_estado_mesa NOT IN ('Ocupada', 'Fuera de servicio')"""

# Mesa ya sentada: tiene un pedido activo (no pagado ni cancelado). Esa mesa puede seguir pidiendo.
_SQL_MESA_YA_SENTADA = """SELECT COUNT(*) FROM Pedido p
       JOIN EstadoPedido ep ON ep.id_estado_pedido = p.id_estado_pedido
       WHERE p.id_mesa = ?
         AND ep.nombre_estado_pedido NOT IN ('Pagado', 'Cancelado')"""

_SQL_RESERVA_PROXIMA = """SELECT r.id_reserva, r.fecha_hora_inicio
       FROM Reserva r
       JOIN TipoReserva tr   ON tr.id_tipo_reserva = r.id_tipo_reserva
       JOIN EstadoReserva er ON er.id_estado_reserva = r.id_estado_reserva
       WHERE r.id_mesa = ?
         AND er.nombre_estado_reserva IN ('Pendiente', 'Confirmada')
         AND r.cedula_cliente <> ?
         AND r.fecha_hora_inicio < date_trunc('minute', NOW() AT TIME ZONE 'America/Bogota') + INTERVAL '2 hours'
         AND r.fecha_hora_inicio + tr.duracion_horas * INTERVAL '1 hour' > (NOW() AT TIME ZONE 'America/Bogota')
       ORDER BY r.fecha_hora_inicio LIMIT 1"""


def crear_pedido(id_mesa: int, cedula_cliente: str, cedula_empleado: str, rol: str = "mesero") -> int:
    """Crea el pedido en estado Pendiente y marca la mesa como Ocupada (una sola transaccion)."""
    try:
        with obtener_cursor(rol=rol, autocommit=False) as (conn, cur):
            cur.execute(
                """SELECT em.nombre_estado_mesa FROM Mesa m
                   JOIN EstadoMesa em ON em.id_estado_mesa = m.id_estado_mesa
                   WHERE m.id_mesa = ?""",
                (id_mesa,),
            )
            fila = cur.fetchone()
            if fila is None:
                raise _regla("La mesa seleccionada no existe.")
            if fila[0] == "Fuera de servicio":
                raise _regla("Esa mesa esta fuera de servicio y no puede recibir pedidos.")
            # Regla del caso: no sentar clientes si todas las mesas estan ocupadas. Una mesa que ya
            # esta sentada (tiene un pedido activo) SI puede seguir pidiendo; el bloqueo es solo
            # para sentar a alguien nuevo en una mesa sin pedido activo.
            cur.execute(_SQL_MESAS_NO_OCUPADAS)
            if cur.fetchone()[0] == 0:
                cur.execute(_SQL_MESA_YA_SENTADA, (id_mesa,))
                if cur.fetchone()[0] == 0:
                    raise _regla("Todas las mesas estan ocupadas: por ahora no se pueden sentar mas clientes.")
            # Regla del caso: una mesa reservada no se ocupa durante las 2 horas previas a la
            # reserva (salvo que el pedido sea del mismo cliente que reservo).
            cur.execute(_SQL_RESERVA_PROXIMA, (id_mesa, cedula_cliente))
            reserva = cur.fetchone()
            if reserva is not None:
                raise _regla(
                    f"La mesa tiene la reserva #{reserva[0]} de otro cliente que inicia a las "
                    f"{reserva[1]:%H:%M} (en menos de 2 horas). Elige otra mesa o espera."
                )
            cur.execute(
                """INSERT INTO Pedido (cedula_empleado, id_mesa, cedula_cliente, id_estado_pedido)
                   VALUES (?, ?, ?, (SELECT id_estado_pedido FROM EstadoPedido WHERE nombre_estado_pedido = 'Pendiente'))
                   RETURNING id_pedido""",
                (cedula_empleado, id_mesa, cedula_cliente),
            )
            id_pedido = cur.fetchone()[0]
            cur.execute(
                """UPDATE Mesa SET id_estado_mesa =
                       (SELECT id_estado_mesa FROM EstadoMesa WHERE nombre_estado_mesa = 'Ocupada')
                   WHERE id_mesa = ?""",
                (id_mesa,),
            )
            conn.commit()
            return id_pedido
    except pyodbc.Error as exc:
        raise traducir_error_pg(exc) from exc


def obtener_pedido(id_pedido: int, rol: str = "mesero") -> dict | None:
    """Cabecera, lineas y personalizaciones del pedido (con total)."""
    try:
        with obtener_cursor(rol=rol, autocommit=True) as (_, cur):
            cur.execute(
                """SELECT id_pedido, fecha_creacion, numero_mesa, nombre_estado_pedido,
                          mesero, nombre_cliente, total_pedido
                   FROM v_pedido_publico WHERE id_pedido = ?""",
                (id_pedido,),
            )
            f = cur.fetchone()
            if f is None:
                return None
            pedido = {"id_pedido": f[0], "fecha": f[1], "mesa": f[2], "estado": f[3],
                      "mesero": f[4], "cliente": f[5], "total": f[6], "lineas": []}
            cur.execute(
                """SELECT d.id_detalle, pl.nombre_plato, d.cantidad_detallepedido,
                          d.precio_unitario, d.observaciones
                   FROM DetallePedido d JOIN Plato pl ON pl.id_plato = d.id_plato
                   WHERE d.id_pedido = ? ORDER BY d.id_detalle""",
                (id_pedido,),
            )
            lineas = {}
            for r in cur.fetchall():
                lineas[r[0]] = {"id_detalle": r[0], "plato": r[1], "cantidad": r[2],
                                "precio": r[3], "observaciones": r[4], "extras": []}
            if lineas:
                cur.execute(
                    """SELECT pd.id_detalle, i.nombre_ingrediente, pd.tipo_accion,
                              pd.cantidad_adicional, i.unidad_medida, pd.precio_ajuste
                       FROM PersonalizacionDetalle pd
                       JOIN Ingrediente i ON i.id_ingrediente = pd.id_ingrediente
                       JOIN DetallePedido d ON d.id_detalle = pd.id_detalle
                       WHERE d.id_pedido = ? ORDER BY pd.id_personalizacion""",
                    (id_pedido,),
                )
                for r in cur.fetchall():
                    lineas[r[0]]["extras"].append(
                        {"ingrediente": r[1], "accion": r[2], "cantidad": r[3],
                         "unidad": r[4], "ajuste": r[5]}
                    )
            pedido["lineas"] = list(lineas.values())
            return pedido
    except pyodbc.Error as exc:
        raise traducir_error_pg(exc) from exc


def agregar_linea(
    id_pedido: int,
    id_plato: int,
    cantidad: int,
    observaciones: str | None,
    id_ingrediente: int | None,
    accion: str | None,
    cantidad_extra: Decimal | None,
    rol: str = "mesero",
) -> int:
    """Agrega un plato al pedido (y, opcionalmente, una personalizacion). Devuelve id_detalle."""
    if cantidad < 1:
        raise _regla("La cantidad debe ser al menos 1.")
    if id_ingrediente and accion not in ("AGREGAR", "QUITAR"):
        raise _regla("Indique si el ingrediente se agrega o se quita.")
    if id_ingrediente and accion == "AGREGAR" and (cantidad_extra is None or cantidad_extra <= 0):
        raise _regla("La cantidad extra del ingrediente debe ser mayor que cero.")

    try:
        with obtener_cursor(rol=rol, autocommit=False) as (conn, cur):
            # Bloquea el pedido: no se le agregan platos si la cocina ya lo tomo.
            cur.execute(
                """SELECT ep.nombre_estado_pedido FROM Pedido p
                   JOIN EstadoPedido ep ON ep.id_estado_pedido = p.id_estado_pedido
                   WHERE p.id_pedido = ? FOR UPDATE OF p""",
                (id_pedido,),
            )
            fila = cur.fetchone()
            if fila is None:
                raise _regla(f"El pedido #{id_pedido} no existe.")
            if fila[0] != "Pendiente":
                raise _regla(
                    f"El pedido #{id_pedido} esta '{fila[0]}': solo se agregan platos a pedidos Pendientes "
                    "(la cocina ya descuenta inventario al empezar a prepararlo)."
                )

            cur.execute(
                """SELECT p.precio_base, p.es_personalizable, ep.nombre_estado_plato
                   FROM Plato p JOIN EstadoPlato ep ON ep.id_estado_plato = p.id_estado_plato
                   WHERE p.id_plato = ?""",
                (id_plato,),
            )
            pl = cur.fetchone()
            if pl is None:
                raise _regla("El plato seleccionado no existe.")
            if pl[2] not in ("Disponible", "De temporada"):
                raise _regla(f"El plato no se puede vender: esta '{pl[2]}'.")
            if id_ingrediente and not pl[1]:
                raise _regla("Ese plato no admite personalizacion.")

            # Stock: la base responde solo el NOMBRE de lo que no alcanza (el mesero no ve inventario).
            cur.execute(
                "SELECT fn_ingredientes_faltantes(?, ?, ?, ?, ?)",
                (id_plato, cantidad, id_ingrediente or None, accion if id_ingrediente else None,
                 cantidad_extra if id_ingrediente and accion == "AGREGAR" else None),
            )
            faltantes = cur.fetchone()[0]
            if faltantes:
                raise _regla(
                    f"No hay suficiente {faltantes} para preparar este plato. Ofrezca otro plato o cambie la personalizacion."
                )

            cur.execute(
                """INSERT INTO DetallePedido (id_pedido, id_plato, cantidad_detallepedido, precio_unitario, observaciones)
                   VALUES (?, ?, ?, ?, ?) RETURNING id_detalle""",
                (id_pedido, id_plato, cantidad, pl[0], (observaciones or "").strip() or None),
            )
            id_detalle = cur.fetchone()[0]

            if id_ingrediente:
                cur.execute(
                    "SELECT precio_adicional, porcion_adicional FROM Ingrediente WHERE id_ingrediente = ?",
                    (id_ingrediente,),
                )
                ing = cur.fetchone()
                if ing is None:
                    raise _regla("El ingrediente seleccionado no existe.")
                if accion == "AGREGAR":
                    ajuste = (Decimal(ing[0]) * Decimal(cantidad_extra) / Decimal(ing[1])).quantize(
                        Decimal("0.01"), rounding=ROUND_HALF_UP
                    )
                    cant = cantidad_extra
                else:
                    ajuste, cant = Decimal("0.00"), None
                cur.execute(
                    """INSERT INTO PersonalizacionDetalle
                           (id_detalle, id_ingrediente, tipo_accion, cantidad_adicional, precio_ajuste)
                       VALUES (?, ?, ?, ?, ?)""",
                    (id_detalle, id_ingrediente, accion, cant, ajuste),
                )
            conn.commit()
            return id_detalle
    except pyodbc.Error as exc:
        raise traducir_error_pg(exc) from exc


def cancelar_pedido(id_pedido: int, rol: str = "mesero") -> None:
    """Cancela un pedido Pendiente y libera la mesa si no le quedan pedidos activos."""
    try:
        with obtener_cursor(rol=rol, autocommit=False) as (conn, cur):
            cur.execute("SELECT id_mesa FROM Pedido WHERE id_pedido = ?", (id_pedido,))
            fila = cur.fetchone()
            cur.execute(
                """UPDATE Pedido SET id_estado_pedido =
                       (SELECT id_estado_pedido FROM EstadoPedido WHERE nombre_estado_pedido = 'Cancelado')
                   WHERE id_pedido = ?
                     AND id_estado_pedido =
                       (SELECT id_estado_pedido FROM EstadoPedido WHERE nombre_estado_pedido = 'Pendiente')""",
                (id_pedido,),
            )
            if fila is None or cur.rowcount != 1:
                conn.rollback()
                raise _regla(f"El pedido #{id_pedido} no esta Pendiente: solo se cancelan pedidos que la cocina no ha tomado.")
            id_mesa = fila[0]
            cur.execute(
                """SELECT COUNT(*) FROM Pedido p
                   JOIN EstadoPedido ep ON ep.id_estado_pedido = p.id_estado_pedido
                   WHERE p.id_mesa = ? AND ep.nombre_estado_pedido IN ('Pendiente','En preparación','Listo','Entregado')""",
                (id_mesa,),
            )
            if cur.fetchone()[0] == 0:
                cur.execute(
                    """UPDATE Mesa SET id_estado_mesa =
                           (SELECT id_estado_mesa FROM EstadoMesa WHERE nombre_estado_mesa = 'Disponible')
                       WHERE id_mesa = ?""",
                    (id_mesa,),
                )
            conn.commit()
    except pyodbc.Error as exc:
        raise traducir_error_pg(exc) from exc
