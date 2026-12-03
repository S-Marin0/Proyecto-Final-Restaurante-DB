-- =============================================================
-- PRUEBAS - SISTEMA DE GESTION DE RESTAURANTE (PostgreSQL)
-- Equipo 5 - Bases de Datos
-- Archivo 5 de 6. AQUI LOS ERRORES SON EL RESULTADO ESPERADO.
-- Correr con psql (sigue despues de un error). Requiere haber corrido
-- esquema_equipo5.sql, poblar_equipo5.sql y vistas_permisos_equipo5.sql.
--
-- Reglas de este archivo:
--   * Cada rechazo va FUERA de BEGIN: en PostgreSQL una sentencia que falla
--     deja inservible la transaccion hasta el ROLLBACK.
--   * Los INSERT usan id explicito alto (9001...) para que (a) no choquen
--     con la llave que no se esta probando y (b) no avancen los SERIAL.
--   * Al terminar, la base queda como la dejo poblar_ (la huella del
--     final se compara con la del inicio).
-- =============================================================

-- Huella de la base ANTES de las pruebas (tablas temporales: no quedan en la base)
CREATE TEMP TABLE _huella_antes AS
SELECT t.table_name,
       md5(query_to_xml(format('SELECT * FROM %I ORDER BY 1', t.table_name), false, true, '')::text) AS huella
FROM information_schema.tables t
WHERE t.table_schema = 'public' AND t.table_type = 'BASE TABLE';

CREATE TEMP TABLE _secuencias_antes AS
SELECT sequencename, last_value FROM pg_sequences WHERE schemaname = 'public';

-- =============================================================
-- PARTE 1. UN RECHAZO POR TIPO DE RESTRICCION
-- =============================================================

SELECT 'P1 PRIMARY KEY' AS prueba;
-- Regla: cada mesa fisica tiene un identificador que no se repite.
-- Rechaza: mesa_pkey (id_mesa = 1 ya existe; numero_mesa 99 es nuevo, asi que
-- la unica restriccion que falla es la PK).
INSERT INTO Mesa (id_mesa, numero_mesa, capacidad_mesa, id_estado_mesa)
VALUES (1, 99, 4, 1);

SELECT 'P2 UNIQUE (llave alterna)' AS prueba;
-- Regla: no pueden existir dos mesas con el mismo numero impreso.
-- Rechaza: mesa_numero_mesa_key (numero_mesa = 1 ya existe; id 9001 es nuevo).
INSERT INTO Mesa (id_mesa, numero_mesa, capacidad_mesa, id_estado_mesa)
VALUES (9001, 1, 4, 1);

SELECT 'P2b UNIQUE (llave alterna: nombre del plato)' AS prueba;
-- Regla: no hay dos platos con el mismo nombre en la carta.
-- Rechaza: plato_nombre_plato_key ('Hamburguesa Clásica' ya existe; id 9001 es
-- nuevo y categoria, estado y menu existen).
INSERT INTO Plato (id_plato, nombre_plato, precio_base, id_categoria_plato, id_estado_plato, id_menu)
VALUES (9001, 'Hamburguesa Clásica', 1000.00, 2, 1, 1);

SELECT 'P2c UNIQUE (llave alterna: nombre del menu)' AS prueba;
-- Regla: no hay dos menus con el mismo nombre.
-- Rechaza: menu_nombre_menu_key ('Menú Principal 2026' ya existe; id 9001 es nuevo).
INSERT INTO Menu (id_menu, nombre_menu, id_estado_menu)
VALUES (9001, 'Menú Principal 2026', 1);

SELECT 'P3 UNIQUE (compuesta)' AS prueba;
-- Regla: un ingrediente aparece una sola vez en la receta de un plato.
-- Rechaza: uq_receta_plato_ingrediente (el plato 1 ya usa el ingrediente 1).
INSERT INTO Receta (id_receta, id_plato, id_ingrediente, cantidad_cruda_requerida)
VALUES (9001, 1, 1, 100.000);

SELECT 'P4 NOT NULL' AS prueba;
-- Regla: el sistema es solo dine-in; todo pedido tiene mesa.
-- Rechaza: NOT NULL de pedido.id_mesa (id 9001 nuevo, empleado, cliente y
-- estado validos: ninguna otra restriccion falla antes).
INSERT INTO Pedido (id_pedido, cedula_empleado, id_mesa, cedula_cliente, id_estado_pedido)
VALUES (9001, 'EMP-TEST-001', NULL, 'CLI-TEST-001', 1);

SELECT 'P5 FOREIGN KEY' AS prueba;
-- Regla: no existe reserva sin un cliente registrado que la solicite.
-- La mesa 3 esta Reservada (estado permitido), tiene capacidad suficiente y el horario
-- no cruza reservas activas. Asi el unico error de esta insercion debe ser la FK de cliente.
INSERT INTO Reserva (id_reserva, fecha_hora_inicio, cantidad_personas, cedula_cliente, id_mesa, id_tipo_reserva, id_estado_reserva)
VALUES (9001, '2026-12-10 20:00:00', 2, 'CLI-TEST-999', 3, 1, 1);

SELECT 'P6 CHECK de negocio: unidad de medida' AS prueba;
-- Regla: la unidad de medida de un ingrediente es de dominio cerrado (g, ml, unidad).
-- Rechaza: chk_ingrediente_unidad ('kilos' no esta en el dominio; el resto de
-- columnas es valido).
INSERT INTO Ingrediente (id_ingrediente, nombre_ingrediente, unidad_medida, stock_actual, stock_minimo, porcion_adicional, id_direccion, zona_almacenamiento)
VALUES (9001, 'Ingrediente Prueba', 'kilos', 10.000, 1.000, 1.000, 1, 'Zona de prueba');

SELECT 'P6c CHECK de columna: la porcion adicional es positiva' AS prueba;
-- Regla: la porcion estandar de un extra es mayor que cero.
-- Rechaza: el CHECK (porcion_adicional > 0) de la columna (unidad 'g' es valida, asi
-- que la unica restriccion que falla es esta).
INSERT INTO Ingrediente (id_ingrediente, nombre_ingrediente, unidad_medida, stock_actual, stock_minimo, porcion_adicional, id_direccion, zona_almacenamiento)
VALUES (9001, 'Ingrediente Prueba', 'g', 10.000, 1.000, 0.000, 1, 'Zona de prueba');

SELECT 'P6d FOREIGN KEY: ingrediente debe referenciar una direccion existente' AS prueba;
-- Rechaza: fk_ingrediente_direccion porque id_direccion=9999 no existe.
INSERT INTO Ingrediente (
    id_ingrediente, nombre_ingrediente, unidad_medida, stock_actual,
    stock_minimo, precio_adicional, porcion_adicional, id_direccion, zona_almacenamiento
)
VALUES (9002, 'Ingrediente con direccion inexistente', 'g', 10.000,
        1.000, 0.00, 1.000, 9999, 'Zona de prueba');

