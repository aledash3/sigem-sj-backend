"""Pruebas unitarias aisladas de Ventas (#4): venta_service y venta_integraciones.

Sin base de datos: la sesión es un MagicMock y los repositorios e integraciones se reemplazan con
``unittest.mock.patch``. Como ``transaccion`` llama a ``commit`` o ``rollback`` sobre la sesión,
cada prueba de error comprueba además que no se confirmó nada.
"""

from datetime import datetime
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import MagicMock, call, patch

import pytest
from sqlalchemy.dialects import postgresql
from sqlalchemy.exc import IntegrityError

from app.models.venta import ZONA_ECUADOR
from app.schemas.venta_schema import CarritoEntrada, VentaEntrada
from app.services import venta_integraciones, venta_service
from app.services.errores import Conflicto, ErrorNegocio, NoEncontrado
from app.services.sri import Comprador

SERVICIO = "app.services.venta_service"
INTEGRACIONES = "app.services.venta_service.integraciones"
COMPRADOR = {"identificacion": "1710034065", "razon_social": "Ana Pérez", "correo": "ana@example.org"}


def _producto(id_producto=1, nombre="Queso", precio="6.70", tarifa="15", activo=True, categoria=3):
    return SimpleNamespace(id=id_producto, nombre=nombre, precio_venta=Decimal(precio),
                           costo_unitario=Decimal("4.00"), tarifa_iva=Decimal(tarifa),
                           activo=activo, id_categoria=categoria)


def _cajero(id_usuario=2):
    return SimpleNamespace(id=id_usuario, rol=SimpleNamespace(nombre="CAJERO"))


def _entrada(**cambios) -> VentaEntrada:
    datos = {"id_origen": "caja01-0001", "id_turno": 1, "medio_pago": "EFECTIVO",
             "monto_recibido": "20.00", "detalles": [{"id_producto": 1, "cantidad": 2}]}
    datos.update(cambios)
    return VentaEntrada(**datos)


def _venta_guardada(**cambios):
    """Venta ya registrada, como la devolvería el repositorio."""
    datos = {"id": 7, "id_turno": 1, "medio_pago": "EFECTIVO", "id_cliente": None, "referencia_pago": None,
             "tipo_comprobante": "TICKET", "monto_recibido": Decimal("20.00"), "comprobante": None,
             "detalles": [SimpleNamespace(id_producto=1, cantidad=Decimal("2.000"))]}
    datos.update(cambios)
    return SimpleNamespace(**datos)


# --- Funciones auxiliares ----------------------------------------------------------------------

def test_agrupar_suma_lineas_repetidas_y_conserva_el_orden():
    carrito = CarritoEntrada(detalles=[{"id_producto": 5, "cantidad": 1}, {"id_producto": 2, "cantidad": 3},
                                       {"id_producto": 5, "cantidad": "0.5"}])
    assert venta_service._agrupar(carrito.detalles) == {5: Decimal("1.5"), 2: Decimal(3)}
    assert list(venta_service._agrupar(carrito.detalles)) == [5, 2]


def test_cargar_productos_inexistente_o_desactivado():
    sesion = MagicMock()
    with patch(f"{SERVICIO}.producto_repository.buscar_por_id", return_value=None), \
            pytest.raises(NoEncontrado, match="El producto 9 no existe"):
        venta_service._cargar_productos(sesion, [9], bloquear=False)
    with patch(f"{SERVICIO}.producto_repository.buscar_por_id", return_value=_producto(activo=False)), \
            pytest.raises(ErrorNegocio, match="Queso está desactivado"):
        venta_service._cargar_productos(sesion, [1], bloquear=False)


def test_cargar_productos_con_bloqueo_usa_la_integracion_y_no_el_repositorio():
    sesion, producto = MagicMock(), _producto()
    with patch(f"{INTEGRACIONES}.bloquear_productos", return_value={1: producto}) as bloquear, \
            patch(f"{SERVICIO}.producto_repository.buscar_por_id") as buscar:
        assert venta_service._cargar_productos(sesion, [1], bloquear=True) == {1: producto}
    bloquear.assert_called_once_with(sesion, [1])
    buscar.assert_not_called()


