from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from zoneinfo import ZoneInfo

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.database import transaccion
from app.models.inventario import LoteCaducidad, MovimientoInventario
from app.models.producto import Producto
from app.models.usuario import Usuario
from app.repositories import (
    compra_repository,
    lote_repository,
    movimiento_repository,
    pedido_repository,
    producto_repository,
)
from app.schemas.inventario_schema import (
    AjusteEntrada,
    AlertaCaducidad,
    AlertasRespuesta,
    AlertaStock,
    CaducidadEntrada,
    CodigoBarrasEntrada,
    EtiquetaEntrada,
    EtiquetaRespuesta,
    RecepcionEntrada,
)
from app.services import bitacora_service, parametro_service
from app.services.errores import Conflicto, ErrorNegocio, NoEncontrado

ECUADOR = ZoneInfo("America/Guayaquil")
LIMITE_CANTIDAD = Decimal("999999999.999")


def _hoy_ecuador() -> date:
    return datetime.now(ECUADOR).date()


def _producto(sesion: Session, id_producto: int) -> Producto:
    producto = producto_repository.buscar_por_id_bloqueado(sesion, id_producto)
    if producto is None:
        raise NoEncontrado("El producto no existe.")
    return producto


def _movimiento(
    sesion: Session,
    producto: Producto,
    actor: Usuario,
    tipo: str,
    cantidad: Decimal,
    saldo: Decimal,
    motivo: str | None = None,
    referencia: str | None = None,
    id_lote: int | None = None,
    usados: list[tuple[LoteCaducidad, Decimal]] | None = None,
) -> MovimientoInventario:
    movimiento = MovimientoInventario(
        id_producto=producto.id,
        id_usuario=actor.id,
        id_lote=id_lote,
        tipo=tipo,
        cantidad=cantidad,
        saldo=saldo,
        motivo=motivo,
        referencia=referencia,
        detalle_lotes=(
            [
                {"id_lote": lote.id, "cantidad": str(cantidad_lote)}
                for lote, cantidad_lote in usados
            ]
            if usados
            else None
        ),
    )
    movimiento_repository.guardar(sesion, movimiento)
    return movimiento


def _validar_caducidad(producto: Producto, fecha: date | None) -> None:
    if producto.es_perecible and fecha is None:
        raise ErrorNegocio(
            f"{producto.nombre}: la fecha de caducidad es obligatoria para un producto perecedero."
        )
    if fecha is not None and fecha < _hoy_ecuador():
        raise ErrorNegocio(
            f"{producto.nombre}: la fecha de caducidad no puede estar en el pasado."
        )


def _descontar_lotes(
    sesion: Session, id_producto: int, cantidad: Decimal
) -> list[tuple[LoteCaducidad, Decimal]]:
    """Consume los lotes que vencen antes y devuelve cuánto salió de cada uno."""
    restante = cantidad
    usados: list[tuple[LoteCaducidad, Decimal]] = []
    for lote in lote_repository.disponibles_fefo(sesion, id_producto):
        if restante <= 0:
            break
        usado = min(lote.cantidad_disponible, restante)
        lote.cantidad_disponible -= usado
        restante -= usado
        usados.append((lote, usado))
    return usados


def _lote_unico(usados: list[tuple[LoteCaducidad, Decimal]]) -> int | None:
    return usados[0][0].id if len(usados) == 1 else None


