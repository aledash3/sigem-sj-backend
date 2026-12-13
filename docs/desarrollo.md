[SIGEM-SJ](../README.md) / [Documentación](../README.md#documentación) / Desarrollo local

# Desarrollo local

Usa **Docker Compose** para levantar la API y PostgreSQL juntos. Si prefieres ejecutar el código con un depurador, sigue la [instalación con uv](#instalación-con-uv). Ambos entornos usan [`pyproject.toml`](../pyproject.toml) y [`uv.lock`](../uv.lock).

## Variables de entorno

Desde la raíz del repositorio, copia [`.env.example`](../.env.example) a `.env` una sola vez. En PowerShell puedes ejecutar `Copy-Item .env.example .env` y en Linux o macOS, `cp .env.example .env`.

| Variable | Valor para Compose | Uso |
| --- | --- | --- |
| `POSTGRES_DB` | `sigem_sj` | Base del proyecto. |
| `POSTGRES_USER` | `sigem` | Usuario de la aplicación. |
| `POSTGRES_PASSWORD` | Genera una contraseña propia | Contraseña de PostgreSQL. |
| `POSTGRES_HOST` | `db` | Nombre del servicio dentro de la red de Compose. |
| `POSTGRES_PORT` | `5432` | Puerto interno de PostgreSQL. |
| `JWT_SECRETO` | Genera un secreto independiente | Firma de los tokens. [Configuración](../app/config.py) exige al menos 32 caracteres. |

Este comando genera un valor aleatorio en un contenedor temporal. Ejecútalo dos veces y copia una salida distinta en cada campo vacío del archivo.

```bash
docker run --rm python:3.13-slim python -c "import secrets; print(secrets.token_hex(32))"
```

> [!CAUTION]
> Mantén `.env` en tu equipo. Evita incluir tokens, contraseñas y datos de clientes en capturas, commits o comentarios públicos.

## Instalación con Docker

Con Git, Docker y el complemento Compose instalados, [clona el repositorio](../README.md#inicio-rápido), completa el archivo de entorno y ejecuta lo siguiente en la raíz.

```bash
docker compose up -d --build
docker compose ps
```

[Compose](../docker-compose.yml) crea el volumen `datos`, espera a que PostgreSQL 17 esté disponible e inicia la API. El [Dockerfile](../Dockerfile) instala Python 3.13 y las dependencias bloqueadas, incluido el grupo de desarrollo. El contenedor de base de datos solo es accesible desde la red de Compose.

Abre [la raíz de la API](http://127.0.0.1:8000/). La respuesta esperada es `{"sistema":"SIGEM-SJ","estado":"en ejecución"}`.

## Primer acceso

En [Swagger UI](http://127.0.0.1:8000/docs), abre la operación, selecciona **Try it out**, completa el cuerpo y pulsa **Execute**.

1. En una base vacía, ejecuta `POST /api/sesiones/administrador-inicial`. Usa un nombre ficticio, cédula de diez dígitos, correo de prueba y contraseña propia de 8 a 72 caracteres. La respuesta `201` confirma el alta. Con usuarios existentes se obtiene `409`.
2. Ejecuta `POST /api/sesiones` con `correo` y `contrasena`. Copia únicamente el valor de `access_token`.
3. Pulsa **Authorize**, pega el token y confirma. Comprueba tu identidad con `GET /api/sesiones/actual`.
4. Para probar los demás perfiles, usa `POST /api/usuarios` con el rol `CAJERO` o `BODEGUERO`. Cambia la sesión desde **Authorize** antes de comprobar los permisos.

### Primera operación

Con el administrador autorizado, ejecuta `POST /api/categorias` con estos datos.

```json
{
  "nombre": "Lácteos",
  "descripcion": "Leche y yogur"
}
```

Espera `201` y guarda el `id` para crear un producto. Confirma con `GET /api/categorias`. Repetir `Lácteos` o enviar `lácteos` devuelve `409`. Un nombre vacío devuelve `422`.

> [!NOTE]
> La [restricción de unicidad](../app/models/categoria.py) usa `lower(nombre)`. Con la configuración regional `C` de PostgreSQL, `LÁCTEOS` puede guardarse como otra categoría porque cambia la vocal acentuada. Comprueba ese caso si importas un catálogo.

### Recorrido de demostración

1. [Configuración](modulos.md#configuración) crea el producto con su categoría, costo y precio.
2. [Proveedores](modulos.md#proveedores) registra un proveedor y una compra. [Inventario](modulos.md#inventario) recibe la compra para disponer de unidades.
3. El cajero abre su propio [turno](modulos.md#caja), registra una [venta](modulos.md#ventas) y verifica el saldo en el kardex. Para un fiado, registra primero al [cliente](modulos.md#clientes) y pide al administrador que le asigne crédito.
4. El cajero cierra el turno. El administrador compara ventas y arqueo en [Reportes](modulos.md#reportes).

## Instalación con uv

Necesitas `uv`, Python 3.13 y una base PostgreSQL accesible desde el equipo. Ajusta en `.env` el host, puerto, usuario, contraseña y nombre de esa base. Por ejemplo, usa `POSTGRES_HOST=127.0.0.1` para una instancia instalada en tu máquina.

```bash
uv sync --locked
uv run --locked uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

Si Compose ocupa el puerto, detén su API con `docker compose stop api` o elige otro puerto para Uvicorn. El nombre `db` solo funciona dentro de la red de Compose.

## Comandos frecuentes

| Objetivo | Comando |
| --- | --- |
| Inspeccionar el arranque | `docker compose logs --tail=80 api db` |
| Aplicar cambios del código o de dependencias | `docker compose up -d --build` |
| Detener los servicios y conservar los datos | `docker compose down` |
| Arrancar los servicios ya construidos | `docker compose up -d` |
| Sincronizar el entorno local después de actualizar la rama | `uv sync --locked` |
| Incorporar una biblioteca | `uv add nombre` o `uv add --dev nombre` |
| Regenerar el bloqueo tras conciliar cambios en `pyproject.toml` | `uv lock` |

Cuando cambien dependencias, incluye `pyproject.toml` y `uv.lock` en el mismo commit. Consulta la [guía de pruebas](pruebas.md) antes de abrir un PR.

## Problemas frecuentes

| Síntoma | Qué revisar |
| --- | --- |
| La API se detiene al arrancar | Revisa los registros y confirma que ambos secretos estén completos y que el servidor pueda conectarse a la base. |
| PostgreSQL rechaza la contraseña después de editar `.env` | El volumen conserva las credenciales con las que se inicializó. Usa las credenciales correctas de esa instancia. |
| Aparece `401` o `403` | Comprueba la vigencia de la sesión y el [rol requerido](requisitos.md#actores-y-permisos). |
| Los cambios locales no aparecen en Docker | La imagen contiene una copia del código. Reconstrúyela desde la rama correcta. |
| El administrador inicial devuelve `409` | Ya existen usuarios en esa base. Inicia sesión con la cuenta creada previamente. |

---

[← Guía de módulos](modulos.md) · [Índice](../README.md#documentación) · [Pruebas y calidad →](pruebas.md)