def test_cotizar_aplica_la_promocion_y_separa_el_iva():
    sesion = MagicMock()
    promocion = SimpleNamespace(id=4, porcentaje=Decimal(10))
    with patch(f"{SERVICIO}.producto_repository.buscar_por_id", return_value=_producto()), \
            patch(f"{SERVICIO}.promocion_service.mejor_descuento", return_value={1: promocion}):
        cotizacion = venta_service.cotizar(sesion, CarritoEntrada(detalles=[{"id_producto": 1, "cantidad": 2}]))
    assert cotizacion.descuento == Decimal("1.34")
    assert cotizacion.total == Decimal("12.06")
    assert cotizacion.subtotal_gravado == Decimal("10.49")
    assert cotizacion.iva == Decimal("1.57")
    assert cotizacion.detalles[0].id_promocion == 4
    sesion.commit.assert_not_called()  # cotizar no guarda nada


def test_comprador_desde_la_venta_o_desde_clientes():
    sesion = MagicMock()
    comprador = venta_service._comprador(sesion, _entrada(solicita_factura=True, cliente_factura=COMPRADOR))
    assert comprador == Comprador(**COMPRADOR)

    with patch(f"{INTEGRACIONES}.datos_facturacion", return_value=Comprador(**COMPRADOR)) as datos:
        venta_service._comprador(sesion, _entrada(solicita_factura=True, id_cliente=8))
    datos.assert_called_once_with(sesion, 8)


@pytest.mark.parametrize("comprador, mensaje", [
    (None, "indique id_cliente o cliente_factura"),
    (Comprador("1712345678", "Ana", "ana@example.org"), "cédula de 10 dígitos o un RUC"),
    (Comprador("1710034065", "Ana", None), "correo: es obligatorio"),
])
def test_comprador_invalido(comprador, mensaje):
    entrada = _entrada(solicita_factura=True, id_cliente=8 if comprador else None)
    with patch(f"{INTEGRACIONES}.datos_facturacion", return_value=comprador), \
            pytest.raises(ErrorNegocio, match=mensaje):
        venta_service._comprador(MagicMock(), entrada)


# --- Idempotencia (DA-01) ----------------------------------------------------------------------

def test_misma_venta_cuando_todo_coincide():
    assert venta_service._misma_venta(_venta_guardada(), _entrada()) is True


@pytest.mark.parametrize("cambio", [
    {"id_turno": 2},
    {"monto_recibido": "25.00"},
    {"detalles": [{"id_producto": 1, "cantidad": 3}]},
    {"medio_pago": "QR", "monto_recibido": None, "referencia_pago": "QR-1", "pago_verificado": True},
    {"solicita_factura": True, "cliente_factura": COMPRADOR},
])
def test_misma_venta_detecta_cualquier_cambio(cambio):
    assert venta_service._misma_venta(_venta_guardada(), _entrada(**cambio)) is False


def test_misma_venta_compara_los_datos_de_facturacion():
    comprobante = SimpleNamespace(identificacion_comprador="1710034065", razon_social_comprador="Ana Pérez",
                                  correo_comprador="ana@example.org")
    guardada = _venta_guardada(tipo_comprobante="FACTURA", comprobante=comprobante)
    assert venta_service._misma_venta(guardada, _entrada(solicita_factura=True, cliente_factura=COMPRADOR))
    otro = {**COMPRADOR, "razon_social": "Otra persona"}
    assert not venta_service._misma_venta(guardada, _entrada(solicita_factura=True, cliente_factura=otro))


def test_reenvio_identico_devuelve_la_original_sin_tocar_nada():
    sesion, guardada = MagicMock(), _venta_guardada()
    with patch(f"{SERVICIO}.venta_repository.buscar_por_origen", return_value=guardada), \
            patch(f"{INTEGRACIONES}.validar_turno") as validar:
        assert venta_service.registrar(sesion, _entrada(), _cajero()) == (guardada, False)
    validar.assert_not_called()
    sesion.commit.assert_not_called()


def test_reenvio_con_otro_contenido_es_conflicto():
    with patch(f"{SERVICIO}.venta_repository.buscar_por_origen", return_value=_venta_guardada()), \
            pytest.raises(Conflicto, match="otro contenido"):
        venta_service.registrar(MagicMock(), _entrada(monto_recibido="50.00"), _cajero())


# --- Registro de la venta ----------------------------------------------------------------------