def recibir(
    sesion: Session, datos: RecepcionEntrada, actor: Usuario
) -> tuple[str, int, list[MovimientoInventario]]:
    """RF-INV-01: solo una recepción válida aumenta el stock y crea sus lotes."""
    try:
        with transaccion(sesion):
            caducidades = {item.id_producto: item for item in datos.caducidades}
            if datos.id_compra is not None:
                origen, id_documento, lineas = _recepcion_de_compra(
                    sesion, datos.id_compra
                )
            else:
                origen, id_documento, lineas = _recepcion_de_pedido(
                    sesion, datos.id_pedido
                )

            productos_documento = {linea[0] for linea in lineas}
            for id_producto in caducidades:
                if id_producto not in productos_documento:
                    raise ErrorNegocio(
                        f"El producto {id_producto} no pertenece al documento recibido."
                    )

            lineas.sort(key=lambda linea: linea[0])
            for id_producto in sorted(productos_documento):
                _producto(sesion, id_producto)

            movimientos = [
                _ingresar_linea(
                    sesion,
                    actor,
                    origen,
                    id_documento,
                    id_producto,
                    cantidad,
                    costo,
                    caducidades.get(id_producto),
                )
                for id_producto, cantidad, costo in lineas
            ]
            _marcar_recibido(sesion, origen, id_documento)
            bitacora_service.registrar(
                sesion,
                actor.id,
                "inventario",
                "RECEPCION",
                None,
                {
                    "origen": origen,
                    "id_documento": id_documento,
                    "productos": [linea[0] for linea in lineas],
                },
            )
    except IntegrityError as error:
        raise Conflicto(
            "La recepción repite un lote o un producto del documento."
        ) from error
    for movimiento in movimientos:
        sesion.refresh(movimiento)
    return origen, id_documento, movimientos


def _recepcion_de_compra(
    sesion: Session, id_compra: int
) -> tuple[str, int, list[tuple[int, Decimal, Decimal]]]:
    # Todas las recepciones asociadas bloquean primero el pedido y después sus
    # facturas. Así nunca se forma el ciclo pedido -> factura / factura -> pedido.
    id_pedido = compra_repository.buscar_id_pedido(sesion, id_compra)
    pedido = None
    compras_pedido = []
    if id_pedido is not None:
        pedido = pedido_repository.buscar_por_id(sesion, id_pedido, bloquear=True)
        if pedido is None:
            raise NoEncontrado("El pedido asociado a la factura no existe.")
        compras_pedido = compra_repository.listar_por_pedido(
            sesion, pedido.id, bloquear=True
        )
        compra = next(
            (item for item in compras_pedido if item.id == id_compra), None
        )
    else:
        compra = compra_repository.buscar_por_id(
            sesion, id_compra, bloquear=True
        )

    if compra is None:
        raise NoEncontrado("La factura de compra no existe.")
    if compra.id_pedido != id_pedido:
        raise Conflicto("La asociación entre pedido y factura cambió durante la recepción.")
    if compra.estado_recepcion != "PENDIENTE":
        raise Conflicto("La factura de compra ya fue recibida.")
    if compra.id_pedido is not None:
        if pedido.estado == "CANCELADO":
            raise Conflicto("El pedido de esta factura está cancelado.")
        if pedido.estado_recepcion == "RECIBIDA":
            raise Conflicto("El pedido de esta factura ya fue recibido.")
        if len(compras_pedido) != 1 or compras_pedido[0].id != compra.id:
            raise Conflicto(
                "El pedido tiene facturas asociadas inconsistentes; no se puede recibir."
            )
        _validar_detalles_pedido_compra(pedido, compra)
    return (
        "COMPRA",
        compra.id,
        [
            (detalle.id_producto, detalle.cantidad, detalle.costo_unitario)
            for detalle in compra.detalles
        ],
    )


