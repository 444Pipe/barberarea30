"""Validaciones de disponibilidad para reservas.

Centraliza la verificación de bloqueos del local (BlockedDate),
inactividades del barbero (BarberUnavailability) y solapamientos
con otras reservas. Todas las rutas que crean o modifican un
Booking deben pasar por aquí.
"""
from datetime import datetime, timedelta, date as date_cls, time as time_cls

from apps.barbers.models import BarberUnavailability
from .models import Booking, BlockedDate


def _parse_date(value):
    if isinstance(value, date_cls) and not isinstance(value, datetime):
        return value
    if isinstance(value, str):
        return datetime.strptime(value.strip(), '%Y-%m-%d').date()
    raise ValueError(f'Fecha inválida: {value!r}')


def _parse_time(value):
    if isinstance(value, time_cls):
        return value
    if isinstance(value, str):
        for fmt in ('%H:%M:%S', '%H:%M'):
            try:
                return datetime.strptime(value.strip(), fmt).time()
            except ValueError:
                continue
    raise ValueError(f'Hora inválida: {value!r}')


# Nombres públicos: las vistas parsean UNA vez con estas funciones y, si fallan,
# responden 400. Antes cada vista parseaba a su manera y, si el parseo fallaba,
# seguía de largo SIN revisar bloqueos.
parse_booking_date = _parse_date
parse_booking_time = _parse_time


def _hora(t):
    """datetime.time → '3:00 p. m.'"""
    return f'{t.hour % 12 or 12}:{t.minute:02d} {"p. m." if t.hour >= 12 else "a. m."}'


def exclusive_barber_problem(service, barber):
    """Regla única de "este servicio solo lo hace X" (spec 002, P-1).

    Devuelve None si `barber` puede hacer `service` (o el servicio no tiene
    barbero exclusivo), o el mensaje para el 400. La usan la reserva web, el
    walk-in, el servicio manual y la edición de la cita (PATCH). No se puede
    forzar: no es un bloqueo de agenda, es quién sabe hacer el servicio.
    """
    if service is None or not service.exclusive_barber_id:
        return None
    if barber is not None and barber.id == service.exclusive_barber_id:
        return None
    owner = service.exclusive_barber
    name = owner.display_name if owner is not None else 'otro barbero'
    return f'El servicio {service.name} solo lo hace {name}.'


# ── Servicios que presta cada barbero (spec 007, design §2.C) ─────────────

def offered_service_ids(barber):
    """Ids de los servicios ACTIVOS marcados en "Servicios que presta".

    Vacío = el barbero presta todos los servicios. Usa el `prefetch_related
    ('specialties')` si lo hay. Un servicio marcado que después se desactivó
    no cuenta: si solo quedan inactivos, vuelve a prestar todo.
    """
    if barber is None:
        return set()
    return {s.id for s in barber.specialties.all() if s.is_active}


def barber_offers(barber, service, offered_ids=None):
    """True si `barber` presta `service`:

    - si el servicio es exclusivo de otro barbero → False (spec 002, manda siempre);
    - si el servicio está inactivo (los que crea "Servicio manual", p. ej.
      "10.22 Kuul") → True: la lista solo habla del catálogo activo, que es lo
      que se marca en el modal;
    - si el barbero no tiene servicios marcados → True (lista vacía = todo);
    - si no → que esté en su lista.

    `offered_ids` permite pasar `offered_service_ids(barber)` ya calculado.
    """
    if service is None or barber is None:
        return True
    if service.exclusive_barber_id and service.exclusive_barber_id != barber.id:
        return False
    if not service.is_active:
        return True
    ids = offered_service_ids(barber) if offered_ids is None else offered_ids
    return not ids or service.id in ids


def service_barber_problem(service, barber):
    """Regla única de "este barbero hace este servicio" (spec 007, I-31).

    Devuelve None si puede, o el mensaje del 400. Primero la de siempre del
    exclusivo (mismo mensaje, spec 002); después la lista "Servicios que
    presta". La usan la reserva web, el walk-in, "El primero libre", el
    "Servicio manual" y la edición de la cita (PATCH).
    """
    not_his = exclusive_barber_problem(service, barber)
    if not_his:
        return not_his
    if not barber_offers(barber, service):
        return f'El servicio {service.name} no lo presta {barber.display_name}.'
    return None