@pytest.fixture
def entorno():
    """Reemplaza repositorios, integraciones y servicios usados por registrar()."""
    producto = _producto()
    guardadas = []

    def guardar(sesion, venta):
        venta.id = 7
        guardadas.append(venta)

    with patch(f"{SERVICIO}.venta_repository") as repositorio, \
            patch(f"{SERVICIO}.integraciones") as integraciones, \
            patch(f"{SERVICIO}.promocion_service.mejor_descuento", return_value={}), \
            patch(f"{SERVICIO}.cliente_service") as clientes, \
            patch(f"{SERVICIO}.comprobante_service") as comprobantes:
        repositorio.buscar_por_origen.return_value = None
        repositorio.guardar.side_effect = guardar
        repositorio.buscar_por_id.return_value = SimpleNamespace(id=7, comprobante=None)
        integraciones.bloquear_productos.return_value = {1: producto}
        yield SimpleNamespace(repositorio=repositorio, integraciones=integraciones, clientes=clientes,
                              comprobantes=comprobantes, producto=producto, guardadas=guardadas)


def test_registrar_en_efectivo_calcula_vuelto_descuenta_stock_y_registra_en_caja(entorno):
    sesion, cajero = MagicMock(), _cajero()
    venta, creada = venta_service.registrar(sesion, _entrada(), cajero)

    assert creada is True and venta.id == 7
    guardada = entorno.guardadas[0]
    assert (guardada.total, guardada.vuelto, guardada.iva) == (Decimal("13.40"), Decimal("6.60"), Decimal("1.75"))
    assert guardada.subtotal == Decimal("11.65") and guardada.tipo_comprobante == "TICKET"
    assert guardada.id_usuario == cajero.id and guardada.fecha_hora.tzinfo == ZONA_ECUADOR
    assert [d.cantidad for d in guardada.detalles] == [Decimal(2)]

    integraciones = entorno.integraciones
    integraciones.descontar_stock.assert_called_once_with(sesion, entorno.producto, Decimal(2), 7, cajero)
    integraciones.registrar_cobro_caja.assert_called_once_with(sesion, 1, cajero, 7, Decimal("13.40"), "EFECTIVO")
    integraciones.registrar_fiado.assert_not_called()
    sesion.commit.assert_called_once()
    sesion.rollback.assert_not_called()


def test_registrar_valida_el_turno_antes_de_bloquear_productos(entorno):
    """DA-02: orden único de bloqueos (turno → productos)."""
    venta_service.registrar(MagicMock(), _entrada(), _cajero())
    nombres = [nombre for nombre, *_ in entorno.integraciones.mock_calls]
    assert nombres.index("validar_turno") < nombres.index("bloquear_productos") < nombres.index("descontar_stock")


def test_registrar_con_pago_insuficiente_no_guarda_ni_descuenta(entorno):
    sesion = MagicMock()
    with pytest.raises(ErrorNegocio, match="no cubre el total"):
        venta_service.registrar(sesion, _entrada(monto_recibido="10.00"), _cajero())
    entorno.repositorio.guardar.assert_not_called()
    entorno.integraciones.descontar_stock.assert_not_called()
    sesion.rollback.assert_called_once()
    sesion.commit.assert_not_called()


def test_registrar_a_fiado_valida_el_credito_y_registra_la_deuda(entorno):
    sesion, cajero = MagicMock(), _cajero()
    venta_service.registrar(sesion, _entrada(medio_pago="FIADO", monto_recibido=None, id_cliente=5), cajero)
    entorno.clientes.validar_venta.assert_called_once_with(sesion, 5, True)
    entorno.integraciones.registrar_fiado.assert_called_once_with(sesion, 5, 7, Decimal("13.40"), cajero)
    guardada = entorno.guardadas[0]
    assert (guardada.monto_recibido, guardada.vuelto) == (Decimal("13.40"), Decimal("0.00"))


def test_si_falla_el_fiado_se_revierte_toda_la_venta(entorno):
    sesion = MagicMock()
    entorno.integraciones.registrar_fiado.side_effect = Conflicto("Crédito insuficiente.")
    with pytest.raises(Conflicto, match="Crédito insuficiente"):
        venta_service.registrar(sesion, _entrada(medio_pago="FIADO", monto_recibido=None, id_cliente=5), _cajero())
    sesion.rollback.assert_called_once()
    sesion.commit.assert_not_called()


