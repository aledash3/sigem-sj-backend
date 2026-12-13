"""Factura electrónica (ficha 03): el cobro no depende de la conexión con el SRI."""

from decimal import Decimal
from xml.etree import ElementTree as ET

import pytest

from app.services import sri
from tests.apoyo_ventas import RUTA, abrir_turno, crear_producto, poner_stock, venta

pytestmark = pytest.mark.anyio
COMPRADOR = {"identificacion": "1710034065", "razon_social": "Cliente de Prueba", "correo": "cliente@example.org"}


@pytest.fixture(autouse=True)
async def turno(cliente, cajero):
    return await abrir_turno(cliente, cajero)


@pytest.fixture
async def queso(cliente, admin, motor):
    producto = await crear_producto(cliente, admin, "Q01", "6.70", "15", "Queso")
    poner_stock(motor, producto["id"], 10)
    return producto


@pytest.fixture
async def negocio(cliente, admin):
    await cliente.patch("/api/parametros", headers=admin, json={"parametros": [
        {"clave": "ruc", "valor": "1790012345001"},
        {"clave": "razon_social", "valor": "Minimarket San José"},
        {"clave": "direccion", "valor": "Quito"},
    ]})


def factura(id_origen: str, id_producto: int):
    return venta(id_origen, [(id_producto, 2)], solicita_factura=True, cliente_factura=COMPRADOR)


async def test_factura_autorizada_en_simulacion(cliente, cajero, negocio, queso):
    respuesta = await cliente.post(RUTA, headers=cajero, json=factura("fa-1", queso["id"]))
    assert respuesta.status_code == 201, respuesta.text
    cuerpo = respuesta.json()
    assert cuerpo["tipo_comprobante"] == "FACTURA"
    comprobante = cuerpo["comprobante"]
    assert comprobante["estado"] == "AUTORIZADO" and comprobante["simulado"] is True
    assert comprobante["numero"] == "001-001-000000001"
    assert len(comprobante["clave_acceso"]) == 49

    respuesta_xml = await cliente.get(f"/api/comprobantes/{comprobante['id']}/xml", headers=cajero)
    assert respuesta_xml.headers["content-type"].startswith("application/xml")
    raiz = ET.fromstring(respuesta_xml.text)
    assert raiz.findtext("infoTributaria/claveAcceso") == comprobante["clave_acceso"]
    assert raiz.findtext("infoFactura/identificacionComprador") == "1710034065"
    assert raiz.findtext("infoFactura/tipoIdentificacionComprador") == "05"
    assert Decimal(raiz.findtext("infoFactura/importeTotal")) == Decimal("13.40")
    assert raiz.findtext("infoFactura/totalConImpuestos/totalImpuesto/codigoPorcentaje") == "4"

    segunda = (await cliente.post(RUTA, headers=cajero, json=factura("fa-2", queso["id"]))).json()
    assert segunda["comprobante"]["numero"] == "001-001-000000002"


async def test_sri_sin_conexion_deja_pendiente_y_reintenta_con_el_mismo_comprobante(
        cliente, cajero, negocio, queso, monkeypatch):
    def sin_conexion(clave, xml):
        raise sri.SinConexionSRI("Tiempo de espera agotado")

    monkeypatch.setattr(sri, "enviar", sin_conexion)
    respuesta = await cliente.post(RUTA, headers=cajero, json=factura("fp-1", queso["id"]))
    assert respuesta.status_code == 201  # el cobro se confirma igual
    pendiente = respuesta.json()["comprobante"]
    assert pendiente["estado"] == "PENDIENTE"

    lista = (await cliente.get("/api/comprobantes?estado=PENDIENTE", headers=cajero)).json()
    assert lista[0]["intentos"] == 1 and lista[0]["ultimo_error"] == "Tiempo de espera agotado"

    monkeypatch.undo()
    reintento = (await cliente.post(f"/api/comprobantes/{pendiente['id']}/envio", headers=cajero)).json()
    assert reintento["estado"] == "AUTORIZADO"
    assert reintento["clave_acceso"] == pendiente["clave_acceso"]
    assert reintento["numero"] == pendiente["numero"] and reintento["intentos"] == 2
    assert (await cliente.post(f"/api/comprobantes/{pendiente['id']}/envio", headers=cajero)).status_code == 409


async def test_reintento_en_lote_y_rechazo(cliente, cajero, negocio, queso, monkeypatch):
    monkeypatch.setattr(sri, "enviar", lambda c, x: (_ for _ in ()).throw(sri.SinConexionSRI()))
    await cliente.post(RUTA, headers=cajero, json=factura("fl-1", queso["id"]))
    monkeypatch.setattr(sri, "enviar", lambda c, x: sri.ResultadoSRI(False, None, None, "RUC no válido", False))
    procesados = (await cliente.post("/api/comprobantes/pendientes/envio", headers=cajero)).json()
    assert [c["estado"] for c in procesados] == ["RECHAZADO"]
    assert procesados[0]["ultimo_error"] == "RUC no válido"