SELECT 'P6e REGLA DE NEGOCIO: no asignar direcciones inactivas' AS prueba;
-- Inserta temporalmente una direccion inactiva y luego intenta asignarla a un ingrediente.
-- La segunda sentencia debe ser rechazada por trg_validar_direccion_ingrediente_activa.
INSERT INTO Direccion (
    id_direccion, activa, tipo_via_principal, numero_via_principal,
    numero_via_generadora, numero_placa
) VALUES (9997, FALSE, 'CL', '80', '90', '26');

INSERT INTO Ingrediente (
    id_ingrediente, nombre_ingrediente, unidad_medida, stock_actual,
    stock_minimo, precio_adicional, porcion_adicional, id_direccion, zona_almacenamiento
) VALUES (9003, 'Ingrediente con direccion inactiva', 'g', 10.000,
          1.000, 0.00, 1.000, 9997, 'Zona de prueba');

DELETE FROM Direccion WHERE id_direccion = 9997;


SELECT 'P6b CHECK de columna: el stock nunca queda negativo' AS prueba;
-- Regla: una salida no puede dejar el inventario de un ingrediente por debajo de cero
-- (es la razon de conservar Ingrediente.stock_actual; ver A.4 del informe).
-- Rechaza: el CHECK (stock_actual >= 0) de la columna (se intenta descontar 1.000.000 g
-- a la carne molida, que tiene unos 21.000 g; la fila no cambia).
UPDATE Ingrediente SET stock_actual = stock_actual - 1000000.000 WHERE id_ingrediente = 1;

SELECT 'P7 CHECK de negocio: signo del movimiento' AS prueba;
-- Regla: una venta nunca suma stock (las salidas son negativas).
-- Rechaza: chk_movimiento_signo (SALIDA_VENTA con cantidad positiva).
INSERT INTO MovimientoInventario (id_movimiento, id_ingrediente, id_detalle, tipo_movimiento, cantidad_movimiento)
VALUES (9001, 1, NULL, 'SALIDA_VENTA', 10.000);

SELECT 'P8 CHECK de negocio: personalizacion' AS prueba;
-- Regla: agregar un ingrediente a un plato exige una cantidad mayor que cero.
-- Rechaza: chk_personalizacion_reglas (AGREGAR con cantidad 0; 'AGREGAR' si
-- esta en el dominio de tipo_accion, por eso no cae en el CHECK de la columna).
INSERT INTO PersonalizacionDetalle (id_personalizacion, id_detalle, id_ingrediente, tipo_accion, cantidad_adicional)
VALUES (9001, 1, 4, 'AGREGAR', 0.000);

SELECT 'P8b CHECK de columna: precio_ajuste no negativo' AS prueba;
-- Regla: el recargo de una personalizacion nunca es negativo.
-- Rechaza: el CHECK (precio_ajuste >= 0) de la columna (QUITAR con cantidad NULL
-- cumple chk_personalizacion_reglas, asi que la unica restriccion que falla es esta).
INSERT INTO PersonalizacionDetalle (id_personalizacion, id_detalle, id_ingrediente, tipo_accion, cantidad_adicional, precio_ajuste)
VALUES (9002, 1, 5, 'QUITAR', NULL, -500.00);

-- =============================================================
-- PARTE 2. ON DELETE: DELETE DE UN PADRE RECHAZADO Y BORRADO EN ORDEN
-- =============================================================

SELECT 'P9 DELETE rechazado: catalogo (RESTRICT)' AS prueba;
-- Regla: un estado de menu en uso no se borra ("nada se borra").
-- Rechaza: menu_id_estado_menu_fkey (solo Menu referencia a EstadoMenu).
DELETE FROM EstadoMenu WHERE id_estado_menu = 1;

SELECT 'P10 DELETE rechazado: pedido con factura (RESTRICT)' AS prueba;
-- Regla: las ventas son intocables; un pedido facturado no se borra.
-- Rechaza: factura_id_pedido_fkey (Detalle y Novedad son CASCADE y no bloquean).
DELETE FROM Pedido WHERE id_pedido = 1;

SELECT 'P11 DELETE en el orden correcto, dentro de una transaccion que se deshace' AS prueba;
-- Columnas: pedidos | facturas | detalles | personalizaciones | novedades | movimientos sin detalle
-- (todo del pedido 1, salvo pedidos, que es el total de la tabla).
SELECT (SELECT COUNT(*) FROM Pedido)                                          AS pedidos,
       (SELECT COUNT(*) FROM Factura WHERE id_pedido = 1)                     AS facturas_p1,
       (SELECT COUNT(*) FROM DetallePedido WHERE id_pedido = 1)               AS detalles_p1,
       (SELECT COUNT(*) FROM PersonalizacionDetalle pd
          JOIN DetallePedido d ON d.id_detalle = pd.id_detalle
         WHERE d.id_pedido = 1)                                               AS personalizaciones_p1,
       (SELECT COUNT(*) FROM Novedad WHERE id_pedido = 1)                     AS novedades_p1,
       (SELECT COUNT(*) FROM MovimientoInventario WHERE id_detalle IS NULL)   AS movimientos_sin_detalle,
       'ANTES' AS momento;
BEGIN;
DELETE FROM Factura WHERE id_pedido = 1;   -- 1o: la factura (RESTRICT) que bloqueaba
DELETE FROM Pedido  WHERE id_pedido = 1;   -- 2o: el pedido; arrastra detalle, personalizacion y novedad (CASCADE)
SELECT (SELECT COUNT(*) FROM Pedido)                                          AS pedidos,
       (SELECT COUNT(*) FROM Factura WHERE id_pedido = 1)                     AS facturas_p1,
       (SELECT COUNT(*) FROM DetallePedido WHERE id_pedido = 1)               AS detalles_p1,
       (SELECT COUNT(*) FROM PersonalizacionDetalle pd
          JOIN DetallePedido d ON d.id_detalle = pd.id_detalle
         WHERE d.id_pedido = 1)                                               AS personalizaciones_p1,
       (SELECT COUNT(*) FROM Novedad WHERE id_pedido = 1)                     AS novedades_p1,
       (SELECT COUNT(*) FROM MovimientoInventario WHERE id_detalle IS NULL)   AS movimientos_sin_detalle,
       'DURANTE' AS momento;
ROLLBACK;
SELECT (SELECT COUNT(*) FROM Pedido)                                          AS pedidos,
       (SELECT COUNT(*) FROM Factura WHERE id_pedido = 1)                     AS facturas_p1,
       (SELECT COUNT(*) FROM DetallePedido WHERE id_pedido = 1)               AS detalles_p1,
       (SELECT COUNT(*) FROM PersonalizacionDetalle pd
          JOIN DetallePedido d ON d.id_detalle = pd.id_detalle
         WHERE d.id_pedido = 1)                                               AS personalizaciones_p1,
       (SELECT COUNT(*) FROM Novedad WHERE id_pedido = 1)                     AS novedades_p1,
       (SELECT COUNT(*) FROM MovimientoInventario WHERE id_detalle IS NULL)   AS movimientos_sin_detalle,
       'DESPUES' AS momento;
