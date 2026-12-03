-- =============================================================
-- ESQUEMA - SISTEMA DE GESTION DE RESTAURANTE (PostgreSQL)
-- Equipo 5 - Bases de Datos
-- Archivo 1 de 6 (corre en orden: esquema, poblar, vistas_permisos, consultas)
-- Contiene solo DROP y CREATE; los datos van en poblar_equipo5.sql
-- =============================================================
--
-- POLITICA DE BORRADO (ON DELETE) - decidida FK por FK:
--   RESTRICT  Catalogos (estados, tipos, categorias) y entidades con historia
--             (cliente, empleado, mesa, plato, menu, ingrediente, pedido):
--             no se borra un padre mientras tenga hijos.
--   CASCADE   Partes que no tienen sentido sin su pedido: detalle,
--             personalizacion y novedad.
--   SET NULL  MovimientoInventario.id_detalle: el movimiento de stock se
--             conserva aunque la linea de venta se borre.
--   Receta -> Plato e Ingrediente: RESTRICT; primero se borran las recetas
--             y despues el plato o el ingrediente, nada queda incompleto.
--
-- CAMBIOS FRENTE AL TALLER 9 (B6) - para justificar en la seccion A:
--   * 8 tablas -> 24. Se agregaron Reserva, TipoReserva, Factura, Novedad, Direccion,
--     Ingrediente, Receta, PersonalizacionDetalle, MovimientoInventario y
--     los catalogos de estado/categoria (EstadoXxx, CategoriaPlato).
--   * Llaves naturales (Numero_mesa, Nombre_plato, Nombre_menu,
--     Nombre_categoria_plato) -> llaves sustitutas id_*. Las cuatro quedan
--     como llaves alternas UNIQUE: Mesa.numero_mesa, Plato.nombre_plato,
--     Menu.nombre_menu y CategoriaPlato.nombre_categoria_plato.
--   * Pedido y DetallePedido: las PK compuestas del Taller 9 pasan a
--     id_pedido e id_detalle (Llaves_candidatas: sin alternas).
--   * Empleado.Nombre_estado_empleado (dependencia transitiva) -> EstadoEmpleado.
--   * Eliminacion de redundancias (BCNF): se eliminaron los atributos derivados
--     Pedido.total y DetallePedido.subtotal para evitar anomalias de
--     actualizacion; se calculan: valor de linea = cantidad_detallepedido *
--     precio_unitario + SUM(precio_ajuste de sus personalizaciones); total del
--     pedido = suma de sus lineas. Se guardan solo las fotos historicas:
--     precio_unitario, precio_ajuste y Factura.monto_total.
--   * Direccion separa la nomenclatura postal en componentes atomicos;
--     una direccion puede relacionarse con varios ingredientes.
--   * Ingrediente.ubicacion se redefine como zona_almacenamiento (nevera,
--     despensa, estanteria): no debe confundirse con la direccion postal.
--   * Ingrediente.stock_actual se conserva a proposito (es derivable de
--     MovimientoInventario) para poder vigilarlo con CHECK (stock_actual >= 0).
--   * Ingrediente.porcion_adicional (nueva): cantidad estandar de un extra, en la
--     unidad del ingrediente (queso 30 g, aguacate 1 unidad). El mesero elige
--     cuantas porciones; la aplicacion inserta UNA fila AGREGAR por porcion en
--     PersonalizacionDetalle, con cantidad_adicional = porcion_adicional y
--     precio_ajuste = precio_adicional (las dos quedan como fotos de la venta).
--
-- REGLAS DE NEGOCIO (validacion duplicada en DAO y PostgreSQL):
--   * Reserva para HOY: la mesa debe estar Disponible o Reservada. Reserva para un
--     dia posterior: el estado actual de la mesa no cuenta (solo capacidad, cierre
--     y cruce de horarios). "Hoy" se mide en hora de Bogota (Neon trabaja en UTC).
--   * La reserva no debe exceder la capacidad de la mesa.
--   * Un ingrediente solo puede asignarse a una Direccion activa.
--   * La reserva y su duracion deben terminar a mas tardar a las 22:00.
--   * No se solapan reservas Pendientes/Confirmadas de la misma mesa.
--   * No se emiten facturas para pedidos Cancelados ni se cancelan pedidos
--     que ya tengan una factura.
--   * Al pasar un pedido a En preparacion se descuenta el inventario (movimientos
--     SALIDA_VENTA + stock_actual), una sola vez; si falta stock, el cambio se rechaza.
--   * Un pedido puede facturarse en varias partes, pero la suma de sus facturas
--     no puede superar el total del pedido: cuando lo iguala queda pagado en su
--     totalidad y no admite mas facturas. Estas reglas requieren triggers, no CHECK simples.
--
-- NOTA: vistas_permisos_equipo5.sql crea las vistas sobre estas tablas; por eso
-- se borran aqui (DROP VIEW IF EXISTS) antes de los DROP TABLE, para poder volver
-- a correr este archivo. Los roles (rol_consulta, rol_operacion) no dependen de las
-- tablas y se conservan; vistas_permisos_ los crea solo si no existen.

