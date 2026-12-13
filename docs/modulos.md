[SIGEM-SJ](../README.md) / [Documentación](../README.md#documentación) / Guía de módulos

# Guía de módulos

Cada sección reúne rutas de uso frecuente y un resultado que puedes comprobar. Abre [Swagger UI](http://127.0.0.1:8000/docs) con la API activa para ver los parámetros y cuerpos completos. Sigue el [primer acceso](desarrollo.md#primer-acceso) si todavía no tienes una sesión.

[Configuración](#configuración) · [Proveedores](#proveedores) · [Inventario](#inventario) · [Ventas](#ventas) · [Caja](#caja) · [Clientes](#clientes) · [Reportes](#reportes)

## Configuración

**RF-CF-01 a 07** · [Issue #1](https://github.com/aledash3/sigem-sj-backend/issues/1) · [PR #8](https://github.com/aledash3/sigem-sj-backend/pull/8) · [Pruebas](../tests/test_producto.py)

El administrador gestiona los usuarios y el catálogo. Cualquier sesión puede consultar productos y categorías.

| Servicio | Uso |
| --- | --- |
| `POST /api/sesiones` y `GET /api/sesiones/actual` | Obtener un token y comprobar el usuario autenticado. |
| `POST /api/usuarios` y `GET /api/usuarios/roles` | Dar de alta a un integrante del negocio con un rol válido. |
| `POST /api/categorias` y `POST /api/productos` | Crear una categoría y un producto asociado. |
| `PATCH /api/categorias/{id_categoria}/iva` | Configurar el IVA de la categoría. |
| `PATCH /api/productos/{id_producto}/precio` | Cambiar el precio de venta y registrar el cambio. |
| `PATCH /api/parametros` y `GET /api/bitacora` | Configurar el negocio y consultar el historial de operaciones sensibles. |

**Reglas.** El código interno es único. Los parámetros incluyen `dias_aviso_caducidad`, `dias_mora`, `compras_cliente_frecuente` y `secuencial_factura`. Tras cinco intentos fallidos consecutivos, el bloqueo de acceso dura 15 minutos por defecto.

**Comprobación.** Un cajero intenta cambiar un precio y recibe `403`. El administrador realiza el cambio y comprueba que la bitácora conserva el valor anterior y el nuevo.

## Proveedores

**RF-PROV-01 a 06** · [Issue #2](https://github.com/aledash3/sigem-sj-backend/issues/2) · [PR #15](https://github.com/aledash3/sigem-sj-backend/pull/15) · [Pruebas](../tests/test_proveedor.py)

El administrador y el bodeguero gestionan proveedores, pedidos y compras. Cualquier sesión puede consultarlos. Solo el administrador confirma pagos.

| Servicio | Uso |
| --- | --- |
| `POST /api/proveedores` y `PATCH /api/proveedores/{id_proveedor}` | Registrar el RUC de 13 dígitos y actualizar los datos de contacto. |
| `POST /api/pedidos` y `PATCH /api/pedidos/{id_pedido}/estado` | Crear un pedido pendiente y actualizar su estado comercial. |
| `POST /api/compras` | Registrar la factura con su número y líneas de compra. |
| `GET /api/pedidos` y `GET /api/compras` | Consultar historial por proveedor, fechas y estado. |
| `PATCH /api/compras/{id_compra}/pago` | Registrar el pago de una factura pendiente. |

**Reglas.** Cada RUC es único y cada número de factura es único por proveedor. El servidor calcula el IVA según la tarifa de cada producto y rechaza un `valor_iva` distinto. La factura vinculada a un pedido debe coincidir en productos y cantidades. El pago y la recepción física se registran por separado.

**Comprobación.** Un RUC duplicado devuelve `409`. Al pagar una factura, esta deja de aparecer entre los pagos pendientes. El stock se mantiene hasta que Inventario confirma la recepción.

## Inventario

**RF-INV-01 a 08** · [Issue #3](https://github.com/aledash3/sigem-sj-backend/issues/3) · [PR #16](https://github.com/aledash3/sigem-sj-backend/pull/16) · [Pruebas](../tests/test_inventario.py)

El administrador y el bodeguero reciben mercancía y generan etiquetas. Cualquier sesión puede consultar lotes, alertas y kardex. Solo el administrador registra ajustes manuales.

| Servicio | Uso |
| --- | --- |
| `POST /api/inventario/recepciones` | Recibir por `id_pedido` o `id_compra` e indicar caducidad para perecibles. |
| `GET /api/inventario/lotes` y `GET /api/inventario/kardex` | Consultar cantidades, origen, movimientos y saldo. |
| `POST /api/inventario/ajustes` | Registrar una diferencia de existencias con motivo. |
| `GET /api/inventario/alertas` | Consultar stock bajo y vencimientos próximos. |
| `PATCH /api/inventario/productos/{id_producto}/codigo-barras` | Asignar un código o generar un EAN-13 interno. |
| `POST /api/inventario/etiquetas` y `POST /api/inventario/etiquetas/pdf` | Obtener datos o imprimir etiquetas con precio final y código de barras. |

**Reglas.** La recepción usa el costo de la factura vinculada aunque se inicie desde el pedido. Las salidas consumen primero los lotes que caducan antes (FEFO). La anulación devuelve las unidades a sus lotes originales sin aumentar la cantidad inicial.

**Comprobación.** Con 10 unidades, recibe 20 e intenta vender 31. La API responde `409`, conserva 30 y no genera una salida. Si dos solicitudes reciben el mismo pedido y su factura a la vez, una obtiene `201` y la otra `409`.

## Ventas

**RF-VEN-01 a 13** · [Issue #4](https://github.com/aledash3/sigem-sj-backend/issues/4) · [PR #14](https://github.com/aledash3/sigem-sj-backend/pull/14) · [Pruebas](../tests/test_venta.py)

El cajero y el administrador cotizan y cobran. El administrador gestiona promociones y autoriza anulaciones con motivo.

| Servicio | Uso |
| --- | --- |
| `GET /api/productos/codigo-barras/{codigo}` | Identificar un producto del catálogo. |
| `POST /api/ventas/cotizacion` | Recalcular el carrito sin reservar stock. |
| `GET /api/promociones` y `POST /api/promociones` | Consultar descuentos vigentes o crear una promoción. |
| `POST /api/ventas` | Registrar el cobro del turno y descontar inventario. |
| `GET /api/ventas/{id_venta}/ticket` | Consultar el ticket de 40 columnas. |
| `POST /api/ventas/{id_venta}/anulacion` | Reintegrar las existencias y registrar el motivo. |
| `GET /api/comprobantes/{id_comprobante}/xml` | Descargar el XML de una factura. |
| `POST /api/comprobantes/pendientes/envio` | Reintentar el envío simulado de comprobantes pendientes. |

**Reglas.** El precio de venta incluye IVA. La promoción se descuenta antes de separar base e impuesto. Usa `monto_recibido` para efectivo, `referencia_pago` y `pago_verificado` para transferencia o QR, e `id_cliente` para fiado. Un reenvío con el mismo `id_origen` y los mismos datos devuelve la venta sin repetir movimientos.

**Comprobación.** Si el producto 1 cuesta $6,70, hay al menos dos unidades, no hay promoción y el turno 1 está abierto a tu nombre, envía el siguiente cuerpo a `POST /api/ventas`. Sustituye los identificadores por los de tu sesión.

```json
{
  "id_origen": "caja01-0007",
  "id_turno": 1,
  "medio_pago": "EFECTIVO",
  "monto_recibido": "20.00",
  "detalles": [{"id_producto": 1, "cantidad": 2}]
}
```

El total es $13,40 y el vuelto es $6,60. El primer envío devuelve `201` y un reenvío idéntico devuelve `200`. Cambiar la cantidad reutilizando el identificador devuelve `409`.

> [!NOTE]
> Para facturar, configura `ruc` y `razon_social` en Parámetros. Indica `solicita_factura=true` y proporciona `id_cliente` o `cliente_factura` con identificación, nombre y correo válidos. La [autorización del SRI](../app/services/sri.py) es simulada. Una factura pendiente pasa a anulada al anular la venta. La nota de crédito de una factura autorizada queda fuera de esta entrega.

## Caja

**RF-CAJ-01 a 10** · [Issue #5](https://github.com/aledash3/sigem-sj-backend/issues/5) · [PR #11](https://github.com/aledash3/sigem-sj-backend/pull/11) · [Pruebas](../tests/test_caja.py)

El cajero y el administrador operan su propio turno. El administrador también puede consultar los turnos de otros usuarios.

| Servicio | Uso |
| --- | --- |
| `POST /api/caja/turnos` | Abrir el turno con `monto_inicial`. |
| `POST /api/caja/turnos/{id_turno}/movimientos` | Registrar un ingreso o egreso manual con concepto. |
| `GET /api/caja/turnos/{id_turno}` | Consultar ventas por medio de pago y efectivo esperado. |
| `POST /api/caja/turnos/{id_turno}/cierre` | Informar efectivo contado, transferencias verificadas y observación si hay diferencia. |

**Reglas.** Cada usuario puede mantener un turno abierto. Las transferencias, QR y fiados no aumentan el efectivo de la gaveta. Ventas y Clientes registran automáticamente sus movimientos. Al anular una venta en efectivo con el turno abierto, Caja genera el egreso correspondiente. Un cierre confirmado conserva sus importes.

**Comprobación.** El siguiente arqueo exige una observación antes de cerrar. Sin ella la API responde `422`.

| Concepto | Importe |
| --- | ---: |
| Fondo inicial | $50,00 |
| Ventas en efectivo | +$30,00 |
| Abono de un cliente | +$10,00 |
| Egreso | −$15,00 |
| **Efectivo esperado** | **$75,00** |
| Efectivo contado | $73,00 |
| **Diferencia** | **−$2,00** |

## Clientes

**RF-CLI-01 a 12** · [Issue #6](https://github.com/aledash3/sigem-sj-backend/issues/6) · [PR #17](https://github.com/aledash3/sigem-sj-backend/pull/17) · [Pruebas](../tests/test_cliente.py)

El cajero y el administrador registran clientes, consultan su historial y cobran abonos. Solo el administrador cambia el límite de fiado.

| Servicio | Uso |
| --- | --- |
| `POST /api/clientes` y `GET /api/clientes` | Registrar una identificación única o buscar por nombre o prefijo con `q`. |
| `GET /api/clientes/{cliente_id}` | Consultar deuda, mora, movimientos, frecuencia y preferencias. |
| `PUT /api/clientes/{cliente_id}/limite` | Establecer el crédito disponible sin bajarlo del saldo pendiente. |
| `POST /api/clientes/{cliente_id}/abonos` | Aplicar un abono en efectivo con `monto` e `id_turno`. |
| `GET /api/clientes/{cliente_id}/compras` | Consultar ventas confirmadas entre `desde` y `hasta`. |

**Reglas.** Un cliente nuevo empieza con límite cero. Los abonos se aplican primero a las deudas más antiguas. Un fiado con abonos no admite anulación. Por defecto, se identifica como frecuente al cliente con al menos ocho compras en 30 días y se marca mora al superar 30 días de deuda.

**Comprobación.** Con límite de $50 y deuda de $35, un fiado de $20 se rechaza. Uno de $10 lleva el saldo a $45. Al abonar $20 queda una deuda de $25 y se registra un solo ingreso en caja.

## Reportes

**RF-REP-01 a 09** · [Issue #7](https://github.com/aledash3/sigem-sj-backend/issues/7) · [PR #12](https://github.com/aledash3/sigem-sj-backend/pull/12) · [PR #18](https://github.com/aledash3/sigem-sj-backend/pull/18) · [Pruebas](../tests/test_reportes.py)

El administrador puede consultar los ocho informes. El cajero solo puede consultar sus propios cierres. Usa `formato=json`, `pdf` o `xlsx` con los mismos filtros y permisos.

| Servicio | Filtros y resultado |
| --- | --- |
| `GET /api/reportes/diario` | `dia` opcional. Ventas por medio de pago, stock bajo y caducidad. |
| `GET /api/reportes/inventario` | `id_categoria` opcional. Existencias y valor por producto y categoría. |
| `GET /api/reportes/sin-movimiento` | `dias` y `dia` opcionales. Última venta y valor inmovilizado. |
| `GET /api/reportes/ventas` | `desde` y `hasta`. Cantidad, venta, base imponible, costo y utilidad. |
| `GET /api/reportes/horarios` | `desde` y `hasta`. Ventas por día de la semana y hora. |
| `GET /api/reportes/cierres` | `desde`, `hasta` e `id_cajero` opcional. Arqueos y anulaciones. |
| `GET /api/reportes/clientes-frecuentes` | `desde`, `hasta` y `minimo_visitas` opcional. Visitas, monto y última compra. |
| `GET /api/reportes/mensual` | `anio` y `mes`. Impuestos por comprobante y compras por proveedor. |

**Reglas.** Los rangos incluyen ambos días en la zona horaria de Guayaquil. La utilidad bruta resta el costo histórico a la base sin IVA. Las anulaciones se detallan en cierres y se excluyen de ventas y utilidad. Un fiado anulado antes del cierre se descuenta del subtotal. Una anulación posterior respeta el arqueo original.

**Comprobación.** Consulta `GET /api/reportes/ventas?desde=2026-12-01&hasta=2026-12-31&formato=json` en un período con datos. Repite en PDF y XLSX y compara venta, base, costo y utilidad. Revisa `avisos` si falta alguna fuente de datos.

---

[← Arquitectura](arquitectura.md) · [Índice](../README.md#documentación) · [Desarrollo local →](desarrollo.md)
