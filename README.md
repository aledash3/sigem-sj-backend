# SIGEM-SJ · Backend del Minimarket San José

API REST del Grupo 01 para la tarea T02_03 de Ingeniería de Software.

**Estado inicial.** Se pueden registrar y consultar categorías en PostgreSQL. El ejemplo muestra cómo conectar FastAPI, Pydantic y SQLAlchemy con una arquitectura por capas. Los siete módulos están en planificación.

[Requisitos de los módulos](docs/requisitos.md) · [Diseño por capas](docs/diseno.md) · [Pruebas](#pruebas) · [Cómo colaborar](#cómo-colaborar)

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

En Linux o macOS, usar `cp .env.example .env`. Abrir `.env` y completar `POSTGRES_PASSWORD` con una contraseña local nueva. Mantener `POSTGRES_HOST=db` para que la API encuentre el contenedor de PostgreSQL. Git excluye el archivo `.env`.

### 3. Iniciar la API

```bash
docker compose up -d --build
docker compose ps
```

Esperar a que la base esté disponible y abrir [Swagger UI](http://127.0.0.1:8000/docs). También se puede consultar [ReDoc](http://127.0.0.1:8000/redoc) o descargar el [contrato OpenAPI](http://127.0.0.1:8000/openapi.json).

La API escucha únicamente en la interfaz local del equipo. Esta versión de desarrollo todavía no tiene autenticación. Usar datos ficticios.

## Probar el ejemplo de categorías

| Método | Ruta | Resultado |
| --- | --- | --- |
| GET | `/` | Estado de la API |
| POST | `/api/categorias` | Registra una categoría y devuelve su identificador |
| GET | `/api/categorias` | Lista las categorías por nombre |

En Swagger, abrir **POST /api/categorias**, seleccionar **Try it out** y ejecutar la solicitud con **Execute**.

```json
{
  "nombre": "Lácteos",
  "descripcion": "Leche y yogur"
}
```

La primera solicitud devuelve `201`. Consultar **GET /api/categorias** para comprobar que se guardó. Si se repite el nombre, incluso cambiando las mayúsculas, la API devuelve `409`. Un nombre vacío o de más de 80 caracteres devuelve `422`.

El ejemplo parte del catálogo de RF-CF-03. Para seguir la petición en el código, revisar el [controlador](app/controllers/categoria_controller.py), el [esquema](app/schemas/categoria_schema.py), el [servicio](app/services/categoria_service.py), el [repositorio](app/repositories/categoria_repository.py) y el [modelo](app/models/categoria.py).

## Pruebas

Tras modificar código o pruebas, reconstruir la imagen para que Docker incluya los cambios.

```bash
docker compose up -d --build
docker compose exec api python -m pytest -q --cov=app.services --cov-report=term-missing
```

Las [pruebas de categorías](tests/test_categoria.py) usan SQLite en memoria para aislar cada caso. El ejemplo en Swagger utiliza la base PostgreSQL local. La cobertura se calcula sobre los servicios implementados.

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

Si falla un control, abre sus detalles en el PR, corrige el problema y sube el cambio a la misma rama. Para repetir el análisis localmente, instala `ruff==0.17.7` en tu entorno virtual y ejecuta `ruff check app tests`.

## Uso diario

- Consultar los registros con `docker compose logs api db`.
- Detener los servicios con `docker compose down`. El volumen conserva los datos de PostgreSQL.
- Volver a iniciar con `docker compose up -d`. Si cambiaron archivos, agregar `--build`.

## Uso de IA

La base inicial se preparó con apoyo de OpenAI Codex. Cada integrante debe revisar el código que integre y documentar sus interacciones, pruebas y correcciones en el anexo individual de la T02_03. Mantener fuera del repositorio las credenciales, los datos personales y los informes individuales.
