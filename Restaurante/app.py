"""
Servidor web Flask - Sistema de Gestion de Restaurante (Equipo 5).

Arquitectura de capas:
  Navegador  <-->  Servidor Web (app.py + templates/)
             <-->  Capa de Datos (dao/*.py, SQL a mano con sentencias preparadas)
             <-->  Modulo de Conexion ODBC (config/conexion.py, pyodbc)
             <-->  PostgreSQL (Neon o local)

No contiene SQL directo: todas las sentencias viven en el paquete dao/.
"""

from datetime import datetime
from decimal import Decimal, InvalidOperation
import os
import sys
from pathlib import Path
from flask import Flask, flash, redirect, render_template, request, session, url_for

# Permite ejecutar "python app.py" desde Restaurante/ o "python Restaurante/app.py" desde la raiz
_CARPETA_APP = Path(__file__).resolve().parent
if str(_CARPETA_APP) not in sys.path:
    sys.path.insert(0, str(_CARPETA_APP))

from config.conexion import ErrorConexionBD, ROLES_VALIDOS, usuario_bd_de_rol, verificar_conexion
from dao import (
    alertas_dao,
    busqueda_dao,
    catalogo_dao,
    cliente_dao,
    cocina_dao,
    detalle_dao,
    factura_dao,
    inventario_dao,
    mesa_dao,
    pedido_dao,
    plato_dao,
    reportes_dao,
    reserva_dao,
    vistas_dao,
)
from dao.errores_pg import ErrorNegocioBD, ErrorPermisoBD

app = Flask(__name__)
app.secret_key = os.getenv("FLASK_SECRET_KEY", "restaurante-equipo5-sesion-local")


# ------------------------------------------------------------------
# Utilidades de formato y sesion de rol (Requisito 7)
# ------------------------------------------------------------------
@app.template_filter("moneda")
def filtro_moneda(valor) -> str:
    """Formatea valores numericos como moneda colombiana (ej. $24.000)."""
    if valor is None:
        return "$0"
    try:
        numero = Decimal(str(valor))
        if numero == numero.to_integral_value():
            return f"${int(numero):,}".replace(",", ".")
        return f"${numero:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    except (InvalidOperation, ValueError):
        return str(valor)


# Roles de la aplicacion: cada uno se conecta con SU usuario de PostgreSQL (sin login: Req 7).
# La seguridad real son los GRANT de la base; esta tabla solo evita mostrar pantallas que el
# usuario de base de datos del rol rechazaria de todos modos.
ETIQUETAS_ROL = {
    "consulta": "Cliente",
    "mesero": "Mesero",
    "chef": "Chef",
    "operacion": "Administrador",
}
ORDEN_ROLES = ("consulta", "mesero", "chef", "operacion")

_TODOS = set(ROLES_VALIDOS)
# endpoint -> roles que pueden abrirlo (los que no aparecen son solo del Administrador)
ACCESO_POR_ENDPOINT = {
    "inicio": _TODOS,
    "probar_permiso": _TODOS,
    "cambiar_rol": _TODOS,
    "busqueda": {"consulta", "mesero", "operacion"},
    "mis_reservas": {"consulta", "operacion"},
    "vistas": {"mesero", "operacion"},
    "mesas": {"mesero", "operacion"},
    "mesas_estado": {"mesero", "operacion"},
    "reservas": {"mesero", "operacion"},
    "facturas": {"mesero", "operacion"},
    "facturas_crear": {"mesero", "operacion"},
    "facturas_actualizar": {"mesero", "operacion"},
    "reservar": {"consulta", "operacion"},
    "clientes_crear": {"mesero", "operacion"},
    "pedidos": {"mesero", "operacion"},
    "pedidos_crear": {"mesero", "operacion"},
    "pedido_detalle": {"mesero", "operacion"},
    "pedido_linea": {"mesero", "operacion"},
    "pedido_cancelar": {"mesero", "operacion"},
    "cocina": {"chef", "operacion"},
    "cocina_avanzar": {"chef", "operacion"},
    "inventario": {"chef", "operacion"},
    "inventario_movimiento": {"chef", "operacion"},
}


def rol_actual() -> str:
    """Devuelve el rol fijo seleccionado en sesion ('consulta' por defecto)."""
    rol = session.get("rol_activo", "consulta")
    return rol if rol in ROLES_VALIDOS else "consulta"


def _roles_permitidos(endpoint: str) -> set:
    return ACCESO_POR_ENDPOINT.get(endpoint, {"operacion"})


@app.before_request
def guardia_de_acceso():
    """Cada rol solo abre las pantallas que le corresponden (y la base lo vuelve a exigir)."""
    endpoint = request.endpoint or ""
    if endpoint in ("", "static"):
        return None
    rol = rol_actual()
    if rol in _roles_permitidos(endpoint):
        return None
    flash(
        f"El rol {ETIQUETAS_ROL[rol]} no tiene acceso a esa pantalla. "
        "Cambie de rol en la barra superior si necesita otra.",
        "permiso",
    )
    return redirect(url_for("inicio"))


@app.context_processor
def inyectar_contexto_global():
    """Expone el rol actual, su etiqueta y el menu que le corresponde en todas las plantillas."""
    rol = rol_actual()
    return {
        "rol_activo": rol,
        "etiqueta_rol": ETIQUETAS_ROL[rol],
        "roles_app": [(r, ETIQUETAS_ROL[r]) for r in ORDEN_ROLES],
        "usuario_bd_esperado": usuario_bd_de_rol(rol),
        "endpoint_actual": request.endpoint or "",
        "puede": lambda endpoint: rol in _roles_permitidos(endpoint),
    }


@app.route("/cambiar-rol", methods=["POST"])
def cambiar_rol():
    """Cambia entre los usuarios fijos de la aplicacion (sin login, Req 7)."""
    nuevo_rol = request.form.get("rol", "consulta").strip()
    if nuevo_rol in ROLES_VALIDOS:
        session["rol_activo"] = nuevo_rol
        flash(
            f"Ahora trabaja como {ETIQUETAS_ROL[nuevo_rol]} "
            f"(usuario de base de datos: {usuario_bd_de_rol(nuevo_rol)}).",
            "info",
        )

    destino = request.form.get("next") or url_for("inicio")
    # Si el nuevo rol no puede abrir la pantalla donde estaba, vuelve al inicio.
    ruta = destino.split("?")[0].rstrip("/") or "/"
    for regla in app.url_map.iter_rules():
        if "GET" in regla.methods and regla.rule.rstrip("/") == ruta and "<" not in regla.rule:
            if nuevo_rol not in _roles_permitidos(regla.endpoint):
                return redirect(url_for("inicio"))
            break
    return redirect(destino)


def _flash_resultado_dml(filas: int, mensaje_ok: str, mensaje_vacio: str) -> None:
    """Informa exito con conteo de filas o advertencia si el registro no existia."""
    if filas and filas > 0:
        flash(f"{mensaje_ok} Filas afectadas: {filas}.", "success")
    else:
        flash(mensaje_vacio, "warning")