def _recepcion_de_pedido(
    sesion: Session, id_pedido: int
) -> tuple[str, int, list[tuple[int, Decimal, Decimal]]]:
    pedido = pedido_repository.buscar_por_id(sesion, id_pedido, bloquear=True)
    if pedido is None:
        raise NoEncontrado("El pedido no existe.")
    if pedido.estado == "CANCELADO":
        raise Conflicto("No se puede recibir un pedido cancelado.")
    if pedido.estado_recepcion != "PENDIENTE":
        raise Conflicto("El pedido ya fue recibido.")
    compras_pedido = compra_repository.listar_por_pedido(
        sesion, pedido.id, bloquear=True
    )
    if len(compras_pedido) > 1:
        raise Conflicto(
            "El pedido tiene más de una factura asociada y no se puede recibir."
        )
    if compras_pedido:
        compra = compras_pedido[0]
        _validar_detalles_pedido_compra(pedido, compra)
        return (
            "PEDIDO",
            pedido.id,
            [
                (detalle.id_producto, detalle.cantidad, detalle.costo_unitario)
                for detalle in compra.detalles
            ],
        )
    return (
        "PEDIDO",
        pedido.id,
        [
            (detalle.id_producto, detalle.cantidad, detalle.costo_unitario)
            for detalle in pedido.detalles
        ],
    )


def _validar_detalles_pedido_compra(pedido, compra) -> None:
    cantidades_pedido = {
        detalle.id_producto: Decimal(detalle.cantidad) for detalle in pedido.detalles
    }
    cantidades_compra = {
        detalle.id_producto: Decimal(detalle.cantidad) for detalle in compra.detalles
    }
    if cantidades_compra != cantidades_pedido:
        raise Conflicto(
            "Los productos y cantidades de la factura deben coincidir con el pedido."
        )


def _ingresar_linea(
    sesion: Session,
    actor: Usuario,
    origen: str,
    id_documento: int,
    id_producto: int,
    cantidad: Decimal,
    costo: Decimal,
    caducidad: CaducidadEntrada | None,
) -> MovimientoInventario:
    producto = _producto(sesion, id_producto)
    if not producto.activo:
        raise Conflicto(f"{producto.nombre}: el producto está inactivo.")
    if producto.stock_actual + cantidad > LIMITE_CANTIDAD:
        raise ErrorNegocio(f"{producto.nombre}: el stock supera el máximo permitido.")
    fecha_caducidad = caducidad.fecha_caducidad if caducidad else None
    _validar_caducidad(producto, fecha_caducidad)
    codigo = caducidad.codigo_lote if caducidad else None
    codigo = codigo or f"{origen[0]}-{id_documento}-{id_producto}"
    if lote_repository.buscar_por_codigo(sesion, id_producto, codigo) is not None:
        raise Conflicto(f"{producto.nombre}: el código de lote ya existe.")
    lote = LoteCaducidad(
        id_producto=producto.id,
        id_compra=id_documento if origen == "COMPRA" else None,
        id_pedido=id_documento if origen == "PEDIDO" else None,
        codigo_lote=codigo,
        cantidad_inicial=cantidad,
        cantidad_disponible=cantidad,
        costo_unitario=costo,
        fecha_ingreso=_hoy_ecuador(),
        fecha_caducidad=fecha_caducidad,
    )
    lote_repository.guardar(sesion, lote)
    producto.stock_actual += cantidad
    if costo > 0:
        producto.costo_unitario = costo
    return _movimiento(
        sesion,
        producto,
        actor,
        "ENTRADA",
        cantidad,
        producto.stock_actual,
        referencia=f"Recepción {origen} {id_documento}",
        id_lote=lote.id,
    )


def _marcar_recibido(sesion: Session, origen: str, id_documento: int) -> None:
    # Los documentos ya fueron bloqueados por _recepcion_de_compra/_pedido en
    # orden pedido -> facturas; estas lecturas usan las instancias de la sesión.
    if origen == "COMPRA":
        compra = compra_repository.buscar_por_id(sesion, id_documento)
        if compra is None:
            raise Conflicto("La factura de compra ya no existe.")
        compra.estado_recepcion = "RECIBIDA"
        if compra.id_pedido is None:
            return
        pedido = pedido_repository.buscar_por_id(sesion, compra.id_pedido)
        id_pedido = compra.id_pedido
    else:
        pedido = pedido_repository.buscar_por_id(sesion, id_documento)
        id_pedido = id_documento
    if pedido is None:
        raise Conflicto("El pedido ya no existe y no se puede confirmar la recepción.")
    if pedido.estado == "CANCELADO":
        raise Conflicto("No se puede recibir un pedido cancelado o inexistente.")
    pedido.estado = "RECIBIDO"
    pedido.estado_recepcion = "RECIBIDA"
    # La recepción es única: todas las facturas del pedido quedan RECIBIDAS y
    # no vuelven a sumar stock.
    for compra_pedido in compra_repository.listar_por_pedido(sesion, id_pedido):
        compra_pedido.estado_recepcion = "RECIBIDA"


