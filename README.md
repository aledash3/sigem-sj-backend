# SIGEM-SJ · Backend del Minimarket San José

API REST del Grupo 01 para la tarea T02_03 de Ingeniería de Software.

**Estado actual.** Configuración (RF-CF-01 a 07) gestiona sesiones, usuarios, catálogo, precios, IVA, parámetros y auditoría. Caja (RF-CAJ-01 a 10) gestiona turnos, movimientos, arqueo y cierre.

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
- **Pruebas:** `tests/conftest.py` ofrece las fixtures `cliente`, `admin`, `cajero` y `producto`, y la función `crear_usuario`.

## Módulo de Caja

El cajero y el administrador operan su propio turno. El administrador puede consultar también los de otros usuarios. En Swagger, autoriza la sesión y conserva el `id` que devuelve la apertura.

| Método y ruta | Datos de ejemplo | Resultado |
| --- | --- | --- |
| POST `/api/caja/turnos` | `{"monto_inicial":"50.00"}` | Abre el turno a nombre del usuario autenticado. Una segunda apertura devuelve 409. |
| POST `/api/caja/turnos/{id_turno}/movimientos` | `{"tipo":"EGRESO","monto":"15.00","concepto":"Pago al panadero"}` | Registra un egreso o un `INGRESO` manual. |
| GET `/api/caja/turnos/{id_turno}` | Sin cuerpo | Devuelve ventas por medio de pago, ingresos, egresos y efectivo esperado. |
| POST `/api/caja/turnos/{id_turno}/cierre` | `{"efectivo_contado":"35.00","transferencias_verificadas":"0"}` | Guarda el arqueo en la bitácora y bloquea el turno. Si el efectivo no cuadra, exige `observacion` (422). |

### Integración con Ventas y Clientes

Las siguientes funciones de [caja_service](app/services/caja_service.py) reciben la misma sesión y el usuario autenticado dentro de la transacción de origen. Los importes son `Decimal`. Los módulos de Ventas (#4) y Clientes (#6) deben llamar a estas funciones al confirmar sus respectivas operaciones.

- `registrar_venta(sesion, id_turno, actor, id_venta, monto, medio_pago)` recibe el total de venta sin vuelto. Los medios son `EFECTIVO`, `TRANSFERENCIA`, `QR` y `FIADO`. El resumen agrupa QR y transferencias.
- `registrar_abono(sesion, id_turno, actor, id_abono, monto)` recibe una sola vez cada abono en efectivo, aunque se reparta entre varios fiados. Se suma a ingresos. Evita ingresarlo también como movimiento manual.

Un cobro repetido del mismo tipo e identificador o un turno cerrado produce un conflicto (409). Deja que el error revierta la transacción completa.

La [prueba del issue #5](tests/test_caja.py) comprueba que $50 iniciales + $30 vendidos en efectivo + $10 de abono − $15 de egreso dan $75. Con $73 contados, solo permite cerrar al justificar los −$2.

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
| `construccion` | Docker construye la imagen local del backend sin publicarla. |

Si falla un control, abre sus detalles en el PR, corrige el problema y sube el cambio a la misma rama. Los controles usan `--locked` para detectar si falta actualizar `uv.lock`.

## Uso diario

- Consultar los registros con `docker compose logs api db`.
- Detener los servicios con `docker compose down`. El volumen conserva los datos de PostgreSQL.
- Volver a iniciar con `docker compose up -d`. Si cambiaron archivos, agregar `--build`.

## Uso de IA

La base inicial se preparó con apoyo de OpenAI Codex. Cada integrante debe revisar el código que integre y documentar sus interacciones, pruebas y correcciones en el anexo individual de la T02_03. Mantener fuera del repositorio las credenciales, los datos personales y los informes individuales.
