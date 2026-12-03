# Modelo acordado de la entidad Direccion

## Interpretación conceptual

Se interpreta la palabra **Activa** que aparece en el mensaje del equipo como un único atributo simple booleano. Fue repetida dos veces en el listado, pero no se crean dos columnas `activa`. Además, `id_direccion` es la clave primaria técnica necesaria para la relación con `Ingrediente`.

La entidad `Direccion` solo contiene estos atributos: 

- `id_direccion` (PK).
- `activa` (BOOLEAN, NOT NULL, DEFAULT TRUE).
- `Via_principal` (compuesto): `tipo_via_principal`, `numero_via_principal`, `letra_via_principal`, `sufijo_via_principal`, `cuadrante_via_principal`.
- `Via_generadora` (compuesto): `numero_via_generadora`, `letra_via_generadora`, `sufijo_via_generadora`, `letra_sufijo_via_generadora`.
- `Placa` (compuesto): `numero_placa`, `sufijo_placa`, `cuadrante_placa`.

## Representación relacional

En el E/R, `Via_principal`, `Via_generadora` y `Placa` se dibujan como atributos compuestos con sus hijos. En PostgreSQL no se crean columnas de tipo objeto ni tablas separadas para cada grupo: se almacenan directamente las columnas hoja indicadas arriba. `id_direccion` identifica la fila y `Ingrediente.id_direccion` la referencia.

Relación: `Direccion (1) —— (N) Ingrediente`. Cada ingrediente tiene una dirección; una dirección puede corresponder a muchos ingredientes. `Ingrediente.zona_almacenamiento` se mantiene aparte porque representa un lugar interno como nevera, despensa o estantería, no parte de la dirección vial.

## Formato estándar

La vista `v_direccion_estandarizada` transforma componentes como:

- `tipo_via_principal = 'CL'`
- `numero_via_principal = '80'`
- `numero_via_generadora = '90'`
- `numero_placa = '26'`
- `sufijo_placa = 'BIS'`

En: `Calle 80 # 90-26 BIS`.

La tabla no almacena una columna adicional con toda la dirección: la representación se genera mediante la vista.

## Regla del atributo activa

Las direcciones tienen `activa = TRUE` por defecto. El selector de creación de ingredientes solo presenta direcciones activas. Al editar, se muestra también la dirección actual aunque esté inactiva, para no perder la referencia histórica; la aplicación permite conservar esa misma FK, pero PostgreSQL rechaza cambiar hacia otra dirección inactiva. La regla se protege con un trigger.

## Atributos excluidos

No pertenecen al alcance acordado y no deben aparecer como columnas en `Direccion`: `referencia_lugar`, `cuadrante_via_generadora`, `letra_sufijo_via_principal`, `complemento`, `barrio`, `localidad`, `municipio`, `departamento`, `codigo_postal` y `pais`.