# ------------------------------------------------------------------
# Inicio + Estado de conexion (Req 1) + Pruebas de permisos (Req 7)
# ------------------------------------------------------------------
def _cargar_datos_portada(rol: str, estado_bd: dict) -> tuple[dict | None, list[dict]]:
    """Carga platos destacados para Cliente o metricas operativas para Personal."""
    resumen = None
    destacados = []
    if not estado_bd["conectado"]:
        return resumen, destacados
    try:
        if rol == "consulta":
            destacados = vistas_dao.obtener_platos_destacados(limite=6, rol=rol)
        elif rol in ("operacion", "mesero"):
            resumen = vistas_dao.obtener_resumen_inicio(rol=rol)
    except (ErrorConexionBD, ErrorPermisoBD, ErrorNegocioBD):
        pass
    return resumen, destacados


@app.route("/", methods=["GET"])
def inicio():
    rol = rol_actual()
    estado_bd = verificar_conexion(rol=rol)
    resumen, destacados = _cargar_datos_portada(rol, estado_bd)
    return render_template(
        "inicio.html",
        estado_bd=estado_bd,
        resumen=resumen,
        destacados=destacados,
        resultado_permiso=None,
    )


@app.route("/probar-permiso", methods=["POST"])
def probar_permiso():
    """Ejecuta pruebas reales contra PostgreSQL para demostrar el rechazo por rol (Req 7)."""
    rol = rol_actual()
    accion = request.form.get("accion", "")
    estado_bd = verificar_conexion(rol=rol)
    resumen, destacados = _cargar_datos_portada(rol, estado_bd)
    resultado_permiso = None

    try:
        if accion == "leer_cliente":
            res = vistas_dao.probar_lectura_tabla_cliente(rol=rol)
            resultado_permiso = {
                "tipo": "ok",
                "titulo": "Consulta directa a la tabla Cliente",
                "detalle": res["mensaje"],
            }
        elif accion == "escribir_plato":
            res = vistas_dao.probar_escritura_tabla_plato(rol=rol)
            resultado_permiso = {
                "tipo": "ok",
                "titulo": "Modificacion sobre la tabla Plato",
                "detalle": res["mensaje"],
            }
        elif accion == "borrar_pedido":
            res = vistas_dao.probar_borrado_tabla_pedido(rol=rol)
            resultado_permiso = {
                "tipo": "ok",
                "titulo": "Eliminacion sobre la tabla Pedido",
                "detalle": res["mensaje"],
            }
    except ErrorPermisoBD as exc:
        resultado_permiso = {
            "tipo": "rechazo_bd",
            "titulo": f"Operacion rechazada por la base de datos ({exc.sqlstate})",
            "detalle": exc.mensaje,
        }
    except (ErrorConexionBD, ErrorNegocioBD) as exc:
        resultado_permiso = {
            "tipo": "error",
            "titulo": "No se pudo completar la verificacion",
            "detalle": str(exc),
        }

    return render_template(
        "inicio.html",
        estado_bd=estado_bd,
        resumen=resumen,
        destacados=destacados,
        resultado_permiso=resultado_permiso,
    )


# ------------------------------------------------------------------
# Requisito 2: Pantalla de busqueda (WHERE parametrizado + ORDER BY desempate)
# ------------------------------------------------------------------
@app.route("/busqueda", methods=["GET"])
def busqueda():
    rol = rol_actual()
    texto = request.args.get("q", "").strip()
    categoria = request.args.get("categoria", "").strip()
    error_bd = None
    categorias = []
    platos = []

    try:
        categorias = busqueda_dao.listar_categorias(rol=rol)
        platos = busqueda_dao.buscar_platos(texto=texto, categoria=categoria, rol=rol)
    except (ErrorConexionBD, ErrorPermisoBD, ErrorNegocioBD) as exc:
        error_bd = str(exc)

    return render_template(
        "busqueda.html",
        texto=texto,
        categoria=categoria,
        categorias=categorias,
        platos=platos,
        error_bd=error_bd,
    )


# ------------------------------------------------------------------
# Requisito 3: Pantalla de reportes (GROUP BY + HAVING + tasa con denominador)
# ------------------------------------------------------------------
@app.route("/reportes", methods=["GET"])
def reportes():
    rol = rol_actual()
    umbral_raw = request.args.get("umbral", "100000").strip()
    try:
        umbral = Decimal(umbral_raw) if umbral_raw else Decimal("100000")
    except InvalidOperation:
        umbral = Decimal("100000")
        flash("El umbral ingresado no es un numero valido; se uso $100.000 por defecto.", "warning")

    error_bd = None
    dias_ventas = []
    top_platos = []
    tasa_pedidos = None
    tasa_reservas = None
    aviso_reservas = None

    try:
        dias_ventas = reportes_dao.ventas_diarias_por_umbral(monto_minimo=umbral, rol=rol)
        top_platos = reportes_dao.top_platos_pagados(limite=5, rol=rol)
        tasa_pedidos = reportes_dao.tasa_pedidos_pagados(rol=rol)
        try:
            tasa_reservas = reportes_dao.tasa_reservas_pendientes(rol=rol)
        except ErrorPermisoBD as exc:
            aviso_reservas = exc.mensaje
    except (ErrorConexionBD, ErrorPermisoBD, ErrorNegocioBD) as exc:
        error_bd = str(exc)

    return render_template(
        "reportes.html",
        umbral=umbral,
        dias_ventas=dias_ventas,
        top_platos=top_platos,
        tasa_pedidos=tasa_pedidos,
        tasa_reservas=tasa_reservas,
        aviso_reservas=aviso_reservas,
        error_bd=error_bd,
    )


# ------------------------------------------------------------------
# Requisito 4: Pantalla de detalle (JOIN 3+ tablas + LEFT JOIN con ceros)
# ------------------------------------------------------------------
@app.route("/detalle", methods=["GET"])
def detalle():
    rol = rol_actual()
    unidad = request.args.get("unidad", "g").strip()
    if unidad not in ("g", "ml", "unidad"):
        unidad = "g"

    error_bd = None
    error_permiso = None
    consumo = []
    mesas = []
    lineas_pedidos = []

    try:
        consumo = detalle_dao.consumo_ingredientes_pagados(unidad=unidad, rol=rol)
        mesas = detalle_dao.pedidos_por_mesa_con_ceros(rol=rol)
        lineas_pedidos = detalle_dao.detalle_pedidos_recientes(limite=15, rol=rol)
    except ErrorPermisoBD as exc:
        error_permiso = exc.mensaje
    except (ErrorConexionBD, ErrorNegocioBD) as exc:
        error_bd = str(exc)

    return render_template(
        "detalle.html",
        unidad=unidad,
        consumo=consumo,
        mesas=mesas,
        lineas_pedidos=lineas_pedidos,
        error_bd=error_bd,
        error_permiso=error_permiso,
    )


