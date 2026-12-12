"""Contabilidad del barbero independiente (spec 005, design §3.4).

Una sola puerta para su plata: cobros, gastos, anulaciones, resumen y CSV.
Todo deja su `EventoIndependiente` (bitácora privada). Nada de aquí crea
`Sale`, `Commission`, `Expense` ni `AuditLog` del local.
"""
import csv
import io
from collections import OrderedDict
from datetime import date as _date
from decimal import Decimal, InvalidOperation

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from .models import METODOS, CobroIndependiente, EventoIndependiente, GastoIndependiente

METODOS_VALIDOS = {m for m, _ in METODOS}
CATEGORIAS_VALIDAS = {c for c, _ in GastoIndependiente.CATEGORIAS}


class ErrorIndependiente(ValueError):
    """Error de negocio con mensaje para mostrar tal cual (en español)."""


def _dinero(valor, campo):
    """Pesos enteros, nunca negativos. Acepta '12.000' o '12000'."""
    if valor in (None, ''):
        return Decimal('0')
    texto = str(valor).strip().replace('$', '').replace(' ', '')
    if '.' in texto and ',' not in texto and len(texto.split('.')[-1]) == 3:
        texto = texto.replace('.', '')       # 12.000 → 12000 (miles)
    texto = texto.replace(',', '')
    try:
        d = Decimal(texto)
    except (InvalidOperation, ValueError):
        raise ErrorIndependiente(f'{campo}: escribe un valor en pesos.')
    if d < 0:
        raise ErrorIndependiente(f'{campo}: no puede ser negativo.')
    return d.quantize(Decimal('1'))


def registrar_evento(barber, user, accion, objeto_id=None, **datos):
    """Una línea en la bitácora privada. Nunca rompe la operación que la llama."""
    try:
        return EventoIndependiente.objects.create(
            barber=barber,
            user=user if getattr(user, 'is_authenticated', False) else None,
            accion=accion, objeto_id=objeto_id,
            datos={k: (str(v) if isinstance(v, (Decimal, _date)) else v) for k, v in datos.items()},
        )
    except Exception:   # la bitácora no debe tumbar un cobro
        import logging
        logging.getLogger(__name__).exception('No se pudo registrar el evento independiente')
        return None


# ── Catálogo ────────────────────────────────────────────────────────────

def servicios_para(barber):
    """Servicios que el independiente puede agendar y cobrar (CA-18): el
    catálogo activo del local, sin los "a consulta" ni los exclusivos de otro
    barbero. (La regla de Keratina del spec 002 se suma al unir esa rama.)"""
    from apps.services.models import Service
    return (Service.objects.filter(is_active=True, requires_consultation=False)
            .filter(Q(exclusive_barber__isnull=True) | Q(exclusive_barber_id=barber.pk))
            .order_by('display_order', 'name'))


# ── Citas por cobrar ────────────────────────────────────────────────────

def citas_por_cobrar(barber, hasta=None):
    """Citas activas del independiente hasta `hasta` (hoy por defecto) sin un
    cobro vigente."""
    from apps.bookings.models import Booking
    hasta = hasta or timezone.localdate()
    return (Booking.objects.filter(barber=barber, status__in=['pending', 'confirmed'], date__lte=hasta)
            .exclude(cobros_independientes__anulado=False)
            .select_related('service').order_by('date', 'time'))


# ── Cobros ──────────────────────────────────────────────────────────────

def cobrar(*, barber, booking, user, descuento=0, propina=0, metodo='efectivo',
           referencia='', notas=''):
    """Cobra una cita del independiente. El precio es el VIGENTE del servicio
    en el catálogo (no lo edita él); él solo pone descuento y propina."""
    from apps.bookings.models import Booking

    if not barber.es_independiente:
        raise ErrorIndependiente('Este barbero no tiene agenda independiente.')
    if metodo not in METODOS_VALIDOS:
        raise ErrorIndependiente('Elige un método de pago válido.')
    descuento = _dinero(descuento, 'Descuento')
    propina = _dinero(propina, 'Propina')

    with transaction.atomic():
        booking = Booking.objects.select_for_update().select_related('service').get(pk=booking.pk)
        if booking.barber_id != barber.pk:
            raise ErrorIndependiente('Esa cita no es de tu agenda.')
        if booking.status not in ('pending', 'confirmed'):
            raise ErrorIndependiente('Esa cita ya está cobrada o cancelada.')
        if CobroIndependiente.objects.filter(booking=booking, anulado=False).exists():
            raise ErrorIndependiente('Esa cita ya tiene un cobro.')
        servicio = booking.service
        if servicio is None or not servicios_para(barber).filter(pk=servicio.pk).exists():
            raise ErrorIndependiente('Ese servicio no se cobra en tu agenda (es "a consulta" o exclusivo de otro barbero).')
        precio = Decimal(servicio.price or 0)
        if descuento > precio:
            raise ErrorIndependiente('El descuento no puede ser mayor que el precio del servicio.')

        cobro = CobroIndependiente.objects.create(
            barber=barber, booking=booking, fecha=booking.date,
            cliente_nombre=booking.client_name or '', servicio_nombre=servicio.name,
            precio=precio, precio_reserva=Decimal(booking.price or 0),
            descuento=descuento, propina=propina, metodo=metodo,
            referencia=(referencia or '')[:120], notas=notas or '', creado_por=user,
        )
        # Como el cobro del local: la cita queda atendida (libera el cupo y deja
        # de contar como "sin cerrar"). `booking.price` no se toca.
        booking.status = 'completed'
        booking.completed_at = timezone.now()
        booking.save(update_fields=['status', 'completed_at'])

    registrar_evento(barber, user, 'cobro_creado', cobro.pk, cita=booking.pk,
                     total=cobro.total, metodo=metodo)
    return cobro


