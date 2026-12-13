from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.controllers import (
    caja_controller,
    categoria_controller,
    cliente_controller,
    compra_controller,
    comprobante_controller,
    inventario_controller,
    parametro_controller,
    pedido_controller,
    producto_controller,
    promocion_controller,
    proveedor_controller,
    reporte_controller,
    sesion_controller,
    usuario_controller,
    venta_controller,
)
from app.database import obtener_motor
from app.esquema import preparar_base_datos
from app.services.errores import ErrorNegocio


@asynccontextmanager
async def ciclo_de_vida(app: FastAPI):
    motor = obtener_motor()
    preparar_base_datos(motor)
    try:
        yield
    finally:
        motor.dispose()


app = FastAPI(
    title="SIGEM-SJ",
    description="API del Sistema de Gestión del Minimarket San José.",
    version="0.1.0",
    lifespan=ciclo_de_vida,
)
for controlador in (
    sesion_controller,
    usuario_controller,
    categoria_controller,
    producto_controller,
    parametro_controller,
    proveedor_controller,
    pedido_controller,
    cliente_controller,
    compra_controller,
    inventario_controller,
    caja_controller,
    reporte_controller,
    venta_controller,
    promocion_controller,
    comprobante_controller,
):
    app.include_router(controlador.router)


@app.exception_handler(ErrorNegocio)
async def error_de_negocio(request: Request, error: ErrorNegocio):
    return JSONResponse(status_code=error.codigo_http, content={"detail": str(error)})


@app.exception_handler(RequestValidationError)
async def datos_invalidos(request: Request, error: RequestValidationError):
    fallo = error.errors()[0]
    campo = fallo["loc"][-1]
    mensajes = {
        "missing": "Campo obligatorio",
        "string_too_short": "El texto no puede estar vacío",
        "string_too_long": "El texto supera la longitud permitida",
        "extra_forbidden": "Campo no permitido",
        "string_type": "Se esperaba texto",
        "string_pattern_mismatch": "Formato inválido",
        "greater_than_equal": "No puede ser negativo",
        "less_than_equal": "Supera el valor máximo permitido",
        "decimal_max_places": "Demasiados decimales",
        "too_short": "Debe incluir al menos un elemento",
    }
    regla_propia = fallo.get("ctx", {}).get("error")
    if isinstance(regla_propia, ValueError):
        # Reglas propias (por ejemplo, el catálogo de parámetros): su mensaje ya nombra el campo
        return JSONResponse(status_code=422, content={"detail": str(regla_propia)})
    if fallo["type"] != "missing" and fallo.get("input", "") is None:
        mensaje = "No puede ser nulo"
    else:
        mensaje = mensajes.get(fallo["type"], "Valor inválido")
    return JSONResponse(status_code=422, content={"detail": f"{campo}: {mensaje}"})


@app.get("/", tags=["Sistema"], summary="Consultar el estado de la API")
def consultar_estado() -> dict[str, str]:
    """Comprueba que la API responde. Esta ruta es pública y no consulta la base de datos."""
    return {"sistema": "SIGEM-SJ", "estado": "en ejecución"}
