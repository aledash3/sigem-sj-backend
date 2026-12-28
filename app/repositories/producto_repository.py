from decimal import Decimal

from sqlalchemy import or_, select, update
from sqlalchemy.orm import Session

from app.models.producto import Producto


def buscar_por_id(sesion: Session, id_producto: int) -> Producto | None:
    return sesion.get(Producto, id_producto)


def buscar_por_ids(sesion: Session, ids: list[int]) -> dict[int, Producto]:
    consulta = select(Producto).where(Producto.id.in_(ids))
    return {producto.id: producto for producto in sesion.scalars(consulta)}


def buscar_por_id_bloqueado(sesion: Session, id_producto: int) -> Producto | None:
    return sesion.scalar(
        select(Producto).where(Producto.id == id_producto).with_for_update(of=Producto)
    )


def bajo_minimo(sesion: Session) -> list[Producto]:
    consulta = (
        select(Producto)
        .where(
            Producto.activo.is_(True),
            Producto.stock_actual <= Producto.stock_minimo,
        )
        .order_by(Producto.nombre)
    )
    return list(sesion.scalars(consulta))


def buscar_por_codigo_barras(sesion: Session, codigo: str) -> Producto | None:
    return sesion.scalar(select(Producto).where(Producto.codigo_barras == codigo))


def buscar(sesion: Session, texto: str | None, id_categoria: int | None, solo_activos: bool) -> list[Producto]:
    consulta = select(Producto).order_by(Producto.nombre)
    if texto:
        consulta = consulta.where(
            or_(
                Producto.nombre.ilike(f"%{texto}%"),
                Producto.codigo_interno == texto,
                Producto.codigo_barras == texto,
            )
        )
    if id_categoria is not None:
        consulta = consulta.where(Producto.id_categoria == id_categoria)
    if solo_activos:
        consulta = consulta.where(Producto.activo.is_(True))
    return list(sesion.scalars(consulta))


def guardar(sesion: Session, producto: Producto) -> None:
    sesion.add(producto)
    sesion.flush()


def actualizar_iva_de_categoria(sesion: Session, id_categoria: int, tarifa: Decimal) -> int:
    resultado = sesion.execute(
        update(Producto).where(Producto.id_categoria == id_categoria).values(tarifa_iva=tarifa)
    )
    return resultado.rowcount
