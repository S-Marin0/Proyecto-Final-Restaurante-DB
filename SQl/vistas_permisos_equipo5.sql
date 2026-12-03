-- =============================================================
-- VISTAS Y PERMISOS - SISTEMA DE GESTION DE RESTAURANTE (PostgreSQL)
-- Equipo 5 - Bases de Datos
-- Archivo 3 de 6. Corre sin errores despues de esquema_ y poblar_, y se puede
-- volver a correr (esquema_equipo5.sql borra las vistas antes que las tablas).
-- Las pruebas de rechazo (SET ROLE, REVOKE) estan en pruebas_equipo5.sql, P16 a P19:
-- aqui los errores no son el resultado esperado.
-- Sin contrasenas en este archivo: los roles rol_* son NOLOGIN (se prueban con SET ROLE)
-- y los usuarios de la aplicacion (app_consulta, app_operacion) se crean sin clave;
-- la clave se pone aparte, a mano, y nunca se entrega (ver LEEME de la aplicacion).
-- =============================================================

-- -------------------------------------------------------------
-- 1. VISTAS
-- -------------------------------------------------------------

-- Vista 1 (junta 5 tablas para una pregunta frecuente: "como va cada pedido
-- y cuanto suma"). El total no se guarda en Pedido: se calcula desde las
-- lineas (cantidad x precio_unitario + recargos de personalizacion).
CREATE OR REPLACE VIEW v_pedido_publico AS
SELECT p.id_pedido,
       p.fecha_creacion,
       m.numero_mesa,
       ep.nombre_estado_pedido,
       e.nombre_empleado AS mesero,
       c.nombre_cliente,
       COALESCE((
         SELECT SUM(d.cantidad_detallepedido * d.precio_unitario
                    + COALESCE((SELECT SUM(pd.precio_ajuste)
                                FROM PersonalizacionDetalle pd
                                WHERE pd.id_detalle = d.id_detalle), 0))
         FROM DetallePedido d
         WHERE d.id_pedido = p.id_pedido), 0) AS total_pedido
FROM Pedido p
JOIN Mesa m          ON m.id_mesa = p.id_mesa
JOIN EstadoPedido ep ON ep.id_estado_pedido = p.id_estado_pedido
JOIN Empleado e      ON e.cedula = p.cedula_empleado
LEFT JOIN Cliente c  ON c.cedula_cliente = p.cedula_cliente;

-- Vista 2 (oculta columnas sensibles): del cliente NO se exponen cedula,
-- telefono ni email; solo nombre, fecha de registro y estado.
CREATE OR REPLACE VIEW v_cliente_publico AS
SELECT c.nombre_cliente,
       c.fecha_registro,
       ec.nombre_estado_cliente
FROM Cliente c
JOIN EstadoCliente ec ON ec.id_estado_cliente = c.id_estado_cliente;

-- Vista 3 (para la pantalla de busqueda): la carta sin ids internos.
CREATE OR REPLACE VIEW v_plato_publico AS
SELECT p.nombre_plato,
       cp.nombre_categoria_plato,
       p.precio_base,
       p.tiempo_preparacion_min,
       ep.nombre_estado_plato
FROM Plato p
JOIN CategoriaPlato cp ON cp.id_categoria_plato = p.id_categoria_plato
JOIN EstadoPlato ep    ON ep.id_estado_plato   = p.id_estado_plato;

-- Vista 4 (para reportes): una fila por linea de pedido, con el importe ya
-- calculado (cantidad x precio_unitario + recargos). La aplicacion agrupa
-- sobre esta vista con GROUP BY / HAVING.
CREATE OR REPLACE VIEW v_linea_pedido AS
SELECT d.id_detalle,
       pe.id_pedido,
       pe.fecha_creacion::date AS dia,
       es.nombre_estado_pedido,
       p.nombre_plato,
       cp.nombre_categoria_plato,
       d.cantidad_detallepedido AS cantidad,
       d.cantidad_detallepedido * d.precio_unitario
         + COALESCE((SELECT SUM(pd.precio_ajuste)
                     FROM PersonalizacionDetalle pd
                     WHERE pd.id_detalle = d.id_detalle), 0) AS importe
FROM DetallePedido d
JOIN Pedido pe          ON pe.id_pedido = d.id_pedido
JOIN EstadoPedido es    ON es.id_estado_pedido = pe.id_estado_pedido
JOIN Plato p            ON p.id_plato = d.id_plato
JOIN CategoriaPlato cp  ON cp.id_categoria_plato = p.id_categoria_plato;

-- Vista 5 (rol Cliente): una reserva con lo minimo para que el cliente la reconozca.
-- Expone la cedula solo para que la aplicacion filtre "mis reservas" (WHERE cedula_cliente = ?);
-- no trae telefono, email ni datos de otros clientes. No hay login: la cedula es el filtro.
CREATE OR REPLACE VIEW v_reserva_publica AS
SELECT r.id_reserva,
       r.cedula_cliente,
       r.fecha_hora_inicio,
       r.fecha_hora_inicio + tr.duracion_horas * INTERVAL '1 hour' AS fecha_hora_fin,
       r.cantidad_personas,
       m.numero_mesa,
       tr.nombre_tipo,
       er.nombre_estado_reserva
FROM Reserva r
JOIN Mesa m           ON m.id_mesa = r.id_mesa
JOIN TipoReserva tr   ON tr.id_tipo_reserva = r.id_tipo_reserva
JOIN EstadoReserva er ON er.id_estado_reserva = r.id_estado_reserva;

-- Vista 6 (rol Chef): la cola de cocina. Pedidos Pendiente / En preparacion / Listo con sus
-- platos y personalizaciones, SIN precios, totales, cliente ni facturas.
CREATE OR REPLACE VIEW v_cola_cocina AS
SELECT p.id_pedido,
       p.fecha_creacion,
       m.numero_mesa,
       ep.id_estado_pedido,
       ep.nombre_estado_pedido,
       d.id_detalle,
       pl.nombre_plato,
       d.cantidad_detallepedido AS cantidad,
       d.observaciones,
       (SELECT STRING_AGG(CASE pd.tipo_accion WHEN 'QUITAR' THEN 'sin ' ELSE 'extra ' END
                          || i.nombre_ingrediente, ', ' ORDER BY i.nombre_ingrediente)
        FROM PersonalizacionDetalle pd
        JOIN Ingrediente i ON i.id_ingrediente = pd.id_ingrediente
        WHERE pd.id_detalle = d.id_detalle) AS personalizacion
FROM Pedido p
JOIN Mesa m          ON m.id_mesa = p.id_mesa
JOIN EstadoPedido ep ON ep.id_estado_pedido = p.id_estado_pedido
JOIN DetallePedido d ON d.id_pedido = p.id_pedido
JOIN Plato pl        ON pl.id_plato = d.id_plato
WHERE ep.nombre_estado_pedido IN ('Pendiente', 'En preparación', 'Listo');

-- Vista: los atributos compuestos del E/R se presentan como una sola direccion legible.
-- En la tabla Direccion solo existen los componentes definidos por el equipo.
DROP VIEW IF EXISTS v_direccion_estandarizada;
CREATE VIEW v_direccion_estandarizada AS
WITH componentes AS (
    SELECT
        d.id_direccion,
        d.activa,
        d.tipo_via_principal,
        d.numero_via_principal,
        d.letra_via_principal,
        d.sufijo_via_principal,
        d.cuadrante_via_principal,
        d.numero_via_generadora,
        d.letra_via_generadora,
        d.sufijo_via_generadora,
        d.letra_sufijo_via_generadora,
        d.numero_placa,
        d.sufijo_placa,
        d.cuadrante_placa,
        CONCAT_WS(' ',
            CASE d.tipo_via_principal
                WHEN 'CL' THEN 'Calle'
                WHEN 'KR' THEN 'Carrera'
                WHEN 'DG' THEN 'Diagonal'
                WHEN 'TV' THEN 'Transversal'
                WHEN 'AC' THEN 'Avenida Calle'
                WHEN 'AK' THEN 'Avenida Carrera'
                WHEN 'AV' THEN 'Avenida'
                WHEN 'AU' THEN 'Autopista'
                WHEN 'CQ' THEN 'Circular'
                WHEN 'CV' THEN 'Circunvalar'
                WHEN 'BL' THEN 'Boulevard'
                WHEN 'CAM' THEN 'Camino'
                WHEN 'CT' THEN 'Carretera'
                WHEN 'PRJ' THEN 'Proyectada'
                WHEN 'PJ' THEN 'Pasaje'
                WHEN 'PS' THEN 'Paseo'
                WHEN 'TC' THEN 'Troncal'
                WHEN 'VT' THEN 'Variante'
                ELSE d.tipo_via_principal
            END,
            CONCAT(
                BTRIM(d.numero_via_principal),
                COALESCE(UPPER(NULLIF(BTRIM(d.letra_via_principal), '')), ''),
                CASE WHEN NULLIF(BTRIM(d.sufijo_via_principal), '') IS NOT NULL
                     THEN ' ' || UPPER(BTRIM(d.sufijo_via_principal)) ELSE '' END,
                CASE WHEN NULLIF(BTRIM(d.cuadrante_via_principal), '') IS NOT NULL
                     THEN ' ' || CASE UPPER(BTRIM(d.cuadrante_via_principal))
                         WHEN 'N' THEN 'Norte' WHEN 'S' THEN 'Sur'
                         WHEN 'E' THEN 'Este' WHEN 'O' THEN 'Oeste' END
                     ELSE '' END
            )
        ) AS via_principal_formateada,
        CONCAT(
            BTRIM(d.numero_via_generadora),
            COALESCE(UPPER(NULLIF(BTRIM(d.letra_via_generadora), '')), ''),
            CASE WHEN NULLIF(BTRIM(d.sufijo_via_generadora), '') IS NOT NULL
                 THEN ' ' || UPPER(BTRIM(d.sufijo_via_generadora)) ELSE '' END,
            COALESCE(UPPER(NULLIF(BTRIM(d.letra_sufijo_via_generadora), '')), '')
        ) AS via_generadora_formateada,
        CONCAT(
            BTRIM(d.numero_placa),
            CASE WHEN NULLIF(BTRIM(d.sufijo_placa), '') IS NOT NULL
                 THEN ' ' || UPPER(BTRIM(d.sufijo_placa)) ELSE '' END,
            CASE WHEN NULLIF(BTRIM(d.cuadrante_placa), '') IS NOT NULL
                 THEN ' ' || CASE UPPER(BTRIM(d.cuadrante_placa))
                     WHEN 'N' THEN 'Norte' WHEN 'S' THEN 'Sur'
                     WHEN 'E' THEN 'Este' WHEN 'O' THEN 'Oeste' END
                 ELSE '' END
        ) AS placa_formateada
    FROM Direccion d
)
SELECT
    id_direccion,
    activa,
    tipo_via_principal,
    numero_via_principal,
    letra_via_principal,
    sufijo_via_principal,
    cuadrante_via_principal,
    numero_via_generadora,
    letra_via_generadora,
    sufijo_via_generadora,
    letra_sufijo_via_generadora,
    numero_placa,
    sufijo_placa,
    cuadrante_placa,
    via_principal_formateada || ' # ' ||
        via_generadora_formateada || '-' || placa_formateada AS direccion_estandarizada
FROM componentes;

-- -------------------------------------------------------------
-- 2. ROLES (NOLOGIN: no tienen contrasena, se usan con SET ROLE)
-- -------------------------------------------------------------
-- CREATE ROLE no tiene IF NOT EXISTS: el bloque DO lo hace re-ejecutable.
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'rol_consulta') THEN
        CREATE ROLE rol_consulta NOLOGIN;      -- Cliente
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'rol_operacion') THEN
        CREATE ROLE rol_operacion NOLOGIN;     -- Administrador
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'rol_mesero') THEN
        CREATE ROLE rol_mesero NOLOGIN;        -- Mesero
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'rol_chef') THEN
        CREATE ROLE rol_chef NOLOGIN;          -- Chef
    END IF;
