"""Registro y anulación de ventas (RF-VEN-01 a 13).

Ventas coordina el cobro: valida el turno (#5), calcula importes con el catálogo (#1) y las
promociones, descuenta existencias (#3), registra el fiado (#6) y prepara la factura, todo en una
sola transacción (DA-02). Si algo falla, no queda ni la venta, ni la salida de stock, ni la deuda.

Orden único de bloqueos (DA-02), para que dos transacciones nunca se esperen en círculo:

    1. venta (solo al anular)  →  2. turno_caja  →  3. producto, en orden de ID

Registrar sigue 2 → 3 y anular sigue 1 → 2 → 3. Cualquier operación nueva que bloquee estas
filas debe respetar el mismo orden.
"""

from collections import defaultdict
from decimal import Decimal

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.database import transaccion
from app.models.comprobante_sri import ANULADO, PENDIENTE
from app.models.producto import Producto
from app.models.usuario import Usuario
from app.models.venta import (
    ANULADA,
    CONFIRMADA,
    EFECTIVO,
    FACTURA,
    FIADO,
    TICKET,
    DetalleVenta,
    Venta,
    ahora_ecuador,
)
from app.repositories import producto_repository, venta_repository
from app.schemas.venta_schema import (
    CarritoEntrada,
    CotizacionRespuesta,
    LineaEntrada,
    TotalesTurno,
    VentaEntrada,
)
from app.services import bitacora_service, cliente_service, comprobante_service, promocion_service
from app.services import venta_integraciones as integraciones
from app.services.errores import Conflicto, ErrorNegocio, NoEncontrado
from app.services.identificacion import validar_identificacion
from app.services.sri import Comprador
from app.services.venta_calculo import (
    CERO,
    LineaCalculada,
    calcular_linea,
    calcular_vuelto,
    totalizar,
)


def _agrupar(detalles: list[LineaEntrada]) -> dict[int, Decimal]:
    """Suma las líneas repetidas del mismo producto conservando el orden del carrito."""
    cantidades: dict[int, Decimal] = defaultdict(Decimal)
    for linea in detalles:
        cantidades[linea.id_producto] += linea.cantidad
    return dict(cantidades)


def _cargar_productos(sesion: Session, ids: list[int], bloquear: bool) -> dict[int, Producto]:
    if bloquear:
        productos = integraciones.bloquear_productos(sesion, ids)
    else:
        productos = {i: p for i in ids if (p := producto_repository.buscar_por_id(sesion, i))}
    for id_producto in ids:
        producto = productos.get(id_producto)
        if producto is None:
            raise NoEncontrado(f"El producto {id_producto} no existe.")
        if not producto.activo:
            raise ErrorNegocio(f"El producto {producto.nombre} está desactivado y no se puede vender.")
    return productos


def _calcular(sesion: Session, cantidades: dict[int, Decimal], bloquear: bool) -> tuple[dict[int, Producto], list[LineaCalculada]]:
    productos = _cargar_productos(sesion, list(cantidades), bloquear)
    promociones = promocion_service.mejor_descuento(sesion, productos, cantidades)
    lineas = []
    for id_producto, cantidad in cantidades.items():
        producto = productos[id_producto]
        promocion = promociones.get(id_producto)
        lineas.append(calcular_linea(
            id_producto=id_producto,
            nombre_producto=producto.nombre,
            cantidad=cantidad,
            precio_unitario=Decimal(producto.precio_venta),
            costo_unitario=Decimal(producto.costo_unitario),
            tarifa_iva=Decimal(producto.tarifa_iva),
            porcentaje_descuento=Decimal(promocion.porcentaje) if promocion else CERO,
            id_promocion=promocion.id if promocion else None,
        ))
    return productos, lineas


def cotizar(sesion: Session, carrito: CarritoEntrada) -> CotizacionRespuesta:
    """RF-VEN-02 a 05: recalcula el carrito sin guardar nada ni reservar stock."""
    _, lineas = _calcular(sesion, _agrupar(carrito.detalles), bloquear=False)
    totales = totalizar(lineas)
    return CotizacionRespuesta(detalles=[l.__dict__ for l in lineas], **totales.__dict__)


def _comprador(sesion: Session, datos: VentaEntrada) -> Comprador:
    """RN-VEN-03. También valida los datos que entregue Clientes (#6)."""
    if datos.cliente_factura:
        comprador = Comprador(**datos.cliente_factura.model_dump())
    elif datos.id_cliente:
        comprador = integraciones.datos_facturacion(sesion, datos.id_cliente)
    else:
        raise ErrorNegocio("Para emitir factura indique id_cliente o cliente_factura.")
    try:
        validar_identificacion(comprador.identificacion)
    except ValueError as error:
        raise ErrorNegocio(str(error)) from error
    if not comprador.correo:
        raise ErrorNegocio("correo: es obligatorio para enviar la factura electrónica.")
    return comprador


