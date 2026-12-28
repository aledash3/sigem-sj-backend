[SIGEM-SJ](../README.md) / [Documentación](../README.md#documentación) / Pruebas y calidad

# Pruebas y calidad

La suite verifica reglas de negocio, contratos HTTP y operaciones que involucran varios módulos. [GitHub Actions](https://github.com/aledash3/sigem-sj-backend/actions/workflows/ci.yml) ejecuta tres controles en paralelo en los PR hacia `desarrollo` y `main`, y en cada actualización de esas ramas.

## Controles del CI

| Control | Qué hace fallar el CI |
| --- | --- |
| Tamaño | Un archivo Python supera 500 líneas físicas, incluidos comentarios y líneas vacías. Se incluyen los scripts y las pruebas. |
| Complejidad | Ruff detecta una función con complejidad ciclomática superior a 10 o más de 12 ramas, además de sus comprobaciones habituales. |
| Pruebas unitarias | Se ejecuta menos del 60 % de las líneas o de las funciones de `app` o de `app.services`. Ambos alcances se evalúan por separado. |
| Suite completa | La cobertura de líneas de `app.services` queda por debajo del 70 %. |

El [control de calidad](../scripts/calidad.py) también señala los archivos de más de 300 líneas, las funciones de más de 40 y los cuerpos idénticos de funciones de al menos 11 líneas. Estos avisos ayudan a decidir qué separar o compartir durante la revisión.

El resumen de GitHub Actions muestra la cobertura unitaria por archivo y aplica ambos mínimos a cada alcance. Una función cuenta como ejecutada si se cubre al menos una línea ejecutable de su cuerpo. Para comprobar sus resultados y límites hacen falta aserciones específicas.

## Resultados de la T02.04

En la [versión evaluada](https://github.com/aledash3/sigem-sj-backend/tree/43ccc5e42bb74ccf9e95743e34734c8859674b5b) pasaron localmente 530 pruebas unitarias y ejemplos con Python 3.13. El paso unitario de GitHub Actions muestra el resumen y publica el archivo `cobertura-unitaria.json` de coverage.py en los artefactos de la ejecución.

| Alcance | Funciones y métodos ejecutados | Líneas ejecutadas |
| --- | ---: | ---: |
| Toda la aplicación | 271/377 (71,88 %) | 3614/3901 (92,64 %) |
| Servicios | 174/174 (100 %) | 1875/1877 (99,89 %) |
| Controladores | 53/76 | 428/451 |
| Repositorios | 12/84 | 188/397 |
| Modelos | 5/7 | 388/391 |
| Esquemas | 17/18 | 615/635 |
| Archivos de la raíz de app | 10/18 | 120/150 |

El denominador incluye funciones con nombre e instrucciones ejecutables, también las anidadas. La entrada vacía del JSON corresponde al módulo y queda fuera del conteo. La cobertura de funciones indica ejecución de al menos una línea del cuerpo. Para verificar el comportamiento se comprueban también valores, errores y efectos de las operaciones.

Las [pruebas de controladores](../tests/unit/controladores) aíslan los servicios con `unittest.mock`. Las [pruebas de consultas](../tests/unit/test_consultas_aisladas.py) comparan expresiones de SQLAlchemy sin abrir conexiones. Las [pruebas de seguridad](../tests/unit/test_seguridad_unittest.py) usan `unittest.TestCase`. Pytest reúne estos casos y ejecuta los ejemplos de doctest. La suite completa incluye pruebas de integración y se informa por separado.

### Aportes del grupo

| Integrante | Pruebas y revisión |
| --- | --- |
| Patricio Proaño | [Configuración, seguridad y catálogo](https://github.com/aledash3/sigem-sj-backend/pull/22) |
| David Cruz | [Caja y Reportes](https://github.com/aledash3/sigem-sj-backend/pull/23), [calidad](https://github.com/aledash3/sigem-sj-backend/pull/25) y [cobertura global](https://github.com/aledash3/sigem-sj-backend/commit/7b5a45f) |
| Alan España | [Inventario, etiquetas, pedidos y compras](https://github.com/aledash3/sigem-sj-backend/pull/24) |
| Antony Cajamarca | [Ventas, promociones y comprobantes](https://github.com/aledash3/sigem-sj-backend/pull/26) |
| Hugo Saldarriaga | [Clientes y reversión de operaciones ante fallos de auditoría](https://github.com/aledash3/sigem-sj-backend/pull/27) |

## Resultados de referencia

Los datos siguientes corresponden a la entrega T02.03.

[Commit `76ad560`](https://github.com/aledash3/sigem-sj-backend/commit/76ad560ce31bb86540e61fa3aedcdf3c1fff656b) · [Ejecución 49163029607](https://github.com/aledash3/sigem-sj-backend/actions/runs/49163029607) · Integración de los siete módulos en `main` mediante el [PR #20](https://github.com/aledash3/sigem-sj-backend/pull/20).

| Comprobación | Resultado observado |
| --- | --- |
| Calidad | Ruff aprobó `app` y `tests`. |
| Suite completa | 222 pruebas aprobadas. |
| Cobertura de `app.services` | 96,81 % con un mínimo exigido del 70 %. |
| Proveedores e Inventario en PostgreSQL 18 | 35 pruebas aprobadas. |
| Construcción y arranque | Imagen construida, API en ejecución y ruta de Clientes presente en OpenAPI. |
| Concurrencia en el contenedor con PostgreSQL 17 | 3 pruebas aprobadas. |

Los grupos de 35 y 3 casos repiten pruebas en otros entornos. Se cuentan dentro de la suite de referencia. Para evaluar cambios posteriores, consulta el resultado del commit que quieras entregar.

## Ejecución local

Prepara el [entorno de desarrollo](desarrollo.md). Con `uv`, ejecuta desde la raíz del repositorio lo siguiente.

```bash
uv sync --locked
uv run --locked ruff check app tests scripts
uv run --locked python -m pytest -q scripts/test_calidad.py
uv run --locked python scripts/calidad.py
uv run --locked python -m pytest -q tests/unit tests/test_venta_calculo.py --doctest-modules app/services/venta_calculo.py app/services/identificacion.py --cov=app --cov-report=term-missing --cov-report=json:cobertura-unitaria.json
uv run --locked python scripts/calidad.py --cobertura cobertura-unitaria.json
uv run --locked python -m pytest -q tests --cov=app.services --cov-report=term-missing --cov-fail-under=70
```

Con Compose puedes ejecutar Ruff y la suite de la aplicación. Ejecuta los controles de `scripts/` desde el repositorio local.

```bash
docker compose exec api ruff check app tests
docker compose exec api python -m pytest -q --cov=app.services --cov-report=term-missing --cov-fail-under=70
```

Pytest usa SQLite en memoria por defecto. Si faltan las variables de PostgreSQL, se omiten los casos exclusivos de concurrencia. Usa `-rs` para ver los motivos. El porcentaje mide las líneas ejecutadas dentro de `app.services` por toda la suite.

## Qué comprueba cada grupo

| Tipo | Caso | Archivo |
| --- | --- | --- |
| Regresión | Verificar el día local de una venta al cruzar el cierre de mes y el número de consultas del carrito. | [Fechas](../tests/test_venta_fechas.py) y [cotización](../tests/test_cotizacion.py) |
| Unitarias | Descuentos, IVA, totales y vuelto con decimales. | [Cálculos de venta](../tests/test_venta_calculo.py) |
| API y permisos | Crear una categoría, rechazar duplicados y verificar cambios de precio por rol. | [Categorías](../tests/test_categoria.py) y [productos](../tests/test_producto.py) |
| Contratos OpenAPI | Comprobar las descripciones, los errores JSON y los tipos de contenido de las etiquetas, las facturas y los tickets. | [OpenAPI](../tests/test_openapi.py) |
| Integración | Recibir mercancía, vender por lotes y anular conservando cantidades y kardex. | [Ventas](../tests/ventas) |
| Integración | Aplicar abonos a la deuda más antigua y comprobar que Caja registra un solo ingreso. | [Clientes](../tests/test_cliente.py) |
| Regresión | Conciliar IVA mixto, fiados anulados y los importes exportados. | [Reportes](../tests/reportes) |
| Simulación | Conservar el comprobante pendiente y reutilizar su numeración al reintentar. | [Comprobantes](../tests/test_comprobante.py) |

## Concurrencia en PostgreSQL

Usa una base exclusiva de pruebas con permiso para crear esquemas. Configura las variables solo en la sesión de pruebas, con una URL de SQLAlchemy del tipo `postgresql+psycopg://usuario:clave@host:5432/base_pruebas`. Sustituye los campos con tus datos locales.

| Variable | Aplicación |
| --- | --- |
| `PRUEBAS_POSTGRESQL_URL` | Habilita los casos simultáneos de Clientes, Ventas e Inventario. |
| `TEST_DATABASE_URL` | Cambia la base de las pruebas que usan la [fixture común](../tests/conftest.py). Úsala solo para el grupo de PostgreSQL 18 indicado abajo. |

Con `PRUEBAS_POSTGRESQL_URL` definida, ejecuta los tres casos.

```bash
uv run --locked python -m pytest -q tests/test_cliente_concurrencia.py tests/test_venta_concurrencia.py tests/test_inventario_concurrencia.py
```

- [Clientes](../tests/test_cliente_concurrencia.py) comprueba que dos cajas respeten juntas el límite de crédito.
- [Ventas](../tests/test_venta_concurrencia.py) registra y anula ventas simultáneas sobre un mismo producto y turno.
- [Inventario](../tests/test_inventario_concurrencia.py) recibe a la vez un pedido y su factura. Deben quedar un lote y una entrada, con respuestas `201` y `409`.

En otra sesión con `TEST_DATABASE_URL` definida, ejecuta el grupo de PostgreSQL 18.

```bash
uv run --locked python -m pytest -q tests/proveedor tests/inventario tests/test_venta_fechas.py tests/test_cotizacion.py
```

Cada caso usa un esquema con nombre único y lo elimina al finalizar. El [flujo de CI](../.github/workflows/ci.yml) muestra cómo se separan ambas ejecuciones.

## Rendimiento

Para RNF-02, ejecuta el ensayo local con SQLite en memoria, sin `TEST_DATABASE_URL`.

```bash
uv run --locked python -m pytest -q -s tests/reportes/test_rendimiento.py::test_rendimiento_mensual
```

El ensayo prepara 10 000 ventas ficticias y mide por separado las consultas HTTP de ventas, inventario y cierres. Cada una debe terminar en menos de 15 segundos. El cronómetro excluye la carga de datos.

## Integración continua

```mermaid
flowchart TB
    A(["PR o actualización de rama"]) --> B["Calidad · Ruff"]
    A --> C["Pruebas · Pytest"]
    A --> D["Construcción · Docker"]
    B --> E{"¿Pasan los tres?"}
    C --> E
    D --> E
    E -->|Sí| F["Controles aprobados"]
    E -->|No| G["Revisar registros y corregir"]
    classDef start fill:#153A57,stroke:#517E9D,color:#FFFFFF
    classDef check fill:#E4EEFC,stroke:#5279A6,color:#193F64
    classDef pass fill:#D9F4EF,stroke:#178378,color:#0A4843
    classDef warn fill:#FFF0CE,stroke:#B88527,color:#593D0A
    class A,E start
    class B,C,D check
    class F pass
    class G warn
```

En un PR, la [revisión de un compañero](../CONTRIBUTING.md#revisión-e-integración) complementa los tres controles automáticos.

---

[← Desarrollo local](desarrollo.md) · [Índice](../README.md#documentación) · [Guía de contribución →](../CONTRIBUTING.md)
