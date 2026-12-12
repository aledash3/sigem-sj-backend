from decimal import Decimal

from sqlalchemy.orm import Session

from app.database import transaccion
from app.models.parametro_sistema import ParametroSistema
from app.models.usuario import Usuario
from app.repositories import categoria_repository, parametro_repository, producto_repository
from app.schemas.parametro_schema import IvaCategoriaRespuesta, ParametroEntrada
from app.services import bitacora_service
from app.services.errores import NoEncontrado


def listar(sesion: Session) -> list[ParametroSistema]:
    return parametro_repository.listar(sesion)


def valor(sesion: Session, clave: str, por_defecto: str | None = None) -> str | None:
    """Lectura para otros módulos: parametro_service.valor(sesion, "dias_mora", "30")."""
    parametro = parametro_repository.buscar(sesion, clave)
    return parametro.valor if parametro else por_defecto


def actualizar(sesion: Session, datos: list[ParametroEntrada], actor: Usuario) -> list[ParametroSistema]:
    """RF-CF-05 y RF-CF-07: crea o actualiza varias claves en una sola transacción."""
    with transaccion(sesion):
        for entrada in datos:
            parametro = parametro_repository.buscar(sesion, entrada.clave)
            anterior = parametro.valor if parametro else None
            if parametro is None:
                parametro = ParametroSistema(clave=entrada.clave, valor=entrada.valor)
            parametro.valor = entrada.valor
            if entrada.descripcion is not None:
                parametro.descripcion = entrada.descripcion
            parametro_repository.guardar(sesion, parametro)
            bitacora_service.registrar(sesion, actor.id, "parametro_sistema", "ACTUALIZAR",
                                       {"clave": entrada.clave, "valor": anterior},
                                       {"clave": entrada.clave, "valor": entrada.valor})
    return parametro_repository.listar(sesion)


def configurar_iva(sesion: Session, id_categoria: int, tarifa: Decimal, actor: Usuario) -> IvaCategoriaRespuesta:
    """RF-CF-05: guarda la tarifa en la categoría (la heredan los productos nuevos) y la aplica
    a los productos que ya existen."""
    with transaccion(sesion):
        categoria = categoria_repository.buscar_por_id(sesion, id_categoria)
        if categoria is None:
            raise NoEncontrado("La categoría no existe.")
        anterior = categoria.tarifa_iva
        categoria.tarifa_iva = tarifa
        actualizados = producto_repository.actualizar_iva_de_categoria(sesion, id_categoria, tarifa)
        bitacora_service.registrar(sesion, actor.id, "categoria", "CONFIGURAR_IVA",
                                   {"id": id_categoria, "tarifa_iva": anterior},
                                   {"id": id_categoria, "tarifa_iva": tarifa, "productos": actualizados})
    return IvaCategoriaRespuesta(id_categoria=id_categoria, tarifa_iva=tarifa, productos_actualizados=actualizados)
