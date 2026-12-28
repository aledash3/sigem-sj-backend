"""Ventas, Clientes y Reportes deben atribuir la venta al mismo día comercial."""

from datetime import date, datetime
from decimal import Decimal

import pytest
from sqlalchemy.orm import Session

from app.models.venta import ZONA_ECUADOR
from app.repositories import cliente_repository, venta_repository
from app.services import reporte_service, venta_service
from tests.apoyo_ventas import RUTA, abrir_turno, crear_producto, poner_stock, venta


@pytest.mark.anyio
async def test_ventas_en_cambio_de_mes(cliente, admin, cajero, comprador, motor, monkeypatch):
    turno = await abrir_turno(cliente, cajero)
    producto = await crear_producto(cliente, admin, "MAR", "10.00")
    poner_stock(motor, producto["id"], 3)
    instantes = [
        datetime(2026, 1, 31, 23, 59, 59, tzinfo=ZONA_ECUADOR),
        datetime(2026, 2, 1, 0, 0, tzinfo=ZONA_ECUADOR),
        datetime(2026, 2, 1, 2, 30, tzinfo=ZONA_ECUADOR),
    ]
    for i, instante in enumerate(instantes):
        monkeypatch.setattr(venta_service, "ahora_ecuador", lambda fecha=instante: fecha)
        datos = venta(f"hora-{i}", [(producto["id"], 1)], id_turno=turno["id"], id_cliente=comprador["id"])
        respuesta = await cliente.post(RUTA, headers=cajero, json=datos)
        assert respuesta.status_code == 201, respuesta.text

    with Session(motor) as db:
        dia = date(2026, 2, 1)
        ventas = venta_repository.listar(db, dia, dia, None, None, 10)
        historial = db.scalars(cliente_repository.confirmadas(comprador["id"], dia, dia))
        assert sorted(v.id_origen for v in ventas) == ["hora-1", "hora-2"]
        assert {v.id for v in historial} == {v.id for v in ventas}
        assert reporte_service.diario(db, dia).totales["total"] == Decimal(20)
        assert reporte_service.mensual(db, 2026, 1).totales["total"] == Decimal(10)
        franjas = reporte_service.horarios(db, dia, dia).secciones["Franjas horarias"]
        assert [f["franja"] for f in franjas] == ["00:00 - 00:59", "02:00 - 02:59"]
        assert "01/02/2026 02:30" in venta_service.ticket(db, ventas[0].id)