def test_registrar_con_factura_crea_el_comprobante_y_lo_envia_despues_del_cobro(entorno):
    sesion = MagicMock()
    # Un solo registro de eventos para comparar el commit con el envío al SRI.
    orden = MagicMock()
    orden.attach_mock(sesion.commit, "commit")
    orden.attach_mock(entorno.comprobantes.enviar, "enviar")
    con_comprobante = SimpleNamespace(id=7, comprobante=SimpleNamespace(id=30))
    entorno.repositorio.buscar_por_id.return_value = con_comprobante
    venta_service.registrar(sesion, _entrada(solicita_factura=True, cliente_factura=COMPRADOR), _cajero())

    guardada = entorno.guardadas[0]
    assert guardada.tipo_comprobante == "FACTURA"
    entorno.comprobantes.crear_para_venta.assert_called_once_with(sesion, guardada, Comprador(**COMPRADOR))
    entorno.comprobantes.enviar.assert_called_once_with(sesion, 30)
    # DA-05: el envío al SRI ocurre después de confirmar el cobro. Si se enviara dentro de la
    # transacción y luego fallara el commit, saldría una factura de una venta revertida.
    assert orden.mock_calls == [call.commit(), call.enviar(sesion, 30)]


def test_envio_simultaneo_del_mismo_id_origen_devuelve_la_venta_ganadora(entorno):
    original = _venta_guardada()
    entorno.repositorio.buscar_por_origen.side_effect = [None, original]
    entorno.repositorio.guardar.side_effect = IntegrityError("INSERT", {}, Exception("venta.id_origen duplicado"))
    assert venta_service.registrar(MagicMock(), _entrada(), _cajero()) == (original, False)


def test_otro_error_de_integridad_no_se_oculta(entorno):
    entorno.repositorio.guardar.side_effect = IntegrityError("INSERT", {}, Exception("fk_producto"))
    with pytest.raises(IntegrityError):
        venta_service.registrar(MagicMock(), _entrada(), _cajero())


def test_obtener_y_listar():
    sesion = MagicMock()
    with patch(f"{SERVICIO}.venta_repository") as repositorio:
        repositorio.buscar_por_id.return_value = None
        with pytest.raises(NoEncontrado, match="La venta no existe"):
            venta_service.obtener(sesion, 99)
        repositorio.listar.return_value = ["v"]
        assert venta_service.listar(sesion, None, None, 1, "ANULADA", 10) == ["v"]
        repositorio.listar.assert_called_once_with(sesion, None, None, 1, "ANULADA", 10)


# --- Anulación (RF-VEN-12/13) ------------------------------------------------------------------

def _venta_para_anular(medio="EFECTIVO", estado="CONFIRMADA", comprobante=None):
    return SimpleNamespace(id=7, id_turno=1, medio_pago=medio, estado=estado, total=Decimal("26.80"),
                           comprobante=comprobante, motivo_anulacion=None, id_usuario_anulacion=None,
                           fecha_anulacion=None,
                           detalles=[SimpleNamespace(id_producto=2, cantidad=Decimal(1)),
                                     SimpleNamespace(id_producto=1, cantidad=Decimal(3))])


@pytest.fixture
def anulacion():
    with patch(f"{SERVICIO}.venta_repository") as repositorio, \
            patch(f"{SERVICIO}.integraciones") as integraciones, \
            patch(f"{SERVICIO}.bitacora_service") as bitacora:
        integraciones.bloquear_productos.side_effect = lambda s, ids: {i: _producto(i) for i in ids}
        integraciones.revertir_cobro_caja.return_value = True
        yield SimpleNamespace(repositorio=repositorio, integraciones=integraciones, bitacora=bitacora)


def test_anular_repone_stock_devuelve_efectivo_y_deja_bitacora(anulacion):
    sesion, administrador = MagicMock(), _cajero(id_usuario=1)
    comprobante = SimpleNamespace(estado="PENDIENTE")
    venta = _venta_para_anular(comprobante=comprobante)
    anulacion.repositorio.buscar_por_id.return_value = venta

    venta_service.anular(sesion, 7, "Devolución del cliente", administrador)

    assert venta.estado == "ANULADA" and venta.motivo_anulacion == "Devolución del cliente"
    assert venta.id_usuario_anulacion == 1 and isinstance(venta.fecha_anulacion, datetime)
    assert comprobante.estado == "ANULADO"  # aún no se había enviado al SRI
    anulacion.repositorio.buscar_por_id.assert_any_call(sesion, 7, bloquear=True)
    anulacion.integraciones.bloquear_productos.assert_called_once_with(sesion, [1, 2])  # en orden de ID
    restituidos = anulacion.integraciones.restituir_stock.call_args_list
    assert [(c.args[1].id, c.args[2]) for c in restituidos] == [(2, Decimal(1)), (1, Decimal(3))]
    anulacion.integraciones.revertir_fiado.assert_not_called()
    _, args, _ = anulacion.bitacora.registrar.mock_calls[0]
    assert args[2:4] == ("venta", "ANULAR") and args[5]["egreso_en_caja"] is True
    sesion.commit.assert_called_once()