# ------------------------------------------------------------------
# Requisito 5: Pantalla de alertas (NOT EXISTS + subconsulta correlacionada)
# ------------------------------------------------------------------
@app.route("/alertas", methods=["GET"])
def alertas():
    rol = rol_actual()
    error_bd = None
    error_permiso = None
    sin_receta = []
    cola_pedidos = []
    bajo_minimo = []

    try:
        sin_receta = alertas_dao.ingredientes_sin_receta(rol=rol)
        cola_pedidos = alertas_dao.pedidos_en_cola(rol=rol)
        bajo_minimo = alertas_dao.ingredientes_bajo_stock_minimo(rol=rol)
    except ErrorPermisoBD as exc:
        error_permiso = exc.mensaje
    except (ErrorConexionBD, ErrorNegocioBD) as exc:
        error_bd = str(exc)

    return render_template(
        "alertas.html",
        sin_receta=sin_receta,
        cola_pedidos=cola_pedidos,
        bajo_minimo=bajo_minimo,
        error_bd=error_bd,
        error_permiso=error_permiso,
    )


# ------------------------------------------------------------------
# Requisito 6: Pantalla sobre vistas (v_pedido_publico y v_cliente_publico)
# ------------------------------------------------------------------
@app.route("/vistas", methods=["GET"])
def vistas():
    rol = rol_actual()
    error_bd = None
    pedidos_vista = []
    clientes_vista = []

    try:
        pedidos_vista = vistas_dao.listar_pedidos_desde_vista(rol=rol)
        clientes_vista = vistas_dao.listar_clientes_desde_vista(rol=rol)
    except (ErrorConexionBD, ErrorPermisoBD, ErrorNegocioBD) as exc:
        error_bd = str(exc)

    return render_template(
        "vistas.html",
        pedidos_vista=pedidos_vista,
        clientes_vista=clientes_vista,
        error_bd=error_bd,
    )


# ------------------------------------------------------------------
# Requisito 8: Formularios (INSERT, UPDATE, DELETE) y excepciones amigables
# ------------------------------------------------------------------
@app.route("/platos", methods=["GET"])
def platos():
    rol = rol_actual()
    error_bd = None
    error_permiso = None
    lista_platos = []
    catalogos = {"categorias": [], "estados": [], "menus": []}

    try:
        lista_platos = plato_dao.listar_platos(rol=rol)
        catalogos = plato_dao.listar_catalogos_plato(rol=rol)
    except ErrorPermisoBD as exc:
        error_permiso = exc.mensaje
    except (ErrorConexionBD, ErrorNegocioBD) as exc:
        error_bd = str(exc)

    return render_template(
        "platos.html",
        platos=lista_platos,
        catalogos=catalogos,
        error_bd=error_bd,
        error_permiso=error_permiso,
    )


@app.route("/platos/crear", methods=["POST"])
def platos_crear():
    rol = rol_actual()
    nombre = request.form.get("nombre_plato", "").strip()
    descripcion = request.form.get("descripcion_plato", "").strip()
    es_personalizable = request.form.get("es_personalizable") == "on"

    if not nombre:
        flash("El nombre del plato es obligatorio.", "error")
        return redirect(url_for("platos"))

    try:
        precio_base = Decimal(request.form.get("precio_base", "0").strip())
        tiempo_min = int(request.form.get("tiempo_preparacion_min", "15").strip())
        # Campo opcional para facilitar pruebas en vivo de violacion de FOREIGN KEY (ej. 999)
        cat_manual = request.form.get("id_categoria_manual", "").strip()
        id_categoria = int(cat_manual) if cat_manual else int(request.form.get("id_categoria_plato", "1"))
        id_estado = int(request.form.get("id_estado_plato", "1"))
        id_menu = int(request.form.get("id_menu", "1"))
    except (InvalidOperation, ValueError):
        flash("Precio, tiempo o identificadores deben ser valores numericos validos.", "error")
        return redirect(url_for("platos"))

    try:
        filas = plato_dao.crear_plato(
            nombre_plato=nombre,
            descripcion_plato=descripcion,
            precio_base=precio_base,
            tiempo_preparacion_min=tiempo_min,
            es_personalizable=es_personalizable,
            id_categoria_plato=id_categoria,
            id_estado_plato=id_estado,
            id_menu=id_menu,
            rol=rol,
        )
        flash(f"Plato '{nombre}' registrado correctamente. Filas afectadas: {filas}.", "success")
    except ErrorPermisoBD as exc:
        flash(exc.mensaje, "permiso")
    except ErrorNegocioBD as exc:
        flash(f"[{exc.tipo}] {exc.mensaje}", "error")
    except ErrorConexionBD as exc:
        flash(str(exc), "error")

    return redirect(url_for("platos"))


@app.route("/platos/actualizar", methods=["POST"])
def platos_actualizar():
    rol = rol_actual()
    try:
        id_plato = int(request.form.get("id_plato", "0"))
        nombre = request.form.get("nombre_plato", "").strip()
        descripcion = request.form.get("descripcion_plato", "").strip()
        precio_base = Decimal(request.form.get("precio_base", "0").strip())
        tiempo_min = int(request.form.get("tiempo_preparacion_min", "0").strip())
        es_personalizable = request.form.get("es_personalizable") == "on"
        id_categoria = int(request.form.get("id_categoria_plato", "1"))
        id_estado = int(request.form.get("id_estado_plato", "1"))
        id_menu = int(request.form.get("id_menu", "1"))
    except (InvalidOperation, ValueError):
        flash("Datos numericos invalidos al actualizar el plato.", "error")
        return redirect(url_for("platos"))

    if not nombre:
        flash("El nombre del plato no puede quedar vacio.", "error")
        return redirect(url_for("platos"))

    try:
        filas = plato_dao.actualizar_plato(
            id_plato=id_plato,
            nombre_plato=nombre,
            descripcion_plato=descripcion,
            precio_base=precio_base,
            tiempo_preparacion_min=tiempo_min,
            es_personalizable=es_personalizable,
            id_categoria_plato=id_categoria,
            id_estado_plato=id_estado,
            id_menu=id_menu,
            rol=rol,
        )
        _flash_resultado_dml(
            filas,
            f"Plato #{id_plato} actualizado correctamente.",
            f"No se encontro el plato #{id_plato} para actualizar.",
        )
    except ErrorPermisoBD as exc:
        flash(exc.mensaje, "permiso")
    except ErrorNegocioBD as exc:
        flash(f"[{exc.tipo}] {exc.mensaje}", "error")
    except ErrorConexionBD as exc:
        flash(str(exc), "error")

    return redirect(url_for("platos"))


@app.route("/platos/eliminar", methods=["POST"])
def platos_eliminar():
    rol = rol_actual()
    try:
        id_plato = int(request.form.get("id_plato", "0"))
    except ValueError:
        flash("Identificador de plato invalido.", "error")
        return redirect(url_for("platos"))

    try:
        filas = plato_dao.eliminar_plato(id_plato=id_plato, rol=rol)
        _flash_resultado_dml(
            filas,
            f"Plato #{id_plato} eliminado correctamente.",
            f"No se encontro el plato #{id_plato} para eliminar.",
        )
    except ErrorPermisoBD as exc:
        flash(exc.mensaje, "permiso")
    except ErrorNegocioBD as exc:
        flash(f"[{exc.tipo}] {exc.mensaje}", "error")
    except ErrorConexionBD as exc:
        flash(str(exc), "error")

    return redirect(url_for("platos"))


