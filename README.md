<div align="center">

# SIGEM-SJ

**Sistema de Gestión del Minimarket San José**

API REST para seguir la mercadería desde la compra al proveedor hasta la venta y el cierre de caja.

[![Integración continua de main](https://img.shields.io/github/actions/workflow/status/aledash3/sigem-sj-backend/ci.yml?branch=main&label=CI&style=for-the-badge&logo=githubactions&logoColor=white&labelColor=19354C)](https://github.com/aledash3/sigem-sj-backend/actions/workflows/ci.yml?query=branch%3Amain)
[![Python 3.13](https://img.shields.io/badge/Python-3.13-356A96?style=for-the-badge&logo=python&logoColor=white&labelColor=19354C)](pyproject.toml)
[![FastAPI](https://img.shields.io/badge/API-FastAPI-087F78?style=for-the-badge&logo=fastapi&logoColor=white&labelColor=19354C)](app/main.py)
[![PostgreSQL](https://img.shields.io/badge/Datos-PostgreSQL-335E83?style=for-the-badge&logo=postgresql&logoColor=white&labelColor=19354C)](docker-compose.yml)
[![Docker Compose](https://img.shields.io/badge/Docker-Compose-1664A5?style=for-the-badge&logo=docker&logoColor=white&labelColor=19354C)](Dockerfile)

[Inicio rápido](#inicio-rápido) · [Módulos](#módulos) · [Documentación](#documentación) · [Equipo](#equipo)

</div>

## Inicio rápido

Necesitas Git y Docker con el complemento Compose. Para probar la entrega del Grupo 01, clona la rama `main`.

```bash
git clone --branch main https://github.com/aledash3/sigem-sj-backend.git
cd sigem-sj-backend
```

1. Copia [`.env.example`](.env.example) a `.env`. En PowerShell usa `Copy-Item .env.example .env`. En Linux o macOS usa `cp .env.example .env`.
2. Define `POSTGRES_PASSWORD` y `JWT_SECRETO` con valores distintos y privados. La [guía de configuración](docs/desarrollo.md#variables-de-entorno) explica cómo generarlos. Conserva `POSTGRES_HOST=db`.
3. Ejecuta `docker compose up -d --build` y comprueba los servicios con `docker compose ps`.
4. Abre [Swagger UI](http://127.0.0.1:8000/docs) y sigue el [primer acceso](docs/desarrollo.md#primer-acceso) para crear el administrador y autorizar tu sesión.

[Estado de la API](http://127.0.0.1:8000/) · [Swagger UI](http://127.0.0.1:8000/docs) · [ReDoc](http://127.0.0.1:8000/redoc) · [OpenAPI JSON](http://127.0.0.1:8000/openapi.json)

> [!IMPORTANT]
> La API se ejecuta en tu equipo. Usa datos ficticios. La autorización de facturas del **SRI es simulada**. Consulta el [alcance y las limitaciones](docs/requisitos.md#alcance-y-limitaciones) antes de evaluar la aplicación.

## Módulos

| Módulo | Qué puedes hacer |
| --- | --- |
| [Configuración](docs/modulos.md#configuración) | Asignar roles, crear productos y controlar precios, IVA y parámetros. |
| [Proveedores](docs/modulos.md#proveedores) | Registrar pedidos, facturas de compra y pagos. |
| [Inventario](docs/modulos.md#inventario) | Recibir lotes, consultar el kardex, detectar caducidades e imprimir etiquetas en PDF. |
| [Ventas](docs/modulos.md#ventas) | Cotizar, aplicar promociones, cobrar, emitir comprobantes y anular ventas. |
| [Caja](docs/modulos.md#caja) | Abrir turnos, registrar movimientos y conciliar el efectivo al cierre. |
| [Clientes](docs/modulos.md#clientes) | Administrar fiados, abonos, mora y preferencias de compra. |
| [Reportes](docs/modulos.md#reportes) | Consultar ocho informes y exportar sus resultados a PDF y Excel. |

## Arquitectura

FastAPI recibe la solicitud y Pydantic valida los datos. Los servicios aplican las reglas del negocio y coordinan los cambios en PostgreSQL mediante SQLAlchemy.

```mermaid
flowchart LR
    A(["Swagger / cliente"]) --> B["Controlador"]
    B --> C["Servicio"]
    C --> D["Repositorio"]
    D --> E["Modelo ORM"]
    E --> F[("PostgreSQL")]
    classDef entrada fill:#153A57,stroke:#517E9D,color:#FFFFFF
    classDef logica fill:#D9F4EF,stroke:#178378,color:#0A4843
    classDef datos fill:#E5EEFA,stroke:#5279A6,color:#183D60
    class A,F entrada
    class B,C logica
    class D,E datos
```

[Ver cómo se registra una venta y qué sucede si falta stock →](docs/arquitectura.md#secuencia-de-una-venta)

## Pruebas y calidad

El [CI](docs/pruebas.md#controles-del-ci) comprueba tamaño, complejidad y cobertura. Las pruebas unitarias deben cubrir como mínimo el 60 % de las líneas y de las funciones, tanto en toda la aplicación como en servicios. La suite completa debe cubrir el 70 % de las líneas.

Consulta cómo [reproducir el CI localmente](docs/pruebas.md#ejecución-local). Con la API en ejecución puedes verificar la aplicación dentro del contenedor.

```bash
docker compose exec api ruff check app tests
docker compose exec api python -m pytest -q --cov=app.services --cov-fail-under=70
```

**T02.04** · [Resultados y contribuciones](docs/pruebas.md#resultados-de-la-t0204). En la medición local pasaron 530 pruebas unitarias y ejemplos. Se ejecutaron 271 de 377 funciones de la aplicación (71,88 %) y las 174 funciones de servicios.

Como referencia histórica, tras integrar el [PR #20](https://github.com/aledash3/sigem-sj-backend/pull/20), el [CI de `main`](https://github.com/aledash3/sigem-sj-backend/actions/runs/49163029607) registró **222 pruebas aprobadas** y **96,81 % de cobertura** en servicios. Los [casos de concurrencia](docs/pruebas.md#concurrencia-en-postgresql) requieren una conexión de prueba adicional.

## Documentación

| Si quieres… | Abre |
| --- | --- |
| Relacionar la SRS con responsables, issues, PR y pruebas | [Requisitos y trazabilidad](docs/requisitos.md) |
| Entender las capas y las decisiones de la SDD | [Arquitectura](docs/arquitectura.md) |
| Explorar permisos, rutas y casos de aceptación | [Guía de módulos](docs/modulos.md) |
| Configurar Docker o Python con `uv` y resolver problemas de arranque | [Desarrollo local](docs/desarrollo.md) |
| Reproducir pruebas e interpretar los controles de GitHub Actions | [Pruebas y calidad](docs/pruebas.md) |
| Preparar un cambio y solicitar revisión | [Guía de contribución](CONTRIBUTING.md) |
| Revisar herramientas, correcciones y responsabilidad académica | [Uso de inteligencia artificial](docs/uso-ia.md) |

## Equipo

**Ingeniería de Software · Grupo 01 · T02.04**

| Integrante | Responsabilidad | GitHub |
| --- | --- | --- |
| Antony Cajamarca | Ventas | [@AntonyCajamarca](https://github.com/AntonyCajamarca) |
| David Cruz | Caja, Reportes, dependencias e integración continua | [@aledash3](https://github.com/aledash3) |
| Alan España | Proveedores e Inventario | [@alanmartin-dev](https://github.com/alanmartin-dev) |
| Patricio Proaño | Configuración | [@Istinger](https://github.com/Istinger) |
| Hugo Saldarriaga | Clientes y fiados | [@ImEcuadorian](https://github.com/ImEcuadorian) |

[Ver tareas del grupo](https://github.com/aledash3/sigem-sj-backend/issues?q=is%3Aissue) · [Ver contribuciones integradas](https://github.com/aledash3/sigem-sj-backend/pulls?q=is%3Apr+is%3Amerged) · [Volver arriba](#sigem-sj)