-- Lectura: durante la transaccion el pedido, su factura, sus detalles, su
-- personalizacion y su novedad desaparecen (CASCADE), y los movimientos de
-- inventario de esos detalles se CONSERVAN con id_detalle = NULL (SET NULL).
-- Despues del ROLLBACK todo vuelve a los valores de ANTES.

SELECT 'P12 DELETE rechazado: ingrediente usado en una receta (RESTRICT)' AS prueba;
-- Se crea un ingrediente de prueba solo usado por una receta (para que la
-- unica FK que lo proteja sea la de Receta), se intenta borrar y luego se
-- borra en el orden correcto: primero la receta, despues el ingrediente.
INSERT INTO Ingrediente (id_ingrediente, nombre_ingrediente, unidad_medida, stock_actual, stock_minimo, porcion_adicional, id_direccion, zona_almacenamiento)
VALUES (9001, 'Ingrediente Prueba', 'g', 10.000, 1.000, 5.000, 1, 'Zona de prueba');
INSERT INTO Receta (id_receta, id_plato, id_ingrediente, cantidad_cruda_requerida)
VALUES (9001, 12, 9001, 5.000);
-- Rechaza: receta_id_ingrediente_fkey (la receta no puede quedar rota).
DELETE FROM Ingrediente WHERE id_ingrediente = 9001;
-- Orden correcto: primero las recetas que lo usan, despues el ingrediente.
BEGIN;
DELETE FROM Receta WHERE id_ingrediente = 9001;
DELETE FROM Ingrediente WHERE id_ingrediente = 9001;
COMMIT;

-- =============================================================
-- PARTE 3. UPDATE CON SU CONTEO PREVIO
-- =============================================================

SELECT 'P13 UPDATE con conteo previo' AS prueba;
-- Cambio: las bebidas disponibles suben 10 %.
-- 1) Conteo previo con el MISMO WHERE que usara el UPDATE.
SELECT COUNT(*) AS filas_que_cumplen
FROM Plato
WHERE id_categoria_plato = 4 AND id_estado_plato = 1;      -- esperado: 3
-- Ventas pagadas calculadas desde sus lineas (vista temporal: no queda en la base).
CREATE TEMP VIEW _ventas_pagadas AS
SELECT COALESCE(SUM(d.cantidad_detallepedido * d.precio_unitario
         + COALESCE((SELECT SUM(pd.precio_ajuste) FROM PersonalizacionDetalle pd
                     WHERE pd.id_detalle = d.id_detalle), 0)), 0) AS ventas_pagadas
FROM DetallePedido d JOIN Pedido p ON p.id_pedido = d.id_pedido
WHERE p.id_estado_pedido = 5;
SELECT ventas_pagadas, 'ANTES' AS momento FROM _ventas_pagadas;
BEGIN;
UPDATE Plato
SET precio_base = ROUND(precio_base * 1.10, 2)
WHERE id_categoria_plato = 4 AND id_estado_plato = 1
RETURNING nombre_plato, precio_base;                        -- esperado: UPDATE 3
-- Tambien sube el recargo de un ingrediente adicional (precio actual del catalogo).
UPDATE Ingrediente SET precio_adicional = precio_adicional * 2 WHERE precio_adicional > 0;
-- Los dos numeros coinciden (3 y 3). Las ventas ya registradas no cambian:
-- DetallePedido.precio_unitario y PersonalizacionDetalle.precio_ajuste guardan
-- lo cobrado en su momento; ventas_pagadas DURANTE debe ser igual a ANTES.
SELECT ventas_pagadas, 'DURANTE' AS momento FROM _ventas_pagadas;
ROLLBACK;
SELECT ventas_pagadas, 'DESPUES' AS momento FROM _ventas_pagadas;
SELECT nombre_plato, precio_base FROM Plato WHERE id_categoria_plato = 4 ORDER BY id_plato;   -- precios originales

-- =============================================================
-- PARTE 4. BEGIN ... ROLLBACK CON CONTEO ANTES, DURANTE Y DESPUES
-- =============================================================

SELECT 'P14 BEGIN ... ROLLBACK' AS prueba;
SELECT (SELECT COUNT(*) FROM Pedido) AS pedidos, (SELECT COUNT(*) FROM DetallePedido) AS detalles, 'ANTES' AS momento;
BEGIN;
INSERT INTO Pedido (id_pedido, fecha_creacion, cedula_empleado, id_mesa, cedula_cliente, id_estado_pedido)
VALUES (9001, '2026-11-16 12:00:00', 'EMP-TEST-001', 7, 'CLI-TEST-002', 1);
INSERT INTO DetallePedido (id_detalle, id_pedido, id_plato, cantidad_detallepedido, precio_unitario)
VALUES (9001, 9001, 1, 1, 24000.00);
SELECT (SELECT COUNT(*) FROM Pedido) AS pedidos, (SELECT COUNT(*) FROM DetallePedido) AS detalles, 'DURANTE' AS momento;
ROLLBACK;
SELECT (SELECT COUNT(*) FROM Pedido) AS pedidos, (SELECT COUNT(*) FROM DetallePedido) AS detalles, 'DESPUES' AS momento;

-- =============================================================
-- PARTE 5. REGLAS DE RESERVA: validacion en DAO y triggers de PostgreSQL
-- =============================================================

SELECT 'P15 REGLAS DE RESERVA: validacion en PostgreSQL y en el DAO' AS prueba;
-- Las mismas reglas se revisan en reserva_dao.py y con el trigger de Reserva.
-- Estados activos: Pendiente y Confirmada. Cancelada, Atendida y No asistio
-- no ocupan el intervalo de una mesa.

SELECT COUNT(*) AS pares_solapados_antes
FROM Reserva r1
JOIN TipoReserva t1 ON t1.id_tipo_reserva = r1.id_tipo_reserva
JOIN EstadoReserva e1 ON e1.id_estado_reserva = r1.id_estado_reserva
JOIN Reserva r2 ON r2.id_mesa = r1.id_mesa AND r2.id_reserva > r1.id_reserva
JOIN TipoReserva t2 ON t2.id_tipo_reserva = r2.id_tipo_reserva
JOIN EstadoReserva e2 ON e2.id_estado_reserva = r2.id_estado_reserva
WHERE e1.nombre_estado_reserva IN ('Pendiente', 'Confirmada')
  AND e2.nombre_estado_reserva IN ('Pendiente', 'Confirmada')
  AND r1.fecha_hora_inicio < r2.fecha_hora_inicio + t2.duracion_horas * INTERVAL '1 hour'
  AND r2.fecha_hora_inicio < r1.fecha_hora_inicio + t1.duracion_horas * INTERVAL '1 hour';

SELECT 'P15a mesa Fuera de servicio: debe rechazarse' AS prueba;
-- Mesa 8 tiene estado Fuera de servicio. La reserva es para HOY (hora de Bogota):
-- el estado actual de la mesa solo bloquea reservas de hoy.
INSERT INTO Reserva (id_reserva, fecha_hora_inicio, cantidad_personas, cedula_cliente, id_mesa, id_tipo_reserva, id_estado_reserva)
VALUES (9001, ((NOW() AT TIME ZONE 'America/Bogota')::date + TIME '18:00'), 4, 'CLI-TEST-002', 8, 1, 1);