END
$$;

-- Usuarios fijos de la aplicacion web (uno por rol). Se crean SIN clave: sin clave
-- nadie puede conectarse con ellos. La clave se pone a mano fuera de este archivo:
--   ALTER ROLE app_mesero PASSWORD '...';   (y lo mismo con los otros tres)
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'app_consulta') THEN
        CREATE ROLE app_consulta LOGIN IN ROLE rol_consulta;
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'app_operacion') THEN
        CREATE ROLE app_operacion LOGIN IN ROLE rol_operacion;
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'app_mesero') THEN
        CREATE ROLE app_mesero LOGIN IN ROLE rol_mesero;
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'app_chef') THEN
        CREATE ROLE app_chef LOGIN IN ROLE rol_chef;
    END IF;
END
$$;

-- Asegura la membresia incluso si los usuarios LOGIN ya existian de una ejecucion anterior.
GRANT rol_consulta  TO app_consulta;
GRANT rol_operacion TO app_operacion;
GRANT rol_mesero    TO app_mesero;
GRANT rol_chef      TO app_chef;

-- Para poder ponerse los roles y probarlos con SET ROLE.
GRANT rol_consulta  TO CURRENT_USER;
GRANT rol_operacion TO CURRENT_USER;
GRANT rol_mesero    TO CURRENT_USER;
GRANT rol_chef      TO CURRENT_USER;

