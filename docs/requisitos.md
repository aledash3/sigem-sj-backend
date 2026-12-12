# Requisitos de SIGEM-SJ

Resumen para el repositorio público de la SRS T02_01 v1.0, secciones 3 y 4. Los módulos describen el alcance previsto. El README indica qué está disponible en esta versión.

| Módulo | Referencias | Resultado esperado |
| --- | --- | --- |
| Configuración | RF-CF-01 a 07 | Gestionar usuarios, roles, categorías, productos, precios, IVA y parámetros del negocio. |
| Proveedores | RF-PROV-01 a 06 | Registrar proveedores con RUC único, pedidos, compras y pagos. Consultar el historial por fechas y estado. |
| Inventario | RF-INV-01 a 08 | Confirmar recepciones, controlar lotes y caducidad, registrar ajustes y kardex, generar alertas y etiquetas. |
| Ventas | RF-VEN-01 a 13 | Calcular IVA, promociones y vuelto. Cobrar en efectivo, transferencia o fiado. Emitir tickets y facturas. Reintegrar existencias al anular. |
| Caja | RF-CAJ-01 a 10 | Abrir un turno por cajero, registrar ingresos y egresos, comparar efectivo contado y esperado y conservar el cierre. |
| Clientes | RF-CLI-01 a 12 | Controlar identificaciones, límites de fiado, abonos, mora, historial, frecuencia y preferencias. |
| Reportes | RF-REP-01 a 09 | Consultar panel diario, inventario, ventas, utilidad, cierres, clientes y resumen mensual. Exportar a PDF y XLSX. |

## Reglas que conectan los módulos

- El administrador controla precios, IVA, permisos y anulaciones. El cajero registra las ventas y los abonos en un turno abierto. El bodeguero recibe mercancía y gestiona las etiquetas.
- Solo una recepción confirmada aumenta las existencias. Una venta sin stock suficiente debe rechazarse sin alterar saldos.
- Para vender a fiado se requiere un cliente registrado con crédito disponible. Los abonos se aplican a las deudas más antiguas.
- El efectivo esperado corresponde al fondo inicial más ventas e ingresos en efectivo menos egresos. Un descuadre requiere observación.
- Al anular una venta, el administrador registra el motivo. La operación queda en el cierre y se excluye de ventas y utilidad.

## Cómo comprobar el alcance

Cada módulo tendrá casos de éxito y de error en Swagger y pruebas automatizadas. El objetivo de RNF-14 es cubrir al menos el 70 % del código de la lógica de negocio con pruebas unitarias. Las pruebas de interfaz, periféricos, operación sin conexión y autorización del SRI requieren verificaciones adicionales al backend.