# ------------------------------------------------------------------
# Gestion de Catalogos: Menus y Categorias de Platos
# ------------------------------------------------------------------
@app.route("/catalogos", methods=["GET"])
def catalogos():
    rol = rol_actual()
    error_bd = None
    error_permiso = None
    menus = []
    estados_menu = []
    categorias = []

    try:
        menus = catalogo_dao.listar_menus(rol=rol)
        estados_menu = catalogo_dao.listar_estados_menu(rol=rol)
        categorias = catalogo_dao.listar_categorias_plato(rol=rol)
    except ErrorPermisoBD as exc:
        error_permiso = exc.mensaje
    except (ErrorConexionBD, ErrorNegocioBD) as exc:
        error_bd = str(exc)

    return render_template(
        "catalogos.html",
        menus=menus,
        estados_menu=estados_menu,
        categorias=categorias,
        error_bd=error_bd,
        error_permiso=error_permiso,
    )


@app.route("/catalogos/menu/crear", methods=["POST"])
def menu_crear():
    rol = rol_actual()
    nombre = request.form.get("nombre_menu", "").strip()
    if not nombre:
        flash("El nombre del menu es obligatorio.", "error")
        return redirect(url_for("catalogos"))
    try:
        id_estado = int(request.form.get("id_estado_menu", "1"))
        filas = catalogo_dao.crear_menu(nombre_menu=nombre, id_estado_menu=id_estado, rol=rol)
        _flash_resultado_dml(filas, f"Menu '{nombre}' creado correctamente.", "No se creo el menu.")
    except ValueError:
        flash("Estado de menu invalido.", "error")
    except ErrorPermisoBD as exc:
        flash(exc.mensaje, "permiso")
    except ErrorNegocioBD as exc:
        flash(f"[{exc.tipo}] {exc.mensaje}", "error")
    except ErrorConexionBD as exc:
        flash(str(exc), "error")
    return redirect(url_for("catalogos"))


@app.route("/catalogos/menu/actualizar", methods=["POST"])
def menu_actualizar():
    rol = rol_actual()
    nombre = request.form.get("nombre_menu", "").strip()
    if not nombre:
        flash("El nombre del menu no puede quedar vacio.", "error")
        return redirect(url_for("catalogos"))
    try:
        id_menu = int(request.form.get("id_menu", "0"))
        id_estado = int(request.form.get("id_estado_menu", "1"))
        filas = catalogo_dao.actualizar_menu(
            id_menu=id_menu, nombre_menu=nombre, id_estado_menu=id_estado, rol=rol
        )
        _flash_resultado_dml(
            filas,
            f"Menu #{id_menu} actualizado correctamente.",
            f"No se encontro el menu #{id_menu}.",
        )
    except ValueError:
        flash("Identificadores invalidos al actualizar el menu.", "error")
    except ErrorPermisoBD as exc:
        flash(exc.mensaje, "permiso")
    except ErrorNegocioBD as exc:
        flash(f"[{exc.tipo}] {exc.mensaje}", "error")
    except ErrorConexionBD as exc:
        flash(str(exc), "error")
    return redirect(url_for("catalogos"))


@app.route("/catalogos/menu/eliminar", methods=["POST"])
def menu_eliminar():
    rol = rol_actual()
    try:
        id_menu = int(request.form.get("id_menu", "0"))
        filas = catalogo_dao.eliminar_menu(id_menu=id_menu, rol=rol)
        _flash_resultado_dml(
            filas,
            f"Menu #{id_menu} eliminado correctamente.",
            f"No se encontro el menu #{id_menu}.",
        )
    except ValueError:
        flash("Identificador de menu invalido.", "error")
    except ErrorPermisoBD as exc:
        flash(exc.mensaje, "permiso")
    except ErrorNegocioBD as exc:
        flash(f"[{exc.tipo}] {exc.mensaje}", "error")
    except ErrorConexionBD as exc:
        flash(str(exc), "error")
    return redirect(url_for("catalogos"))


@app.route("/catalogos/categoria/crear", methods=["POST"])
def categoria_crear():
    rol = rol_actual()
    nombre = request.form.get("nombre_categoria_plato", "").strip()
    descripcion = request.form.get("descripcion_categoria_plato", "").strip()
    if not nombre:
        flash("El nombre de la categoria es obligatorio.", "error")
        return redirect(url_for("catalogos"))
    try:
        filas = catalogo_dao.crear_categoria_plato(
            nombre_categoria_plato=nombre,
            descripcion_categoria_plato=descripcion,
            rol=rol,
        )
        _flash_resultado_dml(
            filas, f"Categoria '{nombre}' creada correctamente.", "No se creo la categoria."
        )
    except ErrorPermisoBD as exc:
        flash(exc.mensaje, "permiso")
    except ErrorNegocioBD as exc:
        flash(f"[{exc.tipo}] {exc.mensaje}", "error")
    except ErrorConexionBD as exc:
        flash(str(exc), "error")
    return redirect(url_for("catalogos"))


@app.route("/catalogos/categoria/actualizar", methods=["POST"])
def categoria_actualizar():
    rol = rol_actual()
    nombre = request.form.get("nombre_categoria_plato", "").strip()
    descripcion = request.form.get("descripcion_categoria_plato", "").strip()
    if not nombre:
        flash("El nombre de la categoria no puede quedar vacio.", "error")
        return redirect(url_for("catalogos"))
    try:
        id_cat = int(request.form.get("id_categoria_plato", "0"))
        filas = catalogo_dao.actualizar_categoria_plato(
            id_categoria_plato=id_cat,
            nombre_categoria_plato=nombre,
            descripcion_categoria_plato=descripcion,
            rol=rol,
        )
        _flash_resultado_dml(
            filas,
            f"Categoria #{id_cat} actualizada correctamente.",
            f"No se encontro la categoria #{id_cat}.",
        )
    except ValueError:
        flash("Identificador de categoria invalido.", "error")
    except ErrorPermisoBD as exc:
        flash(exc.mensaje, "permiso")
    except ErrorNegocioBD as exc:
        flash(f"[{exc.tipo}] {exc.mensaje}", "error")
    except ErrorConexionBD as exc:
        flash(str(exc), "error")
    return redirect(url_for("catalogos"))


@app.route("/catalogos/categoria/eliminar", methods=["POST"])
def categoria_eliminar():
    rol = rol_actual()
    try:
        id_cat = int(request.form.get("id_categoria_plato", "0"))
        filas = catalogo_dao.eliminar_categoria_plato(id_categoria_plato=id_cat, rol=rol)
        _flash_resultado_dml(
            filas,
            f"Categoria #{id_cat} eliminada correctamente.",
            f"No se encontro la categoria #{id_cat}.",
        )
    except ValueError:
        flash("Identificador de categoria invalido.", "error")
    except ErrorPermisoBD as exc:
        flash(exc.mensaje, "permiso")
    except ErrorNegocioBD as exc:
        flash(f"[{exc.tipo}] {exc.mensaje}", "error")
    except ErrorConexionBD as exc:
        flash(str(exc), "error")
    return redirect(url_for("catalogos"))