def _misma_venta(venta: Venta, datos: VentaEntrada) -> bool:
    """DA-01: un reenvío solo es válido si describe exactamente la misma operación."""
    guardadas = {d.id_producto: Decimal(d.cantidad) for d in venta.detalles}
    misma_cabecera = (
        (venta.id_turno, venta.medio_pago, venta.id_cliente, venta.referencia_pago)
        == (datos.id_turno, datos.medio_pago, datos.id_cliente, datos.referencia_pago)
        and guardadas == _agrupar(datos.detalles)
        and (venta.tipo_comprobante == FACTURA) == datos.solicita_factura
    )
    if not misma_cabecera:
        return False
    if datos.medio_pago == EFECTIVO and Decimal(venta.monto_recibido) != datos.monto_recibido:
        return False
    if datos.cliente_factura and venta.comprobante:
        guardado = venta.comprobante
        enviado = datos.cliente_factura
        return (guardado.identificacion_comprador, guardado.razon_social_comprador,
                guardado.correo_comprador) == (enviado.identificacion, enviado.razon_social, enviado.correo)
    return True


def _repetida(venta: Venta, datos: VentaEntrada) -> Venta:
    """DA-01: reenviar la misma venta devuelve la original sin cobrar ni descontar otra vez."""
    if not _misma_venta(venta, datos):
        raise Conflicto(
            f"El id_origen {datos.id_origen} ya se usó en una venta con otro contenido "
            "(productos, pago, cliente o datos de facturación)."
        )
    return venta


def registrar(sesion: Session, datos: VentaEntrada, cajero: Usuario) -> tuple[Venta, bool]:
    """RF-VEN-06 a 11. Devuelve la venta y si se creó ahora (False si era un reenvío)."""
    existente = venta_repository.buscar_por_origen(sesion, datos.id_origen)
    if existente:
        return _repetida(existente, datos), False

    try:
        with transaccion(sesion):
            integraciones.validar_turno(sesion, datos.id_turno, cajero)
            productos, lineas = _calcular(sesion, _agrupar(datos.detalles), bloquear=True)
            totales = totalizar(lineas)

            if datos.medio_pago == EFECTIVO:
                try:
                    recibido = datos.monto_recibido
                    vuelto = calcular_vuelto(totales.total, recibido)
                except ValueError as error:
                    raise ErrorNegocio(str(error)) from error
            else:
                recibido, vuelto = totales.total, CERO
            if datos.id_cliente is not None:
                cliente_service.validar_venta(sesion, datos.id_cliente, datos.medio_pago == FIADO)
            comprador = _comprador(sesion, datos) if datos.solicita_factura else None

            venta = Venta(
                id_origen=datos.id_origen,
                id_usuario=cajero.id,
                id_turno=datos.id_turno,
                id_cliente=datos.id_cliente,
                fecha_hora=ahora_ecuador(),
                medio_pago=datos.medio_pago,
                referencia_pago=datos.referencia_pago,
                tipo_comprobante=FACTURA if comprador else TICKET,
                monto_recibido=recibido,
                vuelto=vuelto,
                estado=CONFIRMADA,
                subtotal=totales.subtotal_iva_0 + totales.subtotal_gravado,
                **totales.__dict__,
                detalles=[
                    DetalleVenta(
                        id_producto=l.id_producto, id_promocion=l.id_promocion,
                        nombre_producto=l.nombre_producto, cantidad=l.cantidad,
                        precio_unitario=l.precio_unitario, costo_unitario=l.costo_unitario,
                        tarifa_iva=l.tarifa_iva, descuento=l.descuento,
                        base_imponible=l.base_imponible, iva=l.iva, total=l.total,
                    )
                    for l in lineas
                ],
            )
            venta_repository.guardar(sesion, venta)

            for linea in lineas:
                integraciones.descontar_stock(sesion, productos[linea.id_producto], linea.cantidad, venta.id, cajero)
            integraciones.registrar_cobro_caja(sesion, datos.id_turno, cajero, venta.id,
                                               totales.total, datos.medio_pago)
            if datos.medio_pago == FIADO:
                integraciones.registrar_fiado(sesion, datos.id_cliente, venta.id, totales.total, cajero)
            if comprador:
                comprobante_service.crear_para_venta(sesion, venta, comprador)
            id_venta = venta.id
    except IntegrityError as error:
        # Dos envíos simultáneos con el mismo id_origen: gana uno, el otro recibe la venta original.
        if "id_origen" not in str(error.orig).lower():
            raise
        return _repetida(venta_repository.buscar_por_origen(sesion, datos.id_origen), datos), False

    venta = obtener(sesion, id_venta)
    if venta.comprobante:
        # El cobro ya está confirmado. Si el SRI no responde, la factura queda PENDIENTE (DA-05).
        comprobante_service.enviar(sesion, venta.comprobante.id)
        sesion.expire(venta)
    return obtener(sesion, id_venta), True


