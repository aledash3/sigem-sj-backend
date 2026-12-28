import pytest

from tests.apoyo_ventas import abrir_turno, crear_producto, poner_stock


@pytest.fixture(autouse=True)
async def turno(cliente, cajero):
    """Caja (#5) exige un turno abierto del cajero; es el turno 1 de cada prueba."""
    return await abrir_turno(cliente, cajero)


@pytest.fixture
async def queso(cliente, admin, motor):
    """$6,70 finales con IVA 15 % (precio de la ficha) y 10 unidades."""
    producto = await crear_producto(cliente, admin, "Q01", "6.70", "15", "Queso")
    poner_stock(motor, producto["id"], 10)
    return producto
