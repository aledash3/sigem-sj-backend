from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.controllers import categoria_controller
from app.database import Base, obtener_motor


@asynccontextmanager
async def ciclo_de_vida(app: FastAPI):
    motor = obtener_motor()
    Base.metadata.create_all(motor)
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
app.include_router(categoria_controller.router)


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
    }
    mensaje = mensajes.get(fallo["type"], "Valor inválido")
    return JSONResponse(status_code=422, content={"detail": f"{campo}: {mensaje}"})


@app.get("/", tags=["Sistema"], summary="Consultar el estado de la API")
def consultar_estado() -> dict[str, str]:
    return {"sistema": "SIGEM-SJ", "estado": "en ejecución"}
