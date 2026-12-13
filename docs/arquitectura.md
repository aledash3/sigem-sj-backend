[SIGEM-SJ](../README.md) / [Documentación](../README.md#documentación) / Arquitectura

# Arquitectura

SIGEM-SJ reúne siete módulos en una aplicación FastAPI y una base PostgreSQL. Una venta puede afectar inventario, crédito y caja. Mantenerlos en la misma base permite confirmar esos cambios juntos o revertirlos ante un error.

La SDD T02_02 v1.0 (secciones 5 a 7) plantea Node.js y Express. Para la T02_03 se eligió Python 3.13 con FastAPI, uno de los frameworks admitidos. El equipo conserva la separación por capas y aprovecha los esquemas Pydantic para validar solicitudes y generar OpenAPI.

## Cómo se conectan los módulos

Las flechas continuas muestran la circulación de datos durante la operación. Las discontinuas indican qué información consulta Reportes en la base compartida.

```mermaid
flowchart TB
    CFG["Configuración"] -->|Catálogo e IVA| V["Ventas"]
    P["Proveedores"] -->|Pedido o factura| I["Inventario"]
    V -->|Salidas y reintegros| I
    V -->|Cobros| C["Caja"]
    V -->|Fiados| CL["Clientes"]
    CL -->|Abonos| C
    P -.-> R(["Reportes"])
    I -.-> R
    V -.-> R
    C -.-> R
    CL -.-> R
    classDef core fill:#153A57,stroke:#517E9D,color:#FFFFFF
    classDef stock fill:#E4EEFC,stroke:#5279A6,color:#193F64
    classDef money fill:#D9F4EF,stroke:#178378,color:#0A4843
    classDef result fill:#FFF0CE,stroke:#B88527,color:#593D0A
    class V,CFG core
    class P,I stock
    class C,CL money
    class R result
```

## Capas y recorrido de una petición

[`app/main.py`](../app/main.py) registra los controladores, prepara el esquema y traduce errores de negocio y validación a respuestas HTTP. Sigue el caso de `POST /api/categorias` para ver las responsabilidades de cada archivo.

| Pieza | Responsabilidad en el alta de una categoría |
| --- | --- |
| [Dependencias](../app/dependencias.py) | Obtener la sesión de base de datos y exigir el rol de administrador. |
| [Esquema](../app/schemas/categoria_schema.py) | Validar el cuerpo de la petición y definir los campos públicos de la respuesta. |
| [Controlador](../app/controllers/categoria_controller.py) | Recibir la solicitud y devolver `201` o traducir el duplicado a `409`. |
| [Servicio](../app/services/categoria_service.py) | Coordinar el registro y convertir la violación del índice único en un error de negocio. |
| [Repositorio](../app/repositories/categoria_repository.py) | Buscar y guardar la categoría mediante SQLAlchemy. |
| [Modelo](../app/models/categoria.py) | Representar la tabla y sus restricciones. |

En `GET /api/clientes`, el [controlador](../app/controllers/cliente_controller.py) recibe el filtro `q` y lo delega al [servicio](../app/services/cliente_service.py), que elimina los espacios de los extremos. El [repositorio](../app/repositories/cliente_repository.py) busca por nombre o prefijo de identificación y devuelve hasta 100 coincidencias ordenadas por nombre e identificador.

## Secuencia de una venta

Caso de una venta nueva en efectivo, con turno abierto y ticket. El cajero envía `id_origen`, `id_turno`, los productos, el medio de pago y el importe recibido.

```mermaid
sequenceDiagram
    autonumber
    actor C as Cajero
    participant V as Ventas
    participant T as Caja
    participant I as Inventario
    participant D as PostgreSQL
    C->>V: POST /api/ventas
    V->>D: Buscar id_origen
    V->>T: Validar y bloquear turno propio
    V->>D: Bloquear productos y guardar venta provisional
    V->>I: Descontar existencias por lote
    alt Hay stock suficiente
        I->>D: Registrar salida en el kardex
        V->>T: Registrar el importe de la venta
        T->>D: Guardar movimiento
        V->>D: Confirmar la transacción
        V-->>C: 201 · Venta y vuelto
    else Faltan unidades
        I-->>V: Stock insuficiente
        V->>D: Revertir la transacción
        V-->>C: 409 · Sin cambios en stock o caja
    end
```

[`venta_service.py`](../app/services/venta_service.py) coordina la operación. [`venta_integraciones.py`](../app/services/venta_integraciones.py) delega los movimientos en sus servicios. En un fiado se registra también la deuda. Si se solicita factura, se guarda el comprobante pendiente antes de confirmar la venta y se intenta enviar después.

## Persistencia y permisos

- [`database.py`](../app/database.py) proporciona una sesión por solicitud. El bloque `transaccion` confirma al salir y revierte ante excepciones. Los cambios de una misma venta comparten esa sesión.
- [`esquema.py`](../app/esquema.py) prepara las tablas al iniciar la aplicación e instala restricciones que protegen la bitácora, los turnos cerrados y sus movimientos.
- La API recibe un JWT de tipo Bearer y comprueba el usuario activo y los [permisos por rol](requisitos.md#actores-y-permisos). Los esquemas públicos excluyen el hash de contraseña.
- En una recepción vinculada, Inventario bloquea primero el pedido, después las facturas y finalmente los productos en orden de identificador. Así dos solicitudes concurrentes compiten por el mismo documento en el mismo orden.

## Decisiones de la SDD

| Decisión | Aplicación en el backend | Cómo se verifica |
| --- | --- | --- |
| DA-01 · Evitar cobros duplicados | Un reenvío idéntico recupera la venta con `200`. Reutilizar el identificador con otros datos produce `409`. | [Reenvío de ventas](../tests/test_venta.py) |
| DA-02 · Consistencia | Importes decimales, turno y productos bloqueados antes del cobro, una sola transacción. Los informes delimitan días según `America/Guayaquil`. | [Ventas simultáneas](../tests/test_venta_concurrencia.py) |
| DA-03 · Control de acceso | La API verifica roles y registra las operaciones sensibles en una bitácora protegida. | [Cambios de precio](../tests/test_producto.py) |
| DA-04 · Consultas separadas | [Reportes](../app/repositories/reporte_repository.py) lee las tablas compartidas y calcula resultados sin modificar las operaciones originales. | [Conciliación y exportaciones](../tests/test_reportes.py) |
| DA-05 · Facturación separada del cobro | El envío simulado ocurre después de confirmar la venta. Si falla, el comprobante puede reintentarse con la misma clave y número. | [Comprobantes](../tests/test_comprobante.py) |

La última decisión está implementada parcialmente. El envío sigue en la misma solicitud HTTP y el reintento se inicia desde la API. Consulta las [limitaciones de facturación](requisitos.md#alcance-y-limitaciones).

---

[← Requisitos y trazabilidad](requisitos.md) · [Índice](../README.md#documentación) · [Guía de módulos →](modulos.md)