-- ==========================================
-- 0. LIMPIEZA (hijos primero, sin CASCADE)
-- ==========================================
DROP VIEW IF EXISTS v_direccion_estandarizada;
DROP VIEW IF EXISTS v_cola_cocina;
DROP VIEW IF EXISTS v_reserva_publica;
DROP VIEW IF EXISTS v_ingrediente_extra;   -- vista retirada: limpia bases montadas con la version anterior
DROP VIEW IF EXISTS v_linea_pedido;
DROP VIEW IF EXISTS v_plato_publico;
DROP VIEW IF EXISTS v_pedido_publico;
DROP VIEW IF EXISTS v_cliente_publico;
DROP TABLE IF EXISTS Novedad;
DROP TABLE IF EXISTS Factura;
DROP TABLE IF EXISTS MovimientoInventario;
DROP TABLE IF EXISTS PersonalizacionDetalle;
DROP TABLE IF EXISTS DetallePedido;
DROP TABLE IF EXISTS Pedido;
DROP TABLE IF EXISTS Receta;
DROP TABLE IF EXISTS Plato;
DROP TABLE IF EXISTS Ingrediente;
DROP TABLE IF EXISTS Direccion;
DROP TABLE IF EXISTS Reserva;
DROP TABLE IF EXISTS Mesa;
DROP TABLE IF EXISTS Cliente;
DROP TABLE IF EXISTS Empleado;
DROP TABLE IF EXISTS Menu;
DROP TABLE IF EXISTS EstadoPedido;
DROP TABLE IF EXISTS EstadoPlato;
DROP TABLE IF EXISTS CategoriaPlato;
DROP TABLE IF EXISTS EstadoMenu;
DROP TABLE IF EXISTS TipoReserva;
DROP TABLE IF EXISTS EstadoReserva;
DROP TABLE IF EXISTS EstadoMesa;
DROP TABLE IF EXISTS EstadoCliente;
DROP TABLE IF EXISTS EstadoEmpleado;

-- ==========================================
-- 1. CATALOGOS BASE Y ESTADOS
-- ==========================================
CREATE TABLE EstadoEmpleado (
    id_estado_empleado SERIAL PRIMARY KEY,
    nombre_estado_empleado VARCHAR(50) NOT NULL UNIQUE
);

CREATE TABLE EstadoMesa (
    id_estado_mesa SERIAL PRIMARY KEY,
    nombre_estado_mesa VARCHAR(50) NOT NULL UNIQUE
);

CREATE TABLE EstadoCliente (
    id_estado_cliente SERIAL PRIMARY KEY,
    nombre_estado_cliente VARCHAR(50) NOT NULL UNIQUE
);

CREATE TABLE EstadoReserva (
    id_estado_reserva SERIAL PRIMARY KEY,
    nombre_estado_reserva VARCHAR(50) NOT NULL UNIQUE
);

CREATE TABLE TipoReserva (
    id_tipo_reserva SERIAL PRIMARY KEY,
    nombre_tipo VARCHAR(50) NOT NULL UNIQUE,
    duracion_horas NUMERIC(4, 2) NOT NULL CHECK (duracion_horas > 0),
    costo_adicional NUMERIC(10, 2) NOT NULL DEFAULT 0.00 CHECK (costo_adicional >= 0),
    descripcion_tipo_reserva TEXT
);

CREATE TABLE EstadoPedido (
    id_estado_pedido SERIAL PRIMARY KEY,
    nombre_estado_pedido VARCHAR(50) NOT NULL UNIQUE
);

CREATE TABLE EstadoPlato (
    id_estado_plato SERIAL PRIMARY KEY,
    nombre_estado_plato VARCHAR(50) NOT NULL UNIQUE
);

CREATE TABLE EstadoMenu (
    id_estado_menu SERIAL PRIMARY KEY,
    nombre_estado_menu VARCHAR(50) NOT NULL UNIQUE
);

CREATE TABLE CategoriaPlato (
    id_categoria_plato SERIAL PRIMARY KEY,
    nombre_categoria_plato VARCHAR(100) NOT NULL UNIQUE,
    descripcion_categoria_plato TEXT
);

-- ==========================================
-- 2. CLIENTES, EMPLEADOS Y MESAS
-- ==========================================
CREATE TABLE Empleado (
    cedula VARCHAR(20) PRIMARY KEY,
    nombre_empleado VARCHAR(100) NOT NULL,
    rol VARCHAR(50) NOT NULL,
    id_estado_empleado INT NOT NULL
        REFERENCES EstadoEmpleado(id_estado_empleado) ON DELETE RESTRICT
);