def consumir(
    sesion: Session,
    id_producto: int,
    cantidad: Decimal,
    actor: Usuario,
    referencia: str | None = None,
) -> MovimientoInventario:
    """Contrato para Ventas: descuenta lotes FEFO dentro de la transacción de la venta."""
    if cantidad <= 0:
        raise ErrorNegocio("La cantidad de salida debe ser mayor que cero.")
    producto = _producto(sesion, id_producto)
    if producto.stock_actual < cantidad:
        raise Conflicto(
            f"{producto.nombre}: stock insuficiente "
            f"({producto.stock_actual} disponible, {cantidad} solicitado)."
        )
    usados = _descontar_lotes(sesion, id_producto, cantidad)
    producto.stock_actual -= cantidad
    return _movimiento(
        sesion,
        producto,
        actor,
        "SALIDA",
        -cantidad,
        producto.stock_actual,
        referencia=referencia,
        id_lote=_lote_unico(usados),
        usados=usados,
    )


def _lote_generico(
    sesion: Session, producto: Producto, cantidad: Decimal
) -> LoteCaducidad:
    if cantidad > LIMITE_CANTIDAD:
        raise ErrorNegocio("La cantidad supera el máximo permitido.")
    codigo = f"REINTEGRO-{producto.id}"
    lote = lote_repository.buscar_por_codigo(sesion, producto.id, codigo)
    if lote is None:
        lote = LoteCaducidad(
            id_producto=producto.id,
            codigo_lote=codigo,
            cantidad_inicial=cantidad,
            cantidad_disponible=cantidad,
            costo_unitario=producto.costo_unitario,
            fecha_ingreso=_hoy_ecuador(),
            fecha_caducidad=None,
        )
        try:
            lote_repository.guardar(sesion, lote)
        except IntegrityError as error:
            raise Conflicto(
                "No se pudo crear el lote de reintegro por una colisión."
            ) from error
    else:
        if (
            lote.cantidad_inicial + cantidad > LIMITE_CANTIDAD
            or lote.cantidad_disponible + cantidad > LIMITE_CANTIDAD
        ):
            raise ErrorNegocio("El lote genérico supera el máximo permitido.")
        lote.cantidad_inicial += cantidad
        lote.cantidad_disponible += cantidad
    return lote


def _devolver_a_lotes(
    sesion: Session,
    producto: Producto,
    cantidad: Decimal,
    movimiento: MovimientoInventario,
) -> list[tuple[LoteCaducidad, Decimal]]:
    """Devuelve a cada lote original lo que salió de él, conservando su caducidad."""
    restante = cantidad
    devueltos: list[tuple[LoteCaducidad, Decimal]] = []
    detalle = movimiento.detalle_lotes
    if not isinstance(detalle, list):
        detalle = []
    for item in detalle:
        if restante <= 0:
            break
        if not isinstance(item, dict):
            continue
        try:
            id_lote_original = item["id_lote"]
            cantidad_origen = Decimal(str(item["cantidad"]))
        except (KeyError, TypeError, ValueError, InvalidOperation, OverflowError):
            continue
        if isinstance(id_lote_original, bool):
            continue
        try:
            id_lote = int(id_lote_original)
        except (TypeError, ValueError, OverflowError):
            continue
        if str(id_lote_original).strip() != str(id_lote):
            continue
        if id_lote <= 0 or not cantidad_origen.is_finite() or cantidad_origen <= 0:
            continue
        lote = lote_repository.buscar_por_id(sesion, id_lote, bloquear=True)
        if lote is None or lote.id_producto != producto.id:
            continue
        devolver = min(cantidad_origen, restante)
        if lote.cantidad_disponible + devolver > lote.cantidad_inicial:
            continue
        lote.cantidad_disponible += devolver
        restante -= devolver
        devueltos.append((lote, devolver))
    if restante > 0:
        devueltos.append((_lote_generico(sesion, producto, restante), restante))
    return devueltos