-- -------------------------------------------------------------
-- 3. PERMISOS
-- -------------------------------------------------------------
-- USAGE en public es necesario para resolver objetos en PostgreSQL 15+.
GRANT USAGE ON SCHEMA public TO rol_consulta, rol_operacion, rol_mesero, rol_chef;

-- Se parte de cero para los tres roles de personal y el cliente: si el script se corre
-- sobre una base con permisos de una version anterior, no queda nada de mas.
REVOKE ALL ON ALL TABLES IN SCHEMA public FROM rol_consulta, rol_mesero, rol_chef;

-- ---------------------------------------------------------------
-- MATRIZ DE VISTAS POR ROL
--   Vista                       Cliente  Mesero  Chef  Administrador
--   v_plato_publico                X        X             X
--   v_reserva_publica              X                      X
--   v_pedido_publico                        X             X
--   v_cliente_publico                       X             X
--   v_cola_cocina                                   X     X
--   v_direccion_estandarizada                       X     X
--   v_linea_pedido (ventas)                                X
-- El cliente (rol_consulta) ya no ve pedidos ni nombres de otros clientes: eso es
-- informacion del personal. No tiene SELECT sobre ninguna tabla.
-- ---------------------------------------------------------------
GRANT SELECT ON v_plato_publico, v_reserva_publica TO rol_consulta;