async def test_anular_venta_con_factura_pendiente(cliente, admin, cajero, negocio, queso, monkeypatch):
    monkeypatch.setattr(sri, "enviar", lambda c, x: (_ for _ in ()).throw(sri.SinConexionSRI()))
    creada = (await cliente.post(RUTA, headers=cajero, json=factura("fn-1", queso["id"]))).json()
    await cliente.post(f"{RUTA}/{creada['id']}/anulacion", headers=admin, json={"motivo": "Cliente desistió"})
    assert (await cliente.get(f"/api/comprobantes/{creada['comprobante']['id']}", headers=cajero)).json()[
        "estado"] == "ANULADO"


async def test_factura_sin_datos_del_negocio_o_del_cliente(cliente, cajero, motor, queso):
    sin_negocio = await cliente.post(RUTA, headers=cajero, json=factura("fx-1", queso["id"]))
    assert sin_negocio.status_code == 422 and "ruc" in sin_negocio.json()["detail"]
    sin_cliente = venta("fx-2", [(queso["id"], 1)], solicita_factura=True)
    assert (await cliente.post(RUTA, headers=cajero, json=sin_cliente)).status_code == 422
    provisional = venta("fx-3", [(queso["id"], 1)], solicita_factura=True, id_cliente=5)
    assert (await cliente.post(RUTA, headers=cajero, json=provisional)).status_code == 404
    assert (await cliente.get(RUTA, headers=cajero)).json() == []


async def test_comprobante_inexistente(cliente, cajero):
    assert (await cliente.get("/api/comprobantes/9", headers=cajero)).status_code == 404
    assert (await cliente.post("/api/comprobantes/9/envio", headers=cajero)).status_code == 404


# --- Revisión del PR: RN-VEN-03 y RF-VEN-10 ----------------------------------------------------

@pytest.mark.parametrize("cambio", [
    {"identificacion": "1712345678"},       # dígito verificador incorrecto
    {"identificacion": "9912345678"},       # provincia inexistente
    {"identificacion": "1710034065000"},    # RUC con establecimiento 000
    {"identificacion": "ABC1234567"},
    {"correo": None},
    {"correo": "sin-arroba"},
])
async def test_datos_de_facturacion_invalidos(cliente, cajero, negocio, queso, cambio):
    comprador = {k: v for k, v in {**COMPRADOR, **cambio}.items() if v is not None}
    datos = venta("fi-1", [(queso["id"], 1)], solicita_factura=True, cliente_factura=comprador)
    assert (await cliente.post(RUTA, headers=cajero, json=datos)).status_code == 422
    assert (await cliente.get(RUTA, headers=cajero)).json() == []


@pytest.mark.parametrize("identificacion, tipo", [("1710034065001", "04"), ("1790012345001", "04"),
                                                  ("0926687856", "05")])
async def test_ruc_y_cedula_validos(cliente, cajero, negocio, queso, identificacion, tipo):
    datos = venta("fi-2", [(queso["id"], 1)], solicita_factura=True,
                  cliente_factura={**COMPRADOR, "identificacion": identificacion})
    creada = (await cliente.post(RUTA, headers=cajero, json=datos)).json()
    xml = (await cliente.get(f"/api/comprobantes/{creada['comprobante']['id']}/xml", headers=cajero)).text
    assert ET.fromstring(xml).findtext("infoFactura/tipoIdentificacionComprador") == tipo


async def test_datos_de_clientes_tambien_se_validan(comprador, cliente, cajero, negocio, queso, monkeypatch):
    from app.services import venta_integraciones

    datos = venta("fi-3", [(queso["id"], 1)], solicita_factura=True, id_cliente=1)
    monkeypatch.setattr(venta_integraciones, "datos_facturacion",
                        lambda s, i: sri.Comprador("1712345678", "Cliente", "c@example.org"))
    assert (await cliente.post(RUTA, headers=cajero, json=datos)).status_code == 422
    monkeypatch.setattr(venta_integraciones, "datos_facturacion",
                        lambda s, i: sri.Comprador("1710034065", "Cliente", None))
    respuesta = await cliente.post(RUTA, headers=cajero, json=datos)
    assert respuesta.status_code == 422 and "correo" in respuesta.json()["detail"]


async def test_secuencial_es_el_siguiente_numero_de_configuracion(cliente, admin, cajero, negocio, queso):
    await cliente.patch("/api/parametros", headers=admin, json={"parametros": [
        {"clave": "secuencial_factura", "valor": "25"}, {"clave": "ambiente_sri", "valor": "2"}]})
    creada = (await cliente.post(RUTA, headers=cajero, json=factura("fs-1", queso["id"]))).json()
    assert creada["comprobante"]["numero"] == "001-001-000000025"
    assert creada["comprobante"]["clave_acceso"][23] == "2"  # ambiente de producción
    parametros = {p["clave"]: p["valor"] for p in (await cliente.get("/api/parametros", headers=admin)).json()}
    assert parametros["secuencial_factura"] == "26"


async def test_secuencial_inicia_en_uno_si_no_esta_configurado(cliente, admin, cajero, negocio, queso):
    creada = (await cliente.post(RUTA, headers=cajero, json=factura("fs-2", queso["id"]))).json()
    assert creada["comprobante"]["numero"] == "001-001-000000001"
    parametros = {p["clave"]: p["valor"] for p in (await cliente.get("/api/parametros", headers=admin)).json()}
    assert parametros["secuencial_factura"] == "2"