SELECT 'P15b mesa Ocupada: debe rechazarse' AS prueba;
-- Mesa 1 tiene estado Ocupada y la reserva es para HOY (hora de Bogota).
INSERT INTO Reserva (id_reserva, fecha_hora_inicio, cantidad_personas, cedula_cliente, id_mesa, id_tipo_reserva, id_estado_reserva)
VALUES (9002, ((NOW() AT TIME ZONE 'America/Bogota')::date + TIME '18:00'), 4, 'CLI-TEST-002', 1, 1, 1);

SELECT 'P15g mesa Ocupada hoy, reserva para otra fecha: debe aceptarse' AS prueba;
-- La misma mesa 1 (Ocupada ahora) SI se puede reservar para dentro de 30 dias:
-- el estado actual no cuenta fuera de hoy. Se deshace con ROLLBACK.
BEGIN;
INSERT INTO Reserva (id_reserva, fecha_hora_inicio, cantidad_personas, cedula_cliente, id_mesa, id_tipo_reserva, id_estado_reserva)
VALUES (9008, ((NOW() AT TIME ZONE 'America/Bogota')::date + TIME '18:00') + INTERVAL '30 days', 4, 'CLI-TEST-002', 1, 1, 1);  -- esperado: INSERT 0 1
ROLLBACK;

SELECT 'P15c capacidad excedida: debe rechazarse' AS prueba;
-- Mesa 3 esta Reservada y admite 6 personas; se intentan 7 en un horario que no cruza otras reservas.
INSERT INTO Reserva (id_reserva, fecha_hora_inicio, cantidad_personas, cedula_cliente, id_mesa, id_tipo_reserva, id_estado_reserva)
VALUES (9003, '2026-12-10 18:00:00', 7, 'CLI-TEST-002', 3, 1, 1);

SELECT 'P15d cierre 22:00: debe rechazarse si la duracion termina 22:01' AS prueba;
-- Reserva estandar de 2 horas: 20:01 + 2 horas = 22:01.
INSERT INTO Reserva (id_reserva, fecha_hora_inicio, cantidad_personas, cedula_cliente, id_mesa, id_tipo_reserva, id_estado_reserva)
VALUES (9004, '2026-12-10 20:01:00', 4, 'CLI-TEST-002', 3, 1, 1);

SELECT 'P15e y P15f: solapamiento rechazado e intervalos contiguos permitidos' AS prueba;
-- Se crean dos intervalos temporales en una fecha sin reservas del conjunto de ejemplo.
-- Mesa 3 tiene capacidad 6 y esta Reservada; el primer intervalo es 17:00-19:00.
-- El segundo es 15:00-17:00: termina exactamente cuando comienza el primero.
-- Ambos INSERT deben aceptarse. Despues se intenta 18:00-20:00, que se solapa.
BEGIN;
INSERT INTO Reserva (id_reserva, fecha_hora_inicio, cantidad_personas, cedula_cliente, id_mesa, id_tipo_reserva, id_estado_reserva)
VALUES (9005, '2026-12-10 17:00:00', 4, 'CLI-TEST-002', 3, 1, 1); -- esperado: INSERT 0 1
INSERT INTO Reserva (id_reserva, fecha_hora_inicio, cantidad_personas, cedula_cliente, id_mesa, id_tipo_reserva, id_estado_reserva)
VALUES (9006, '2026-12-10 15:00:00', 4, 'CLI-TEST-003', 3, 1, 1); -- esperado: INSERT 0 1 (contiguo)
SAVEPOINT antes_del_solapamiento;
INSERT INTO Reserva (id_reserva, fecha_hora_inicio, cantidad_personas, cedula_cliente, id_mesa, id_tipo_reserva, id_estado_reserva)
VALUES (9007, '2026-12-10 18:00:00', 4, 'CLI-TEST-004', 3, 1, 1); -- esperado: rechazo por cruce
ROLLBACK TO SAVEPOINT antes_del_solapamiento;
ROLLBACK;

SELECT COUNT(*) AS pares_solapados_despues
FROM Reserva r1
JOIN TipoReserva t1 ON t1.id_tipo_reserva = r1.id_tipo_reserva
JOIN EstadoReserva e1 ON e1.id_estado_reserva = r1.id_estado_reserva
JOIN Reserva r2 ON r2.id_mesa = r1.id_mesa AND r2.id_reserva > r1.id_reserva
JOIN TipoReserva t2 ON t2.id_tipo_reserva = r2.id_tipo_reserva
JOIN EstadoReserva e2 ON e2.id_estado_reserva = r2.id_estado_reserva
WHERE e1.nombre_estado_reserva IN ('Pendiente', 'Confirmada')
  AND e2.nombre_estado_reserva IN ('Pendiente', 'Confirmada')
  AND r1.fecha_hora_inicio < r2.fecha_hora_inicio + t2.duracion_horas * INTERVAL '1 hour'
  AND r2.fecha_hora_inicio < r1.fecha_hora_inicio + t1.duracion_horas * INTERVAL '1 hour';

-- Lectura: el trigger de PostgreSQL rechaza mesa no reservable, sobrecupo,
-- cierre y cruces; el DAO aplica las mismas reglas antes del INSERT.
-- Los dos mecanismos usan bloqueo por mesa para proteger solicitudes concurrentes.

-- =============================================================
-- PARTE 6. PERMISOS: ROLES, VISTAS Y REVOKE
-- =============================================================

SELECT 'P16 rol_consulta (Cliente) lee sus dos vistas (debe funcionar)' AS prueba;
-- Regla: el cliente ve el menu disponible y sus reservas, sin permiso sobre ninguna tabla.
-- Acepta: la vista se ejecuta con los privilegios de su dueño, no del rol.
SET ROLE rol_consulta;
SELECT COUNT(*) AS platos_en_vista   FROM v_plato_publico;       -- esperado: platos del menu
SELECT COUNT(*) AS reservas_en_vista FROM v_reserva_publica;     -- esperado: igual al total de Reserva
RESET ROLE;
-- Lectura: la aplicacion agrega WHERE cedula_cliente = ? para mostrar solo "mis reservas".

SELECT 'P17 rol_consulta (Cliente) rechazado en pedidos, clientes y tablas' AS prueba;
-- Regla: el cliente no ve pedidos ni datos de otros clientes: eso es informacion del personal.
-- Rechaza: falta de GRANT SELECT sobre las tablas y sobre v_pedido_publico y v_cliente_publico.
SET ROLE rol_consulta;
SELECT COUNT(*) FROM Pedido;                 -- esperado: permission denied for table pedido
SELECT telefono FROM Cliente;                -- esperado: permission denied for table cliente
SELECT COUNT(*) FROM v_pedido_publico;       -- esperado: permission denied for view v_pedido_publico
SELECT COUNT(*) FROM v_cliente_publico;      -- esperado: permission denied for view v_cliente_publico
RESET ROLE;
-- Lectura: lo que antes veia el rol de consulta ahora es de mesero y administrador (ver P28 a P33).