CREATE TABLE Mesa (
    id_mesa SERIAL PRIMARY KEY,
    numero_mesa INT NOT NULL UNIQUE CHECK (numero_mesa > 0),
    capacidad_mesa INT NOT NULL CHECK (capacidad_mesa > 0),
    id_estado_mesa INT NOT NULL
        REFERENCES EstadoMesa(id_estado_mesa) ON DELETE RESTRICT
);

CREATE TABLE Cliente (
    cedula_cliente VARCHAR(20) PRIMARY KEY,
    nombre_cliente VARCHAR(100) NOT NULL,
    telefono VARCHAR(20),
    email VARCHAR(100),
    fecha_registro TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    id_estado_cliente INT NOT NULL
        REFERENCES EstadoCliente(id_estado_cliente) ON DELETE RESTRICT
);

-- ==========================================
-- 3. RESERVAS
-- ==========================================
CREATE TABLE Reserva (
    id_reserva SERIAL PRIMARY KEY,
    fecha_hora_inicio TIMESTAMP NOT NULL,
    cantidad_personas INT NOT NULL CHECK (cantidad_personas > 0),
    cedula_cliente VARCHAR(20) NOT NULL
        REFERENCES Cliente(cedula_cliente) ON DELETE RESTRICT,
    id_mesa INT NOT NULL
        REFERENCES Mesa(id_mesa) ON DELETE RESTRICT,
    id_tipo_reserva INT NOT NULL
        REFERENCES TipoReserva(id_tipo_reserva) ON DELETE RESTRICT,
    id_estado_reserva INT NOT NULL
        REFERENCES EstadoReserva(id_estado_reserva) ON DELETE RESTRICT
);

-- ==========================================
-- 4. MENU, PLATOS, INGREDIENTES Y RECETAS
-- ==========================================
CREATE TABLE Menu (
    id_menu SERIAL PRIMARY KEY,
    nombre_menu VARCHAR(100) NOT NULL UNIQUE,
    id_estado_menu INT NOT NULL
        REFERENCES EstadoMenu(id_estado_menu) ON DELETE RESTRICT
);

CREATE TABLE Plato (
    id_plato SERIAL PRIMARY KEY,
    nombre_plato VARCHAR(100) NOT NULL UNIQUE,
    descripcion_plato TEXT,
    precio_base NUMERIC(10, 2) NOT NULL CHECK (precio_base >= 0),
    tiempo_preparacion_min INT NOT NULL DEFAULT 15 CHECK (tiempo_preparacion_min >= 0),
    es_personalizable BOOLEAN NOT NULL DEFAULT TRUE,
    id_categoria_plato INT NOT NULL
        REFERENCES CategoriaPlato(id_categoria_plato) ON DELETE RESTRICT,
    id_estado_plato INT NOT NULL
        REFERENCES EstadoPlato(id_estado_plato) ON DELETE RESTRICT,
    id_menu INT NOT NULL
        REFERENCES Menu(id_menu) ON DELETE RESTRICT
);

-- Direccion: los atributos Via_principal, Via_generadora y Placa son
-- compuestos en el modelo E/R. En PostgreSQL se almacenan sus componentes
-- atomicos como columnas. "activa" indica si la direccion puede asignarse
-- a nuevos ingredientes. id_direccion es la PK tecnica de la entidad.
CREATE TABLE Direccion (
    id_direccion SERIAL PRIMARY KEY,
    activa BOOLEAN NOT NULL DEFAULT TRUE,
    tipo_via_principal VARCHAR(10) NOT NULL,
    numero_via_principal VARCHAR(10) NOT NULL,
    letra_via_principal VARCHAR(2),
    sufijo_via_principal VARCHAR(10),
    cuadrante_via_principal VARCHAR(2),
    numero_via_generadora VARCHAR(10) NOT NULL,
    letra_via_generadora VARCHAR(2),
    sufijo_via_generadora VARCHAR(10),
    letra_sufijo_via_generadora VARCHAR(2),
    numero_placa VARCHAR(10) NOT NULL,
    sufijo_placa VARCHAR(10),
    cuadrante_placa VARCHAR(2),
    CONSTRAINT chk_direccion_tipo_via CHECK (
        tipo_via_principal IN (
            'CL', 'KR', 'DG', 'TV', 'AC', 'AK', 'AV', 'AU',
            'CQ', 'CV', 'BL', 'CAM', 'CT', 'PRJ', 'PJ', 'PS', 'TC', 'VT'
        )
    ),
    CONSTRAINT chk_direccion_cuadrantes CHECK (
        (cuadrante_via_principal IS NULL OR UPPER(cuadrante_via_principal) IN ('N', 'S', 'E', 'O'))
        AND (cuadrante_placa IS NULL OR UPPER(cuadrante_placa) IN ('N', 'S', 'E', 'O'))
    ),
    CONSTRAINT chk_direccion_numeros_no_vacios CHECK (
        BTRIM(numero_via_principal) <> ''
        AND BTRIM(numero_via_generadora) <> ''
        AND BTRIM(numero_placa) <> ''
    )
);