-- ---------------------------------------------------------------
-- Reserva de un cliente (nuevo o ya registrado) SIN darle permisos de escritura.
-- rol_consulta sigue sin INSERT sobre Cliente ni Reserva: lo unico que puede hacer es
-- EJECUTAR estas funciones, que corren con los permisos de su duenio (SECURITY DEFINER),
-- validan todo y escriben en un solo paso (si algo falla, no queda ni el cliente).
-- Controles: cedula y nombre obligatorios, fecha futura y a lo sumo 90 dias, 1..20 personas,
-- cliente Bloqueado rechazado, maximo 3 reservas activas por cedula, mesa asignada por la
-- base (la mas pequenia que sirva y que no se cruce); los triggers de Reserva siguen activos.
-- Limite conocido: sin login, quien conozca una cedula podria reservar a su nombre.
-- ---------------------------------------------------------------
CREATE OR REPLACE FUNCTION fn_reservar_como_cliente(
    p_cedula          VARCHAR,
    p_nombre          VARCHAR,
    p_telefono        VARCHAR,
    p_email           VARCHAR,
    p_fecha_hora      TIMESTAMP,
    p_personas        INT,
    p_id_tipo_reserva INT
)
RETURNS TABLE (out_id_reserva INT, out_numero_mesa INT)
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public, pg_temp
AS $$
DECLARE
    v_cedula      TEXT := BTRIM(COALESCE(p_cedula, ''));
    v_nombre      TEXT := BTRIM(COALESCE(p_nombre, ''));
    v_ahora       TIMESTAMP := (NOW() AT TIME ZONE 'America/Bogota');
    v_estado_cli  TEXT;
    v_activas     INT;
    v_mesa        RECORD;
    v_id          INT;
    v_max_grupo   INT;