SELECT 'P18 rol_operacion rechazado al borrar ventas' AS prueba;
-- Regla: quien atiende pedidos los crea y modifica, pero las ventas son
-- intocables ("nada se borra").
-- Rechaza: rol_operacion no tiene DELETE sobre Pedido ni ningún permiso sobre Factura.
SET ROLE rol_operacion;
SELECT COUNT(*) FROM Pedido;                 -- esperado: funciona (tiene SELECT)
DELETE FROM Pedido WHERE id_pedido = 1;      -- esperado: permission denied for table pedido
DELETE FROM Factura WHERE id_pedido = 1;     -- esperado: permission denied for table factura
RESET ROLE;
-- Lectura: puede leer pedidos, pero no borrarlos ni tocar la facturación.

SELECT 'P19 REVOKE y su rechazo' AS prueba;
-- Regla: un permiso concedido se puede retirar y el rechazo es inmediato.
-- Rechaza: tras el REVOKE, rol_consulta pierde SELECT sobre v_plato_publico.
REVOKE SELECT ON v_plato_publico FROM rol_consulta;
SET ROLE rol_consulta;
SELECT COUNT(*) FROM v_plato_publico;        -- esperado: permission denied for view v_plato_publico
RESET ROLE;
GRANT SELECT ON v_plato_publico TO rol_consulta;   -- se deja todo como estaba
-- Lectura: la misma consulta que funcionaba en P16 ahora es rechazada; el
-- GRANT final restaura el permiso para que la base quede como estaba.

SELECT 'P20 rol_operacion registra la salida de inventario (debe funcionar)' AS prueba;
-- Regla: al enviar un pedido a cocina, quien opera registra el movimiento y descuenta
-- el stock. Id explicito alto y ROLLBACK: la base y las secuencias no cambian.
SET ROLE rol_operacion;
BEGIN;
INSERT INTO MovimientoInventario (id_movimiento, id_ingrediente, id_detalle, tipo_movimiento, cantidad_movimiento)
VALUES (9001, 1, NULL, 'SALIDA_VENTA', -1.000);                     -- esperado: INSERT 0 1
UPDATE Ingrediente SET stock_actual = stock_actual - 1.000 WHERE id_ingrediente = 1;   -- esperado: UPDATE 1
ROLLBACK;
RESET ROLE;
-- Lectura: rol_operacion puede escribir el inventario que su flujo necesita.

SELECT 'P21 rol_operacion no puede modificar la clave primaria del ingrediente' AS prueba;
-- Regla: el operador solo puede actualizar columnas funcionales; no puede cambiar id_ingrediente.
-- Rechaza: no existe GRANT UPDATE para la PK id_ingrediente (permission denied).
SET ROLE rol_operacion;
UPDATE Ingrediente SET id_ingrediente = 9999 WHERE id_ingrediente = 1;   -- esperado: permission denied for table ingrediente
RESET ROLE;

SELECT 'P22 rol_operacion borra una personalizacion (debe funcionar)' AS prueba;
-- Regla: el mesero corrige un extra anotado por error. Dentro de BEGIN ... ROLLBACK:
-- la fila vuelve y la base queda igual.
SET ROLE rol_operacion;
BEGIN;
DELETE FROM PersonalizacionDetalle WHERE id_personalizacion = 1;        -- esperado: DELETE 1
ROLLBACK;
RESET ROLE;
-- Lectura: rol_operacion puede borrar personalizaciones, pero sigue sin DELETE sobre
-- Pedido ni Factura (P18).

SELECT 'P23 factura sobre pedido Cancelado: debe rechazarse' AS prueba;
-- En los datos semilla el pedido 8 tiene estado Cancelado y no tiene factura.
INSERT INTO Factura (numero_factura, fecha_emision, monto_total, metodo_pago, id_pedido)
VALUES ('FAC-TEST-CANCELADO', CURRENT_TIMESTAMP, 1000.00, 'Efectivo', 8);

SELECT 'P24 no se puede cancelar un pedido con factura asociada: debe rechazarse' AS prueba;
-- El pedido 1 tiene una factura en los datos semilla.
UPDATE Pedido
SET id_estado_pedido = (SELECT id_estado_pedido FROM EstadoPedido WHERE nombre_estado_pedido = 'Cancelado')
WHERE id_pedido = 1;

SELECT 'P25 resumen de facturas asociadas a pedidos Cancelados (debe ser 0)' AS prueba;
SELECT COUNT(*) AS facturas_de_pedidos_cancelados
FROM Factura f
JOIN Pedido p ON p.id_pedido = f.id_pedido
JOIN EstadoPedido ep ON ep.id_estado_pedido = p.id_estado_pedido
WHERE ep.nombre_estado_pedido = 'Cancelado';

SELECT 'P26 pedido ya pagado en su totalidad: otra factura debe rechazarse' AS prueba;
-- El pedido 1 ya tiene una factura por su total completo en los datos semilla.
INSERT INTO Factura (numero_factura, fecha_emision, monto_total, metodo_pago, id_pedido)
VALUES ('FAC-TEST-DOBLE', CURRENT_TIMESTAMP, 1000.00, 'Efectivo', 1);

SELECT 'P27 factura parcial que se pasa del saldo y pago en dos partes' AS prueba;
-- Autocontenida: crea su propio pedido Entregado (ids 9020) para no depender de los datos que haya
-- en ese momento (si la app ya cobro los pedidos Entregados, la prueba debe dar igual). Todo dentro de
-- BEGIN ... ROLLBACK, con ids explicitos para no avanzar secuencias.
-- 1) Primera mitad del total: debe aceptarse.
-- 2) Una segunda factura mayor al saldo: debe rechazarse.
-- 3) La segunda factura por el saldo exacto: debe aceptarse (queda pagado en su totalidad).
-- 4) Una tercera factura: debe rechazarse (ya no hay saldo).
BEGIN;
INSERT INTO Pedido (id_pedido, cedula_empleado, id_mesa, cedula_cliente, id_estado_pedido)
VALUES (9020, 'EMP-TEST-001', 3, 'CLI-TEST-002',
        (SELECT id_estado_pedido FROM EstadoPedido WHERE nombre_estado_pedido = 'Entregado'));
INSERT INTO DetallePedido (id_detalle, id_pedido, id_plato, cantidad_detallepedido, precio_unitario)
SELECT 9020, 9020, 1, 2, precio_base FROM Plato WHERE id_plato = 1;                         -- total = 2 hamburguesas
INSERT INTO Factura (numero_factura, monto_total, metodo_pago, id_pedido)
SELECT 'FAC-TEST-PARTE1', ROUND(total_pedido / 2, 2), 'Efectivo', id_pedido
FROM v_pedido_publico WHERE id_pedido = 9020;                                               -- esperado: INSERT 0 1
SAVEPOINT antes_exceso;
INSERT INTO Factura (numero_factura, monto_total, metodo_pago, id_pedido)
SELECT 'FAC-TEST-EXCESO', total_pedido, 'Tarjeta', id_pedido
FROM v_pedido_publico WHERE id_pedido = 9020;                                               -- esperado: rechazo, excede el saldo
ROLLBACK TO SAVEPOINT antes_exceso;
INSERT INTO Factura (numero_factura, monto_total, metodo_pago, id_pedido)
SELECT 'FAC-TEST-PARTE2', vp.total_pedido - (SELECT SUM(f.monto_total) FROM Factura f WHERE f.id_pedido = vp.id_pedido),
       'Tarjeta', vp.id_pedido