# ------------------------------------------------------------------
# Gestion de Mesas (CRUD completo)
# ------------------------------------------------------------------
@app.route("/mesas", methods=["GET"])
def mesas():
    rol = rol_actual()
    error_bd = None
    error_permiso = None
    lista_mesas = []
    estados_mesa = []

    try:
        lista_mesas = mesa_dao.listar_mesas(rol=rol)
        estados_mesa = mesa_dao.listar_estados_mesa(rol=rol)
    except ErrorPermisoBD as exc:
        error_permiso = exc.mensaje
    except (ErrorConexionBD, ErrorNegocioBD) as exc:
        error_bd = str(exc)

    return render_template(
        "mesas.html",
        mesas=lista_mesas,
        estados_mesa=estados_mesa,
        error_bd=error_bd,
        error_permiso=error_permiso,
    )


@app.route("/mesas/crear", methods=["POST"])
def mesas_crear():
    rol = rol_actual()
    try:
        numero_mesa = int(request.form.get("numero_mesa", "0"))
        capacidad_mesa = int(request.form.get("capacidad_mesa", "0"))
        id_estado_mesa = int(request.form.get("id_estado_mesa", "1"))
        filas = mesa_dao.crear_mesa(
            numero_mesa=numero_mesa,
            capacidad_mesa=capacidad_mesa,
            id_estado_mesa=id_estado_mesa,
            rol=rol,
        )
        _flash_resultado_dml(
            filas, f"Mesa #{numero_mesa} agregada correctamente.", "No se registro la mesa."
        )
    except ValueError:
        flash("Numero de mesa, capacidad y estado deben ser enteros validos.", "error")
    except ErrorPermisoBD as exc:
        flash(exc.mensaje, "permiso")
    except ErrorNegocioBD as exc:
        flash(f"[{exc.tipo}] {exc.mensaje}", "error")
    except ErrorConexionBD as exc:
        flash(str(exc), "error")
    return redirect(url_for("mesas"))


@app.route("/mesas/actualizar", methods=["POST"])
def mesas_actualizar():
    rol = rol_actual()
    try:
        id_mesa = int(request.form.get("id_mesa", "0"))
        numero_mesa = int(request.form.get("numero_mesa", "0"))
        capacidad_mesa = int(request.form.get("capacidad_mesa", "0"))
        id_estado_mesa = int(request.form.get("id_estado_mesa", "1"))
        filas = mesa_dao.actualizar_mesa(
            id_mesa=id_mesa,
            numero_mesa=numero_mesa,
            capacidad_mesa=capacidad_mesa,
            id_estado_mesa=id_estado_mesa,
            rol=rol,
        )
        _flash_resultado_dml(
            filas,
            f"Mesa {numero_mesa} actualizada correctamente.",
            f"No se encontro la mesa #{id_mesa}.",
        )
    except ValueError:
        flash("Datos numericos invalidos al actualizar la mesa.", "error")
    except ErrorPermisoBD as exc:
        flash(exc.mensaje, "permiso")
    except ErrorNegocioBD as exc:
        flash(f"[{exc.tipo}] {exc.mensaje}", "error")
    except ErrorConexionBD as exc:
        flash(str(exc), "error")
    return redirect(url_for("mesas"))


@app.route("/mesas/eliminar", methods=["POST"])
def mesas_eliminar():
    rol = rol_actual()
    try:
        id_mesa = int(request.form.get("id_mesa", "0"))
        filas = mesa_dao.eliminar_mesa(id_mesa=id_mesa, rol=rol)
        _flash_resultado_dml(
            filas,
            f"Mesa #{id_mesa} eliminada correctamente.",
            f"No se encontro la mesa #{id_mesa}.",
        )
    except ValueError:
        flash("Identificador de mesa invalido.", "error")
    except ErrorPermisoBD as exc:
        flash(exc.mensaje, "permiso")
    except ErrorNegocioBD as exc:
        flash(f"[{exc.tipo}] {exc.mensaje}", "error")
    except ErrorConexionBD as exc:
        flash(str(exc), "error")
    return redirect(url_for("mesas"))


# ------------------------------------------------------------------
# Gestion de Inventario (Ingredientes + Movimientos atomicos)
# ------------------------------------------------------------------
@app.route("/inventario", methods=["GET"])
def inventario():
    rol = rol_actual()
    error_bd = None
    error_permiso = None
    ingredientes = []
    movimientos = []
    direcciones = []

    try:
        ingredientes = inventario_dao.listar_ingredientes(rol=rol)
        movimientos = inventario_dao.listar_movimientos_recientes(limite=20, rol=rol)
        direcciones = inventario_dao.listar_direcciones(rol=rol)
    except ErrorPermisoBD as exc:
        error_permiso = exc.mensaje
    except (ErrorConexionBD, ErrorNegocioBD) as exc:
        error_bd = str(exc)

    return render_template(
        "inventario.html",
        ingredientes=ingredientes,
        movimientos=movimientos,
        direcciones=direcciones,
        unidades=inventario_dao.UNIDADES_VALIDAS,
        error_bd=error_bd,
        error_permiso=error_permiso,
    )


@app.route("/inventario/ingrediente/crear", methods=["POST"])
def ingrediente_crear():
    rol = rol_actual()
    nombre = request.form.get("nombre_ingrediente", "").strip()
    unidad = request.form.get("unidad_medida", "g").strip()
    zona_almacenamiento = request.form.get("zona_almacenamiento", "").strip()

    if not nombre:
        flash("El nombre del ingrediente es obligatorio.", "error")
        return redirect(url_for("inventario"))

    try:
        stock_inicial = Decimal(request.form.get("stock_inicial", "0").strip() or "0")
        stock_minimo = Decimal(request.form.get("stock_minimo", "0").strip() or "0")
        precio_adicional = Decimal(request.form.get("precio_adicional", "0").strip() or "0")
        porcion_adicional = Decimal(request.form.get("porcion_adicional", "0").strip() or "0")
        id_direccion = int(request.form.get("id_direccion", "0"))
        filas = inventario_dao.crear_ingrediente(
            nombre_ingrediente=nombre,
            unidad_medida=unidad,
            stock_inicial=stock_inicial,
            stock_minimo=stock_minimo,
            precio_adicional=precio_adicional,
            porcion_adicional=porcion_adicional,
            id_direccion=id_direccion,
            zona_almacenamiento=zona_almacenamiento,
            rol=rol,
        )
        _flash_resultado_dml(
            filas,
            f"Ingrediente '{nombre}' agregado al inventario.",
            "No se pudo registrar el ingrediente.",
        )
    except (InvalidOperation, ValueError):
        flash("Stock, precios, porcion e identificador de direccion deben ser valores validos.", "error")
    except ErrorPermisoBD as exc:
        flash(exc.mensaje, "permiso")
    except ErrorNegocioBD as exc:
        flash(f"[{exc.tipo}] {exc.mensaje}", "error")
    except ErrorConexionBD as exc:
        flash(str(exc), "error")
    return redirect(url_for("inventario"))


