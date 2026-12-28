from datetime import date
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from app.models.promocion import Promocion
from app.schemas.promocion_schema import PromocionEntrada
from app.services import promocion_service as servicio

ACTOR = SimpleNamespace(id=3)


def test_desactivar_dos_veces_conserva_una_transicion():
    db = MagicMock()
    oferta = Promocion(id=10, activa=True)
    with (
        patch.object(servicio.promocion_repository, "buscar_por_id", return_value=oferta),
        patch.object(servicio.bitacora_service, "registrar") as registrar,
    ):
        servicio.desactivar(db, 10, ACTOR)
        servicio.desactivar(db, 10, ACTOR)
    assert oferta.activa is False
    registrar.assert_called_once_with(
        db, 3, "promocion", "DESACTIVAR", {"id": 10, "activa": True}, {"id": 10, "activa": False}
    )


def test_promocion_de_categoria_de_un_solo_dia():
    db = MagicMock()
    dia = date(2026, 12, 31)
    datos = PromocionEntrada(
        nombre="Fin de año", id_categoria=5, porcentaje=15, fecha_inicio=dia, fecha_fin=dia
    )
    with (
        patch.object(servicio.categoria_repository, "buscar_por_id", return_value=object()),
        patch.object(servicio.promocion_repository, "guardar") as guardar,
        patch.object(servicio.bitacora_service, "registrar") as bitacora,
    ):
        promo = servicio.crear(db, datos, ACTOR)
    assert promo.id_categoria == 5 and promo.porcentaje == 15
    assert promo.id_usuario == 3 and promo.fecha_inicio == promo.fecha_fin == dia
    guardar.assert_called_once_with(db, promo)
    assert bitacora.call_args.args[3] == "CREAR"
    db.commit.assert_called_once()


def test_listado_de_vigentes_envia_fecha_local():
    hoy = date(2026, 1, 1)
    db = MagicMock()
    with (
        patch.object(servicio, "hoy", return_value=hoy),
        patch.object(servicio.promocion_repository, "listar", return_value=[]) as listar,
    ):
        assert servicio.listar(db, True) == []
    listar.assert_called_once_with(db, True, hoy)