FROM v_pedido_publico vp WHERE vp.id_pedido = 9020;                                         -- esperado: INSERT 0 1
SAVEPOINT antes_tercera;
INSERT INTO Factura (numero_factura, monto_total, metodo_pago, id_pedido)
SELECT 'FAC-TEST-PARTE3', 1.00, 'Efectivo', id_pedido
FROM v_pedido_publico WHERE id_pedido = 9020;                                               -- esperado: rechazo, ya pagado en su totalidad
ROLLBACK TO SAVEPOINT antes_tercera;
ROLLBACK;

-- =============================================================
-- PARTE 7. ROLES DE PERSONAL: MESERO Y CHEF, E INVENTARIO AL PASAR A COCINA
-- Los INSERT usan ids explicitos (9001...) para no avanzar las secuencias, y todo
-- queda dentro de BEGIN ... ROLLBACK.
-- =============================================================

SELECT 'P28 rol_mesero toma un pedido con personalizaciones (debe funcionar)' AS prueba;
-- Regla: el mesero crea el pedido, sus lineas y sus extras; ve el total en v_pedido_publico.
-- Acepta: el mesero tiene INSERT sobre Pedido, DetallePedido y PersonalizacionDetalle.
BEGIN;
SET ROLE rol_mesero;
INSERT INTO Pedido (id_pedido, cedula_empleado, id_mesa, cedula_cliente, id_estado_pedido)
VALUES (9001, 'EMP-TEST-001', 3, 'CLI-TEST-002', 1);                       -- esperado: INSERT 0 1
INSERT INTO DetallePedido (id_detalle, id_pedido, id_plato, cantidad_detallepedido, precio_unitario)
SELECT 9001, 9001, 1, 1, precio_base FROM Plato WHERE id_plato = 1;        -- hamburguesa sin cebolla + 2 quesos
INSERT INTO DetallePedido (id_detalle, id_pedido, id_plato, cantidad_detallepedido, precio_unitario)
SELECT 9002, 9001, 1, 1, precio_base FROM Plato WHERE id_plato = 1;        -- hamburguesa normal
INSERT INTO PersonalizacionDetalle (id_personalizacion, id_detalle, id_ingrediente, tipo_accion, cantidad_adicional, precio_ajuste)
VALUES (9001, 9001, 5, 'QUITAR', NULL, 0);                                 -- sin cebolla
INSERT INTO PersonalizacionDetalle (id_personalizacion, id_detalle, id_ingrediente, tipo_accion, cantidad_adicional, precio_ajuste)
SELECT 9002, 9001, id_ingrediente, 'AGREGAR', porcion_adicional, precio_adicional FROM Ingrediente WHERE id_ingrediente = 4;
INSERT INTO PersonalizacionDetalle (id_personalizacion, id_detalle, id_ingrediente, tipo_accion, cantidad_adicional, precio_ajuste)
SELECT 9003, 9001, id_ingrediente, 'AGREGAR', porcion_adicional, precio_adicional FROM Ingrediente WHERE id_ingrediente = 4;
SELECT total_pedido AS total_del_pedido_9001 FROM v_pedido_publico WHERE id_pedido = 9001;   -- esperado: 53000.00
RESET ROLE;

SELECT 'P29 rol_mesero rechazado en inventario, catalogos y cocina' AS prueba;
-- Regla: el mesero no ve stock ni movimientos, no cambia precios del menu ni borra pedidos.
-- Rechaza: falta de permisos (permission denied) en cada sentencia.
SET ROLE rol_mesero;
SAVEPOINT p29a;
SELECT stock_actual FROM Ingrediente;                         -- esperado: permission denied for table ingrediente
ROLLBACK TO SAVEPOINT p29a;
SELECT * FROM MovimientoInventario;                           -- esperado: permission denied for table movimientoinventario
ROLLBACK TO SAVEPOINT p29a;
UPDATE Plato SET precio_base = 1 WHERE id_plato = 1;          -- esperado: permission denied for table plato
ROLLBACK TO SAVEPOINT p29a;
SELECT * FROM v_cola_cocina;                                  -- esperado: permission denied for view v_cola_cocina
ROLLBACK TO SAVEPOINT p29a;
DELETE FROM Pedido WHERE id_pedido = 9001;                    -- esperado: permission denied for table pedido
ROLLBACK TO SAVEPOINT p29a;
RESET ROLE;

SELECT 'P30 rol_chef ve la cola sin precios, clientes ni facturas' AS prueba;
-- Regla: el chef ve platos y personalizaciones por preparar; no ve cuanto cuesta ni quien es el cliente.
SET ROLE rol_chef;
SELECT id_pedido, nombre_plato, cantidad, personalizacion
FROM v_cola_cocina WHERE id_pedido = 9001 ORDER BY id_detalle;              -- esperado: 2 lineas
SAVEPOINT p30a;
SELECT * FROM Factura;                                        -- esperado: permission denied for table factura
ROLLBACK TO SAVEPOINT p30a;
SELECT * FROM v_cliente_publico;                              -- esperado: permission denied for view v_cliente_publico
ROLLBACK TO SAVEPOINT p30a;
SELECT total_pedido FROM v_pedido_publico;                    -- esperado: permission denied for view v_pedido_publico
ROLLBACK TO SAVEPOINT p30a;
UPDATE Pedido SET cedula_empleado = 'EMP-TEST-001' WHERE id_pedido = 9001;   -- esperado: permission denied for table pedido
ROLLBACK TO SAVEPOINT p30a;
RESET ROLE;

