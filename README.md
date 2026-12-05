# Sistema de Gestion de Restaurante · Aplicacion Web (Equipo 5)

Aplicacion web desarrollada en **Python + Flask + ODBC (`pyodbc`)** conectada a **PostgreSQL** (Neon o local), con SQL escrito a mano (sin ORM) y capa de datos separada.

---

## 1. Requisitos previos

1. **Python 3.10 o superior**.
2. **Controlador ODBC de PostgreSQL (`psqlODBC` 64-bit)**:
   - En Windows debe aparecer instalado el driver `PostgreSQL Unicode(x64)` (se instala desde el Stack Builder de PostgreSQL o desde https://www.postgresql.org/ftp/odbc/releases/).
3. **Base de datos PostgreSQL (Neon o local)** con los scripts de `SQl/` ejecutados segun el caso:
   - Base vacia: `esquema_equipo5.sql`, `poblar_equipo5.sql`, `vistas_permisos_equipo5.sql`.
   - Verificacion: `consultas_equipo5.sql` y `pruebas_equipo5.sql` (las violaciones anunciadas en los comentarios son intencionales).
4. **Asignar contrasenas a los cuatro usuarios fijos de la aplicacion** (a mano en `psql` o la consola SQL de Neon; nunca se guardan en los scripts; use claves distintas y solo letras y numeros):
   ```sql
   ALTER ROLE app_consulta  PASSWORD 'clave_cliente';
   ALTER ROLE app_mesero    PASSWORD 'clave_mesero';
   ALTER ROLE app_chef      PASSWORD 'clave_chef';
   ALTER ROLE app_operacion PASSWORD 'clave_administrador';
   ```

### Roles de la aplicacion

La aplicacion no tiene login (Requisito 7): el selector **"Ver como"** de la barra superior cambia el usuario de PostgreSQL con el que se conecta. La seguridad real son los permisos (`GRANT`) de cada rol en la base; la aplicacion solo evita mostrar pantallas que la base rechazaria.

| Rol en la app | Usuario de BD | Pantallas | Vistas que lee |
|---|---|---|---|
| Cliente | `app_consulta` | Carta, Reservar (aunque no este registrado), Mis reservas (filtradas por cedula) | `v_plato_publico`, `v_reserva_publica` |
| Mesero | `app_mesero` | Carta, Pedidos (crear y agregar platos con extras/quitar), registrar clientes nuevos, Mesas (solo estado), Reservas, Cobrar | `v_plato_publico`, `v_pedido_publico`, `v_cliente_publico` |
| Chef | `app_chef` | Cocina (cola y cambio de estado), Inventario (stock y movimientos) | `v_cola_cocina`, `v_direccion_estandarizada` |
| Administrador | `app_operacion` | Todo lo anterior + reportes, consumo, alertas, platos, menus, mesas, inventario completo | todas, incl. `v_linea_pedido` |

El Cliente no tiene permisos de escritura: reserva ejecutando la funcion `fn_reservar_como_cliente` (SECURITY DEFINER), que registra al cliente nuevo y crea la reserva en una sola transaccion, asigna la mesa y limita a 3 reservas activas por cedula.

Al pasar un pedido a **En preparacion** (Chef), un trigger de PostgreSQL descuenta el inventario una sola vez; si falta stock, el cambio se rechaza.

---

La conexion usa `UseServerSidePrepare=0` en `config/conexion.py` para la compatibilidad observada entre psqlODBC y el pooler de Neon. El timeout por defecto es de 30 segundos; el valor de `DB_TIMEOUT` en `.env` prevalece.

## 2. Configuracion externa (sin contrasenas en el codigo)

1. Entre a la carpeta `Restaurante/`.
2. Copie `.env.example` como `.env`:
   ```powershell
   Copy-Item .env.example .env
   ```
3. Edite `.env` con los datos reales de su servidor PostgreSQL (Neon o local) y las contrasenas que asigno en el paso anterior:
   - Para **Neon**: use el host de su proyecto (`ep-....neon.tech`), `DB_NAME=neondb` y `DB_SSLMODE=require`.
   - Para **PostgreSQL local**: use `DB_HOST=localhost`, el nombre de su base local y `DB_SSLMODE=prefer`.

> **Importante:** el archivo `.env` esta excluido en `.gitignore` y nunca debe incluirse en el `.zip` de entrega.

---

## 3. Instalacion de dependencias y ejecucion

Desde la carpeta `Restaurante/`:

### Opcion A — En CMD (Simbolo del sistema)
```bat
python -m venv .venv
.venv\Scripts\activate.bat
python -m pip install -r requirements.txt
python app.py
```

### Opcion B — En PowerShell
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python app.py
```

*(Si no desea crear un entorno virtual, puede instalar las dependencias directamente con `python -m pip install -r requirements.txt` y ejecutar `python app.py`.)*

Luego abra en su navegador:

> **http://127.0.0.1:5000**

---

## 4. Ejecutar la demostracion de Inyeccion SQL (Requisito 10)

La demostracion vive en un script de prueba **aparte** (fuera de la aplicacion web):

```powershell
python pruebas/demo_inyeccion_sql.py
```

El script ejecuta la misma busqueda sobre `v_plato_publico` con la entrada `' OR '1'='1` primero de forma concatenada (vulnerable, devuelve todas las filas) y luego con sentencia preparada `?` (segura, devuelve 0 filas).

---

## 5. Estructura de capas

- `app.py` y `templates/`: servidor web HTTP y vistas HTML (sin SQL).
- `config/conexion.py`: lectura de `.env`, conexion ODBC (`pyodbc`), cambio de usuario por rol (`app_consulta` / `app_mesero` / `app_chef` / `app_operacion`), cierre garantizado de cursores/conexiones y manejo de base caida/dormida.
- `dao/`: capa de datos con SQL escrito a mano y 100 % sentencias preparadas (`?`):
  - `errores_pg.py`: traduccion de excepciones (`23505` UNIQUE, `23514` CHECK, `23503` FK, `42501` permisos).
  - `busqueda_dao.py`: Req 2 (`WHERE ILIKE ?` + `ORDER BY` con desempate).
  - `reportes_dao.py`: Req 3 (`GROUP BY` + `HAVING` + tasas con denominador explicito).
  - `detalle_dao.py`: Req 4 (JOIN de 4 y 6 tablas + `LEFT JOIN` con ceros visibles).
  - `alertas_dao.py`: Req 5 (`NOT EXISTS` + subconsulta correlacionada).
  - `vistas_dao.py`: Req 6 y 7 (lectura sobre `v_pedido_publico` y `v_cliente_publico` + pruebas reales de permisos).
  - `plato_dao.py`: Req 8 (`INSERT`, `UPDATE`, `DELETE` completo de `Plato` con conteo de filas afectadas).
  - `catalogo_dao.py`: CRUD de `Menu` y `CategoriaPlato` (lectura de `EstadoMenu`).
  - `mesa_dao.py`: CRUD completo de `Mesa` (numero, capacidad y estado).
  - `inventario_dao.py`: CRUD de `Ingrediente` y registro atomico de movimientos (`ENTRADA_COMPRA` / `SALIDA_VENTA`) sincronizando `stock_actual`.
  - `factura_dao.py`: lectura, emision (`INSERT`) y actualizacion (`UPDATE`) de `Factura` (sin `DELETE`, preservando la regla de ventas intocables).
  - `pedido_dao.py`: toma de pedidos del mesero (crea el pedido Pendiente y ocupa la mesa, agrega platos copiando el precio vigente, personalizacion AGREGAR/QUITAR con recargo proporcional a la porcion, cancelacion solo si sigue Pendiente; antes de agregar un plato consulta `fn_ingredientes_faltantes`, que avisa que ingrediente no alcanza sin mostrar cantidades).
  - `cocina_dao.py`: cola del chef y cambio de estado (el descuento de inventario lo hace el trigger).
  - `reserva_dao.py`: Req 9 y Regla B.2 (validacion de capacidad + no solapamiento, transaccion `Reserva` + `Mesa`, `COMMIT` / `ROLLBACK` y fallo forzado a la mitad).
- `pruebas/demo_inyeccion_sql.py`: Req 10 (archivo aparte de demostracion de inyeccion SQL).


## 6. Reglas de negocio adicionales para reservas y facturación

La aplicación aplica estas validaciones en el servidor (no dependen únicamente de los controles HTML):

- Una reserva solo puede asignarse a mesas cuyo estado sea `Disponible` o `Reservada`. Las mesas `Ocupada`, `Fuera de servicio`, `En limpieza` y cualquier estado no permitido se rechazan. Una mesa `Reservada` puede utilizarse en otro horario solo si no hay cruce con una reserva `Pendiente` o `Confirmada`.
- El restaurante cierra a las **22:00**. No se permite iniciar una reserva a las 22:00 o después, y la duración completa debe terminar a más tardar a las 22:00. Por ejemplo, una reserva de dos horas que comienza a las 20:00 termina exactamente al cierre y puede aceptarse; si comienza a las 20:01, debe rechazarse.
- La verificación de disponibilidad se hace dentro de la transacción, después de bloquear la fila de `Mesa` con `FOR UPDATE`, para serializar dos intentos concurrentes sobre la misma mesa.
- En el esquema actual no existe `EstadoFactura`: el estado `Cancelado` pertenece a `Pedido` (`EstadoPedido`). Por tanto, no se emiten ni se pagan facturas asociadas a pedidos cancelados. La misma regla se aplica al actualizar/asociar una factura.
- El archivo `pruebas/test_reglas_negocio.py` contiene pruebas unitarias sin conexión real a Neon para los límites de horario y los rechazos de facturación. Desde `Restaurante/` se ejecutan así:

  ```powershell
  .\.venv\Scripts\python.exe -m unittest discover -s pruebas -p "test_*.py" -v
  ```

**Nota sobre mesas ocupadas:** el modelo solo almacena el estado actual de la mesa, no la hora estimada en que termina el pedido que la ocupa. Por seguridad, mientras el estado siga siendo `Ocupada`, no se acepta una nueva reserva para esa mesa, incluso si se elige una fecha posterior. Cuando se marque `Disponible`, podrá reservarse; si está `Reservada`, se verifican los intervalos registrados.

**Reglas del caso que valida la aplicación al crear un pedido** (`dao/pedido_dao.py`, función `crear_pedido`; el esquema no puede vigilarlas porque comparan varias filas o tablas):
- No se sientan clientes nuevos si todas las mesas (menos las fuera de servicio) están `Ocupada`; una mesa que ya está sentada (con un pedido activo) sí puede seguir pidiendo.
- No se abre un pedido en una mesa con una reserva `Pendiente` o `Confirmada` de **otro cliente** que empiece en menos de 2 horas (o que ya esté en curso); con la reserva a las 19:00 se puede sentar a alguien desde las 17:00. El mismo cliente que reservó sí puede.
- Las dos devuelven un mensaje `REGLA_NEGOCIO` y no escriben nada en la base.


## Actualizacion de Direccion e inventario

El esquema actualizado reemplaza `Ingrediente.ubicacion` por `Ingrediente.id_direccion` (FK NOT NULL) y `Ingrediente.zona_almacenamiento`. `Direccion` contiene solamente `id_direccion` (PK), `activa` y los componentes atomicos de `Via_principal`, `Via_generadora` y `Placa`. La pantalla Inventario muestra las direcciones activas mediante la vista `v_direccion_estandarizada`. Por eso, antes de abrir la aplicacion deben ejecutarse `esquema_equipo5.sql` + `poblar_equipo5.sql` + `vistas_permisos_equipo5.sql` en una base vacia. Si la base ya existe, basta con volver a correr los cinco scripts: `esquema_equipo5.sql` recrea todo (los roles y sus claves se conservan).

El formulario tambien solicita `porcion_adicional`, porque esa columna es NOT NULL y tiene CHECK > 0 en el esquema de este proyecto.