def reintegrar(
    sesion: Session,
    id_producto: int,
    cantidad: Decimal,
    actor: Usuario,
    referencia: str | None = None,
    id_lote: int | None = None,
    id_movimiento: int | None = None,
) -> MovimientoInventario:
    """Contrato para Ventas al anular: devuelve cada cantidad a su lote de origen."""
    if cantidad <= 0:
        raise ErrorNegocio("La cantidad de reintegro debe ser mayor que cero.")
    producto = _producto(sesion, id_producto)
    if producto.stock_actual + cantidad > LIMITE_CANTIDAD:
        raise ErrorNegocio(f"{producto.nombre}: el stock supera el máximo permitido.")
    if id_lote is not None:
        lote = lote_repository.buscar_por_id(sesion, id_lote, bloquear=True)
        if lote is None or lote.id_producto != id_producto:
            raise NoEncontrado("El lote no existe para ese producto.")
        if lote.cantidad_disponible + cantidad > lote.cantidad_inicial:
            raise ErrorNegocio(
                "La cantidad reintegrada supera la cantidad consumida del lote."
            )
        lote.cantidad_disponible += cantidad
        devueltos = [(lote, cantidad)]
    else:
        movimiento = None
        if id_movimiento is not None:
            movimiento = movimiento_repository.buscar_por_id(sesion, id_movimiento)
            if movimiento is None:
                raise NoEncontrado("El movimiento de salida no existe.")
        elif referencia is not None:
            movimiento = movimiento_repository.salida_por_referencia(
                sesion, id_producto, referencia
            )
        if movimiento is not None and (
            movimiento.id_producto != id_producto or movimiento.tipo != "SALIDA"
        ):
            raise NoEncontrado("El movimiento de salida no corresponde al producto.")
        if movimiento is not None:
            if referencia is None:
                referencia = movimiento.referencia
            ya_devuelto = (
                movimiento_repository.total_reintegrado(
                    sesion, id_producto, referencia
                )
                if referencia is not None
                else Decimal(0)
            )
            if ya_devuelto + cantidad > abs(movimiento.cantidad):
                raise ErrorNegocio(
                    "La cantidad de reintegro supera lo que queda de la salida original."
                )
            devueltos = _devolver_a_lotes(sesion, producto, cantidad, movimiento)
        else:
            devueltos = [(_lote_generico(sesion, producto, cantidad), cantidad)]
    producto.stock_actual += cantidad
    return _movimiento(
        sesion,
        producto,
        actor,
        "REINTEGRO",
        cantidad,
        producto.stock_actual,
        referencia=referencia,
        id_lote=_lote_unico(devueltos),
        usados=devueltos,
    )