SELECT 'P31 rol_chef pasa el pedido a En preparacion: se descuenta el inventario' AS prueba;
-- Regla: al pasar a En preparacion se registran las salidas y baja el stock, una sola vez.
-- Consumo esperado: carne 300 g, pan 2 u, queso 120 g (60 receta + 60 extras), cebolla 25 g (solo 1 hamburguesa:
-- la otra la quito) y 9 movimientos SALIDA_VENTA. El chef solo cambia el estado: el trigger escribe el inventario.
CREATE TEMP TABLE _stock_p31 AS SELECT id_ingrediente, stock_actual FROM Ingrediente;
SET ROLE rol_chef;
UPDATE Pedido SET id_estado_pedido = (SELECT id_estado_pedido FROM EstadoPedido WHERE nombre_estado_pedido = 'En preparación')
WHERE id_pedido = 9001;                                       -- esperado: UPDATE 1
RESET ROLE;
SELECT i.nombre_ingrediente, a.stock_actual - i.stock_actual AS descontado
FROM Ingrediente i JOIN _stock_p31 a USING (id_ingrediente)
WHERE a.stock_actual <> i.stock_actual ORDER BY 1;
SELECT COUNT(*) AS movimientos_del_pedido
FROM MovimientoInventario m JOIN DetallePedido d USING (id_detalle) WHERE d.id_pedido = 9001;   -- esperado: 9
-- Pasar a Listo y volver a En preparacion no descuenta otra vez.
SET ROLE rol_chef;
UPDATE Pedido SET id_estado_pedido = (SELECT id_estado_pedido FROM EstadoPedido WHERE nombre_estado_pedido = 'Listo') WHERE id_pedido = 9001;
UPDATE Pedido SET id_estado_pedido = (SELECT id_estado_pedido FROM EstadoPedido WHERE nombre_estado_pedido = 'En preparación') WHERE id_pedido = 9001;
RESET ROLE;
SELECT COUNT(*) AS movimientos_despues_de_repetir
FROM MovimientoInventario m JOIN DetallePedido d USING (id_detalle) WHERE d.id_pedido = 9001;   -- esperado: 9 (igual)
ROLLBACK;
SELECT 'P32 stock insuficiente: el cambio a En preparacion se rechaza completo' AS prueba;
-- Regla: no se prepara un pedido si falta algun ingrediente.
-- Rechaza: el trigger levanta "Stock insuficiente"; el pedido sigue Pendiente y no queda ningun movimiento.
BEGIN;
INSERT INTO Pedido (id_pedido, cedula_empleado, id_mesa, cedula_cliente, id_estado_pedido)
VALUES (9002, 'EMP-TEST-001', 3, 'CLI-TEST-002', 1);
INSERT INTO DetallePedido (id_detalle, id_pedido, id_plato, cantidad_detallepedido, precio_unitario)
SELECT 9003, 9002, 1, 1, precio_base FROM Plato WHERE id_plato = 1;
UPDATE Ingrediente SET stock_actual = 0 WHERE id_ingrediente IN (SELECT id_ingrediente FROM Receta WHERE id_plato = 1);
SET ROLE rol_chef;
SAVEPOINT p32a;
UPDATE Pedido SET id_estado_pedido = (SELECT id_estado_pedido FROM EstadoPedido WHERE nombre_estado_pedido = 'En preparación')
WHERE id_pedido = 9002;                                       -- esperado: Stock insuficiente para preparar el pedido 9002
ROLLBACK TO SAVEPOINT p32a;
RESET ROLE;
SELECT (SELECT nombre_estado_pedido FROM Pedido p JOIN EstadoPedido e USING (id_estado_pedido) WHERE p.id_pedido = 9002) AS estado_del_pedido,
       (SELECT COUNT(*) FROM MovimientoInventario m JOIN DetallePedido d USING (id_detalle) WHERE d.id_pedido = 9002) AS movimientos;   -- esperado: Pendiente | 0
ROLLBACK;

SELECT 'P33 un cliente NUEVO reserva solo, sin permisos de escritura (debe funcionar)' AS prueba;
-- Regla: rol_consulta no escribe en tablas, pero puede ejecutar fn_reservar_como_cliente, que registra al
-- cliente (estado Nuevo) y crea la reserva Pendiente en una sola transaccion, eligiendo la mesa.
BEGIN;
SET ROLE rol_consulta;
SELECT * FROM fn_reservar_como_cliente('CLI-NUEVO-1', 'Cliente Nuevo', '3001234567', NULL,
       ((NOW() AT TIME ZONE 'America/Bogota')::date + 10) + TIME '19:00', 2, 1);   -- esperado: una fila (id_reserva, mesa)
RESET ROLE;
SELECT c.cedula_cliente, ec.nombre_estado_cliente AS estado_cliente, er.nombre_estado_reserva AS estado_reserva
FROM Cliente c
JOIN EstadoCliente ec ON ec.id_estado_cliente = c.id_estado_cliente
JOIN Reserva r ON r.cedula_cliente = c.cedula_cliente
JOIN EstadoReserva er ON er.id_estado_reserva = r.id_estado_reserva
WHERE c.cedula_cliente = 'CLI-NUEVO-1';                                            -- esperado: Nuevo | Pendiente
ROLLBACK;

SELECT 'P34 rechazos de la reserva del cliente: escritura directa, fecha, bloqueado, tope y mesa' AS prueba;
-- Rechaza: INSERT directo (permission denied), fecha pasada, cliente Bloqueado, 4a reserva activa,
-- personas fuera de rango y grupo mas grande que la mesa mas grande en servicio.
BEGIN;
INSERT INTO Cliente (cedula_cliente, nombre_cliente, id_estado_cliente)
VALUES ('CLI-BLOQ-1', 'Cliente Bloqueado', (SELECT id_estado_cliente FROM EstadoCliente WHERE nombre_estado_cliente = 'Bloqueado'));
SET ROLE rol_consulta;
SAVEPOINT p34a;
INSERT INTO Cliente (cedula_cliente, nombre_cliente, id_estado_cliente) VALUES ('X-1', 'X', 4);   -- esperado: permission denied for table cliente
ROLLBACK TO SAVEPOINT p34a;
INSERT INTO Reserva (fecha_hora_inicio, cantidad_personas, cedula_cliente, id_mesa, id_tipo_reserva, id_estado_reserva)
VALUES (NOW() + INTERVAL '5 days', 2, 'CLI-TEST-001', 1, 1, 1);                                   -- esperado: permission denied for table reserva
ROLLBACK TO SAVEPOINT p34a;
SELECT * FROM fn_reservar_como_cliente('CLI-NUEVO-2', 'Ana', NULL, NULL, TIMESTAMP '2020-01-01 19:00', 2, 1);   -- esperado: debe ser futura
ROLLBACK TO SAVEPOINT p34a;
SELECT * FROM fn_reservar_como_cliente('CLI-BLOQ-1', 'Cliente Bloqueado', NULL, NULL,
       ((NOW() AT TIME ZONE 'America/Bogota')::date + 10) + TIME '19:00', 2, 1);                   -- esperado: No es posible registrar reservas
ROLLBACK TO SAVEPOINT p34a;
SELECT * FROM fn_reservar_como_cliente('CLI-NUEVO-2', 'Ana', NULL, NULL,
       ((NOW() AT TIME ZONE 'America/Bogota')::date + 10) + TIME '19:00', 21, 1);                  -- esperado: entre 1 y 20
ROLLBACK TO SAVEPOINT p34a;
SELECT * FROM fn_reservar_como_cliente('CLI-NUEVO-2', 'Ana', NULL, NULL,
       ((NOW() AT TIME ZONE 'America/Bogota')::date + 10) + TIME '19:00', 20, 1);                  -- esperado: El grupo maximo que podemos recibir es de 8 personas
