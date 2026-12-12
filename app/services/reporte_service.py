import calendar
from collections import defaultdict
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal
from itertools import groupby

from sqlalchemy.orm import Session

from app.repositories import reporte_repository as repo
from app.schemas.reporte_schema import Reporte
from app.services import parametro_service
from app.services.errores import ErrorNegocio

DIAS = ("Lunes", "Martes", "Miércoles", "Jueves", "Viernes", "Sábado", "Domingo")
CERO = Decimal("0.00")


def dinero(monto: Decimal) -> Decimal:
    return monto.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def informe(titulo: str, desde: date, hasta: date) -> Reporte:
    if desde > hasta:
        raise ErrorNegocio("La fecha inicial debe ser anterior o igual a la final.")
    return Reporte(titulo=titulo, periodo=str(desde) if desde == hasta else f"{desde} a {hasta}")


def _fuente(sesion, reporte, nombre):
    tabla = repo.tabla(sesion, nombre)
    if tabla is None:
        reporte.avisos.append(f"Fuente pendiente: {nombre}. El informe es parcial.")
    return tabla


def _ventas(sesion, reporte, desde, hasta):
    venta = _fuente(sesion, reporte, "venta")
    if venta is None:
        reporte.avisos.append("Se muestran cobros de Caja sin conciliación con Ventas.")
    return repo.ventas(sesion, venta, desde, hasta)


def diario(sesion: Session, dia: date | None) -> Reporte:
    dia = dia or datetime.now(repo.ECUADOR).date()
    r = Reporte(titulo="Panel diario", periodo=str(dia))
    ventas = _ventas(sesion, r, dia, dia)
    medios = defaultdict(list)
    for _, medio, monto in ventas:
        medios["TRANSFERENCIA" if medio == "QR" else medio].append(monto)
    r.secciones["Medios de pago"] = [
        {"medio": medio, "ventas": len(montos), "total": sum(montos, CERO)}
        for medio, montos in sorted(medios.items())
    ]
    bajos = [
        {"producto": p.nombre, "stock": p.stock_actual, "mínimo": p.stock_minimo}
        for p in repo.productos(sesion)
        if p.stock_actual <= p.stock_minimo
    ]
    r.secciones["Stock mínimo"] = bajos
    r.totales = {
        "ventas": len(ventas),
        "total": sum((v[2] for v in ventas), CERO),
        "stock_bajo": len(bajos),
    }
    lote = _fuente(sesion, r, "lote_caducidad")
    if lote is not None:
        dias = int(parametro_service.valor(sesion, "dias_aviso_caducidad", "7"))
        alertas = [
            {"producto": p, "caducidad": str(fecha), "disponible": stock}
            for p, fecha, stock in repo.lotes(sesion, lote, dia, dias)
        ]
        r.secciones["Próximos a caducar"] = alertas
        r.totales["lotes_por_vencer"] = len(alertas)
    return r


def inventario(sesion: Session, id_categoria: int | None) -> Reporte:
    r = Reporte(titulo="Inventario valorizado", periodo="Existencias actuales")
    filas = []
    categorias = defaultdict(Decimal)
    for p in repo.productos(sesion, id_categoria):
        valor = dinero(p.stock_actual * p.costo_unitario)
        filas.append(
            {
                "código": p.codigo_interno,
                "producto": p.nombre,
                "categoría": p.categoria.nombre,
                "stock": p.stock_actual,
                "unidad": p.unidad_medida,
                "costo_unitario": p.costo_unitario,
                "valor": valor,
            }
        )
        categorias[p.categoria.nombre] += valor
    r.secciones["Productos"] = filas
    r.secciones["Categorías"] = [
        {"categoría": k, "valor": v} for k, v in sorted(categorias.items())
    ]
    r.totales = {"productos": len(filas), "valor": sum(categorias.values(), CERO)}
    return r


