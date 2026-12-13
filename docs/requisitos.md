[SIGEM-SJ](../README.md) / [Documentación](../README.md#documentación) / Requisitos y trazabilidad

# Requisitos y trazabilidad

La **SRS de la T02_01** define el sistema completo del Minimarket San José. Esta entrega de la **T02_03** implementa el backend. La tabla permite pasar de cada familia de requisitos a la tarea asignada, el código revisado y una prueba reproducible. La [arquitectura](arquitectura.md) recoge las decisiones de la **SDD de la T02_02**.

## Trazabilidad funcional

Los identificadores corresponden a la SRS v1.0, secciones 3 y 4.1. Cada issue contiene las tareas y el caso de aceptación. El cierre del issue acredita el trabajo integrado, con las salvedades del [alcance](#alcance-y-limitaciones).

| Módulo y requisitos | Responsable | Issue | PR | Evidencia principal |
| --- | --- | --- | --- | --- |
| [Configuración](modulos.md#configuración) · RF-CF-01 a 07 | Patricio Proaño | [#1](https://github.com/aledash3/sigem-sj-backend/issues/1) | [#8](https://github.com/aledash3/sigem-sj-backend/pull/8) | [Permisos y precios](../tests/test_producto.py) |
| [Proveedores](modulos.md#proveedores) · RF-PROV-01 a 06 | Alan España | [#2](https://github.com/aledash3/sigem-sj-backend/issues/2) | [#15](https://github.com/aledash3/sigem-sj-backend/pull/15) | [Pedidos y pagos](../tests/test_proveedor.py) |
| [Inventario](modulos.md#inventario) · RF-INV-01 a 08 | Alan España | [#3](https://github.com/aledash3/sigem-sj-backend/issues/3) | [#16](https://github.com/aledash3/sigem-sj-backend/pull/16) | [Lotes y kardex](../tests/test_inventario.py) |
| [Ventas](modulos.md#ventas) · RF-VEN-01 a 13 | Antony Cajamarca | [#4](https://github.com/aledash3/sigem-sj-backend/issues/4) | [#14](https://github.com/aledash3/sigem-sj-backend/pull/14) | [Cobros](../tests/test_venta.py) y [SRI simulado](../tests/test_comprobante.py) |
| [Caja](modulos.md#caja) · RF-CAJ-01 a 10 | David Cruz | [#5](https://github.com/aledash3/sigem-sj-backend/issues/5) | [#11](https://github.com/aledash3/sigem-sj-backend/pull/11) | [Arqueo](../tests/test_caja.py) |
| [Clientes](modulos.md#clientes) · RF-CLI-01 a 12 | Hugo Saldarriaga | [#6](https://github.com/aledash3/sigem-sj-backend/issues/6) | [#17](https://github.com/aledash3/sigem-sj-backend/pull/17) | [Fiados y abonos](../tests/test_cliente.py) |
| [Reportes](modulos.md#reportes) · RF-REP-01 a 09 | David Cruz | [#7](https://github.com/aledash3/sigem-sj-backend/issues/7) | [#12](https://github.com/aledash3/sigem-sj-backend/pull/12) y [#18](https://github.com/aledash3/sigem-sj-backend/pull/18) | [Totales y exportaciones](../tests/test_reportes.py) |

## Actores y permisos

| Operación | Administrador | Cajero | Bodeguero |
| --- | :---: | :---: | :---: |
| Consultar catálogo, lotes, kardex y alertas | Sí | Sí | Sí |
| Gestionar usuarios, precios, IVA y parámetros | Sí | — | — |
| Registrar proveedores, pedidos, compras y recepciones | Sí | — | Sí |
| Generar etiquetas | Sí | — | Sí |
| Registrar ajustes de inventario o pagar compras | Sí | — | — |
| Operar un turno propio, vender y cobrar abonos | Sí | Sí | — |
| Anular ventas o modificar límites de crédito | Sí | — | — |
| Consultar el informe de cierres | Todos | Propios | — |
| Consultar costos y utilidad en Reportes | Sí | — | — |

El servidor comprueba la identidad y el rol en [las dependencias de FastAPI](../app/dependencias.py). Una sesión válida sin el permiso requerido recibe `403`.

## Reglas que conectan los módulos

- **Compra y recepción.** Registrar o pagar una factura no aumenta el stock. La recepción física de un pedido y su factura solo se contabiliza una vez.
- **Venta y caja.** Cada venta exige turno propio abierto y medio de pago. Una existencia insuficiente revierte el cobro y los movimientos de inventario.
- **Crédito.** El saldo resultante debe respetar el límite. Un abono cubre primero las deudas más antiguas y genera un único ingreso en caja.
- **Anulación.** Requiere administrador y motivo. La venta anulada se excluye de ventas y utilidad, pero permanece visible en el informe de cierres.
- **Arqueo.** Una diferencia de efectivo requiere observación. Los importes de un turno cerrado se conservan.

## Alcance y limitaciones

| Referencia | Qué se puede comprobar | Qué queda pendiente |
| --- | --- | --- |
| RNF-01, 02 y 14 | [Cálculos decimales](../tests/test_venta_calculo.py), ensayo con 10 000 ventas y [cobertura de servicios](pruebas.md#resultados-de-referencia). | El ensayo de rendimiento usa datos de prueba. El tiempo depende del equipo. |
| RNF-10 y 11 | [Bloqueo de sesión](../tests/test_sesion.py), contraseñas con bcrypt y [protección de la bitácora](../app/esquema.py). | La configuración del entorno de despliegue se verifica por separado. |
| RI-SW-01, RF-VEN-10, RN-VEN-04 y RNF-04 | Se genera XML, se simula la autorización y se pueden reenviar comprobantes pendientes. | Firma electrónica, validación contra el XSD oficial, autorización en el ambiente de pruebas del SRI y reenvío automático al reconectar. |
| RNF-08 | `id_origen` evita duplicar una venta reenviada. | Almacenamiento local de 500 ventas sin conexión y prueba de sincronización de 15 ventas en menos de dos minutos. |
| RI-SW-02 y RNF-12 | La API local expone HTTP en `127.0.0.1`. | HTTPS, certificado válido, TLS y redirección o rechazo de HTTP. |
| RNF-07, 09 y 15 | [Instalación local](desarrollo.md) y persistencia con un volumen de Docker. | Medir disponibilidad, automatizar respaldos, ensayar restauración y cronometrar una instalación independiente en Linux y Windows. |
| RNF-13 | Registro y consulta de clientes. | Rectificación o anonimización preservando datos tributarios y verificación del plazo de 15 días. |
| RI-UI, RI-HW, RI-SW-03 y RNF-03, 05, 06 y 16 | La API entrega datos, tickets y etiquetas. | Pruebas con interfaz, navegador, teclado, lector, impresora y usuarios finales. |

Los documentos originales de la asignatura son la referencia para los criterios de aceptación. Este resumen público enlaza las evidencias del backend y delimita qué puede demostrarse desde Swagger.

---

[← Inicio](../README.md) · [Índice](../README.md#documentación) · [Arquitectura →](arquitectura.md)