ROLLBACK TO SAVEPOINT p34a;
SELECT out_numero_mesa FROM fn_reservar_como_cliente('CLI-NUEVO-3', 'Luis', NULL, NULL, ((NOW() AT TIME ZONE 'America/Bogota')::date + 11) + TIME '19:00', 2, 1);
SELECT out_numero_mesa FROM fn_reservar_como_cliente('CLI-NUEVO-3', 'Luis', NULL, NULL, ((NOW() AT TIME ZONE 'America/Bogota')::date + 12) + TIME '19:00', 2, 1);
SELECT out_numero_mesa FROM fn_reservar_como_cliente('CLI-NUEVO-3', 'Luis', NULL, NULL, ((NOW() AT TIME ZONE 'America/Bogota')::date + 13) + TIME '19:00', 2, 1);   -- 3 reservas: aceptadas
SAVEPOINT p34b;
SELECT * FROM fn_reservar_como_cliente('CLI-NUEVO-3', 'Luis', NULL, NULL,
       ((NOW() AT TIME ZONE 'America/Bogota')::date + 14) + TIME '19:00', 2, 1);                   -- esperado: Ya tiene 3 reservas activas
ROLLBACK TO SAVEPOINT p34b;
RESET ROLE;
ROLLBACK;

SELECT 'P35 rol_mesero registra clientes nuevos, pero no los edita ni borra ni ve su contacto' AS prueba;
-- Regla: el mesero tiene INSERT sobre Cliente (columnas basicas); no UPDATE, no DELETE, no SELECT de telefono/email.
-- Rechaza: cedula repetida (llave primaria) y permission denied en las otras tres sentencias.
BEGIN;
SET ROLE rol_mesero;
INSERT INTO Cliente (cedula_cliente, nombre_cliente, telefono, email, id_estado_cliente)
VALUES ('CLI-MESERO-1', 'Cliente del Mesero', '3000000000', 'a@ejemplo.test',
        (SELECT id_estado_cliente FROM EstadoCliente WHERE nombre_estado_cliente = 'Nuevo'));   -- esperado: INSERT 0 1
SAVEPOINT p35a;
INSERT INTO Cliente (cedula_cliente, nombre_cliente, id_estado_cliente) VALUES ('CLI-MESERO-1', 'Repetido', 4);   -- esperado: duplicate key
ROLLBACK TO SAVEPOINT p35a;
UPDATE Cliente SET nombre_cliente = 'Otro' WHERE cedula_cliente = 'CLI-MESERO-1';          -- esperado: permission denied for table cliente
ROLLBACK TO SAVEPOINT p35a;
DELETE FROM Cliente WHERE cedula_cliente = 'CLI-MESERO-1';                                 -- esperado: permission denied for table cliente
ROLLBACK TO SAVEPOINT p35a;
SELECT telefono FROM Cliente;                                                              -- esperado: permission denied for table cliente
ROLLBACK TO SAVEPOINT p35a;
RESET ROLE;
ROLLBACK;

SELECT 'P36 el mesero verifica el stock al tomar el pedido, sin ver el inventario' AS prueba;
-- Regla: fn_ingredientes_faltantes devuelve solo los NOMBRES de lo que no alcanza (NULL si todo alcanza),
-- contando lo que ya piden otros pedidos Pendientes y respetando el ingrediente QUITADO.
BEGIN;
-- Para aislar la prueba, los pedidos Pendientes de la poblacion pasan a Listo (no descuenta nada) y se deshace al final.
UPDATE Pedido SET id_estado_pedido = (SELECT id_estado_pedido FROM EstadoPedido WHERE nombre_estado_pedido = 'Listo')
 WHERE id_estado_pedido = (SELECT id_estado_pedido FROM EstadoPedido WHERE nombre_estado_pedido = 'Pendiente');
SET ROLE rol_mesero;
SELECT fn_ingredientes_faltantes(1, 1, NULL, NULL, NULL) AS hay_stock;                 -- esperado: (NULL)
RESET ROLE;
UPDATE Ingrediente SET stock_actual = 0 WHERE id_ingrediente = 1;                      -- se agota la carne
SET ROLE rol_mesero;
SELECT fn_ingredientes_faltantes(1, 1, NULL, NULL, NULL) AS sin_carne;                 -- esperado: Carne ...
SELECT fn_ingredientes_faltantes(1, 1, 1, 'QUITAR', NULL) AS quitando_la_carne;        -- esperado: (NULL) la carne no se usa
RESET ROLE;
UPDATE Ingrediente SET stock_actual = (SELECT cantidad_cruda_requerida FROM Receta WHERE id_plato = 1 AND id_ingrediente = 1)
 WHERE id_ingrediente = 1;                                                              -- alcanza para UNA hamburguesa
SET ROLE rol_mesero;
SELECT fn_ingredientes_faltantes(1, 1, NULL, NULL, NULL) AS una_hamburguesa;           -- esperado: (NULL)
SELECT fn_ingredientes_faltantes(1, 2, NULL, NULL, NULL) AS dos_hamburguesas;          -- esperado: Carne ...
RESET ROLE;
INSERT INTO Pedido (id_pedido, cedula_empleado, id_mesa, cedula_cliente, id_estado_pedido)
VALUES (9010, 'EMP-TEST-001', 3, 'CLI-TEST-002', 1);
INSERT INTO DetallePedido (id_detalle, id_pedido, id_plato, cantidad_detallepedido, precio_unitario)
SELECT 9010, 9010, 1, 1, precio_base FROM Plato WHERE id_plato = 1;                    -- un Pendiente ya reserva esa carne
SET ROLE rol_mesero;
SELECT fn_ingredientes_faltantes(1, 1, NULL, NULL, NULL) AS ya_comprometida;           -- esperado: Carne ...
RESET ROLE;
ROLLBACK;

-- Las funciones de reserva avanzan la secuencia de Reserva y el ROLLBACK no la devuelve: se restaura.
SELECT setval('reserva_id_reserva_seq',
              (SELECT last_value FROM _secuencias_antes WHERE sequencename = 'reserva_id_reserva_seq'))
       AS secuencia_reserva_restaurada;

-- Las secuencias no se deshacen con ROLLBACK: P31 y P32 la avanzaron por el trigger: se devuelve la de movimientos a donde estaba.
SELECT setval('movimientoinventario_id_movimiento_seq',
              (SELECT last_value FROM _secuencias_antes WHERE sequencename = 'movimientoinventario_id_movimiento_seq'))
       AS secuencia_restaurada;

-- =============================================================
-- CIERRE: LA BASE QUEDO COMO LA DEJO poblar_
-- =============================================================

SELECT 'CIERRE: tablas cuyo contenido cambio (debe ser 0)' AS prueba;
SELECT COUNT(*) AS tablas_distintas
FROM _huella_antes a
JOIN (SELECT t.table_name,
             md5(query_to_xml(format('SELECT * FROM %I ORDER BY 1', t.table_name), false, true, '')::text) AS huella
      FROM information_schema.tables t
      WHERE t.table_schema = 'public' AND t.table_type = 'BASE TABLE') d
  ON d.table_name = a.table_name
WHERE d.huella <> a.huella;

SELECT 'CIERRE: secuencias que avanzaron (debe ser 0)' AS prueba;
SELECT COUNT(*) AS secuencias_distintas
FROM _secuencias_antes s
JOIN pg_sequences q ON q.schemaname = 'public' AND q.sequencename = s.sequencename
WHERE q.last_value IS DISTINCT FROM s.last_value;