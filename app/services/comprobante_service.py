"""Comprobantes electrónicos del SRI, separados del cobro (DA-05)."""

from sqlalchemy.orm import Session

from app.database import transaccion
from app.models.comprobante_sri import AUTORIZADO, PENDIENTE, RECHAZADO, ComprobanteSRI
from app.models.parametro_sistema import ParametroSistema
from app.models.venta import Venta, ahora_ecuador
from app.repositories import venta_repository
from app.services import parametro_service, sri
from app.services.errores import Conflicto, ErrorNegocio, NoEncontrado


def emisor(sesion: Session) -> sri.Emisor:
    """Datos del negocio configurados por el administrador en /api/parametros (#1)."""
    ruc = parametro_service.valor(sesion, "ruc")
    razon_social = parametro_service.valor(sesion, "razon_social")
    if not ruc or not razon_social:
        raise ErrorNegocio("Configure los parámetros ruc y razon_social antes de emitir facturas.")
    return sri.Emisor(
        ruc=ruc,
        razon_social=razon_social,
        direccion=parametro_service.valor(sesion, "direccion", "S/N"),
        establecimiento=parametro_service.valor(sesion, "establecimiento", "001"),
        punto_emision=parametro_service.valor(sesion, "punto_emision", "001"),
        ambiente=parametro_service.valor(sesion, "ambiente_sri", "1"),
    )


def _siguiente_secuencial(sesion: Session) -> int:
    """`secuencial_factura` guarda el último número emitido. Se bloquea la fila para que dos
    facturas simultáneas no reciban el mismo número (además lo impide uq_comprobante_numero)."""
    parametro = venta_repository.bloquear_parametro(sesion, "secuencial_factura")
    if parametro is None:
        parametro = ParametroSistema(clave="secuencial_factura", valor="0",
                                     descripcion="Último secuencial de factura emitido")
        sesion.add(parametro)
    siguiente = int(parametro.valor) + 1
    parametro.valor = str(siguiente)
    return siguiente


def crear_para_venta(sesion: Session, venta: Venta, comprador: sri.Comprador) -> ComprobanteSRI:
    """Se ejecuta dentro de la transacción de la venta; no confirma por su cuenta."""
    datos = emisor(sesion)
    secuencial = _siguiente_secuencial(sesion)
    clave = sri.clave_acceso(venta.fecha_hora.date(), datos.ruc, datos.ambiente, datos.establecimiento,
                             datos.punto_emision, secuencial)
    comprobante = ComprobanteSRI(
        venta=venta,
        establecimiento=datos.establecimiento,
        punto_emision=datos.punto_emision,
        secuencial=secuencial,
        clave_acceso=clave,
        tipo_identificacion=sri.tipo_identificacion(comprador.identificacion),
        identificacion_comprador=comprador.identificacion,
        razon_social_comprador=comprador.razon_social,
        correo_comprador=comprador.correo,
        xml=sri.generar_xml_factura(venta, datos, comprador, clave, secuencial),
        estado=PENDIENTE,
    )
    sesion.add(comprobante)
    sesion.flush()
    return comprobante


def obtener(sesion: Session, id_comprobante: int) -> ComprobanteSRI:
    comprobante = venta_repository.buscar_comprobante(sesion, id_comprobante)
    if comprobante is None:
        raise NoEncontrado("El comprobante no existe.")
    return comprobante


def listar(sesion: Session, estado: str | None, limite: int) -> list[ComprobanteSRI]:
    return venta_repository.listar_comprobantes(sesion, estado, limite)


def enviar(sesion: Session, id_comprobante: int) -> ComprobanteSRI:
    """Envía o reenvía un comprobante PENDIENTE con la misma clave de acceso y el mismo número.

    Si el SRI no responde, el comprobante sigue PENDIENTE y se registra el intento.
    """
    with transaccion(sesion):
        comprobante = venta_repository.buscar_comprobante(sesion, id_comprobante, bloquear=True)
        if comprobante is None:
            raise NoEncontrado("El comprobante no existe.")
        if comprobante.estado != PENDIENTE:
            raise Conflicto(f"El comprobante ya está {comprobante.estado}.")
        comprobante.intentos += 1
        try:
            resultado = sri.enviar(comprobante.clave_acceso, comprobante.xml)
        except sri.SinConexionSRI as error:
            comprobante.ultimo_error = (str(error) or "El SRI no respondió.")[:500]
        else:
            comprobante.simulado = resultado.simulado
            if resultado.autorizado:
                comprobante.estado = AUTORIZADO
                comprobante.numero_autorizacion = resultado.numero_autorizacion
                comprobante.fecha_autorizacion = resultado.fecha_autorizacion or ahora_ecuador()
                comprobante.ultimo_error = None
            else:
                comprobante.estado = RECHAZADO
                comprobante.ultimo_error = (resultado.mensaje or "Rechazado por el SRI.")[:500]
    return obtener(sesion, id_comprobante)


def enviar_pendientes(sesion: Session, limite: int = 50) -> list[ComprobanteSRI]:
    """Reintento en lote, por ejemplo al recuperar la conexión o desde una tarea programada."""
    ids = [c.id for c in venta_repository.listar_comprobantes(sesion, PENDIENTE, limite)]
    return [enviar(sesion, id_comprobante) for id_comprobante in ids]
