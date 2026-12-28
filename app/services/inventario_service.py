"""Coordinación de recepciones, reintegros, ajustes y consultas de inventario."""

from datetime import date, datetime, timedelta
from decimal import Decimal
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
    RecepcionEntrada,
)
from app.services import (
    bitacora_service,
    inventario_ajustes,
    inventario_reintegros,
    parametro_service,
)
from app.services.errores import Conflicto, ErrorNegocio
from app.services.inventario_codigos import (
    _asignar_codigo_interno,
    _generar_ean13,
    asignar_codigo_barras,
    etiquetas,
)
from app.services.inventario_documentos import _recepcion_de_compra, _recepcion_de_pedido
from app.services.inventario_movimientos import (
    LIMITE_CANTIDAD,
    _descontar_lotes,
    _movimiento,
    _producto,
    consumir,
    validar_caducidad,
)
from app.services.inventario_reintegros import _devolver_a_lotes, _lote_generico

# Conservamos la interfaz del módulo al separar las reglas por responsabilidad.
__all__ = [
    "_asignar_codigo_interno",
    "_descontar_lotes",
    "_devolver_a_lotes",
    "_generar_ean13",
    "_lote_generico",
    "ajustar",
    "alertas",
    "asignar_codigo_barras",
    "consumir",
    "etiquetas",
    "kardex",
    "listar_lotes",
    "recibir",
    "reintegrar",
]

ECUADOR = ZoneInfo("America/Guayaquil")


def _hoy_ecuador() -> date:
    return datetime.now(ECUADOR).date()


def _validar_caducidad(producto: Producto, fecha: date | None) -> None:
    validar_caducidad(producto, fecha, _hoy_ecuador())


def recibir(
    sesion: Session, datos: RecepcionEntrada, actor: Usuario
) -> tuple[str, int, list[MovimientoInventario]]:
    """RF-INV-01: solo una recepción válida aumenta el stock y crea sus lotes."""
    try:
        with transaccion(sesion):
            caducidades = {item.id_producto: item for item in datos.caducidades}
            if datos.id_compra is not None:
                origen, id_documento, lineas = _recepcion_de_compra(sesion, datos.id_compra)
            else:
                origen, id_documento, lineas = _recepcion_de_pedido(sesion, datos.id_pedido)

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
        raise Conflicto("La recepción repite un lote o un producto del documento.") from error
    for movimiento in movimientos:
        sesion.refresh(movimiento)
    return origen, id_documento, movimientos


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
    return inventario_reintegros.reintegrar(
        sesion, id_producto, cantidad, actor, _hoy_ecuador(), referencia, id_lote, id_movimiento
    )


def ajustar(
    sesion: Session, datos: AjusteEntrada, actor: Usuario
) -> tuple[MovimientoInventario, Decimal]:
    return inventario_ajustes.ajustar(sesion, datos, actor, _hoy_ecuador())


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
    return movimiento_repository.listar(sesion, id_producto, desde, hasta, tipo, limite)


def alertas(sesion: Session) -> AlertasRespuesta:
    """RF-INV-06 y 07: stock bajo el mínimo y lotes dentro del umbral de caducidad."""
    dias = int(parametro_service.valor(sesion, "dias_aviso_caducidad", "7"))
    hoy = _hoy_ecuador()
    limite = hoy + timedelta(days=dias)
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
            dias_restantes=(lote.fecha_caducidad - hoy).days,
            cantidad_disponible=lote.cantidad_disponible,
        )
        for lote in lote_repository.por_vencer(sesion, limite)
    ]
    return AlertasRespuesta(dias_aviso=dias, stock_minimo=stock, por_caducar=caducidad)