def ajustar(sesion: Session, datos: AjusteEntrada, actor: Usuario) -> tuple[
    MovimientoInventario, Decimal
]:
    """RF-INV-04: entrada o salida autorizada, con motivo y registro en el kardex."""
    if datos.cantidad <= 0:
        raise ErrorNegocio("La cantidad del ajuste debe ser mayor que cero.")
    try:
        with transaccion(sesion):
            producto = _producto(sesion, datos.id_producto)
            if not producto.activo:
                raise Conflicto("No se puede ajustar un producto inactivo.")
            if datos.tipo == "ENTRADA":
                _validar_caducidad(producto, datos.fecha_caducidad)
                if producto.stock_actual + datos.cantidad > LIMITE_CANTIDAD:
                    raise ErrorNegocio(
                        f"{producto.nombre}: el stock supera el máximo permitido."
                    )
                if (
                    datos.codigo_lote is not None
                    and lote_repository.buscar_por_codigo(
                        sesion, producto.id, datos.codigo_lote
                    )
                    is not None
                ):
                    raise Conflicto("Ya existe un lote con ese código.")
                lote = LoteCaducidad(
                    id_producto=producto.id,
                    codigo_lote=datos.codigo_lote,
                    cantidad_inicial=datos.cantidad,
                    cantidad_disponible=datos.cantidad,
                    costo_unitario=producto.costo_unitario,
                    fecha_ingreso=_hoy_ecuador(),
                    fecha_caducidad=datos.fecha_caducidad,
                )
                lote_repository.guardar(sesion, lote)
                producto.stock_actual += datos.cantidad
                movimiento = _movimiento(
                    sesion,
                    producto,
                    actor,
                    "AJUSTE",
                    datos.cantidad,
                    producto.stock_actual,
                    motivo=datos.motivo,
                    referencia="AJUSTE",
                    id_lote=lote.id,
                )
            else:
                if producto.stock_actual < datos.cantidad:
                    raise Conflicto(
                        f"{producto.nombre}: stock insuficiente "
                        f"({producto.stock_actual} disponible, {datos.cantidad} solicitado)."
                    )
                usados = _descontar_lotes(sesion, producto.id, datos.cantidad)
                producto.stock_actual -= datos.cantidad
                movimiento = _movimiento(
                    sesion,
                    producto,
                    actor,
                    "AJUSTE",
                    -datos.cantidad,
                    producto.stock_actual,
                    motivo=datos.motivo,
                    referencia="AJUSTE",
                    id_lote=_lote_unico(usados),
                    usados=usados,
                )
            bitacora_service.registrar(
                sesion,
                actor.id,
                "inventario",
                "AJUSTE",
                None,
                {
                    "id_producto": producto.id,
                    "tipo": datos.tipo,
                    "cantidad": str(datos.cantidad),
                    "motivo": datos.motivo,
                },
            )
    except IntegrityError as error:
        raise Conflicto("Ya existe un lote con ese código.") from error
    sesion.refresh(movimiento)
    stock = producto.stock_actual
    return movimiento, stock


def listar_lotes(
    sesion: Session,
    id_producto: int | None,
    solo_disponibles: bool,
    hasta: date | None,
) -> list[LoteCaducidad]:
    return lote_repository.listar(sesion, id_producto, solo_disponibles, hasta)


def kardex(
    sesion: Session,
    id_producto: int | None,
    desde: date | None,
    hasta: date | None,
    tipo: str | None,
    limite: int,
) -> list[MovimientoInventario]:
    if desde is not None and hasta is not None and desde > hasta:
        raise ErrorNegocio("La fecha inicial debe ser anterior o igual a la final.")
    return movimiento_repository.listar(
        sesion, id_producto, desde, hasta, tipo, limite
    )


def alertas(sesion: Session) -> AlertasRespuesta:
    """RF-INV-06 y 07: stock bajo el mínimo y lotes dentro del umbral de caducidad."""
    dias = int(parametro_service.valor(sesion, "dias_aviso_caducidad", "7"))
    limite = _hoy_ecuador() + timedelta(days=dias)
    stock = [
        AlertaStock(
            producto=producto,
            stock_actual=producto.stock_actual,
            stock_minimo=producto.stock_minimo,
            faltante=max(producto.stock_minimo - producto.stock_actual, Decimal(0)),
        )
        for producto in producto_repository.bajo_minimo(sesion)
    ]
    caducidad = [
        AlertaCaducidad(
            producto=lote.producto,
            id_lote=lote.id,
            codigo_lote=lote.codigo_lote,
            fecha_caducidad=lote.fecha_caducidad,
            dias_restantes=(lote.fecha_caducidad - _hoy_ecuador()).days,
            cantidad_disponible=lote.cantidad_disponible,
        )
        for lote in lote_repository.por_vencer(sesion, limite)
    ]
    return AlertasRespuesta(dias_aviso=dias, stock_minimo=stock, por_caducar=caducidad)


