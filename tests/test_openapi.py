import pytest

from app.main import app


def test_operaciones_documentadas_y_errores_json():
    contrato = app.openapi()
    modelo = contrato["components"]["schemas"]["ErrorRespuesta"]
    assert modelo["properties"]["detail"]["type"] == "string"
    for ruta, metodos in contrato["paths"].items():
        for metodo, operacion in metodos.items():
            assert operacion.get("description"), (metodo, ruta)
            respuestas = operacion["responses"]
            if operacion.get("security"):
                assert "401" in respuestas, (metodo, ruta)
            if operacion.get("parameters") or operacion.get("requestBody"):
                assert "422" in respuestas, (metodo, ruta)
            for codigo, respuesta in respuestas.items():
                if codigo.startswith("4"):
                    contenido = respuesta.get("content", {})
                    assert set(contenido) == {"application/json"}, (metodo, ruta, codigo)
                    assert contenido["application/json"]["schema"] == {
                        "$ref": "#/components/schemas/ErrorRespuesta"
                    }, (metodo, ruta, codigo)


@pytest.mark.parametrize(
    "ruta, metodo, codigo, tipo",
    [
        ("/api/inventario/etiquetas/pdf", "post", "201", "application/pdf"),
        ("/api/comprobantes/{id_comprobante}/xml", "get", "200", "application/xml"),
        ("/api/ventas/{id_venta}/ticket", "get", "200", "text/plain"),
    ],
)
def test_descargas_en_openapi(ruta, metodo, codigo, tipo):
    respuesta = app.openapi()["paths"][ruta][metodo]["responses"][codigo]
    assert set(respuesta["content"]) == {tipo}
    esquema = respuesta["content"][tipo]["schema"]
    assert esquema["type"] == "string"
    if tipo == "application/pdf":
        assert esquema["format"] == "binary"


@pytest.mark.anyio
async def test_errores_reales_de_sesion_y_validacion(cliente, admin):
    sin_sesion = await cliente.get("/api/categorias")
    id_invalido = await cliente.get("/api/productos/abc", headers=admin)
    ticket = await cliente.get("/api/ventas/abc/ticket", headers=admin)
    for respuesta, codigo in [(sin_sesion, 401), (id_invalido, 422), (ticket, 422)]:
        assert respuesta.status_code == codigo
        assert respuesta.headers["content-type"].startswith("application/json")
        assert isinstance(respuesta.json()["detail"], str)