def _choca_en_la_silla(booking):
    """¿Otra cita activa de la misma silla ocupa ya la hora de `booking`?"""
    from datetime import datetime, timedelta
    from apps.bookings.models import Booking
    barber = booking.barber
    inicio = datetime.combine(booking.date, booking.time)
    fin = inicio + timedelta(minutes=barber.occupied_minutes(booking.duration_minutes or 60))
    otras = (Booking.objects.filter(barber_id__in=barber.silla_ids(), date=booking.date,
                                    status__in=['pending', 'confirmed'])
             .exclude(pk=booking.pk).values_list('barber_id', 'time', 'duration_minutes'))
    for otro_id, t, dur in otras:
        s = datetime.combine(booking.date, t)
        e = s + timedelta(minutes=barber.occupied_minutes_in_silla(otro_id, dur))
        if inicio < e and fin > s:
            return True
    return False


def anular_cobro(*, cobro, user, motivo=''):
    """Anula un cobro (no se borra). La cita vuelve a "por cobrar"; si en ese
    rato otra cita ocupó la silla, se queda atendida y se avisa.
    Devuelve (cobro, aviso)."""
    from apps.bookings.models import Booking

    aviso = ''
    with transaction.atomic():
        cobro = CobroIndependiente.objects.select_for_update().get(pk=cobro.pk)
        if cobro.anulado:
            raise ErrorIndependiente('Ese cobro ya estaba anulado.')
        cobro.anulado = True
        cobro.anulado_en = timezone.now()
        cobro.motivo_anulacion = (motivo or '')[:255]
        cobro.save(update_fields=['anulado', 'anulado_en', 'motivo_anulacion', 'actualizado_en'])

        booking = Booking.objects.select_for_update().get(pk=cobro.booking_id)
        if booking.status == 'completed':
            if booking.barber_id and _choca_en_la_silla(booking):
                aviso = ('El cobro quedó anulado, pero la cita sigue como atendida porque '
                         'su hora ya la ocupa otra cita.')
            else:
                booking.status = 'confirmed'
                booking.completed_at = None
                booking.save(update_fields=['status', 'completed_at'])

    registrar_evento(cobro.barber, user, 'cobro_anulado', cobro.pk, cita=cobro.booking_id,
                     total=cobro.total, motivo=cobro.motivo_anulacion)
    return cobro, aviso


# ── Gastos ──────────────────────────────────────────────────────────────

def registrar_gasto(*, barber, user, fecha, categoria, descripcion, monto, metodo='efectivo'):
    if not barber.es_independiente:
        raise ErrorIndependiente('Este barbero no tiene agenda independiente.')
    if categoria not in CATEGORIAS_VALIDAS:
        raise ErrorIndependiente('Elige una categoría: productos, herramientas u otros.')
    if metodo not in METODOS_VALIDOS:
        raise ErrorIndependiente('Elige un método de pago válido.')
    descripcion = (descripcion or '').strip()
    if not descripcion:
        raise ErrorIndependiente('Escribe en qué fue el gasto.')
    monto = _dinero(monto, 'Monto')
    if monto <= 0:
        raise ErrorIndependiente('El monto debe ser mayor que cero.')
    if isinstance(fecha, str):
        try:
            fecha = _date.fromisoformat(fecha.strip()[:10])
        except ValueError:
            raise ErrorIndependiente('Fecha inválida. Usa el formato AAAA-MM-DD.')
    fecha = fecha or timezone.localdate()
    gasto = GastoIndependiente.objects.create(
        barber=barber, fecha=fecha, categoria=categoria, descripcion=descripcion[:255],
        monto=monto, metodo=metodo, creado_por=user,
    )
    registrar_evento(barber, user, 'gasto_creado', gasto.pk, monto=monto, categoria=categoria)
    return gasto


def anular_gasto(*, gasto, user, motivo=''):
    with transaction.atomic():
        gasto = GastoIndependiente.objects.select_for_update().get(pk=gasto.pk)
        if gasto.anulado:
            raise ErrorIndependiente('Ese gasto ya estaba anulado.')
        gasto.anulado = True
        gasto.anulado_en = timezone.now()
        gasto.motivo_anulacion = (motivo or '')[:255]
        gasto.save(update_fields=['anulado', 'anulado_en', 'motivo_anulacion'])
    registrar_evento(gasto.barber, user, 'gasto_anulado', gasto.pk, monto=gasto.monto,
                     motivo=gasto.motivo_anulacion)
    return gasto