def _generar_ean13(id_producto: int) -> str:
    base = f"200{id_producto:09d}"
    suma = sum(
        int(digito) * (1 if posicion % 2 == 0 else 3)
        for posicion, digito in enumerate(base)
    )
    return f"{base}{(10 - suma % 10) % 10}"


def _asignar_codigo_interno(
    sesion: Session, producto: Producto, actor: Usuario
) -> str:
    if producto.codigo_barras:
        return producto.codigo_barras
    codigo = _generar_ean13(producto.id)
    if producto_repository.buscar_por_codigo_barras(sesion, codigo) is not None:
        raise Conflicto("Ya existe un producto con ese código de barras.")
    anterior = producto.codigo_barras
    producto.codigo_barras = codigo
    bitacora_service.registrar(
        sesion,
        actor.id,
        "producto",
        "ASIGNAR_CODIGO_BARRAS",
        {"id": producto.id, "codigo_barras": anterior},
        {"id": producto.id, "codigo_barras": codigo},
    )
    sesion.flush()
    return codigo


def asignar_codigo_barras(
    sesion: Session, id_producto: int, datos: CodigoBarrasEntrada, actor: Usuario
) -> Producto:
    """RF-INV-08: cada producto recibe un código único; el interno es un EAN-13 válido."""
    try:
        with transaccion(sesion):
            producto = _producto(sesion, id_producto)
            if not producto.activo:
                raise Conflicto("No se puede asignar un código a un producto inactivo.")
            if datos.codigo is None:
                if producto.codigo_barras and not datos.regenerar:
                    raise Conflicto("El producto ya tiene un código de barras.")
                codigo = _generar_ean13(producto.id)
            else:
                codigo = datos.codigo
            existente = producto_repository.buscar_por_codigo_barras(sesion, codigo)
            if existente is not None and existente.id != producto.id:
                raise Conflicto("Ya existe un producto con ese código de barras.")
            anterior = producto.codigo_barras
            producto.codigo_barras = codigo
            sesion.flush()
            bitacora_service.registrar(
                sesion,
                actor.id,
                "producto",
                "ASIGNAR_CODIGO_BARRAS",
                {"id": producto.id, "codigo_barras": anterior},
                {"id": producto.id, "codigo_barras": codigo},
            )
    except IntegrityError as error:
        raise Conflicto("Ya existe un producto con ese código de barras.") from error
    sesion.refresh(producto)
    return producto


def etiquetas(
    sesion: Session, datos: EtiquetaEntrada, actor: Usuario
) -> list[EtiquetaRespuesta]:
    """RF-INV-08: nombre, precio final con IVA y código de barras para imprimir."""
    try:
        with transaccion(sesion):
            resultado = []
            for id_producto in datos.id_productos:
                producto = _producto(sesion, id_producto)
                if not producto.activo:
                    raise Conflicto(f"{producto.nombre}: el producto está inactivo.")
                codigo = _asignar_codigo_interno(sesion, producto, actor)
                resultado.append(
                    EtiquetaRespuesta(
                        id_producto=producto.id,
                        nombre=producto.nombre,
                        codigo_barras=codigo,
                        precio=producto.precio_venta,
                        copias=datos.copias,
                    )
                )
    except IntegrityError as error:
        raise Conflicto("Ya existe un producto con ese código de barras.") from error
    return resultado
