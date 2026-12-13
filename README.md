# SIGEM-SJ · Backend del Minimarket San José

API REST del Grupo 01 para la tarea T02_03 de Ingeniería de Software.

**Estado actual.** Configuración (RF-CF-01 a 07) gestiona sesiones, usuarios, catálogo, precios, IVA, parámetros y auditoría. Caja (RF-CAJ-01 a 10) gestiona turnos, movimientos, arqueo y cierre. [Proveedores](#módulo-de-proveedores) (RF-PROV-01 a 06) administra catálogo, pedidos, compras y pagos. [Inventario](#módulo-de-inventario) (RF-INV-01 a 08) recibe mercancía, controla lotes, ajustes, kardex y etiquetas. [Reportes](#módulo-de-reportes) (RF-REP-01 a 09) consulta y exporta los datos disponibles.

[Requisitos de los módulos](docs/requisitos.md) · [Diseño por capas](docs/diseno.md) · [Pruebas](#dependencias-y-pruebas) · [Cómo colaborar](#cómo-colaborar)

## Inicio rápido

Se necesitan Git y Docker con el complemento Compose. La imagen incluye Python 3.13 y las dependencias del proyecto.

### 1. Clonar el repositorio

```bash
git clone https://github.com/aledash3/sigem-sj-backend.git
cd sigem-sj-backend
```

### 2. Configurar PostgreSQL

En PowerShell, copiar el ejemplo una sola vez.

```powershell
Copy-Item .env.example .env
```

En Linux o macOS, usar `cp .env.example .env`. Abrir `.env` y completar `POSTGRES_PASSWORD` con una contraseña local nueva y `JWT_SECRETO` con un valor aleatorio propio de al menos 32 caracteres; la API no arranca con uno vacío o más corto (por ejemplo, `python -c "import secrets; print(secrets.token_hex(32))"`). Si ya tenías un `.env`, agrega solo `JWT_SECRETO`. Mantener `POSTGRES_HOST=db` para que la API encuentre el contenedor de PostgreSQL. Git excluye el archivo `.env`.

### 3. Iniciar la API

```bash
docker compose up -d --build
docker compose ps
```

Esperar a que la base esté disponible y abrir [Swagger UI](http://127.0.0.1:8000/docs). También se puede consultar [ReDoc](http://127.0.0.1:8000/redoc) o descargar el [contrato OpenAPI](http://127.0.0.1:8000/openapi.json).

La API escucha únicamente en la interfaz local del equipo. Usar datos ficticios.

### 4. Crear tu administrador local

No hay usuarios ni contraseñas en el repositorio. Con la base vacía, cada integrante crea su propio administrador:

1. En Swagger, ejecutar **POST /api/sesiones/administrador-inicial** con datos ficticios. Solo funciona una vez; después responde `409`. También registra los roles `ADMINISTRADOR`, `CAJERO` y `BODEGUERO`.
2. Ejecutar **POST /api/sesiones** con ese correo y contraseña, y copiar `access_token`.
3. Pulsar **Authorize**, pegar el token y confirmar. Desde ahí, crear cajeros y bodegueros con **POST /api/usuarios**.

## Módulo de Configuración

| Método | Ruta | Rol | Requisito |
| --- | --- | --- | --- |
| POST | `/api/sesiones` | Público | Inicio de sesión; bloqueo de 15 minutos tras 5 fallos (RNF-10) |
| POST | `/api/sesiones/administrador-inicial` | Público, una sola vez | Primer acceso sin publicar credenciales |
| GET, POST, PATCH | `/api/usuarios`, `/api/usuarios/{id}`, `/api/usuarios/{id}/desactivar` | Administrador | RF-CF-01, 02 y 06 |
| GET | `/api/productos`, `/api/productos/{id}`, `/api/productos/codigo-barras/{codigo}` | Cualquier sesión | RF-CF-03, RF-VEN-01 |
| POST, PATCH | `/api/productos`, `/api/productos/{id}` | Administrador | RF-CF-03 |
| PATCH | `/api/productos/{id}/precio`, `/api/productos/{id}/desactivar` | Administrador | RF-CF-04; queda en la bitácora |
| GET, PATCH | `/api/parametros` | Lectura: cualquier sesión. Cambios: administrador | RF-CF-05 y 07 |
| PATCH | `/api/categorias/{id}/iva` | Administrador | IVA por categoría (RF-CF-05) |
| GET | `/api/bitacora` | Administrador | Registro inmutable (RNF-11) |

### Cómo usarlo desde otro módulo

- **Usuario y permisos:** `from app.dependencias import UsuarioActual, SoloAdministrador, requiere_roles`. Por ejemplo, `usuario: Annotated[Usuario, Depends(requiere_roles(CAJERO, ADMINISTRADOR))]`. Los nombres de rol están en `app/models/rol.py`.
- **Errores:** lanzar `NoEncontrado`, `Conflicto`, `SinPermiso` o `ErrorNegocio` de `app/services/errores.py`. `main.py` responde `{"detail": "..."}` con 404, 409, 403 o 422.
- **Transacciones:** envolver la operación del servicio en `with transaccion(sesion):` (de `app/database.py`). A diferencia de `sesion.begin()`, funciona aunque la sesión ya haya leído el usuario autenticado.
- **Bitácora:** `bitacora_service.registrar(sesion, usuario.id, "venta", "ANULAR", anterior, nuevo)` dentro de la misma transacción.
- **Parámetros:** `parametro_service.valor(sesion, "dias_mora", "30")`. Claves acordadas: `dias_aviso_caducidad`, `dias_mora`, `compras_cliente_frecuente`, `razon_social`, `ruc`, `direccion`, `secuencial_factura`.
- **Producto:** `Producto.stock_actual` lo modifica solo Inventario. Las llaves foráneas apuntan a `producto.id`, `usuario.id` y `categoria.id`.
- **Pruebas:** `tests/conftest.py` ofrece las fixtures `cliente`, `admin`, `cajero`, `bodeguero` y `producto`, y la función `crear_usuario`.

## Módulo de Caja

El cajero y el administrador operan su propio turno. El administrador puede consultar también los de otros usuarios. En Swagger, autoriza la sesión y conserva el `id` que devuelve la apertura.

| Método y ruta | Datos de ejemplo | Resultado |
| --- | --- | --- |
| POST `/api/caja/turnos` | `{"monto_inicial":"50.00"}` | Abre el turno a nombre del usuario autenticado. Una segunda apertura devuelve 409. |
| POST `/api/caja/turnos/{id_turno}/movimientos` | `{"tipo":"EGRESO","monto":"15.00","concepto":"Pago al panadero"}` | Registra un egreso o un `INGRESO` manual. |
| GET `/api/caja/turnos/{id_turno}` | Sin cuerpo | Devuelve ventas por medio de pago, ingresos, egresos y efectivo esperado. |
| POST `/api/caja/turnos/{id_turno}/cierre` | `{"efectivo_contado":"35.00","transferencias_verificadas":"0"}` | Guarda el arqueo en la bitácora y bloquea el turno. Si el efectivo no cuadra, exige `observacion` (422). |

### Clientes y fiados (#6)

El cajero y el administrador pueden buscar y registrar clientes. Solo el administrador cambia el límite. El abono exige un turno abierto del usuario autenticado. Swagger muestra los cuerpos y errores en `/docs`.

| Método y ruta | Uso |
| --- | --- |
| POST /api/clientes | Registrar nombre completo, teléfono, correo de hasta 120 caracteres e identificación única de 10 o 13 dígitos. |
| GET /api/clientes?q=Ana | Buscar por nombre o prefijo de identificación. Devuelve hasta 100 coincidencias. |
| PUT /api/clientes/{id}/limite | Fijar el límite en dólares. Empieza en cero y no puede bajar de la deuda. |
| GET /api/clientes/{id} | Consultar saldo, mora, movimientos, frecuencia, cinco productos por cantidad y medio habitual. |
| POST /api/clientes/{id}/abonos | Enviar monto positivo e id_turno. Se registra un solo ingreso de efectivo por abono. |
| GET /api/clientes/{id}/compras?desde=2026-01-01&hasta=2026-01-31 | Consultar ventas confirmadas. Ambas fechas son opcionales e inclusivas en Ecuador. |

Ventas recibe id_cliente. Un fiado bloquea al cliente hasta confirmar el cobro. Un abono se aplica por fecha de deuda y luego por número de venta. La anulación revierte una deuda sin abonos. Si el turno sigue abierto, Caja descuenta el fiado del subtotal y conserva el movimiento original. El efectivo esperado y los arqueos cerrados se mantienen intactos. Si ya recibió pagos se rechaza con 409 para preservar el efectivo registrado. Los umbrales iniciales son más de 30 días de mora y 8 compras en 30 días. Se ajustan con dias_mora, compras_cliente_frecuente y dias_cliente_frecuente.

Para verificar el caso de aceptación con Docker, ejecutar `docker compose exec api python -m pytest -q tests/test_cliente.py`. La prueba de dos cajas simultáneas usa PostgreSQL en CI.

### Integración con Ventas y Clientes

Las siguientes funciones de [caja_service](app/services/caja_service.py) reciben la misma sesión y el usuario autenticado dentro de la transacción de origen. Los importes son `Decimal`. Los módulos de Ventas (#4) y Clientes (#6) deben llamar a estas funciones al confirmar sus respectivas operaciones.

- `registrar_venta(sesion, id_turno, actor, id_venta, monto, medio_pago)` recibe el total de venta sin vuelto. Los medios son `EFECTIVO`, `TRANSFERENCIA`, `QR` y `FIADO`. El resumen agrupa QR y transferencias.
- `registrar_abono(sesion, id_turno, actor, id_abono, monto)` recibe una sola vez cada abono en efectivo, aunque se reparta entre varios fiados. Se suma a ingresos. Evita ingresarlo también como movimiento manual.

Un cobro repetido del mismo tipo e identificador o un turno cerrado produce un conflicto (409). Deja que el error revierta la transacción completa.

La [prueba del issue #5](tests/test_caja.py) comprueba que $50 iniciales + $30 vendidos en efectivo + $10 de abono − $15 de egreso dan $75. Con $73 contados, solo permite cerrar al justificar los −$2.

## Módulo de Reportes

En Swagger, abre **Reportes** con sesión de administrador. Las ocho rutas son de lectura (`GET`). Elige `formato=json`, `pdf` o `xlsx` con los mismos filtros. El cajero puede obtener solo sus propios cierres. Tanto la consulta como los archivos aplican el mismo control de permisos.

| Ruta bajo `/api/reportes/` | Filtros | Resultado |
| --- | --- | --- |
| `diario` | `dia` opcional | Ventas por medio de pago y alertas de stock y caducidad. |
| `inventario` | `id_categoria` opcional | Stock activo, costo y valor por producto y categoría. |
| `sin-movimiento` | `dias` y `dia` opcionales | Última venta y valor inmovilizado. Incluye artículos sin ventas anteriores. |
| `ventas` | `desde`, `hasta` | Cantidades, ventas, base sin IVA, costo histórico y utilidad bruta por producto y categoría. |
| `horarios` | `desde`, `hasta` | Número de ventas y total por día de la semana y hora. |
| `cierres` | `desde`, `hasta`, `id_cajero` opcional | Turnos cerrados, importes de Caja y detalle separado de anulaciones. |
| `clientes-frecuentes` | `desde`, `hasta`, `minimo_visitas` opcional | Clientes ordenados por monto, con visitas y última compra. |
| `mensual` | `anio`, `mes` | Base imponible, IVA y total por comprobante, más compras por proveedor. |

Por ejemplo, `GET /api/reportes/ventas?desde=2026-12-01&hasta=2026-12-31&formato=xlsx`. Las fechas incluyen ambos días en la zona de Guayaquil. El reporte suma el total de cada línea de venta confirmada con su descuento e IVA. La utilidad se calcula restando el costo histórico de la base sin IVA.

En `cierres`, el subtotal de fiados coincide con el arqueo de Caja. Se excluyen los fiados anulados antes del cierre. Las anulaciones posteriores conservan el saldo del cierre original. En ambos casos se muestra la anulación por separado.

### Datos que necesita cada módulo

Reportes lee las tablas de la SDD sin crearlas ni modificarlas. Si falta una fuente, revisa `avisos` en JSON o las notas del archivo antes de usar los totales. Mientras falte `venta`, el panel y las franjas horarias muestran cobros de Caja sin conciliar. Los demás informes omiten las secciones que aún no se pueden calcular.

- **Ventas (#4)** aporta `venta` y `detalle_venta` con fechas UTC, estados `CONFIRMADA` y `ANULADA`, medio, subtotal, IVA, total, cantidad, costo unitario y subtotal de línea. El resumen mensual usa `tipo_comprobante` si existe o identifica facturas por la relación con `comprobante_sri`.
- **Inventario (#3)** actualiza `producto.stock_actual` y aporta `lote_caducidad`. El panel toma el stock actual y el umbral de días de Configuración.
- **Proveedores (#2)** aporta `compra_proveedor` y `proveedor`. **Clientes (#6)** aporta `cliente` y Ventas registra `id_cliente` en cada compra asociada.

Para comprobar los totales de los tres formatos y medir las consultas con 10.000 ventas ficticias, ejecuta `uv run --locked python -m pytest tests/test_reportes.py -q -s`. Las [pruebas](tests/test_reportes.py) usan tablas temporales aisladas.

## Módulo de Proveedores

Administrador y bodeguero gestionan proveedores, pedidos y compras; cualquier sesión puede consultarlos. En Swagger, autorizar la sesión y abrir el grupo **Proveedores**.

| Método y ruta | Rol | Requisito |
| --- | --- | --- |
| GET `/api/proveedores`, `/api/proveedores/{id}` | Cualquier sesión | Consulta por razón social o RUC exacto, y filtro `activo` |
| POST `/api/proveedores` | Administrador, bodeguero | RF-PROV-01 y 02: RUC único de 13 dígitos, correo válido de hasta 120 caracteres y plazo de pago no negativo |
| PATCH `/api/proveedores/{id}` | Administrador, bodeguero | RF-PROV-02: edición parcial y activación o desactivación |
| GET `/api/pedidos`, `/api/pedidos/{id}` | Cualquier sesión | RF-PROV-04: filtros por proveedor, fechas y estado |
| POST `/api/pedidos` | Administrador, bodeguero | RF-PROV-03: el pedido nace `PENDIENTE` y no mueve stock |
| PATCH `/api/pedidos/{id}/estado` | Administrador, bodeguero | RF-PROV-04: solo `PENDIENTE` pasa a `RECIBIDO` o `CANCELADO` |
| GET `/api/compras`, `/api/compras/{id}` | Cualquier sesión | RF-PROV-06: historial por proveedor, fechas y estado de pago |
| POST `/api/compras` | Administrador, bodeguero | RF-PROV-05: el servidor calcula el IVA con la tarifa del producto (15 % vigente) y lo redondea a centavos; si se envía `valor_iva`, debe coincidir o responde 422; número único por proveedor |
| PATCH `/api/compras/{id}/pago` | Administrador | RF-PROV-06: marca `PAGADA`; la recepción es independiente |

Las facturas nacen con `estado_pago = PENDIENTE` y `estado_recepcion = PENDIENTE`. El `valor_iva` es opcional en la petición: el servidor suma por línea `subtotal_linea × tarifa_iva / 100` (15 % en el escenario vigente) y redondea a centavos; un valor enviado distinto al calculado devuelve 422. Registrar un pedido o una compra no modifica `producto.stock_actual`: la recepción de mercancía corresponde a Inventario (#3). Los importes se guardan como `Decimal` y el pago solo lo registra el administrador.

Validación de entrada: los identificadores de ruta deben ser mayores que cero, las cantidades mayores que cero, los costos e IVA no negativos y cada pedido o factura admite hasta 100 líneas. Un rango de fechas invertido también devuelve 422.

La [prueba del issue #2](tests/test_proveedor.py) cubre alta y edición con RUC duplicado, correo de hasta 120 caracteres, pedidos de tres productos, cancelación, IVA calculado al 15 %, rechazo de un IVA incoherente, pago único y permisos por rol.

## Módulo de Inventario

Administrador y bodeguero reciben mercancía, ajustan existencias y generan etiquetas; cualquier sesión consulta lotes, kardex y alertas. En Swagger, autorizar la sesión y abrir el grupo **Inventario**.

| Método y ruta | Rol | Requisito |
| --- | --- | --- |
| GET `/api/inventario/lotes` | Cualquier sesión | RF-INV-02: cantidad, costo, caducidad y documento de origen |
| GET `/api/inventario/kardex` | Cualquier sesión | RF-INV-05: filtros por producto, fechas y tipo |
| GET `/api/inventario/alertas` | Cualquier sesión | RF-INV-06 y 07: stock mínimo y lotes dentro del umbral configurado |
| POST `/api/inventario/recepciones` | Administrador, bodeguero | RF-INV-01: confirma una compra o un pedido y recién ahí aumenta el stock |
| POST `/api/inventario/ajustes` | Administrador | RF-INV-04: entrada o salida con motivo obligatorio |
| PATCH `/api/inventario/productos/{id}/codigo-barras` | Administrador, bodeguero | RF-INV-08: asigna un código único o genera un EAN-13 interno |
| POST `/api/inventario/etiquetas`, `/etiquetas/pdf` | Administrador, bodeguero | RF-INV-08: nombre, precio final con IVA y código de barras |

### Recepciones y lotes

Una recepción recibe **toda** una factura de compra o un pedido. Las cantidades y costos salen de sus líneas; la fecha de caducidad se envía por producto y es obligatoria cuando `es_perecible` es verdadero. Cada recepción crea un lote, aumenta `producto.stock_actual` y deja un movimiento `ENTRADA`. La operación es idempotente: repetirla devuelve `409` y no vuelve a sumar stock.

```json
{
  "id_compra": 1,
  "caducidades": [
    {"id_producto": 1, "fecha_caducidad": "2027-01-31", "codigo_lote": "LOTE-001"}
  ]
}
```

La compra queda con `estado_recepcion = RECIBIDA`. Cada pedido admite una sola factura, y los productos y cantidades de ambas deben coincidir. Si la compra referencia un pedido, ambos pasan a `RECIBIDO` al confirmar la recepción. Un pedido cancelado, ya recibido o con una asociación de factura inconsistente no puede recibirse.

### Consumo, ajustes y kardex

- `inventario_service.consumir(sesion, id_producto, cantidad, actor, referencia)` es el contrato para Ventas (#4). Descuenta primero los lotes que vencen antes (FEFO), rechaza cualquier salida que deje stock negativo y **no** hace commit: se ejecuta dentro de la transacción de la venta.
- `inventario_service.reintegrar(sesion, id_producto, cantidad, actor, referencia, id_lote=None, id_movimiento=None)` devuelve unidades al anular una venta. Localiza la salida por `id_movimiento` o por su `referencia` y restaura solo `cantidad_disponible` en los lotes originales, conservando `cantidad_inicial` y la caducidad. Solo si la salida no tiene desglose (datos anteriores) usa el lote genérico `REINTEGRO-{id}`. Tampoco hace commit.
- Los ajustes del administrador también usan FEFO en las salidas, exigen `motivo` y quedan en la bitácora. El kardex guarda cantidad con signo (positiva en entradas, negativa en salidas), saldo resultante, usuario, motivo y referencia. Sus filas no se modifican ni se borran.
- Las alertas comparan el stock contra `stock_minimo` y usan `dias_aviso_caducidad` de Configuración. Los lotes ya vencidos aparecen con días restantes negativos.

`Producto.precio_venta` es el precio final con IVA incluido. Por eso la etiqueta lo imprime tal cual. El PDF dibuja un código de barras gráfico escaneable: EAN-13 cuando el código es válido y Code128 cuando el código externo no supera el dígito verificador. Los códigos internos generados son EAN-13 válidos con prefijo `200`; los códigos suministrados solo deben ser únicos y tener 13 dígitos.

Validación de entrada: los identificadores deben ser mayores que cero, las cantidades mayores que cero y cada recepción o solicitud de etiquetas admite hasta 100 elementos. El reintegro no puede superar la cantidad de la salida original, incluso sumando devoluciones anteriores, y las cantidades nunca dejan stock ni lotes negativos ni exceden el máximo de las columnas numéricas.

La [prueba del issue #3](tests/test_inventario.py) reproduce la aceptación: parte de 10 unidades, recibe 20, intenta consumir 31 sin alterar las 30 existentes ni crear una salida, y luego comprueba el orden FEFO, los ajustes, el reintegro multilote, la sincronización pedido/factura, las alertas y las etiquetas con código de barras.

## Probar el ejemplo de categorías

| Método | Ruta | Resultado |
| --- | --- | --- |
| GET | `/` | Estado de la API |
| POST | `/api/categorias` | Registra una categoría y devuelve su identificador |
| GET | `/api/categorias` | Lista las categorías por nombre |

Las categorías requieren sesión: registrar exige rol administrador y consultar, cualquier rol. En Swagger, después de **Authorize**, abrir **POST /api/categorias**, seleccionar **Try it out** y ejecutar la solicitud con **Execute**.

```json
{
  "nombre": "Lácteos",
  "descripcion": "Leche y yogur"
}
```

La primera solicitud devuelve `201`. Consultar **GET /api/categorias** para comprobar que se guardó. Si se repite el nombre, incluso cambiando las mayúsculas, la API devuelve `409`. Un nombre vacío o de más de 80 caracteres devuelve `422`.

El ejemplo parte del catálogo de RF-CF-03. Para seguir la petición en el código, revisar el [controlador](app/controllers/categoria_controller.py), el [esquema](app/schemas/categoria_schema.py), el [servicio](app/services/categoria_service.py), el [repositorio](app/repositories/categoria_repository.py) y el [modelo](app/models/categoria.py).

## Dependencias y pruebas

Todo el backend comparte `pyproject.toml` y `uv.lock`. El primero declara las dependencias directas y el segundo fija las versiones resueltas para desarrollo, Docker y GitHub Actions. La imagen incluye el grupo `dev` para ejecutar las pruebas del equipo.

### Con Docker

Tras modificar código o pruebas, reconstruir la imagen para que Docker incluya los cambios.

```bash
docker compose up -d --build
docker compose exec api python -m pytest -q --cov=app.services --cov-report=term-missing
```

### Con Python local

Instala [uv](https://docs.astral.sh/uv/getting-started/installation/) y configura `.env` como indica el paso 2. Desde la raíz del repositorio ejecuta

```bash
uv sync --locked
uv run --locked ruff check app tests
uv run --locked python -m pytest -q --cov=app.services --cov-report=term-missing --cov-fail-under=70
```

Las pruebas usan SQLite en memoria para aislar cada caso. Las fixtures comunes están en [tests/conftest.py](tests/conftest.py). El ejemplo en Swagger utiliza la base PostgreSQL local.

Al actualizar tu rama desde `desarrollo`, ejecuta `uv sync --locked` o reconstruye la imagen de Docker. Para añadir una biblioteca usa `uv add nombre` o `uv add --dev nombre` si solo sirve para desarrollo. Incluye los cambios de `pyproject.toml` y `uv.lock` en el mismo commit. Si dos ramas cambian las dependencias, combina sus declaraciones en `pyproject.toml` y regenera el archivo de bloqueo con `uv lock`.

## Cómo colaborar

La rama `main` contiene la versión estable. Las funcionalidades se integran en `desarrollo`. El equipo asignará un issue por módulo cuando estén incorporados los colaboradores.

| Módulo | Rama propuesta |
| --- | --- |
| Configuración | `feat/configuracion` |
| Proveedores | `feat/proveedores` |
| Inventario | `feat/inventario` |
| Ventas | `feat/ventas` |
| Caja | `feat/caja` |
| Clientes | `feat/clientes` |
| Reportes | `feat/reportes` |

Para empezar una funcionalidad, actualizar `desarrollo` y crear la rama correspondiente. Por ejemplo, para Caja se usarían estos comandos.

```bash
git switch desarrollo
git pull --ff-only origin desarrollo
git switch -c feat/caja
```

1. Revisar los requisitos del issue. Usar español para los nombres del dominio, `snake_case` para archivos y funciones, y `PascalCase` para clases.
2. Implementar el caso de uso, documentarlo en Swagger y añadir pruebas de éxito y error. Cada integrante trabaja con su propia cuenta.
3. Escribir un commit por cambio lógico con [Conventional Commits](https://www.conventionalcommits.org/es/v1.0.0/). Usar `feat` para funciones, `fix` para correcciones, `test` para pruebas y `docs` para documentación.
4. Publicar la rama y abrir un pull request hacia `desarrollo`. Enlazar el issue real, resumir los cambios e indicar cómo reproducir las pruebas.
5. Pedir la revisión de un compañero. Tras integrar y verificar el módulo, cerrar su issue. El PR final irá de `desarrollo` a `main`.

### Ejemplos de commits

```text
feat(caja): registra la apertura de turno
fix(caja): impide una segunda apertura del mismo cajero
test(caja): comprueba el cierre con diferencia de efectivo
```

## Integración continua

El [flujo de GitHub Actions](.github/workflows/ci.yml) se ejecuta en cada PR hacia `desarrollo` o `main` y al actualizar esas ramas. Los tres controles se ejecutan en paralelo.

| Control | Qué comprueba |
| --- | --- |
| `calidad` | Ruff analiza el código de `app/` y `tests/`. |
| `pruebas` | Pytest ejecuta las pruebas y exige al menos un 70 % de cobertura en `app.services`. |
| `construccion` | Docker construye el backend, inicia la API con PostgreSQL temporal, verifica la ruta de Clientes en OpenAPI y ejecuta pruebas de concurrencia de Clientes, Ventas e Inventario en un esquema aislado. |

Si falla un control, abre sus detalles en el PR, corrige el problema y sube el cambio a la misma rama. Los controles usan `--locked` para detectar si falta actualizar `uv.lock`.

## Uso diario

- Consultar los registros con `docker compose logs api db`.
- Detener los servicios con `docker compose down`. El volumen conserva los datos de PostgreSQL.
- Volver a iniciar con `docker compose up -d`. Si cambiaron archivos, agregar `--build`.

## Uso de inteligencia artificial

El equipo utilizó herramientas de IA generativa para desarrollar, revisar y probar SIGEM-SJ.

### Registro de herramientas utilizadas

| Integrante | Empresa | Herramienta | Módulo o tarea | Pull request |
| --- | --- | --- | --- | --- |
| David Cruz | OpenAI | Codex | Integración continua | [#9](https://github.com/aledash3/sigem-sj-backend/pull/9) |
| David Cruz | OpenAI | Codex | Gestión de dependencias | [#10](https://github.com/aledash3/sigem-sj-backend/pull/10) |
| David Cruz | OpenAI | Codex | Caja | [#11](https://github.com/aledash3/sigem-sj-backend/pull/11) |
| David Cruz | OpenAI | Codex | Reportes | [#12](https://github.com/aledash3/sigem-sj-backend/pull/12) |
| Patricio Proaño | Anthropic | Claude Code | Configuración | [#8](https://github.com/aledash3/sigem-sj-backend/pull/8) |
| Antony Cajamarca | Anthropic | Claude | Ventas | [#14](https://github.com/aledash3/sigem-sj-backend/pull/14) |
| Alan España | OpenAI | Codex | Proveedores | [#15](https://github.com/aledash3/sigem-sj-backend/pull/15) |
| Alan España | OpenAI | Codex | Inventario | [#16](https://github.com/aledash3/sigem-sj-backend/pull/16) |
| Hugo Saldarriaga | OpenAI | Codex | Clientes y fiados | [#17](https://github.com/aledash3/sigem-sj-backend/pull/17) |

### Alcance del uso de IA

| Integrante | Actividades asistidas | Métodos de verificación |
| --- | --- | --- |
| David Cruz | Inicialización del repositorio, implementación de Caja y Reportes, gestión de dependencias con uv, integración continua, pruebas y documentación. | Ruff, Pytest, PostgreSQL, Docker y GitHub Actions. |
| Antony Cajamarca | Implementación de Ventas (cálculo de IVA y vuelto, cobro idempotente, promociones, anulación, factura SRI simulada), integración con Caja y Reportes, correcciones de la revisión del PR #14 (idempotencia, identificación del comprador, secuencial de facturas y reversión en caja), pruebas y documentación. | Ruff, Pytest, PostgreSQL, Docker, Swagger y GitHub Actions. |
| Patricio Proaño | Correcciones solicitadas en la revisión del PR #8 sobre herencia del IVA, campos nulos, tipos y rangos de parámetros, validación de `JWT_SECRETO`, inmutabilidad de la bitácora y estilo del código. | Ruff, Pytest, PostgreSQL y GitHub Actions. |
| Alan España | Análisis de revisiones y apoyo puntual con propuestas de cambios y pruebas. El integrante definió y distribuyó buena parte de la lógica, y revisó y corrigió varias propuestas de código generadas por la IA. | Ruff, Pytest y GitHub Actions. |
| Hugo Saldarriaga | Clientes, fiados, abonos, integración con Ventas y Caja, pruebas e integración continua. | Ruff, Pytest, PostgreSQL, Docker y validación de OpenAPI. |

### Responsabilidad académica

Cada integrante es responsable de comprender, revisar y validar sus contribuciones. En el anexo de su informe individual de la T02_03 debe documentar las consultas a la IA, las respuestas, las correcciones y las evidencias de verificación.

Las credenciales, los datos personales de prueba y los informes individuales deben mantenerse fuera del repositorio público.