CREATE TABLE Ingrediente (
    id_ingrediente SERIAL PRIMARY KEY,
    nombre_ingrediente VARCHAR(100) NOT NULL,
    unidad_medida VARCHAR(20) NOT NULL,
    stock_actual NUMERIC(10, 3) NOT NULL DEFAULT 0.000 CHECK (stock_actual >= 0),
    stock_minimo NUMERIC(10, 3) NOT NULL DEFAULT 0.000 CHECK (stock_minimo >= 0),
    precio_adicional NUMERIC(10, 2) NOT NULL DEFAULT 0.00 CHECK (precio_adicional >= 0),
    -- Porcion estandar de un extra (en la unidad del ingrediente). Sin DEFAULT: cada
    -- ingrediente debe decidirla de forma explicita.
    porcion_adicional NUMERIC(10, 3) NOT NULL CHECK (porcion_adicional > 0),
    id_direccion INT NOT NULL,
    zona_almacenamiento VARCHAR(100),
    CONSTRAINT fk_ingrediente_direccion
        FOREIGN KEY (id_direccion)
        REFERENCES Direccion(id_direccion) ON DELETE RESTRICT,
    -- Regla de negocio: la unidad de medida es de dominio cerrado.
    CONSTRAINT chk_ingrediente_unidad
        CHECK (unidad_medida IN ('g', 'ml', 'unidad'))
);

CREATE TABLE Receta (
    id_receta SERIAL PRIMARY KEY,
    id_plato INT NOT NULL
        REFERENCES Plato(id_plato) ON DELETE RESTRICT,
    id_ingrediente INT NOT NULL
        REFERENCES Ingrediente(id_ingrediente) ON DELETE RESTRICT,
    cantidad_cruda_requerida NUMERIC(10, 3) NOT NULL CHECK (cantidad_cruda_requerida > 0),
    CONSTRAINT uq_receta_plato_ingrediente UNIQUE (id_plato, id_ingrediente)
);

-- ==========================================
-- 5. PEDIDOS Y DETALLE DE CONSUMO
-- ==========================================
CREATE TABLE Pedido (
    id_pedido SERIAL PRIMARY KEY,
    fecha_creacion TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    cedula_empleado VARCHAR(20) NOT NULL
        REFERENCES Empleado(cedula) ON DELETE RESTRICT,
    id_mesa INT NOT NULL
        REFERENCES Mesa(id_mesa) ON DELETE RESTRICT,
    cedula_cliente VARCHAR(20) NOT NULL
        REFERENCES Cliente(cedula_cliente) ON DELETE RESTRICT,
    id_estado_pedido INT NOT NULL
        REFERENCES EstadoPedido(id_estado_pedido) ON DELETE RESTRICT
);

CREATE TABLE DetallePedido (
    id_detalle SERIAL PRIMARY KEY,
    id_pedido INT NOT NULL
        REFERENCES Pedido(id_pedido) ON DELETE CASCADE,
    id_plato INT NOT NULL
        REFERENCES Plato(id_plato) ON DELETE RESTRICT,
    cantidad_detallepedido INT NOT NULL DEFAULT 1 CHECK (cantidad_detallepedido > 0),
    -- Precio cobrado en el momento de la venta (foto historica: el precio_base
    -- del plato puede cambiar despues sin alterar ventas pasadas).
    precio_unitario NUMERIC(10, 2) NOT NULL CHECK (precio_unitario >= 0),
    observaciones TEXT
);

CREATE TABLE PersonalizacionDetalle (
    id_personalizacion SERIAL PRIMARY KEY,
    id_detalle INT NOT NULL
        REFERENCES DetallePedido(id_detalle) ON DELETE CASCADE,
    id_ingrediente INT NOT NULL
        REFERENCES Ingrediente(id_ingrediente) ON DELETE RESTRICT,
    tipo_accion VARCHAR(20) NOT NULL CHECK (tipo_accion IN ('AGREGAR', 'QUITAR')),
    cantidad_adicional NUMERIC(10, 3) DEFAULT 1.000,
    -- Foto del recargo cobrado por esta personalizacion (0 si es QUITAR). Se copia de
    -- Ingrediente.precio_adicional al vender; si ese precio cambia, la venta no cambia.
    precio_ajuste NUMERIC(10, 2) NOT NULL DEFAULT 0.00 CHECK (precio_ajuste >= 0),
    CONSTRAINT chk_personalizacion_reglas CHECK (
        (tipo_accion = 'AGREGAR' AND cantidad_adicional > 0) OR
        (tipo_accion = 'QUITAR' AND (cantidad_adicional IS NULL OR cantidad_adicional = 0))
    )
);