def services_for(barber, qs=None):
    """Servicios activos que presta `barber` (lista), en el orden de `qs`.

    Incluye los "a consulta": la web los muestra con "Consulta" y WhatsApp.
    """
    from apps.services.models import Service

    if qs is None:
        qs = Service.objects.filter(is_active=True)
    ids = offered_service_ids(barber)
    return [s for s in qs if s.is_active and barber_offers(barber, s, ids)]


def closing_problem(barber, service, date, time, duration_minutes):
    """Un servicio con `ends_before_close` (Keratina) tiene que TERMINAR
    antes del cierre de ese día, también domingos y festivos (spec 002, P-3).

    Devuelve None si termina a tiempo (o el servicio no tiene la regla), o el
    mensaje de error. `duration_minutes` pasa por `occupied_minutes`.
    """
    if barber is None or service is None or not getattr(service, 'ends_before_close', False):
        return None
    d = _parse_date(date)
    t = _parse_time(time)
    close = barber.closing_time(d)
    if close is None:
        return None
    minutes = barber.occupied_minutes(duration_minutes)
    start = datetime.combine(d, t)
    end = start + timedelta(minutes=minutes)
    close_dt = datetime.combine(d, close)
    if end <= close_dt:
        return None
    horas = f'{minutes // 60} h' if minutes % 60 == 0 else f'{minutes} min'
    ultimo = close_dt - timedelta(minutes=minutes)
    inicio = (
        f'La última hora de inicio ese día es {_hora(ultimo.time())}.'
        if ultimo.date() == d else 'Ese día no alcanza a terminar a tiempo.'
    )
    return (
        f'{service.name} dura {horas} y tiene que terminar antes del cierre '
        f'({_hora(close)} el {d.strftime("%d/%m/%Y")}). {inicio}'
    )


def unavailability_conflict(barber, date, time, duration_minutes):
    """Mensaje de error si [date time, +duración) cae sobre un bloqueo de
    inactividad (BarberUnavailability) del barbero; None si no.

    `duration_minutes` pasa por `occupied_minutes` (Frank = 2h siempre).
    """
    if barber is None:
        return None
    d = _parse_date(date)
    t = _parse_time(time)
    req_start = datetime.combine(d, t)
    req_end = req_start + timedelta(minutes=barber.occupied_minutes(duration_minutes))
    for u_start, u_end in BarberUnavailability.objects.filter(
        barber=barber, date=d
    ).values_list('start_time', 'end_time'):
        u_s = datetime.combine(d, u_start)
        u_e = datetime.combine(d, u_end)
        if u_s < req_end and u_e > req_start:
            name = getattr(barber, 'display_name', None) or 'El barbero'
            return (
                f'{name} está bloqueado de '
                f'{u_start.strftime("%I:%M %p")} a {u_end.strftime("%I:%M %p")} '
                f'el {d.strftime("%Y-%m-%d")}. La reserva '
                f'({t.strftime("%I:%M %p")}–{req_end.strftime("%I:%M %p")}) '
                f'se cruza con ese bloqueo.'
            )
    return None


def bookings_in_unavailability(barber=None, date_from=None, date_to=None):
    """Reservas ACTIVAS (pending/confirmed) que caen dentro de un bloqueo de
    inactividad de su barbero.

    Son las citas que "siguen apareciendo" aunque el barbero esté bloqueado:
    las que ya existían cuando se creó el bloqueo, las forzadas como walk-in y
    las que entraron por huecos ya cerrados. Devuelve una lista de dicts
    `{'booking', 'block'}` ordenada por fecha y hora. Solo lee, no cambia nada.
    """
    blocks = BarberUnavailability.objects.all()
    bookings = Booking.objects.filter(
        status__in=['pending', 'confirmed'], barber__isnull=False,
    ).select_related('barber', 'service')
    if barber is not None:
        blocks = blocks.filter(barber=barber)
        bookings = bookings.filter(barber=barber)
    if date_from is not None:
        blocks = blocks.filter(date__gte=date_from)
        bookings = bookings.filter(date__gte=date_from)
    if date_to is not None:
        blocks = blocks.filter(date__lte=date_to)
        bookings = bookings.filter(date__lte=date_to)

    by_day = {}
    for u in blocks:
        by_day.setdefault((u.barber_id, u.date), []).append(u)
    if not by_day:
        return []

    hits = []
    for bk in bookings.order_by('date', 'time'):
        day_blocks = by_day.get((bk.barber_id, bk.date))
        if not day_blocks:
            continue
        bk_start = datetime.combine(bk.date, bk.time)
        bk_end = bk_start + timedelta(minutes=bk.barber.occupied_minutes(bk.duration_minutes))
        for u in day_blocks:
            if datetime.combine(bk.date, u.start_time) < bk_end                     and datetime.combine(bk.date, u.end_time) > bk_start:
                hits.append({'booking': bk, 'block': u})
                break
    return hits


