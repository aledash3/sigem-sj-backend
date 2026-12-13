from pydantic import BaseModel


class ErrorRespuesta(BaseModel):
    detail: str


def errores(**descripciones: str) -> dict:
    """Documenta en Swagger los errores de una ruta: errores(e403="...", e404="...")."""
    return {int(codigo[1:]): {"model": ErrorRespuesta, "description": texto} for codigo, texto in descripciones.items()}