BEGIN
    IF v_cedula = '' OR LENGTH(v_cedula) > 20 THEN
        RAISE EXCEPTION 'Indique una cedula valida (maximo 20 caracteres).';
    END IF;
    IF v_nombre = '' OR LENGTH(v_nombre) > 100 THEN
        RAISE EXCEPTION 'Indique su nombre (maximo 100 caracteres).';
    END IF;
    IF p_personas IS NULL OR p_personas < 1 OR p_personas > 20 THEN
        RAISE EXCEPTION 'La cantidad de personas debe estar entre 1 y 20.';
    END IF;
    IF p_fecha_hora IS NULL OR p_fecha_hora <= v_ahora THEN
        RAISE EXCEPTION 'La fecha y hora de la reserva debe ser futura.';
    END IF;
    IF p_fecha_hora > v_ahora + INTERVAL '90 days' THEN
        RAISE EXCEPTION 'Solo se reserva con un maximo de 90 dias de anticipacion.';
    END IF;
    IF NOT EXISTS (SELECT 1 FROM TipoReserva WHERE id_tipo_reserva = p_id_tipo_reserva) THEN
        RAISE EXCEPTION 'El tipo de reserva seleccionado no existe.';
    END IF;

    SELECT ec.nombre_estado_cliente INTO v_estado_cli
      FROM Cliente c JOIN EstadoCliente ec ON ec.id_estado_cliente = c.id_estado_cliente
     WHERE c.cedula_cliente = v_cedula;

    IF FOUND THEN
        IF v_estado_cli = 'Bloqueado' THEN
            RAISE EXCEPTION 'No es posible registrar reservas para esa cedula. Comuniquese con el restaurante.';
        END IF;
        -- Cliente ya registrado: sus datos NO se modifican desde aqui.
    ELSE
        INSERT INTO Cliente (cedula_cliente, nombre_cliente, telefono, email, id_estado_cliente)
        VALUES (v_cedula, v_nombre, NULLIF(BTRIM(COALESCE(p_telefono, '')), ''),
                NULLIF(BTRIM(COALESCE(p_email, '')), ''),
                (SELECT id_estado_cliente FROM EstadoCliente WHERE nombre_estado_cliente = 'Nuevo'));
    END IF;

    SELECT COUNT(*) INTO v_activas
      FROM Reserva r JOIN EstadoReserva er ON er.id_estado_reserva = r.id_estado_reserva
     WHERE r.cedula_cliente = v_cedula
       AND er.nombre_estado_reserva IN ('Pendiente', 'Confirmada')
       AND r.fecha_hora_inicio >= v_ahora;
    IF v_activas >= 3 THEN
        RAISE EXCEPTION 'Ya tiene 3 reservas activas. Cancele o espere a que se atiendan para reservar otra.';
    END IF;

    -- Un grupo mas grande que la mesa mas grande en servicio no se arregla cambiando de hora.
    SELECT MAX(m.capacidad_mesa) INTO v_max_grupo
      FROM Mesa m JOIN EstadoMesa em ON em.id_estado_mesa = m.id_estado_mesa
     WHERE em.nombre_estado_mesa <> 'Fuera de servicio';
    IF v_max_grupo IS NULL OR p_personas > v_max_grupo THEN
        RAISE EXCEPTION 'El grupo maximo que podemos recibir es de % personas. Para grupos mas grandes, comuniquese con el restaurante.',
            COALESCE(v_max_grupo, 0);
    END IF;

    -- La mesa la elige la base: la mas pequenia que alcance y que los triggers acepten.
    FOR v_mesa IN
        SELECT m.id_mesa, m.numero_mesa
          FROM Mesa m JOIN EstadoMesa em ON em.id_estado_mesa = m.id_estado_mesa
         WHERE m.capacidad_mesa >= p_personas
           AND em.nombre_estado_mesa <> 'Fuera de servicio'
         ORDER BY m.capacidad_mesa, m.numero_mesa
    LOOP
        BEGIN
            INSERT INTO Reserva (fecha_hora_inicio, cantidad_personas, cedula_cliente, id_mesa,
                                 id_tipo_reserva, id_estado_reserva)
            VALUES (p_fecha_hora, p_personas, v_cedula, v_mesa.id_mesa, p_id_tipo_reserva,
                    (SELECT id_estado_reserva FROM EstadoReserva WHERE nombre_estado_reserva = 'Pendiente'))
            RETURNING id_reserva INTO v_id;
            out_id_reserva := v_id;
            out_numero_mesa := v_mesa.numero_mesa;
            RETURN NEXT;
            RETURN;
        EXCEPTION WHEN SQLSTATE 'P0001' THEN
            NULL;   -- cruce, cierre 22:00, estado de la mesa hoy...: se prueba la siguiente mesa
        END;
    END LOOP;

    RAISE EXCEPTION 'No hay mesa disponible para % personas en ese horario (el restaurante cierra a las 22:00). Pruebe otra hora o fecha.', p_personas;
END;
$$;

-- Tipos de reserva visibles para el formulario del cliente (sin dar SELECT sobre la tabla).
CREATE OR REPLACE FUNCTION fn_tipos_reserva_publicos()
RETURNS TABLE (out_id_tipo INT, out_nombre VARCHAR, out_duracion NUMERIC, out_costo NUMERIC)
LANGUAGE sql
SECURITY DEFINER
SET search_path = public, pg_temp
AS $$
    SELECT id_tipo_reserva, nombre_tipo, duracion_horas, costo_adicional
      FROM TipoReserva ORDER BY id_tipo_reserva;