def test_anular_bloquea_el_turno_antes_que_los_productos(anulacion):
    """DA-02: el interbloqueo 40P01 aparecía cuando la anulación invertía este orden."""
    anulacion.repositorio.buscar_por_id.return_value = _venta_para_anular()
    venta_service.anular(MagicMock(), 7, "Devolución", _cajero(1))
    nombres = [nombre for nombre, *_ in anulacion.integraciones.mock_calls]
    assert nombres.index("revertir_cobro_caja") < nombres.index("bloquear_productos")


def test_anular_fiado_revierte_la_deuda_y_conserva_una_factura_autorizada(anulacion):
    autorizada = SimpleNamespace(estado="AUTORIZADO")
    anulacion.repositorio.buscar_por_id.return_value = _venta_para_anular("FIADO", comprobante=autorizada)
    sesion, administrador = MagicMock(), _cajero(1)
    venta_service.anular(sesion, 7, "Devolución", administrador)
    anulacion.integraciones.revertir_fiado.assert_called_once_with(sesion, 7, administrador)
    assert autorizada.estado == "AUTORIZADO"  # una factura autorizada requiere nota de crédito


@pytest.mark.parametrize("venta, error", [(None, NoEncontrado), (_venta_para_anular(estado="ANULADA"), Conflicto)])
def test_anular_inexistente_o_ya_anulada_no_repone_nada(anulacion, venta, error):
    sesion = MagicMock()
    anulacion.repositorio.buscar_por_id.return_value = venta
    with pytest.raises(error):
        venta_service.anular(sesion, 7, "Devolución", _cajero(1))
    anulacion.integraciones.restituir_stock.assert_not_called()
    anulacion.bitacora.registrar.assert_not_called()
    sesion.rollback.assert_called_once()


# --- Totales y ticket --------------------------------------------------------------------------

def test_totales_turno_separa_anuladas_y_suma_por_medio_de_pago():
    filas = [("CONFIRMADA", "EFECTIVO", 2, Decimal("20.10")), ("CONFIRMADA", "QR", 1, 6.7),
             ("ANULADA", "EFECTIVO", 1, Decimal("13.40")), ("CONFIRMADA", "FIADO", 1, None)]
    with patch(f"{SERVICIO}.venta_repository.totales_por_turno", return_value=filas):
        totales = venta_service.totales_turno(MagicMock(), 1)
    assert totales.por_medio_pago == {"EFECTIVO": Decimal("20.10"), "TRANSFERENCIA": Decimal("0.00"),
                                      "QR": Decimal("6.70"), "FIADO": Decimal("0.00")}
    assert (totales.ventas_confirmadas, totales.total) == (4, Decimal("26.80"))
    assert (totales.ventas_anuladas, totales.total_anulado) == (1, Decimal("13.40"))


def test_ticket_de_40_columnas_con_descuento_factura_y_anulacion():
    venta = SimpleNamespace(
        id=7, estado="ANULADA", fecha_hora=datetime(2026, 12, 12, 19, 36, tzinfo=ZONA_ECUADOR),
        detalles=[SimpleNamespace(nombre_producto="Queso", cantidad=Decimal("2.000"), precio_unitario=Decimal("6.70"),
                                  total=Decimal("12.06"), descuento=Decimal("1.34"))],
        subtotal_iva_0=Decimal("0.00"), subtotal_gravado=Decimal("10.49"), iva=Decimal("1.57"),
        total=Decimal("12.06"), medio_pago="EFECTIVO", monto_recibido=Decimal("20.00"), vuelto=Decimal("7.94"),
        comprobante=SimpleNamespace(numero="001-001-000000025"),
    )
    with patch(f"{SERVICIO}.venta_repository.buscar_por_id", return_value=venta):
        lineas = venta_service.ticket(MagicMock(), 7).splitlines()
    assert all(len(linea) <= 40 for linea in lineas)
    assert "12/12/2026 19:36" in lineas[2]
    assert "  2 x 6.70" in lineas[5] and lineas[5].endswith("12.06")
    assert lineas[6].startswith("  Descuento") and lineas[6].endswith("-1.34")
    assert any(linea.startswith("TOTAL") and linea.endswith("12.06") for linea in lineas)
    assert any(linea.startswith("Vuelto") and linea.endswith("7.94") for linea in lineas)
    assert "Factura 001-001-000000025" in "\n".join(lineas)
    assert "*** VENTA ANULADA ***" in "\n".join(lineas)


