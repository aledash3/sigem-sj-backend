# Módulo de Ventas (issue #4)

RF-VEN-01 a RF-VEN-13. Responsable: Antony Cajamarca. Rama: `feat/ventas`, integrada con `desarrollo` (Configuración #1, Caja #5 y Reportes #7 ya incluidos).

## Rutas

| Método | Ruta | Rol | Requisitos |
| --- | --- | --- | --- |
| GET | `/api/productos?texto=` y `/api/productos/codigo-barras/{codigo}` | Cualquier sesión | RF-VEN-01 (rutas de #1) |
| POST | `/api/ventas/cotizacion` | Cajero o administrador | RF-VEN-02 a 05: recalcula el carrito sin guardar |
| POST | `/api/ventas` | Cajero o administrador | RF-VEN-06 a 11: cobra la venta. 201 si es nueva y 200 si es un reenvío del mismo `id_origen` |
| GET | `/api/ventas`, `/api/ventas/{id}`, `/api/ventas/{id}/ticket` | Cajero o administrador | Consulta y ticket de 40 columnas |
| GET | `/api/ventas/turnos/{id_turno}/totales` | Cajero o administrador | Totales por medio de pago para Caja (#5) y Reportes (#7) |
| POST | `/api/ventas/{id}/anulacion` | Administrador | RF-VEN-12 y 13: con motivo; una segunda solicitud recibe 409 |
| GET, POST, PATCH | `/api/promociones`, `/api/promociones/{id}/desactivar` | Lectura: cualquier sesión. Cambios: administrador | RF-VEN-05 |
| GET, POST | `/api/comprobantes`, `/{id}`, `/{id}/xml`, `/{id}/envio`, `/pendientes/envio` | Cajero o administrador | RF-VEN-10 y 11: factura del SRI |

## Acuerdos que propone este módulo

1. **El precio incluye IVA.** `Producto.precio_venta` es el precio final de la etiqueta (PVP). Por línea: total = precio × cantidad − descuento; base = total / (1 + IVA); IVA = total − base, con redondeo a dos decimales. Así, "dos unidades a $6,70 finales" cobran exactamente $13,40. **Hay que confirmarlo con Patricio (#1) y Alan (#3, etiquetas).**
2. **Una sola transacción.** Ventas llama a Inventario, Caja y Clientes desde `app/services/venta_integraciones.py`, sin confirmar nada por su cuenta. Si una función lanza `ErrorNegocio`, se revierten la venta, el stock y la deuda.
3. **Idempotencia (DA-01).** `id_origen` es único. Un reenvío idéntico devuelve la venta original (200). Si cambia cualquier dato de la operación (productos, cantidades, turno, medio de pago, monto recibido, referencia, cliente, tipo de comprobante o datos de facturación), responde 409.
4. **Concurrencia (DA-02).** Orden único de bloqueos: **venta (al anular) → turno_caja → producto (por ID)**. Registrar y anular lo respetan, así dos operaciones simultáneas nunca se esperan en círculo (interbloqueo `40P01`). Las filas de producto se bloquean con `FOR UPDATE OF producto`. El secuencial de factura se bloquea en `parametro_sistema` y además lo protege el índice único `uq_comprobante_numero`.
5. **Datos del comprador (RN-VEN-03).** Cédula (módulo 10) o RUC válidos y correo obligatorio, tanto si llegan en `cliente_factura` como desde Clientes (#6). La validación está en `app/services/identificacion.py`, reutilizable por Clientes.
6. **El SRI va aparte (DA-05).** La factura se crea PENDIENTE en la misma transacción que la venta. El envío ocurre después del cobro. Si falla, queda PENDIENTE y el reintento usa la misma clave y el mismo número.
7. **Caja (#5) integrada.** Cada venta exige el turno ABIERTO del propio cajero (404, 403 o 409) y registra en la misma transacción un movimiento `VENTA` por el total cobrado, sin el vuelto, con `caja_service.registrar_venta`.
8. **Columnas de la SDD para Reportes (#7).** `venta.subtotal` (base sin IVA), `venta.valor_iva`, `detalle_venta.subtotal_linea` (base sin IVA de la línea) y `costo_unitario`. Las anuladas tienen `estado = 'ANULADA'`.
9. **El costo no se expone.** `DetalleVenta.costo_unitario` se guarda para Reportes, pero ninguna respuesta de Ventas lo devuelve.

## Integración de `venta_integraciones.py`

| Función | Módulo | Integración |
| --- | --- | --- |
| `validar_turno`, `registrar_cobro_caja` | Caja (#5) | Usa `caja_service` dentro de la transacción de venta |
| `descontar_stock`, `restituir_stock` | Inventario (#3) | Usa `inventario_service.consumir` y `reintegrar`; aplica FEFO, conserva lotes y caducidades, y registra el kardex |
| `registrar_fiado`, `revertir_fiado` | Hugo (#6) | Rechaza el fiado con 409 |
| `datos_facturacion` | Hugo (#6) | 404: por ahora se envía `cliente_factura` en la venta |

Las operaciones de Inventario mantienen la firma y se ejecutan en la misma transacción de la venta. `tests/test_venta.py` incluye un flujo de recepción, venta FEFO y anulación que comprueba stock general, existencias y cantidades iniciales de los lotes, caducidades y movimientos del kardex.

## Parámetros que usa (de `/api/parametros`)

`ruc` y `razon_social` (obligatorios para facturar), `direccion`, `establecimiento` (001), `punto_emision` (001), `ambiente_sri` (1 = pruebas, 2 = producción; añadido al catálogo de Configuración) y `secuencial_factura`: el **siguiente** número que se emitirá, como lo define Configuración. Si no está configurado, empieza en 1; cada factura lo avanza en uno.

## Pruebas de concurrencia

`tests/test_venta_concurrencia.py` registra y anula a la vez en PostgreSQL real. Se omite en el CI (SQLite) y se ejecuta con `PRUEBAS_POSTGRESQL_URL` apuntando a una base exclusiva para pruebas; las instrucciones están en el propio archivo. `test_registrar_y_anular_bloquean_turno_antes_que_productos` comprueba el orden de bloqueos también con SQLite.

## Pendiente

- **SRI simulado.** `sri.enviar` autoriza siempre y marca `simulado=true`. Falta lo siguiente: firma XAdES-BES con el certificado .p12, validación contra el XSD oficial y el cliente SOAP de recepción y autorización.
- La anulación de una factura ya AUTORIZADA requiere una nota de crédito (fuera del alcance de esta versión). Una factura PENDIENTE pasa a ANULADO.
- `id_cliente` todavía no es clave foránea: lo será cuando exista la tabla `cliente` (#6).
- **Anulación y caja (RF-VEN-12/13):** al anular una venta en efectivo con su turno abierto se registra un `EGRESO` por la devolución (`caja_service.registrar_anulacion_venta`), y el arqueo vuelve a cuadrar. Transferencia, QR y fiado no mueven efectivo. Con el turno cerrado no se modifica el arqueo y la anulación aparece en el informe de cierres; una devolución posterior en efectivo la registra el cajero como egreso de su turno actual.
- Las pruebas de Reportes crean tablas simuladas de ventas; ahora retiran antes las reales en su base aislada. Conviene que pasen a usar las tablas reales.