@app.route("/inventario/ingrediente/actualizar", methods=["POST"])
def ingrediente_actualizar():
    rol = rol_actual()
    nombre = request.form.get("nombre_ingrediente", "").strip()
    unidad = request.form.get("unidad_medida", "g").strip()
    zona_almacenamiento = request.form.get("zona_almacenamiento", "").strip()

    if not nombre:
        flash("El nombre del ingrediente no puede quedar vacio.", "error")
        return redirect(url_for("inventario"))

    try:
        id_ing = int(request.form.get("id_ingrediente", "0"))
        stock_minimo = Decimal(request.form.get("stock_minimo", "0").strip() or "0")
        precio_adicional = Decimal(request.form.get("precio_adicional", "0").strip() or "0")
        porcion_adicional = Decimal(request.form.get("porcion_adicional", "0").strip() or "0")
        id_direccion = int(request.form.get("id_direccion", "0"))
        filas = inventario_dao.actualizar_ingrediente(
            id_ingrediente=id_ing,
            nombre_ingrediente=nombre,
            unidad_medida=unidad,
            stock_minimo=stock_minimo,
            precio_adicional=precio_adicional,
            porcion_adicional=porcion_adicional,
            id_direccion=id_direccion,
            zona_almacenamiento=zona_almacenamiento,
            rol=rol,
        )
        _flash_resultado_dml(
            filas,
            f"Ingrediente #{id_ing} actualizado correctamente.",
            f"No se encontro el ingrediente #{id_ing}.",
        )
    except (InvalidOperation, ValueError):
        flash("Datos numericos invalidos al actualizar el ingrediente.", "error")
    except ErrorPermisoBD as exc:
        flash(exc.mensaje, "permiso")
    except ErrorNegocioBD as exc:
        flash(f"[{exc.tipo}] {exc.mensaje}", "error")
    except ErrorConexionBD as exc:
        flash(str(exc), "error")
    return redirect(url_for("inventario"))


@app.route("/inventario/ingrediente/eliminar", methods=["POST"])
def ingrediente_eliminar():
    rol = rol_actual()
    try:
        id_ing = int(request.form.get("id_ingrediente", "0"))
        filas = inventario_dao.eliminar_ingrediente(id_ingrediente=id_ing, rol=rol)
        _flash_resultado_dml(
            filas,
            f"Ingrediente #{id_ing} eliminado del inventario.",
            f"No se encontro el ingrediente #{id_ing}.",
        )
    except ValueError:
        flash("Identificador de ingrediente invalido.", "error")
    except ErrorPermisoBD as exc:
        flash(exc.mensaje, "permiso")
    except ErrorNegocioBD as exc:
        flash(f"[{exc.tipo}] {exc.mensaje}", "error")
    except ErrorConexionBD as exc:
        flash(str(exc), "error")
    return redirect(url_for("inventario"))


@app.route("/inventario/movimiento", methods=["POST"])
def inventario_movimiento():
    rol = rol_actual()
    tipo = request.form.get("tipo_movimiento", "ENTRADA_COMPRA").strip()
    try:
        id_ing = int(request.form.get("id_ingrediente", "0"))
        cantidad = Decimal(request.form.get("cantidad", "0").strip())
        res = inventario_dao.registrar_movimiento_stock(
            id_ingrediente=id_ing,
            tipo_movimiento=tipo,
            cantidad=cantidad,
            rol=rol,
        )
        signo = "+" if res["delta"] > 0 else ""
        flash(
            f"Movimiento aplicado en '{res['nombre_ingrediente']}': {signo}{res['delta']} "
            f"{res['unidad_medida']} (stock: {res['stock_anterior']} -> {res['nuevo_stock']}).",
            "success",
        )
    except (InvalidOperation, ValueError):
        flash("Ingrediente y cantidad deben ser valores numericos validos.", "error")
    except ErrorPermisoBD as exc:
        flash(exc.mensaje, "permiso")
    except ErrorNegocioBD as exc:
        flash(f"[{exc.tipo}] {exc.mensaje}", "error")
    except ErrorConexionBD as exc:
        flash(str(exc), "error")
    return redirect(url_for("inventario"))


# ------------------------------------------------------------------
# Gestion de Facturas (Lectura, Creacion y Actualizacion; sin DELETE)
# ------------------------------------------------------------------
@app.route("/facturas", methods=["GET"])
def facturas():
    rol = rol_actual()
    error_bd = None
    error_permiso = None
    lista_facturas = []
    pedidos = []
    numero_sugerido = "FAC-001-0001"

    try:
        lista_facturas = factura_dao.listar_facturas(rol=rol)
        pedidos = factura_dao.listar_pedidos_facturacion(rol=rol)
        numero_sugerido = factura_dao.sugerir_numero_factura(rol=rol)
    except ErrorPermisoBD as exc:
        error_permiso = exc.mensaje
    except (ErrorConexionBD, ErrorNegocioBD) as exc:
        error_bd = str(exc)

    return render_template(
        "facturas.html",
        facturas=lista_facturas,
        pedidos=pedidos,
        metodos_pago=factura_dao.METODOS_PAGO,
        numero_sugerido=numero_sugerido,
        error_bd=error_bd,
        error_permiso=error_permiso,
    )


@app.route("/facturas/crear", methods=["POST"])
def facturas_crear():
    rol = rol_actual()
    numero_factura = request.form.get("numero_factura", "").strip()
    metodo_pago = request.form.get("metodo_pago", "Efectivo").strip()
    marcar_pagado = request.form.get("marcar_pedido_pagado") == "on"

    if not numero_factura or not metodo_pago:
        flash("El numero de factura y el metodo de pago son obligatorios.", "error")
        return redirect(url_for("facturas"))

    try:
        id_pedido = int(request.form.get("id_pedido", "0"))
        monto_total = Decimal(request.form.get("monto_total", "0").strip())
        filas = factura_dao.crear_factura(
            numero_factura=numero_factura,
            id_pedido=id_pedido,
            monto_total=monto_total,
            metodo_pago=metodo_pago,
            marcar_pedido_pagado=marcar_pagado,
            rol=rol,
        )
        _flash_resultado_dml(
            filas,
            f"Factura {numero_factura} emitida para el pedido #{id_pedido}.",
            "No se pudo emitir la factura.",
        )
    except (InvalidOperation, ValueError):
        flash("El pedido y el monto total deben ser valores numericos validos.", "error")
    except ErrorPermisoBD as exc:
        flash(exc.mensaje, "permiso")
    except ErrorNegocioBD as exc:
        flash(f"[{exc.tipo}] {exc.mensaje}", "error")
    except ErrorConexionBD as exc:
        flash(str(exc), "error")
    return redirect(url_for("facturas"))