def obtener(sesion: Session, id_venta: int) -> Venta:
    venta = venta_repository.buscar_por_id(sesion, id_venta)
    if venta is None:
        raise NoEncontrado("La venta no existe.")
    return venta


def listar(sesion: Session, desde, hasta, id_turno, estado, limite: int) -> list[Venta]:
    return venta_repository.listar(sesion, desde, hasta, id_turno, estado, limite)


def anular(sesion: Session, id_venta: int, motivo: str, administrador: Usuario) -> Venta:
    """RF-VEN-12 y 13: solo el administrador (lo exige el controlador), con motivo.

    Repone las unidades y deja kardex y bitácora una sola vez: una segunda solicitud recibe 409.
    """
    with transaccion(sesion):
        venta = venta_repository.buscar_por_id(sesion, id_venta, bloquear=True)
        if venta is None:
            raise NoEncontrado("La venta no existe.")
        if venta.estado == ANULADA:
            raise Conflicto("La venta ya fue anulada.")

        # 2. Turno de caja antes que los productos, igual que al registrar.
        devolucion_en_caja = integraciones.revertir_cobro_caja(sesion, venta, administrador)
        # 3. Productos en orden de ID.
        productos = integraciones.bloquear_productos(sesion, sorted({d.id_producto for d in venta.detalles}))
        for detalle in venta.detalles:
            integraciones.restituir_stock(sesion, productos[detalle.id_producto], Decimal(detalle.cantidad),
                                          venta.id, administrador)
        if venta.medio_pago == FIADO:
            integraciones.revertir_fiado(sesion, venta.id, administrador)
        if venta.comprobante and venta.comprobante.estado == PENDIENTE:
            # Aún no se envió al SRI: se retira. Una factura ya AUTORIZADA requiere nota de crédito.
            venta.comprobante.estado = ANULADO

        venta.estado = ANULADA
        venta.motivo_anulacion = motivo
        venta.id_usuario_anulacion = administrador.id
        venta.fecha_anulacion = ahora_ecuador()
        bitacora_service.registrar(
            sesion, administrador.id, "venta", "ANULAR",
            {"id": venta.id, "estado": CONFIRMADA, "total": venta.total},
            {"id": venta.id, "estado": ANULADA, "motivo": motivo,
             "unidades_repuestas": {d.id_producto: d.cantidad for d in venta.detalles},
             "egreso_en_caja": devolucion_en_caja},
        )
    return obtener(sesion, id_venta)


def totales_turno(sesion: Session, id_turno: int) -> TotalesTurno:
    """Para Caja (#5) y Reportes (#7). El efectivo esperado del cierre usa por_medio_pago['EFECTIVO']."""
    por_medio = {medio: CERO for medio in ("EFECTIVO", "TRANSFERENCIA", "QR", "FIADO")}
    confirmadas = anuladas = 0
    total_anulado = CERO
    for estado, medio, cantidad, suma in venta_repository.totales_por_turno(sesion, id_turno):
        suma = Decimal(str(suma or 0)).quantize(Decimal("0.01"))
        if estado == CONFIRMADA:
            confirmadas += cantidad
            por_medio[medio] += suma
        else:
            anuladas += cantidad
            total_anulado += suma
    return TotalesTurno(id_turno=id_turno, ventas_confirmadas=confirmadas, por_medio_pago=por_medio,
                        total=sum(por_medio.values(), CERO), ventas_anuladas=anuladas,
                        total_anulado=total_anulado)


def ticket(sesion: Session, id_venta: int) -> str:
    """RF-VEN-09: texto de 40 columnas para la impresora térmica."""
    venta = obtener(sesion, id_venta)
    ancho = 40
    filas = ["MINIMARKET SAN JOSÉ".center(ancho), f"Venta N.º {venta.id}".center(ancho),
             f"{venta.fecha_hora:%d/%m/%Y %H:%M}".center(ancho), "-" * ancho]
    for d in venta.detalles:
        filas.append(d.nombre_producto[:ancho])
        filas.append(f"  {Decimal(d.cantidad).normalize()} x {d.precio_unitario}".ljust(ancho - 10)
                     + f"{d.total:>10}")
        if d.descuento:
            filas.append("  Descuento".ljust(ancho - 10) + f"{-d.descuento:>10}")
    filas.append("-" * ancho)
    for etiqueta, valor in (("Subtotal IVA 0 %", venta.subtotal_iva_0), ("Subtotal gravado", venta.subtotal_gravado),
                            ("IVA", venta.iva), ("TOTAL", venta.total), (f"Pago {venta.medio_pago.lower()}",
                            venta.monto_recibido), ("Vuelto", venta.vuelto)):
        filas.append(etiqueta.ljust(ancho - 12) + f"{valor:>12}")
    if venta.comprobante:
        filas.append(f"Factura {venta.comprobante.numero}".center(ancho))
    if venta.estado == ANULADA:
        filas.append("*** VENTA ANULADA ***".center(ancho))
    filas.append("Gracias por su compra".center(ancho))
    return "\n".join(filas) + "\n"