# ── Resumen ─────────────────────────────────────────────────────────────

def _cero_metodos():
    return OrderedDict((m, Decimal('0')) for m, _ in METODOS)


def resumen(barber, desde, hasta, agrupar='dia'):
    """La única cuenta del independiente (CA-16): pantallas y CSV salen de aquí.
    Excluye lo anulado. `agrupar` = 'dia' | 'mes'."""
    cobros = list(CobroIndependiente.objects.filter(
        barber=barber, anulado=False, fecha__gte=desde, fecha__lte=hasta).order_by('fecha', 'id'))
    gastos = list(GastoIndependiente.objects.filter(
        barber=barber, anulado=False, fecha__gte=desde, fecha__lte=hasta).order_by('fecha', 'id'))

    def clave(d):
        return d.strftime('%Y-%m') if agrupar == 'mes' else d.isoformat()

    filas = OrderedDict()

    def fila(k):
        return filas.setdefault(k, {
            'periodo': k, 'servicios': 0, 'bruto': Decimal('0'), 'descuentos': Decimal('0'),
            'propinas': Decimal('0'), 'ingresos': Decimal('0'), 'gastos': Decimal('0'),
        })

    por_metodo = _cero_metodos()
    gastos_por_metodo = _cero_metodos()
    gastos_por_categoria = OrderedDict((c, Decimal('0')) for c, _ in GastoIndependiente.CATEGORIAS)
    tot = {'servicios': 0, 'bruto': Decimal('0'), 'descuentos': Decimal('0'),
           'propinas': Decimal('0'), 'ingresos': Decimal('0'), 'gastos': Decimal('0')}

    for c in cobros:
        f = fila(clave(c.fecha))
        for campo, valor in (('bruto', c.precio), ('descuentos', c.descuento),
                             ('propinas', c.propina), ('ingresos', c.total)):
            f[campo] += valor
            tot[campo] += valor
        f['servicios'] += 1
        tot['servicios'] += 1
        por_metodo[c.metodo] = por_metodo.get(c.metodo, Decimal('0')) + c.total
    for g in gastos:
        f = fila(clave(g.fecha))
        f['gastos'] += g.monto
        tot['gastos'] += g.monto
        gastos_por_categoria[g.categoria] = gastos_por_categoria.get(g.categoria, Decimal('0')) + g.monto
        gastos_por_metodo[g.metodo] = gastos_por_metodo.get(g.metodo, Decimal('0')) + g.monto

    lista = sorted(filas.values(), key=lambda x: x['periodo'])
    for f in lista:
        f['neto'] = f['ingresos'] - f['gastos']
    tot['neto'] = tot['ingresos'] - tot['gastos']
    return {
        'desde': desde, 'hasta': hasta, 'agrupar': agrupar,
        'totales': tot,
        'por_metodo': por_metodo,
        'gastos_por_metodo': gastos_por_metodo,
        'gastos_por_categoria': gastos_por_categoria,
        'efectivo_en_mano': por_metodo['efectivo'] - gastos_por_metodo['efectivo'],
        'filas': lista,
    }


def exportar_csv(barber, desde, hasta, user):
    """CSV con SOLO sus cobros y gastos del rango (CA-17). Deja constancia."""
    cobros = CobroIndependiente.objects.filter(
        barber=barber, anulado=False, fecha__gte=desde, fecha__lte=hasta).order_by('fecha', 'id')
    gastos = GastoIndependiente.objects.filter(
        barber=barber, anulado=False, fecha__gte=desde, fecha__lte=hasta).order_by('fecha', 'id')
    salida = io.StringIO()
    w = csv.writer(salida)
    w.writerow(['tipo', 'fecha', 'detalle', 'cliente', 'precio', 'descuento', 'propina',
                'total', 'metodo', 'referencia'])

    def seguro(texto):
        # Evita que Excel interprete un texto como fórmula.
        texto = texto or ''
        return "'" + texto if texto[:1] in ('=', '+', '-', '@') else texto

    for c in cobros:
        w.writerow(['cobro', c.fecha.isoformat(), seguro(c.servicio_nombre), seguro(c.cliente_nombre),
                    int(c.precio), int(c.descuento), int(c.propina), int(c.total), c.metodo,
                    seguro(c.referencia)])
    for g in gastos:
        w.writerow(['gasto', g.fecha.isoformat(), seguro(f'{g.get_categoria_display()}: {g.descripcion}'),
                    '', '', '', '', -int(g.monto), g.metodo, ''])
    r = resumen(barber, desde, hasta)
    w.writerow([])
    w.writerow(['total ingresos', '', '', '', '', '', '', int(r['totales']['ingresos'])])
    w.writerow(['total gastos', '', '', '', '', '', '', -int(r['totales']['gastos'])])
    w.writerow(['neto', '', '', '', '', '', '', int(r['totales']['neto'])])
    registrar_evento(barber, user, 'exportacion', None, desde=desde, hasta=hasta)
    return salida.getvalue()