-- ==========================================
-- 6. INVENTARIO, FACTURA Y NOVEDADES
-- ==========================================
CREATE TABLE MovimientoInventario (
    id_movimiento SERIAL PRIMARY KEY,
    id_ingrediente INT NOT NULL
        REFERENCES Ingrediente(id_ingrediente) ON DELETE RESTRICT,
    id_detalle INT
        REFERENCES DetallePedido(id_detalle) ON DELETE SET NULL,
    tipo_movimiento VARCHAR(50) NOT NULL,
    cantidad_movimiento NUMERIC(10, 3) NOT NULL,
    fecha_hora_movimiento TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    -- Regla de negocio: una venta nunca suma stock y una compra nunca lo resta.
    CONSTRAINT chk_movimiento_signo CHECK (
        (tipo_movimiento = 'SALIDA_VENTA'   AND cantidad_movimiento < 0) OR
        (tipo_movimiento = 'ENTRADA_COMPRA' AND cantidad_movimiento > 0)
    )
);

CREATE TABLE Factura (
    numero_factura VARCHAR(50) PRIMARY KEY,
    fecha_emision TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    -- Foto de lo cobrado al emitir la factura (un pedido puede tener n facturas).
    monto_total NUMERIC(10, 2) NOT NULL CHECK (monto_total >= 0),
    metodo_pago VARCHAR(50) NOT NULL,
    id_pedido INT NOT NULL
        REFERENCES Pedido(id_pedido) ON DELETE RESTRICT,
    CONSTRAINT chk_factura_metodo_pago
        CHECK (metodo_pago IN ('Efectivo', 'Tarjeta', 'Transferencia'))
);

CREATE TABLE Novedad (
    id_novedad SERIAL PRIMARY KEY,
    fecha_hora_novedad TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    descripcion_novedad TEXT NOT NULL,
    id_pedido INT NOT NULL
        REFERENCES Pedido(id_pedido) ON DELETE CASCADE,
    id_estado_pedido INT NOT NULL
        REFERENCES EstadoPedido(id_estado_pedido) ON DELETE RESTRICT
);

-- =============================================================
-- 8. REGLAS DE NEGOCIO TAMBIEN VIGILADAS POR POSTGRESQL
-- La aplicacion vuelve a validar estas reglas en sus DAO. Los triggers
-- evitan que una insercion directa desde otro cliente SQL las omita.
-- =============================================================

CREATE OR REPLACE FUNCTION fn_validar_reserva_negocio()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
DECLARE
    v_estado_reserva TEXT;
    v_estado_mesa TEXT;
    v_capacidad INTEGER;
    v_duracion NUMERIC(4, 2);
    v_fin TIMESTAMP;
    v_cierre TIMESTAMP;
    v_reserva_conflicto INTEGER;
    v_hoy DATE := (NOW() AT TIME ZONE 'America/Bogota')::date;
BEGIN
    SELECT er.nombre_estado_reserva
      INTO v_estado_reserva
      FROM EstadoReserva er
     WHERE er.id_estado_reserva = NEW.id_estado_reserva;

    IF v_estado_reserva IS NULL THEN
        RAISE EXCEPTION 'El estado de reserva indicado no existe.'
            USING ERRCODE = '23503';
    END IF;

    -- Los estados terminales no ocupan horario ni deben bloquear una cancelacion.
    IF v_estado_reserva NOT IN ('Pendiente', 'Confirmada') THEN
        RETURN NEW;
    END IF;

    -- Serializa las solicitudes de una misma mesa dentro de la transaccion.
    PERFORM pg_advisory_xact_lock(53001, NEW.id_mesa);

    SELECT m.capacidad_mesa, em.nombre_estado_mesa
      INTO v_capacidad, v_estado_mesa
      FROM Mesa m
      JOIN EstadoMesa em ON em.id_estado_mesa = m.id_estado_mesa
     WHERE m.id_mesa = NEW.id_mesa
     FOR UPDATE OF m;

    IF NOT FOUND THEN
        RAISE EXCEPTION 'La mesa seleccionada no existe.'
            USING ERRCODE = '23503';
    END IF;

    -- El estado de la mesa describe el momento actual: solo bloquea reservas de hoy.
    -- Una reserva para un dia posterior se valida por capacidad, cierre y horarios.
    IF NEW.fecha_hora_inicio::date <= v_hoy
       AND LOWER(BTRIM(v_estado_mesa)) NOT IN ('disponible', 'reservada') THEN
        RAISE EXCEPTION 'La mesa % no se puede reservar hoy porque su estado actual es %.',
            NEW.id_mesa, v_estado_mesa
            USING ERRCODE = 'P0001';
    END IF;

    IF NEW.cantidad_personas > v_capacidad THEN
        RAISE EXCEPTION 'La cantidad de personas (%) supera la capacidad de la mesa (%).',
            NEW.cantidad_personas, v_capacidad
            USING ERRCODE = 'P0001';
    END IF;

    SELECT tr.duracion_horas
      INTO v_duracion
      FROM TipoReserva tr
     WHERE tr.id_tipo_reserva = NEW.id_tipo_reserva;

    IF v_duracion IS NULL THEN
        RAISE EXCEPTION 'El tipo de reserva indicado no existe.'
            USING ERRCODE = '23503';
    END IF;

    v_fin := NEW.fecha_hora_inicio + v_duracion * INTERVAL '1 hour';
    v_cierre := DATE_TRUNC('day', NEW.fecha_hora_inicio) + INTERVAL '22 hours';

    IF NEW.fecha_hora_inicio >= v_cierre
       OR v_fin > v_cierre
       OR v_fin::date <> NEW.fecha_hora_inicio::date THEN
        RAISE EXCEPTION 'La reserva y su duracion deben terminar a mas tardar a las 22:00.'
            USING ERRCODE = 'P0001';
    END IF;

    SELECT r.id_reserva
      INTO v_reserva_conflicto
      FROM Reserva r
      JOIN TipoReserva tr ON tr.id_tipo_reserva = r.id_tipo_reserva
      JOIN EstadoReserva er ON er.id_estado_reserva = r.id_estado_reserva
     WHERE r.id_mesa = NEW.id_mesa
       AND er.nombre_estado_reserva IN ('Pendiente', 'Confirmada')
       AND (TG_OP = 'INSERT' OR r.id_reserva <> NEW.id_reserva)
       AND r.fecha_hora_inicio < v_fin
       AND NEW.fecha_hora_inicio <
           r.fecha_hora_inicio + tr.duracion_horas * INTERVAL '1 hour'
     ORDER BY r.fecha_hora_inicio
     LIMIT 1;

    IF v_reserva_conflicto IS NOT NULL THEN
        RAISE EXCEPTION 'La mesa % tiene un cruce con la reserva activa #% .',
            NEW.id_mesa, v_reserva_conflicto
            USING ERRCODE = 'P0001';
    END IF;

    RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS trg_validar_reserva_negocio ON Reserva;
