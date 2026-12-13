# Módulo de Ventas (issue #4)

RF-VEN-01 a RF-VEN-13. Responsable: Antony Cajamarca. Rama: `feat/ventas`, basada en `feat/configuracion` (#1) porque usa su Producto, sus usuarios y sus permisos.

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
3. **Idempotencia (DA-01).** `id_origen` es único. Si llega un reenvío con el mismo contenido, se devuelve la venta original. Si el contenido cambia, se responde 409.
4. **Concurrencia.** Las filas de producto se bloquean (`FOR UPDATE OF producto`, en orden de ID) antes de descontar. El secuencial de factura se bloquea en `parametro_sistema` y además lo protege el índice único `uq_comprobante_numero`.
5. **El SRI va aparte (DA-05).** La factura se crea PENDIENTE en la misma transacción que la venta. El envío ocurre después del cobro. Si falla, queda PENDIENTE y el reintento usa la misma clave y el mismo número.
6. **El costo no se expone.** `DetalleVenta.costo_unitario` se guarda para Reportes, pero ninguna respuesta de Ventas lo devuelve.

## Qué reemplaza cada compañero en `venta_integraciones.py`

| Función | Responsable | Versión provisional actual |
| --- | --- | --- |
| `validar_turno` | David (#5) | Acepta cualquier turno |
| `descontar_stock`, `restituir_stock` | Alan (#3) | Modifica `stock_actual` directamente, sin lotes ni kardex |
| `registrar_fiado`, `revertir_fiado` | Hugo (#6) | Rechaza el fiado con 409 |
| `datos_facturacion` | Hugo (#6) | 404: por ahora se envía `cliente_factura` en la venta |

Al integrar, se mantiene la firma y se cambia solo el cuerpo. Las pruebas de `tests/test_venta.py` reemplazan estas funciones con `monkeypatch`, así que siguen sirviendo.

## Parámetros que usa (de `/api/parametros`)

`ruc` y `razon_social` (obligatorios para facturar), `direccion`, `establecimiento` (001), `punto_emision` (001), `ambiente_sri` (1 = pruebas) y `secuencial_factura` (último número emitido; se actualiza solo).

## Pendiente

- **SRI simulado.** `sri.enviar` autoriza siempre y marca `simulado=true`. Falta lo siguiente: firma XAdES-BES con el certificado .p12, validación contra el XSD oficial y el cliente SOAP de recepción y autorización.
- La anulación de una factura ya AUTORIZADA requiere una nota de crédito (fuera del alcance de esta versión). Una factura PENDIENTE pasa a ANULADO.
- `id_turno` e `id_cliente` todavía no son claves foráneas: lo serán cuando existan `turno_caja` y `cliente`.