$$;

REVOKE ALL ON FUNCTION fn_reservar_como_cliente(VARCHAR, VARCHAR, VARCHAR, VARCHAR, TIMESTAMP, INT, INT) FROM PUBLIC;
REVOKE ALL ON FUNCTION fn_tipos_reserva_publicos() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION fn_reservar_como_cliente(VARCHAR, VARCHAR, VARCHAR, VARCHAR, TIMESTAMP, INT, INT)
    TO rol_consulta, rol_operacion;
GRANT EXECUTE ON FUNCTION fn_tipos_reserva_publicos() TO rol_consulta, rol_operacion;

-- rol_operacion (Administrador): lectura de todas las vistas de trabajo.
GRANT SELECT ON v_pedido_publico, v_cliente_publico, v_plato_publico, v_linea_pedido,
                v_direccion_estandarizada, v_reserva_publica, v_cola_cocina
TO rol_operacion;

-- Lectura de tablas que usan los formularios y DAO.
GRANT SELECT ON Pedido, DetallePedido, PersonalizacionDetalle, Mesa, Plato,
                Ingrediente, Direccion, Cliente, Empleado, EstadoPedido,
                Reserva, TipoReserva, EstadoReserva, EstadoMesa, CategoriaPlato,
                EstadoPlato, Menu, EstadoMenu, EstadoEmpleado, EstadoCliente,
                Receta, MovimientoInventario, Factura
TO rol_operacion;

-- Permisos operativos con minimo privilegio y alineados con los formularios/DAO.
-- Catalogos operativos y mesas: alta/baja y edicion de los campos del formulario.
REVOKE INSERT, UPDATE, DELETE ON Plato, Menu, CategoriaPlato, Mesa FROM rol_operacion;
GRANT INSERT, UPDATE, DELETE ON Plato, Menu, CategoriaPlato TO rol_operacion;
GRANT INSERT, DELETE ON Mesa TO rol_operacion;
GRANT UPDATE (numero_mesa, capacidad_mesa, id_estado_mesa) ON Mesa TO rol_operacion;

-- Ingrediente: no se permite modificar la PK; stock_actual solo se mueve mediante
-- el DAO transaccional de inventario, junto con una fila de MovimientoInventario.
REVOKE INSERT, UPDATE, DELETE ON Ingrediente FROM rol_operacion;
GRANT INSERT (
    nombre_ingrediente, unidad_medida, stock_actual, stock_minimo,
    precio_adicional, porcion_adicional, id_direccion, zona_almacenamiento
) ON Ingrediente TO rol_operacion;
GRANT UPDATE (
    nombre_ingrediente, unidad_medida, stock_actual, stock_minimo,
    precio_adicional, porcion_adicional, id_direccion, zona_almacenamiento
) ON Ingrediente TO rol_operacion;
GRANT DELETE ON Ingrediente TO rol_operacion;

-- Reserva: la aplicacion registra reservas; no se habilitan borrados ni cambios
-- directos de historial desde el formulario actual.
REVOKE INSERT, UPDATE, DELETE ON Reserva, Factura, Pedido,
    DetallePedido, PersonalizacionDetalle, MovimientoInventario FROM rol_operacion;
GRANT INSERT ON Reserva TO rol_operacion;

-- Factura se puede emitir y corregir, pero no eliminar. El trigger impide asociarla
-- a pedidos Cancelados y tambien impide cancelar pedidos que ya tienen factura.
GRANT INSERT, UPDATE ON Factura TO rol_operacion;

-- Pedido puede crearse; su unico campo actualizable por el flujo de facturacion
-- es el estado. No se permite alterar fecha, cliente, empleado o mesa.
GRANT INSERT ON Pedido TO rol_operacion;
GRANT UPDATE (id_estado_pedido) ON Pedido TO rol_operacion;

-- Las lineas y personalizaciones se pueden crear/editar; solo se permite borrar
-- personalizaciones individuales, no pedidos ni sus lineas historicas.
GRANT INSERT, UPDATE ON DetallePedido, PersonalizacionDetalle TO rol_operacion;
GRANT DELETE ON PersonalizacionDetalle TO rol_operacion;
GRANT INSERT ON MovimientoInventario TO rol_operacion;