CREATE TRIGGER trg_validar_reserva_negocio
BEFORE INSERT OR UPDATE ON Reserva
FOR EACH ROW
EXECUTE FUNCTION fn_validar_reserva_negocio();

CREATE OR REPLACE FUNCTION fn_validar_factura_pedido_no_cancelado()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
DECLARE
    v_estado_pedido TEXT;
BEGIN
    SELECT ep.nombre_estado_pedido
      INTO v_estado_pedido
      FROM Pedido p
      JOIN EstadoPedido ep ON ep.id_estado_pedido = p.id_estado_pedido
     WHERE p.id_pedido = NEW.id_pedido
     FOR UPDATE OF p;

    IF NOT FOUND THEN
        RAISE EXCEPTION 'El pedido asociado a la factura no existe.'
            USING ERRCODE = '23503';
    END IF;

    IF LOWER(BTRIM(v_estado_pedido)) = 'cancelado' THEN
        RAISE EXCEPTION 'No se puede emitir ni asociar una factura a un pedido Cancelado.'
            USING ERRCODE = 'P0001';
    END IF;

    RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS trg_factura_pedido_no_cancelado ON Factura;
CREATE TRIGGER trg_factura_pedido_no_cancelado
BEFORE INSERT OR UPDATE ON Factura
FOR EACH ROW
EXECUTE FUNCTION fn_validar_factura_pedido_no_cancelado();

-- Un pedido se puede facturar en varias partes (n facturas), pero la suma de sus
-- facturas no puede superar el total del pedido. El total se calcula igual que en
-- v_pedido_publico: cantidad x precio_unitario + recargos de personalizacion.
-- El nombre del trigger ordena despues de trg_factura_pedido_no_cancelado, que ya
-- bloquea la fila del pedido; asi dos cobros simultaneos del mismo pedido se hacen
-- uno tras otro.
CREATE OR REPLACE FUNCTION fn_validar_factura_saldo()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
DECLARE
    v_total NUMERIC(12, 2);
    v_cobrado NUMERIC(12, 2);
BEGIN
    SELECT COALESCE(SUM(d.cantidad_detallepedido * d.precio_unitario
                        + COALESCE((SELECT SUM(pd.precio_ajuste)
                                    FROM PersonalizacionDetalle pd
                                    WHERE pd.id_detalle = d.id_detalle), 0)), 0)
      INTO v_total
      FROM DetallePedido d
     WHERE d.id_pedido = NEW.id_pedido;

    SELECT COALESCE(SUM(f.monto_total), 0)
      INTO v_cobrado
      FROM Factura f
     WHERE f.id_pedido = NEW.id_pedido
       AND (TG_OP = 'INSERT' OR f.numero_factura <> OLD.numero_factura);

    IF v_cobrado >= v_total THEN
        RAISE EXCEPTION 'El pedido % ya esta pagado en su totalidad (facturado % de %).',
            NEW.id_pedido, v_cobrado, v_total
            USING ERRCODE = 'P0001';
    END IF;

    IF v_cobrado + NEW.monto_total > v_total THEN
        RAISE EXCEPTION 'La factura excede el saldo del pedido %: saldo pendiente %, factura %.',
            NEW.id_pedido, v_total - v_cobrado, NEW.monto_total
            USING ERRCODE = 'P0001';
    END IF;

    RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS trg_factura_saldo ON Factura;
