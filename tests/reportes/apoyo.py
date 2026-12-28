RUTA = "/api/reportes/"
FECHAS = {"desde": "2026-12-12", "hasta": "2026-12-12"}
FILTROS = {
    "diario": {"dia": "2026-12-12"},
    "inventario": {},
    "sin-movimiento": {"dias": 15, "dia": "2026-12-12"},
    "ventas": FECHAS,
    "horarios": FECHAS,
    "cierres": FECHAS,
    "clientes-frecuentes": {**FECHAS, "minimo_visitas": 1},
    "mensual": {"anio": 2026, "mes": 12},
}


async def informe(cliente, admin, nombre, **opciones):
    respuesta = await cliente.get(RUTA + nombre, headers=admin, params=FILTROS[nombre] | opciones)
    assert respuesta.status_code == 200, respuesta.text
    return respuesta.json()