def sin_movimiento(sesion: Session, dias: int | None, dia: date | None) -> Reporte:
    dia = dia or datetime.now(repo.ECUADOR).date()
    dias = dias or int(parametro_service.valor(sesion, "dias_sin_movimiento", "30"))
    r = Reporte(titulo="Productos sin movimiento", periodo=f"Al {dia} · Mínimo {dias} días")
    venta = _fuente(sesion, r, "venta")
    detalle = _fuente(sesion, r, "detalle_venta")
    if venta is None or detalle is None:
        return r
    ultimas = repo.ultimas_ventas(sesion, venta, detalle, dia)
    filas = []
    for p in repo.productos(sesion):
        ultima = repo.local(ultimas[p.id]).date() if p.id in ultimas else None
        if ultima and (dia - ultima).days < dias:
            continue
        filas.append(
            {
                "producto": p.nombre,
                "última_venta": str(ultima) if ultima else "Sin ventas",
                "stock": p.stock_actual,
                "valor": dinero(p.stock_actual * p.costo_unitario),
            }
        )
    r.secciones["Productos"] = filas
    r.totales = {
        "productos": len(filas),
        "valor_inmovilizado": sum((f["valor"] for f in filas), CERO),
    }
    return r


def _acumulado():
    return {"cantidad": Decimal(0), "venta": CERO, "base": CERO, "costo": CERO, "utilidad": CERO}


def ventas_producto(sesion: Session, desde: date, hasta: date) -> Reporte:
    r = informe("Ventas y utilidad bruta", desde, hasta)
    venta = _fuente(sesion, r, "venta")
    detalle = _fuente(sesion, r, "detalle_venta")
    if venta is None or detalle is None:
        return r
    productos = {p.id: p for p in repo.productos(sesion, activos=False)}
    por_producto = defaultdict(_acumulado)
    por_categoria = defaultdict(_acumulado)
    r.totales = _acumulado()
    lineas = repo.lineas(sesion, venta, detalle, desde, hasta)
    for _, grupo in groupby(lineas, key=lambda x: x.id_venta):
        # Redondear importes acumulados evita perder centavos entre líneas o dejar una negativa.
        filas = list(grupo)
        peso = sum(f.subtotal_linea for f in filas)
        acumulado = venta_previa = base_previa = CERO
        for f in filas:
            p = productos[f.id_producto]
            acumulado += f.subtotal_linea
            proporcion = acumulado / peso if peso else 1
            venta_acum = dinero(f.total * proporcion)
            base_acum = dinero(f.subtotal * proporcion)
            monto, base = venta_acum - venta_previa, base_acum - base_previa
            venta_previa, base_previa = venta_acum, base_acum
            costo = dinero(f.cantidad * f.costo_unitario)
            for saldo in (por_producto[p.id], por_categoria[p.categoria.nombre], r.totales):
                saldo["cantidad"] += f.cantidad
                saldo["venta"] += monto
                saldo["base"] += base
                saldo["costo"] += costo
                saldo["utilidad"] += base - costo
    r.secciones["Productos"] = [
        {
            "código": productos[i].codigo_interno,
            "producto": productos[i].nombre,
            "categoría": productos[i].categoria.nombre,
            **valores,
        }
        for i, valores in sorted(por_producto.items())
    ]
    r.secciones["Categorías"] = [{"categoría": k, **v} for k, v in sorted(por_categoria.items())]
    return r


def horarios(sesion: Session, desde: date, hasta: date) -> Reporte:
    r = informe("Ventas por día y hora", desde, hasta)
    ventas = _ventas(sesion, r, desde, hasta)
    grupos = defaultdict(list)
    for fecha, _, monto in ventas:
        hora = repo.local(fecha)
        grupos[hora.weekday(), hora.hour].append(monto)
    r.secciones["Franjas horarias"] = [
        {
            "día": DIAS[dia],
            "franja": f"{hora:02}:00 - {hora:02}:59",
            "ventas": len(montos),
            "total": sum(montos, CERO),
        }
        for (dia, hora), montos in sorted(grupos.items())
    ]
    r.totales = {"ventas": len(ventas), "total": sum((v[2] for v in ventas), CERO)}
    return r