CREATE TRIGGER trg_factura_saldo
BEFORE INSERT OR UPDATE OF monto_total, id_pedido ON Factura
FOR EACH ROW
EXECUTE FUNCTION fn_validar_factura_saldo();

CREATE OR REPLACE FUNCTION fn_impedir_cancelar_pedido_facturado()
RETURNS TRIGGER
LANGUAGE plpgsql
SECURITY DEFINER SET search_path = public, pg_temp   -- el chef cambia estados pero no lee Factura
AS $$
DECLARE
    v_nuevo_estado TEXT;
BEGIN
    IF NEW.id_estado_pedido IS DISTINCT FROM OLD.id_estado_pedido THEN
        SELECT ep.nombre_estado_pedido
          INTO v_nuevo_estado
          FROM EstadoPedido ep
         WHERE ep.id_estado_pedido = NEW.id_estado_pedido;

        IF LOWER(BTRIM(COALESCE(v_nuevo_estado, ''))) = 'cancelado'
           AND EXISTS (SELECT 1 FROM Factura f WHERE f.id_pedido = OLD.id_pedido) THEN
            RAISE EXCEPTION 'No se puede cancelar un pedido que ya tiene una factura asociada.'
                USING ERRCODE = 'P0001';
        END IF;
    END IF;

    RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS trg_impedir_cancelar_pedido_facturado ON Pedido;
CREATE TRIGGER trg_impedir_cancelar_pedido_facturado
BEFORE UPDATE OF id_estado_pedido ON Pedido
FOR EACH ROW
EXECUTE FUNCTION fn_impedir_cancelar_pedido_facturado();

-- Al pasar un pedido a En preparacion se descuenta el inventario, una sola vez:
--   * por cada linea: receta x cantidad, salvo el ingrediente que el cliente QUITO;
--   * por cada personalizacion AGREGAR: su cantidad_adicional (una fila por porcion).
-- Se registra un MovimientoInventario SALIDA_VENTA por cada consumo y se baja
-- Ingrediente.stock_actual. Si falta stock, el cambio de estado se rechaza completo.
-- SECURITY DEFINER: lo ejecuta con los permisos de quien creo las tablas, asi el chef
-- (que solo puede cambiar el estado) no necesita permisos de escritura sobre inventario.
CREATE OR REPLACE FUNCTION fn_descontar_inventario_pedido()
RETURNS TRIGGER
LANGUAGE plpgsql
SECURITY DEFINER SET search_path = public, pg_temp
AS $$
DECLARE
    v_estado TEXT;
    v_faltante TEXT;