-- Secuencias para los INSERT que realiza la aplicacion.
GRANT USAGE ON SEQUENCE pedido_id_pedido_seq,
                        detallepedido_id_detalle_seq,
                        personalizaciondetalle_id_personalizacion_seq,
                        plato_id_plato_seq,
                        menu_id_menu_seq,
                        categoriaplato_id_categoria_plato_seq,
                        mesa_id_mesa_seq,
                        ingrediente_id_ingrediente_seq,
                        reserva_id_reserva_seq,
                        movimientoinventario_id_movimiento_seq
TO rol_operacion;

-- Direccion se administra como catalogo por el equipo/administrador SQL.
-- La aplicacion solo consulta las direcciones existentes desde el formulario.

-- =============================================================
-- ROL MESERO (rol_mesero): pedidos, personalizaciones, mesas, reservas y cobro.
-- No ve stock, movimientos de inventario, empleados, catalogos ni ventas globales.
-- No descuenta inventario: eso lo hace el trigger al pasar el pedido a En preparacion.
-- =============================================================
GRANT SELECT ON v_pedido_publico, v_cliente_publico, v_plato_publico TO rol_mesero;

GRANT SELECT ON Pedido, DetallePedido, PersonalizacionDetalle, Mesa, Plato, Menu,
                CategoriaPlato, EstadoPlato, Reserva, TipoReserva, EstadoReserva,
                EstadoMesa, EstadoPedido, Factura
TO rol_mesero;
-- Solo las columnas que usan los formularios (sin telefono ni email del cliente,
-- y del ingrediente solo lo necesario para elegir extras).
GRANT SELECT (cedula_cliente, nombre_cliente) ON Cliente TO rol_mesero;
GRANT SELECT (cedula, nombre_empleado) ON Empleado TO rol_mesero;
GRANT SELECT (id_ingrediente, nombre_ingrediente, unidad_medida, porcion_adicional, precio_adicional)
ON Ingrediente TO rol_mesero;

-- Receta: solo que ingredientes lleva cada plato (para ofrecer 'quitar'), sin cantidades.
GRANT SELECT (id_plato, id_ingrediente) ON Receta TO rol_mesero;
-- Registrar clientes nuevos (solo INSERT de estas columnas; no edita ni borra clientes).
GRANT INSERT (cedula_cliente, nombre_cliente, telefono, email, id_estado_cliente) ON Cliente TO rol_mesero;
GRANT SELECT ON EstadoCliente TO rol_mesero;   -- catalogo: para asignar el estado 'Nuevo'
GRANT INSERT ON Pedido TO rol_mesero;
GRANT UPDATE (id_estado_pedido) ON Pedido TO rol_mesero;
GRANT INSERT, UPDATE ON DetallePedido TO rol_mesero;
GRANT INSERT, UPDATE, DELETE ON PersonalizacionDetalle TO rol_mesero;
GRANT INSERT ON Reserva TO rol_mesero;
GRANT UPDATE (id_estado_mesa) ON Mesa TO rol_mesero;
GRANT INSERT, UPDATE ON Factura TO rol_mesero;
GRANT USAGE ON SEQUENCE pedido_id_pedido_seq,
                        detallepedido_id_detalle_seq,
                        personalizaciondetalle_id_personalizacion_seq,
                        reserva_id_reserva_seq
TO rol_mesero;

-- ---------------------------------------------------------------
-- Verificacion de stock al TOMAR el pedido (el trigger de cocina sigue siendo el guardia final).
-- El mesero no ve el inventario; ejecuta esta funcion (SECURITY DEFINER) y recibe solo el
-- NOMBRE de los ingredientes que no alcanzan, sin cantidades. Considera lo que ya se compro en
-- pedidos Pendientes (todavia sin descontar), para no prometer dos veces el mismo ingrediente.
-- Misma formula que fn_descontar_inventario_pedido: receta x cantidad (menos el ingrediente
-- QUITADO) mas la cantidad de cada AGREGAR. Devuelve NULL si todo alcanza.
-- ---------------------------------------------------------------
CREATE OR REPLACE FUNCTION fn_ingredientes_faltantes(
    p_id_plato       INT,
    p_cantidad       INT,
    p_id_ingrediente INT,
    p_accion         VARCHAR,
    p_cantidad_extra NUMERIC
)
RETURNS TEXT
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public, pg_temp
AS $$
DECLARE
    v_faltantes TEXT;