# --- venta_integraciones -----------------------------------------------------------------------

MODULO = "app.services.venta_integraciones"


def test_validar_turno_exige_escritura_en_caja():
    sesion, cajero = MagicMock(), _cajero()
    with patch(f"{MODULO}.caja_service._turno") as turno:
        venta_integraciones.validar_turno(sesion, 3, cajero)
    turno.assert_called_once_with(sesion, 3, cajero, escribir=True)


@pytest.mark.parametrize("monto, llamadas", [(Decimal("0.00"), 0), (Decimal("13.40"), 1)])
def test_registrar_cobro_caja_omite_las_ventas_de_total_cero(monto, llamadas):
    sesion, cajero = MagicMock(), _cajero()
    with patch(f"{MODULO}.caja_service.registrar_venta") as registrar:
        venta_integraciones.registrar_cobro_caja(sesion, 1, cajero, 7, monto, "EFECTIVO")
    if llamadas:
        # El importe exacto: contar llamadas dejaría pasar $14,40 en vez de $13,40.
        registrar.assert_called_once_with(sesion, 1, cajero, 7, monto, "EFECTIVO")
    else:
        registrar.assert_not_called()


def test_revertir_cobro_caja_segun_el_medio_de_pago():
    sesion, usuario = MagicMock(), _cajero(1)
    with patch(f"{MODULO}.caja_service.registrar_anulacion_venta", return_value=True) as anular, \
            patch(f"{MODULO}.turno_caja_repository.buscar") as buscar_turno:
        efectivo = SimpleNamespace(id=7, id_turno=1, medio_pago="EFECTIVO", total=Decimal("13.40"))
        assert venta_integraciones.revertir_cobro_caja(sesion, efectivo, usuario) is True
        anular.assert_called_once_with(sesion, 1, usuario, 7, Decimal("13.40"))

        qr = SimpleNamespace(id=8, id_turno=1, medio_pago="QR", total=Decimal(5))
        cero = SimpleNamespace(id=9, id_turno=1, medio_pago="EFECTIVO", total=Decimal(0))
        assert venta_integraciones.revertir_cobro_caja(sesion, qr, usuario) is False
        assert venta_integraciones.revertir_cobro_caja(sesion, cero, usuario) is False

        fiado = SimpleNamespace(id=10, id_turno=4, medio_pago="FIADO", total=Decimal(5))
        assert venta_integraciones.revertir_cobro_caja(sesion, fiado, usuario) is False
        buscar_turno.assert_called_once_with(sesion, 4, bloquear=True)  # serializa con el cierre
    assert anular.call_count == 1


def test_bloquear_productos_usa_for_update_ordenado_por_id():
    sesion = MagicMock()
    sesion.scalars.return_value = [_producto(1), _producto(3)]
    assert list(venta_integraciones.bloquear_productos(sesion, [3, 1])) == [1, 3]
    consulta = sesion.scalars.call_args.args[0]
    sql = str(consulta.compile(dialect=postgresql.dialect())).upper()
    assert "ORDER BY PRODUCTO.ID" in sql and "FOR UPDATE OF PRODUCTO" in sql


def test_stock_se_delega_a_inventario_con_la_referencia_de_la_venta():
    sesion, usuario, producto = MagicMock(), _cajero(), _producto(5)
    with patch(f"{MODULO}.inventario_service") as inventario:
        venta_integraciones.descontar_stock(sesion, producto, Decimal(2), 7, usuario)
        venta_integraciones.restituir_stock(sesion, producto, Decimal(2), 7, usuario)
    assert inventario.mock_calls == [
        call.consumir(sesion, 5, Decimal(2), usuario, referencia="VENTA-7"),
        call.reintegrar(sesion, 5, Decimal(2), usuario, referencia="VENTA-7"),
    ]