def cierres(sesion: Session, desde: date, hasta: date, cajero: int | None) -> Reporte:
    r = informe("Cierres de caja", desde, hasta)
    turnos = repo.cierres(sesion, desde, hasta, cajero)
    ids = [t.id for t, _ in turnos]
    importes = defaultdict(
        lambda: dict.fromkeys(("efectivo", "transferencia", "fiado", "ingresos", "egresos"), CERO)
    )
    for turno, tipo, medio, monto in repo.movimientos(sesion, ids):
        if tipo == "VENTA":
            clave = "transferencia" if medio == "QR" else medio.lower()
        else:
            clave = "egresos" if tipo == "EGRESO" else "ingresos"
        importes[turno][clave] += monto
    r.secciones["Turnos"] = [
        {
            "turno": t.id,
            "cajero": nombre,
            "cierre": repo.local(t.fecha_cierre).strftime("%Y-%m-%d %H:%M"),
            "inicial": t.monto_inicial,
            **importes[t.id],
            "diferencia": t.diferencia,
        }
        for t, nombre in turnos
    ]
    r.totales = {"turnos": len(ids), "diferencia": sum((t.diferencia for t, _ in turnos), CERO)}
    venta = _fuente(sesion, r, "venta")
    if venta is not None:
        r.secciones["Anulaciones"] = [
            {"turno": turno, "venta": str(identificador), "estado": "Anulada", "monto": total}
            for turno, identificador, total in repo.anulaciones(sesion, venta, ids)
        ]
    return r


def frecuentes(sesion: Session, desde: date, hasta: date, minimo: int | None) -> Reporte:
    r = informe("Clientes frecuentes", desde, hasta)
    venta = _fuente(sesion, r, "venta")
    cliente = _fuente(sesion, r, "cliente")
    if venta is None or cliente is None:
        return r
    minimo = minimo or int(parametro_service.valor(sesion, "compras_cliente_frecuente", "8"))
    filas = [
        {
            "id_cliente": i,
            "cliente": nombre,
            "visitas": visitas,
            "total": total,
            "última_compra": str(repo.local(ultima).date()),
        }
        for i, nombre, visitas, total, ultima in repo.clientes(
            sesion, venta, cliente, desde, hasta, minimo
        )
    ]
    r.secciones["Clientes"] = filas
    r.totales = {"clientes": len(filas), "total": sum((f["total"] for f in filas), CERO)}
    return r


def mensual(sesion: Session, anio: int, mes: int) -> Reporte:
    desde = date(anio, mes, 1)
    hasta = date(anio, mes, calendar.monthrange(anio, mes)[1])
    r = informe("Resumen mensual", desde, hasta)
    venta = _fuente(sesion, r, "venta")
    if venta is not None:
        sri = None if "tipo_comprobante" in venta.c else _fuente(sesion, r, "comprobante_sri")
        por_tipo = defaultdict(lambda: {"base_imponible": CERO, "iva": CERO, "total": CERO})
        for base, iva, total, tipo in repo.comprobantes(sesion, venta, sri, desde, hasta):
            fila = por_tipo[tipo or "Sin clasificar"]
            fila["base_imponible"] += base
            fila["iva"] += iva
            fila["total"] += total
        r.secciones["Comprobantes"] = [{"tipo": k, **v} for k, v in sorted(por_tipo.items())]
        for clave in ("base_imponible", "iva", "total"):
            r.totales[clave] = sum((f[clave] for f in por_tipo.values()), CERO)
    compra = _fuente(sesion, r, "compra_proveedor")
    proveedor = _fuente(sesion, r, "proveedor")
    if compra is not None and proveedor is not None:
        filas = [
            {"id_proveedor": i, "proveedor": nombre, "compras": n, "monto": monto}
            for i, nombre, n, monto in repo.compras(sesion, compra, proveedor, desde, hasta)
        ]
        r.secciones["Proveedores"] = filas
        r.totales["compras"] = sum((f["monto"] for f in filas), CERO)
    return r
