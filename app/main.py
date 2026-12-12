from contextlib import asynccontextmanager

from fastapi import FastAPI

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


@app.get("/", tags=["Sistema"], summary="Consultar el estado de la API")
def consultar_estado() -> dict[str, str]:
    return {"sistema": "SIGEM-SJ", "estado": "en ejecución"}