@app.route("/facturas/actualizar", methods=["POST"])
def facturas_actualizar():
    rol = rol_actual()
    numero_factura = request.form.get("numero_factura", "").strip()
    metodo_pago = request.form.get("metodo_pago", "Efectivo").strip()

    if not numero_factura or not metodo_pago:
        flash("Numero de factura y metodo de pago son obligatorios.", "error")
        return redirect(url_for("facturas"))

    try:
        id_pedido = int(request.form.get("id_pedido", "0"))
        monto_total = Decimal(request.form.get("monto_total", "0").strip())
        filas = factura_dao.actualizar_factura(
            numero_factura=numero_factura,
            id_pedido=id_pedido,
            monto_total=monto_total,
            metodo_pago=metodo_pago,
            rol=rol,
        )
        _flash_resultado_dml(
            filas,
            f"Factura {numero_factura} actualizada correctamente.",
            f"No se encontro la factura {numero_factura}.",
        )
    except (InvalidOperation, ValueError):
        flash("El pedido y el monto total deben ser valores numericos validos.", "error")
    except ErrorPermisoBD as exc:
        flash(exc.mensaje, "permiso")
    except ErrorNegocioBD as exc:
        flash(f"[{exc.tipo}] {exc.mensaje}", "error")
    except ErrorConexionBD as exc:
        flash(str(exc), "error")
    return redirect(url_for("facturas"))


# ------------------------------------------------------------------
# Requisito 9 + Regla B.2: Transaccion multi-tabla (Reserva + Mesa)
# ------------------------------------------------------------------
@app.route("/reservas", methods=["GET", "POST"])
def reservas():
    rol = rol_actual()
    error_bd = None
    error_permiso = None
    resultado_tx = None
    lista_reservas = []
    catalogos = {"clientes": [], "mesas": [], "tipos": []}

    if request.method == "POST":
        cedula_cliente = request.form.get("cedula_cliente", "").strip()
        fecha_raw = request.form.get("fecha_hora_inicio", "").strip()
        # Convierte "YYYY-MM-DDTHH:MM" (input datetime-local) a "YYYY-MM-DD HH:MM:00"
        fecha_sql = fecha_raw.replace("T", " ")
        if len(fecha_sql) == 16:
            fecha_sql += ":00"
        forzar_fallo = request.form.get("forzar_fallo") == "on"

        try:
            id_mesa = int(request.form.get("id_mesa", "0"))
            id_tipo_reserva = int(request.form.get("id_tipo_reserva", "0"))
            cantidad_personas = int(request.form.get("cantidad_personas", "0"))
        except ValueError:
            flash("Mesa, tipo de reserva y cantidad de personas deben ser enteros.", "error")
            return redirect(url_for("reservas"))

        if not cedula_cliente or not fecha_sql:
            flash("Debe seleccionar cliente y fecha/hora de inicio.", "error")
            return redirect(url_for("reservas"))

        try:
            resultado_tx = reserva_dao.registrar_reserva_transaccion(
                cedula_cliente=cedula_cliente,
                id_mesa=id_mesa,
                id_tipo_reserva=id_tipo_reserva,
                fecha_hora_inicio=fecha_sql,
                cantidad_personas=cantidad_personas,
                forzar_fallo=forzar_fallo,
                rol=rol,
            )
        except ErrorPermisoBD as exc:
            error_permiso = exc.mensaje
        except ErrorNegocioBD as exc:
            flash(f"[{exc.tipo}] {exc.mensaje}", "error")
        except ErrorConexionBD as exc:
            error_bd = str(exc)

    if not error_permiso and not error_bd:
        try:
            lista_reservas = reserva_dao.listar_reservas(rol=rol)
            catalogos = reserva_dao.listar_catalogos_reserva(rol=rol)
        except ErrorPermisoBD as exc:
            error_permiso = exc.mensaje
        except (ErrorConexionBD, ErrorNegocioBD) as exc:
            error_bd = str(exc)

    return render_template(
        "reservas.html",
        reservas=lista_reservas,
        catalogos=catalogos,
        resultado_tx=resultado_tx,
        error_bd=error_bd,
        error_permiso=error_permiso,
    )




# ------------------------------------------------------------------
# Rol Chef: cola de cocina (el descuento de inventario lo hace PostgreSQL con un trigger)
# ------------------------------------------------------------------
@app.route("/cocina", methods=["GET"])
def cocina():
    rol = rol_actual()
    error_bd = None
    error_permiso = None
    pedidos = []
    try:
        pedidos = cocina_dao.listar_cola(rol=rol)
    except ErrorPermisoBD as exc:
        error_permiso = exc.mensaje
    except (ErrorConexionBD, ErrorNegocioBD) as exc:
        error_bd = str(exc)
    return render_template("cocina.html", pedidos=pedidos, error_bd=error_bd, error_permiso=error_permiso)


@app.route("/cocina/avanzar", methods=["POST"])
def cocina_avanzar():
    rol = rol_actual()
    try:
        id_pedido = int(request.form.get("id_pedido", "0"))
        estado_actual = request.form.get("estado_actual", "").strip()
        nuevo = cocina_dao.avanzar_estado(id_pedido, estado_actual, rol=rol)
        if nuevo == "En preparación":
            flash(
                f"Pedido #{id_pedido} en preparacion. El inventario se descuento automaticamente "
                "(receta, ingredientes quitados y extras).",
                "success",
            )
        else:
            flash(f"Pedido #{id_pedido} marcado como {nuevo}.", "success")
    except ValueError:
        flash("Pedido no valido.", "error")
    except ErrorPermisoBD as exc:
        flash(exc.mensaje, "permiso")
    except ErrorNegocioBD as exc:
        flash(f"[{exc.tipo}] {exc.mensaje}", "error")
    except ErrorConexionBD as exc:
        flash(str(exc), "error")
    return redirect(url_for("cocina"))


# ------------------------------------------------------------------
# Rol Cliente: sus reservas (vista v_reserva_publica filtrada por cedula, sin login)
# ------------------------------------------------------------------
@app.route("/mis-reservas", methods=["GET"])
def mis_reservas():
    rol = rol_actual()
    cedula = request.args.get("cedula", "").strip()
    reservas_cliente = None
    error_bd = None
    error_permiso = None
    if cedula:
        try:
            reservas_cliente = reserva_dao.listar_reservas_cliente(cedula, rol=rol)
        except ErrorPermisoBD as exc:
            error_permiso = exc.mensaje
        except (ErrorConexionBD, ErrorNegocioBD) as exc:
            error_bd = str(exc)
    return render_template(
        "mis_reservas.html",
        cedula=cedula,
        reservas=reservas_cliente,
        error_bd=error_bd,
        error_permiso=error_permiso,
    )


# ------------------------------------------------------------------
# Rol Mesero: cambiar solo el estado de una mesa
# ------------------------------------------------------------------
@app.route("/mesas/estado", methods=["POST"])
def mesas_estado():
    rol = rol_actual()
    try:
        filas = mesa_dao.cambiar_estado_mesa(
            id_mesa=int(request.form.get("id_mesa", "0")),
            id_estado_mesa=int(request.form.get("id_estado_mesa", "0")),
            rol=rol,
        )
        _flash_resultado_dml(filas, "Estado de la mesa actualizado.", "La mesa no existe.")
    except ValueError:
        flash("Datos de mesa no validos.", "error")
    except ErrorPermisoBD as exc:
        flash(exc.mensaje, "permiso")
    except ErrorNegocioBD as exc:
        flash(f"[{exc.tipo}] {exc.mensaje}", "error")
    except ErrorConexionBD as exc:
        flash(str(exc), "error")
    return redirect(url_for("mesas"))