def check_booking_conflict(
    *,
    barber,
    date,
    time,
    duration_minutes,
    exclude_booking_id=None,
    check_overlap=True,
    check_unavailability=True,
):
    """Devuelve un string de error si la franja [date time, +duration) no se
    puede usar para reservar con `barber`. Devuelve None si está libre.

    Considera, en orden:
      1. BlockedDate (cierre total del local o ventana parcial de atención).
      2. BarberUnavailability del barbero (solape real, no solo hora de inicio).
         Se puede omitir con check_unavailability=False (ej. walk-in / servicio
         manual que se fuerza sobre el bloqueo del barbero, con confirmación).
      3. Reservas existentes del barbero que se cruzan (si check_overlap).
    """
    try:
        d = _parse_date(date)
        t = _parse_time(time)
    except ValueError as exc:
        return str(exc)

    # Frank ocupa 2h reales aunque se pida con otra duración.
    if barber is not None:
        dur = barber.occupied_minutes(duration_minutes)
    else:
        dur = int(duration_minutes or 60)
    req_start = datetime.combine(d, t)
    req_end = req_start + timedelta(minutes=dur)

    # 1. BlockedDate global (local cerrado o ventana parcial)
    try:
        blocked = BlockedDate.objects.get(date=d)
    except BlockedDate.DoesNotExist:
        blocked = None

    if blocked is not None:
        if not blocked.start_time or not blocked.end_time:
            desc = f' ({blocked.description})' if blocked.description else ''
            return (
                f'El {d.strftime("%Y-%m-%d")} la barbería está cerrada{desc}. '
                f'Por favor elige otra fecha.'
            )
        if t < blocked.start_time or req_end.time() > blocked.end_time \
                or req_end.date() != req_start.date():
            return (
                f'El {d.strftime("%Y-%m-%d")} solo se atiende de '
                f'{blocked.start_time.strftime("%I:%M %p")} a '
                f'{blocked.end_time.strftime("%I:%M %p")}. '
                f'El horario elegido no cabe en esa franja.'
            )

    # 2. BarberUnavailability del barbero (solape real)
    if check_unavailability and barber is not None:
        err = unavailability_conflict(barber, d, t, duration_minutes)
        if err:
            return err

    # 3. Otras reservas del barbero (solape real). Misma silla (spec 005): se
    # cuentan también las de los otros perfiles de la misma persona; el mensaje
    # no dice de qué cita se trata (ni cliente ni servicio).
    if check_overlap and barber is not None:
        qs = Booking.objects.filter(
            barber_id__in=barber.silla_ids(), date=d, status__in=['pending', 'confirmed']
        )
        if exclude_booking_id is not None:
            qs = qs.exclude(pk=exclude_booking_id)
        for bk_barber_id, bk_time, bk_duration in qs.values_list('barber_id', 'time', 'duration_minutes'):
            bk_start = datetime.combine(d, bk_time)
            bk_end = bk_start + timedelta(minutes=barber.occupied_minutes_in_silla(bk_barber_id, bk_duration))
            if req_start < bk_end and req_end > bk_start:
                name = getattr(barber, 'display_name', None) or 'El barbero'
                return (
                    f'{name} ya tiene una cita activa que se cruza con las '
                    f'{t.strftime("%I:%M %p")} el {d.strftime("%Y-%m-%d")}. '
                    f'Por favor elige otro horario.'
                )

    return None