BEGIN
    SELECT ep.nombre_estado_pedido INTO v_estado
      FROM EstadoPedido ep
     WHERE ep.id_estado_pedido = NEW.id_estado_pedido;

    IF v_estado IS DISTINCT FROM 'En preparación' THEN
        RETURN NEW;
    END IF;

    -- Idempotente: si el pedido ya tiene salidas de inventario, no se descuenta dos veces.
    IF EXISTS (SELECT 1
                 FROM MovimientoInventario m
                 JOIN DetallePedido d ON d.id_detalle = m.id_detalle
                WHERE d.id_pedido = NEW.id_pedido
                  AND m.tipo_movimiento = 'SALIDA_VENTA') THEN
        RETURN NEW;
    END IF;

    INSERT INTO MovimientoInventario (id_ingrediente, id_detalle, tipo_movimiento, cantidad_movimiento)
    SELECT r.id_ingrediente, d.id_detalle, 'SALIDA_VENTA',
           -(r.cantidad_cruda_requerida * d.cantidad_detallepedido)
      FROM DetallePedido d
      JOIN Receta r ON r.id_plato = d.id_plato
     WHERE d.id_pedido = NEW.id_pedido
       AND NOT EXISTS (SELECT 1
                         FROM PersonalizacionDetalle pd
                        WHERE pd.id_detalle = d.id_detalle
                          AND pd.id_ingrediente = r.id_ingrediente
                          AND pd.tipo_accion = 'QUITAR');

    INSERT INTO MovimientoInventario (id_ingrediente, id_detalle, tipo_movimiento, cantidad_movimiento)
    SELECT pd.id_ingrediente, pd.id_detalle, 'SALIDA_VENTA', -pd.cantidad_adicional
      FROM PersonalizacionDetalle pd
      JOIN DetallePedido d ON d.id_detalle = pd.id_detalle
     WHERE d.id_pedido = NEW.id_pedido
       AND pd.tipo_accion = 'AGREGAR';

    -- Stock insuficiente: mensaje claro (el CHECK de stock_actual lo rechazaria igual).
    SELECT i.nombre_ingrediente || ' (necesita ' || u.usado || ' ' || i.unidad_medida
           || ', hay ' || i.stock_actual || ')'
      INTO v_faltante
      FROM Ingrediente i
      JOIN (SELECT m.id_ingrediente, SUM(-m.cantidad_movimiento) AS usado
              FROM MovimientoInventario m
              JOIN DetallePedido d ON d.id_detalle = m.id_detalle
             WHERE d.id_pedido = NEW.id_pedido AND m.tipo_movimiento = 'SALIDA_VENTA'
             GROUP BY m.id_ingrediente) u ON u.id_ingrediente = i.id_ingrediente
     WHERE i.stock_actual < u.usado
     ORDER BY i.nombre_ingrediente
     LIMIT 1;

    IF v_faltante IS NOT NULL THEN
        RAISE EXCEPTION 'Stock insuficiente para preparar el pedido %: %.', NEW.id_pedido, v_faltante
            USING ERRCODE = 'P0001';
    END IF;

    UPDATE Ingrediente i
       SET stock_actual = i.stock_actual - u.usado
      FROM (SELECT m.id_ingrediente, SUM(-m.cantidad_movimiento) AS usado
              FROM MovimientoInventario m
              JOIN DetallePedido d ON d.id_detalle = m.id_detalle
             WHERE d.id_pedido = NEW.id_pedido AND m.tipo_movimiento = 'SALIDA_VENTA'
             GROUP BY m.id_ingrediente) u
     WHERE i.id_ingrediente = u.id_ingrediente;

    RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS trg_descontar_inventario ON Pedido;
CREATE TRIGGER trg_descontar_inventario
AFTER UPDATE OF id_estado_pedido ON Pedido
FOR EACH ROW
WHEN (OLD.id_estado_pedido IS DISTINCT FROM NEW.id_estado_pedido)
EXECUTE FUNCTION fn_descontar_inventario_pedido();

-- Una direccion inactiva puede seguir asociada a ingredientes historicos,
-- pero no puede asignarse a un ingrediente nuevo ni reemplazar su direccion.
CREATE OR REPLACE FUNCTION fn_validar_direccion_ingrediente_activa()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
DECLARE
    v_activa BOOLEAN;
BEGIN
    IF TG_OP = 'INSERT' THEN
        SELECT d.activa INTO v_activa
        FROM Direccion d
        WHERE d.id_direccion = NEW.id_direccion;
    ELSIF NEW.id_direccion IS DISTINCT FROM OLD.id_direccion THEN
        SELECT d.activa INTO v_activa
        FROM Direccion d
        WHERE d.id_direccion = NEW.id_direccion;
    ELSE
        RETURN NEW;
    END IF;

    IF NOT FOUND THEN
        RAISE EXCEPTION 'La direccion seleccionada no existe.'
            USING ERRCODE = '23503';
    END IF;

    IF v_activa IS NOT TRUE THEN
        RAISE EXCEPTION 'No se puede asignar una direccion inactiva a un ingrediente.'
            USING ERRCODE = 'P0001';
    END IF;
    RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS trg_validar_direccion_ingrediente_activa ON Ingrediente;
CREATE TRIGGER trg_validar_direccion_ingrediente_activa
BEFORE INSERT OR UPDATE OF id_direccion ON Ingrediente
FOR EACH ROW
EXECUTE FUNCTION fn_validar_direccion_ingrediente_activa();

-- ==========================================
-- 9. INDICES
-- ==========================================
CREATE INDEX idx_plato_menu ON Plato(id_menu);
CREATE INDEX idx_pedido_cliente ON Pedido(cedula_cliente);
CREATE INDEX idx_pedido_mesa ON Pedido(id_mesa);
CREATE INDEX idx_pedido_empleado ON Pedido(cedula_empleado);
CREATE INDEX idx_detalle_pedido ON DetallePedido(id_pedido);
CREATE INDEX idx_personalizacion_detalle ON PersonalizacionDetalle(id_detalle);
CREATE INDEX idx_movimiento_ingrediente ON MovimientoInventario(id_ingrediente);
CREATE INDEX idx_movimiento_detalle ON MovimientoInventario(id_detalle);
CREATE INDEX idx_reserva_fecha ON Reserva(fecha_hora_inicio);
CREATE INDEX idx_ingrediente_direccion ON Ingrediente(id_direccion);
CREATE INDEX idx_reserva_mesa_estado_fecha ON Reserva(id_mesa, id_estado_reserva, fecha_hora_inicio);
CREATE INDEX idx_factura_pedido ON Factura(id_pedido);