# ------------------------------------------------------------------
# Rol Mesero / Administrador: tomar pedidos
# ------------------------------------------------------------------
def _entero(nombre: str, defecto: int = 0) -> int:
    return int(request.form.get(nombre, defecto) or defecto)


@app.route("/pedidos", methods=["GET"])
def pedidos():
    rol = rol_actual()
    lista, datos = [], {}
    error_bd = error_permiso = None
    try:
        lista = pedido_dao.listar_pedidos(rol=rol)
        datos = pedido_dao.datos_formulario(rol=rol)
    except ErrorPermisoBD as exc:
        error_permiso = exc.mensaje
    except (ErrorConexionBD, ErrorNegocioBD) as exc:
        error_bd = str(exc)
    return render_template("pedidos.html", pedidos=lista, datos=datos,
                           error_bd=error_bd, error_permiso=error_permiso)


@app.route("/pedidos/crear", methods=["POST"])
def pedidos_crear():
    rol = rol_actual()
    try:
        id_pedido = pedido_dao.crear_pedido(
            _entero("id_mesa"),
            request.form.get("cedula_cliente", "").strip(),
            request.form.get("cedula_empleado", "").strip(),
            rol=rol,
        )
        flash(f"Pedido #{id_pedido} creado. Agregue los platos.", "success")
        return redirect(url_for("pedido_detalle", id_pedido=id_pedido))
    except ValueError:
        flash("Mesa no valida.", "error")
    except ErrorPermisoBD as exc:
        flash(exc.mensaje, "permiso")
    except ErrorNegocioBD as exc:
        flash(f"[{exc.tipo}] {exc.mensaje}", "error")
    except ErrorConexionBD as exc:
        flash(str(exc), "error")
    return redirect(url_for("pedidos"))


@app.route("/pedidos/<int:id_pedido>", methods=["GET"])
def pedido_detalle(id_pedido: int):
    rol = rol_actual()
    pedido, datos = None, {}
    error_bd = error_permiso = None
    try:
        pedido = pedido_dao.obtener_pedido(id_pedido, rol=rol)
        datos = pedido_dao.datos_formulario(rol=rol)
    except ErrorPermisoBD as exc:
        error_permiso = exc.mensaje
    except (ErrorConexionBD, ErrorNegocioBD) as exc:
        error_bd = str(exc)
    if pedido is None and not (error_bd or error_permiso):
        flash(f"El pedido #{id_pedido} no existe.", "error")
        return redirect(url_for("pedidos"))
    return render_template("pedido_detalle.html", pedido=pedido, datos=datos,
                           error_bd=error_bd, error_permiso=error_permiso)


@app.route("/pedidos/<int:id_pedido>/linea", methods=["POST"])
def pedido_linea(id_pedido: int):
    rol = rol_actual()
    try:
        id_ing = _entero("id_ingrediente")
        extra = request.form.get("cantidad_extra", "").strip()
        pedido_dao.agregar_linea(
            id_pedido,
            _entero("id_plato"),
            _entero("cantidad", 1),
            request.form.get("observaciones"),
            id_ing or None,
            request.form.get("tipo_accion") or None,
            Decimal(extra) if extra else None,
            rol=rol,
        )
        flash("Plato agregado al pedido.", "success")
    except (ValueError, InvalidOperation):
        flash("Revise los datos del plato (cantidad y extra deben ser numeros).", "error")
    except ErrorPermisoBD as exc:
        flash(exc.mensaje, "permiso")
    except ErrorNegocioBD as exc:
        flash(f"[{exc.tipo}] {exc.mensaje}", "error")
    except ErrorConexionBD as exc:
        flash(str(exc), "error")
    return redirect(url_for("pedido_detalle", id_pedido=id_pedido))


@app.route("/pedidos/<int:id_pedido>/cancelar", methods=["POST"])
def pedido_cancelar(id_pedido: int):
    rol = rol_actual()
    try:
        pedido_dao.cancelar_pedido(id_pedido, rol=rol)
        flash(f"Pedido #{id_pedido} cancelado.", "success")
    except ErrorPermisoBD as exc:
        flash(exc.mensaje, "permiso")
    except ErrorNegocioBD as exc:
        flash(f"[{exc.tipo}] {exc.mensaje}", "error")
    except ErrorConexionBD as exc:
        flash(str(exc), "error")
    return redirect(url_for("pedido_detalle", id_pedido=id_pedido))


# ------------------------------------------------------------------
# Cliente: reservar sin estar registrado (funcion de PostgreSQL, sin permisos de escritura)
# ------------------------------------------------------------------
@app.route("/reservar", methods=["GET", "POST"])
def reservar():
    rol = rol_actual()
    error_bd = error_permiso = None
    tipos = []
    confirmacion = None
    valores = request.form if request.method == "POST" else {}
    try:
        tipos = cliente_dao.tipos_reserva(rol=rol)
        if request.method == "POST":
            try:
                fecha = datetime.strptime(
                    f"{request.form.get('fecha', '').strip()} {request.form.get('hora', '').strip()}",
                    "%Y-%m-%d %H:%M",
                )
                personas = int(request.form.get("personas", "0") or 0)
                id_tipo = int(request.form.get("id_tipo_reserva", "0") or 0)
            except ValueError:
                flash("Revise la fecha, la hora y la cantidad de personas.", "error")
            else:
                try:
                    confirmacion = cliente_dao.reservar_como_cliente(
                        request.form.get("cedula", ""),
                        request.form.get("nombre", ""),
                        request.form.get("telefono"),
                        request.form.get("email"),
                        fecha,
                        personas,
                        id_tipo,
                        rol=rol,
                    )
                    confirmacion["cedula"] = request.form.get("cedula", "").strip()
                    confirmacion["fecha"] = fecha
                    valores = {}
                except ErrorNegocioBD as exc:
                    flash(exc.mensaje, "error")
    except ErrorPermisoBD as exc:
        error_permiso = exc.mensaje
    except (ErrorConexionBD, ErrorNegocioBD) as exc:
        error_bd = str(exc)
    return render_template("reservar.html", tipos=tipos, confirmacion=confirmacion, valores=valores,
                           error_bd=error_bd, error_permiso=error_permiso)


# ------------------------------------------------------------------
# Mesero / Administrador: registrar un cliente nuevo
# ------------------------------------------------------------------
@app.route("/clientes/crear", methods=["POST"])
def clientes_crear():
    rol = rol_actual()
    try:
        cedula = cliente_dao.crear_cliente(
            request.form.get("cedula", ""),
            request.form.get("nombre", ""),
            request.form.get("telefono"),
            request.form.get("email"),
            rol=rol,
        )
        flash(f"Cliente {cedula} registrado. Ya puede tomarle un pedido o reservarle una mesa.", "success")
    except ErrorPermisoBD as exc:
        flash(exc.mensaje, "permiso")
    except ErrorNegocioBD as exc:
        flash(f"[{exc.tipo}] {exc.mensaje}", "error")
    except ErrorConexionBD as exc:
        flash(str(exc), "error")
    return redirect(url_for("pedidos"))


if __name__ == "__main__":
    puerto = int(os.getenv("FLASK_PORT", "5000"))
    app.run(host="127.0.0.1", port=puerto, debug=False)