BEGIN
    -- Serializa las verificaciones: dos meseros no consultan el mismo stock a la vez.
    -- El bloqueo se libera al terminar la transaccion que agrega el plato.
    PERFORM pg_advisory_xact_lock(53002, 0);

    WITH comprometido AS (          -- lo que piden los pedidos Pendientes (aun sin descontar)
        SELECT r.id_ingrediente, r.cantidad_cruda_requerida * d.cantidad_detallepedido AS cant
          FROM DetallePedido d
          JOIN Pedido p        ON p.id_pedido = d.id_pedido
          JOIN EstadoPedido ep ON ep.id_estado_pedido = p.id_estado_pedido
          JOIN Receta r        ON r.id_plato = d.id_plato
         WHERE ep.nombre_estado_pedido = 'Pendiente'
           AND NOT EXISTS (SELECT 1 FROM PersonalizacionDetalle pd
                            WHERE pd.id_detalle = d.id_detalle
                              AND pd.id_ingrediente = r.id_ingrediente
                              AND pd.tipo_accion = 'QUITAR')
        UNION ALL
        SELECT pd.id_ingrediente, pd.cantidad_adicional
          FROM PersonalizacionDetalle pd
          JOIN DetallePedido d ON d.id_detalle = pd.id_detalle
          JOIN Pedido p        ON p.id_pedido = d.id_pedido
          JOIN EstadoPedido ep ON ep.id_estado_pedido = p.id_estado_pedido
         WHERE ep.nombre_estado_pedido = 'Pendiente' AND pd.tipo_accion = 'AGREGAR'
    ), nueva AS (                   -- lo que pide la linea que se quiere agregar
        SELECT r.id_ingrediente, r.cantidad_cruda_requerida * p_cantidad AS cant
          FROM Receta r
         WHERE r.id_plato = p_id_plato
           AND (COALESCE(p_accion, '') <> 'QUITAR' OR r.id_ingrediente IS DISTINCT FROM p_id_ingrediente)
        UNION ALL
        SELECT p_id_ingrediente, p_cantidad_extra
         WHERE p_accion = 'AGREGAR' AND p_id_ingrediente IS NOT NULL
    ), necesario AS (
        SELECT id_ingrediente, SUM(cant) AS total
          FROM (SELECT * FROM comprometido UNION ALL SELECT * FROM nueva) t
         GROUP BY id_ingrediente
    )
    SELECT string_agg(i.nombre_ingrediente, ', ' ORDER BY i.nombre_ingrediente)
      INTO v_faltantes
      FROM necesario n
      JOIN Ingrediente i ON i.id_ingrediente = n.id_ingrediente
     WHERE i.stock_actual < n.total
       AND n.id_ingrediente IN (SELECT id_ingrediente FROM nueva);   -- solo los que esta linea usa

    RETURN v_faltantes;
END;
$$;

REVOKE ALL ON FUNCTION fn_ingredientes_faltantes(INT, INT, INT, VARCHAR, NUMERIC) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION fn_ingredientes_faltantes(INT, INT, INT, VARCHAR, NUMERIC)
    TO rol_mesero, rol_operacion;

-- =============================================================
-- ROL CHEF (rol_chef): ve la cola de cocina, cambia el estado de los pedidos e
-- inventario. No ve clientes, facturas ni precios de venta.
-- Al pasar un pedido a En preparacion, el trigger fn_descontar_inventario_pedido
-- (SECURITY DEFINER) registra los movimientos y baja el stock; por eso el chef no
-- necesita escribir en el inventario para ese paso.
-- =============================================================
GRANT SELECT ON v_cola_cocina, v_direccion_estandarizada TO rol_chef;
GRANT SELECT ON EstadoPedido, Ingrediente, MovimientoInventario, Receta TO rol_chef;
GRANT SELECT (id_pedido, id_estado_pedido) ON Pedido TO rol_chef;   -- necesario para el WHERE del UPDATE
GRANT SELECT (id_plato, nombre_plato) ON Plato TO rol_chef;
GRANT SELECT (id_detalle, id_pedido) ON DetallePedido TO rol_chef;   -- para mostrar a que pedido pertenece cada movimiento
GRANT UPDATE (id_estado_pedido) ON Pedido TO rol_chef;

-- Inventario manual (entradas de compra y ajustes): movimiento + stock, y nada mas.
GRANT INSERT ON MovimientoInventario TO rol_chef;
GRANT UPDATE (stock_actual, stock_minimo) ON Ingrediente TO rol_chef;
GRANT USAGE ON SEQUENCE movimientoinventario_id_movimiento_seq TO rol_chef;
