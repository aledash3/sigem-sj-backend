import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.bitacora_auditoria import BitacoraAuditoria
from app.models.usuario import Usuario
from app.repositories import bitacora_repository
from tests.conftest import ADMIN


@pytest.mark.anyio
async def test_listar_filtra_antes_de_limitar_y_ordena_por_id_descendente(motor, admin):
    with Session(motor) as sesion:
        usuario_id = sesion.scalar(select(Usuario.id).where(Usuario.correo == ADMIN["correo"]))
        ids = []
        for entidad in ["pedido_proveedor"] * 3 + ["cliente"]:
            evento = BitacoraAuditoria(id_usuario=usuario_id, entidad=entidad, accion="CREAR")
            bitacora_repository.agregar(sesion, evento)
            ids.append(evento.id)
        a, b, c, d = ids
        assert a < b < c < d

        pedidos = bitacora_repository.listar(sesion, "pedido_proveedor", 2)
        todos = bitacora_repository.listar(sesion, None, 2)
        assert [evento.id for evento in pedidos] == [c, b]
        assert [evento.id for evento in todos] == [d, c]
