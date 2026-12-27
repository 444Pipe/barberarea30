"""Disponibilidad reutilizable de un barbero (spec 007, design §2.A).

Antes todo esto vivía dentro de `barber_availability_view`. Se movió SIN
cambiarlo (prueba `DisponibilidadSinCambiosTests`) para poder preguntar
también "¿cuál es la próxima hora libre de este barbero?" (orden de
`/reservar/`) y "¿tiene horas en los próximos 7 días?" (avisos del panel).

- `day_slots`: lo que responde `/api/barbers/<id>/availability/` para un día.
- `next_free_slot`: primer slot libre desde ahora, mirando N días.
- `upcoming_load`: citas activas de la silla en los próximos días.

La ventana sale de `Barber.window_for_service` (horario, festivos, "horario
a elección", horario especial del local), las citas ocupadas son las de TODA
la silla (spec 005) y cuentan los bloqueos `BarberUnavailability`.
"""
from datetime import datetime, timedelta

from django.utils import timezone

SLOT_SIZE = 30  # cada bloque del calendario = 30 min
ACTIVE_STATUSES = ('pending', 'confirmed')


def service_duration_for(barber, service):
    """Minutos que se reservan: la duración efectiva del servicio (Frank, mínimo
    2 h). Sin servicio, un bloque de 30 min; Frank, 2 h igual."""
    if service is not None:
        return barber.effective_duration_minutes(service)
    if barber.is_frank:
        return 120
    return SLOT_SIZE


def _day_data(barber, target_date, service):
    """Ventana, citas de la silla y bloqueos de un día (consultas normales)."""
    from apps.bookings.models import Booking
    from .models import BarberUnavailability

    window = barber.window_for_service(target_date, service)
    if not window:
        return {'window': None, 'booked': [], 'unavail': []}
    booked = list(Booking.objects.filter(
        barber_id__in=barber.silla_ids(), date=target_date,
        status__in=ACTIVE_STATUSES,
    ).values_list('barber_id', 'time', 'duration_minutes'))
    unavail = list(BarberUnavailability.objects.filter(
        barber=barber, date=target_date,
    ).values_list('start_time', 'end_time'))
    return {'window': window, 'booked': booked, 'unavail': unavail}


def day_slots(barber, target_date, service=None, *, now=None, prefetched=None):
    """Slots de `target_date` con su disponibilidad.

    Devuelve `{'day_off': True, 'slots': []}` si ese día no se atiende, o
    `{'day_off': False, 'availability_status', 'available_count',
    'total_slots', 'slots': [{'time', 'available'}], 'service_duration',
    'slots_needed'}`.

    `prefetched` (opcional): `{'window', 'booked', 'unavail'}` de ese día ya
    cargados (`booked` = [(barber_id, time, duration)], `unavail` =
    [(start, end)]), para no consultar la BD día por día.
    """
    service_duration = service_duration_for(barber, service)
    # Cuántos bloques ocupa este servicio (mínimo 1)
    slots_needed = max(1, -(-service_duration // SLOT_SIZE))  # ceil division

    data = prefetched if prefetched is not None else _day_data(barber, target_date, service)
    window = data['window']
    if not window:
        return {'day_off': True, 'slots': []}
    start_time = window['start']
    end_time = window['end']
    last_start = window['last_start']

    # Solo 'pending'/'confirmed' ocupan el slot (una 'completed' ya se atendió).
    # Misma silla (spec 005): las citas del otro perfil de la persona también.
    booked_ranges = []
    for bk_barber_id, bk_time, bk_duration in data['booked']:
        bk_start = datetime.combine(target_date, bk_time)
        bk_end = bk_start + timedelta(minutes=barber.occupied_minutes_in_silla(bk_barber_id, bk_duration))
        booked_ranges.append((bk_start, bk_end))

    unavail_ranges = [
        (datetime.combine(target_date, s), datetime.combine(target_date, e))
        for s, e in data['unavail']
    ]

    # Para cada slot se verifica que TODO el servicio quepa libre. Ejemplo:
    # Diamond VIP (120 min) a las 11:00 necesita 11:00–13:00 libre.
    # Con turnos propios (spec 011) la lista avanza cada `slot_minutes`, y después
    # de una cita o bloqueo vuelve a empezar justo cuando termina: sin huecos.
    turno = barber.slot_minutes
    ocupado = booked_ranges + unavail_ranges

    slots = []
    current = datetime.combine(target_date, start_time)
    end = datetime.combine(target_date, end_time)
    now_local = timezone.localtime(now) if now is not None else timezone.localtime()

    # Hasta dónde se ofrecen slots. Con `last_start` el último turno es esa
    # hora exacta (domingos y festivos: 6:30 p.m.); sin él, se ofrecen bloques
    # hasta el cierre y el servicio debe caber antes de esa hora.
    if last_start:
        slot_limit = datetime.combine(target_date, last_start) + timedelta(minutes=1 if turno else SLOT_SIZE)
    else:
        slot_limit = end

    while current < slot_limit:
        slot_end = current + timedelta(minutes=turno or SLOT_SIZE)
        if turno:
            fines = [f for i, f in ocupado if i < slot_end and f > current]
            if fines:
                slot_end = min(fines)
        service_end = current + timedelta(minutes=service_duration)

        is_available = True

        # 1. Sin `last_start`, el servicio debe caber dentro del horario
        if not last_start and service_end > end:
            is_available = False

        # 2. Conflicto con reservas existentes para TODA la ventana del servicio
        if is_available:
            for br_start, br_end in booked_ranges:
                if current < br_end and service_end > br_start:
                    is_available = False
                    break

        # 3. Conflicto con bloqueos manuales para TODA la ventana
        if is_available:
            for ur_start, ur_end in unavail_ranges:
                if current < ur_end and service_end > ur_start:
                    is_available = False
                    break

        # 4. Si es hoy, las horas pasadas no están disponibles
        if is_available and target_date == now_local.date() and current.time() <= now_local.time():
            is_available = False

        slots.append({
            'time': current.strftime('%H:%M'),
            'available': is_available,
        })
        current = slot_end

    total_slots = len(slots)
    available_count = sum(1 for s in slots if s['available'])

    if available_count == 0:
        availability_status = 'unavailable'
    elif available_count < total_slots * 0.3:
        availability_status = 'partial'
    else:
        availability_status = 'available'

    return {
        'day_off': False,
        'availability_status': availability_status,
        'available_count': available_count,
        'total_slots': total_slots,
        'slots': slots,
        'service_duration': service_duration,
        'slots_needed': slots_needed,
    }


def next_free_slot(barber, service=None, *, horizon_days=14, now=None, shop_days=None):
    """`(date, 'HH:MM')` del primer slot libre desde `now` (hoy incluido) en los
    próximos `horizon_days` días, o None si no hay ninguno.

    Carga una sola vez las citas de la silla, los bloqueos, los horarios de
    trabajo (`BarberWorkHours`) y los horarios especiales del local
    (`BlockedDate`) del rango, y recorre los días en memoria con `day_slots`.
    `shop_days` ({date: BlockedDate}) permite compartir esa última consulta
    entre varios barberos.
    """
    from apps.bookings.models import BlockedDate, Booking
    from .models import BarberUnavailability

    now_local = timezone.localtime(now) if now is not None else timezone.localtime()
    today = now_local.date()
    last = today + timedelta(days=max(horizon_days, 1) - 1)

    if shop_days is None:
        shop_days = {b.date: b for b in BlockedDate.objects.filter(date__range=(today, last))}
    work_hours = list(barber.work_hours.filter(date_from__lte=last, date_to__gte=today))
    booked_by_day = {}
    for bk_barber_id, bk_date, bk_time, bk_duration in Booking.objects.filter(
        barber_id__in=barber.silla_ids(), date__range=(today, last),
        status__in=ACTIVE_STATUSES,
    ).values_list('barber_id', 'date', 'time', 'duration_minutes'):
        booked_by_day.setdefault(bk_date, []).append((bk_barber_id, bk_time, bk_duration))
    unavail_by_day = {}
    for u_date, u_start, u_end in BarberUnavailability.objects.filter(
        barber=barber, date__range=(today, last),
    ).values_list('date', 'start_time', 'end_time'):
        unavail_by_day.setdefault(u_date, []).append((u_start, u_end))

    day = today
    while day <= last:
        window = barber.window_for_service(day, service, work_hours=work_hours,
                                          shop=shop_days.get(day))
        if window:
            result = day_slots(barber, day, service, now=now_local, prefetched={
                'window': window,
                'booked': booked_by_day.get(day, []),
                'unavail': unavail_by_day.get(day, []),
            })
            for slot in result['slots']:
                if slot['available']:
                    return day, slot['time']
        day += timedelta(days=1)
    return None


AGENDA_DIAS = 7       # con una hora libre en estos días, está "Activo"
AGENDA_HORIZONTE = 14  # hasta dónde se busca la próxima hora (igual que /reservar/)
_DIAS = ('lun', 'mar', 'mié', 'jue', 'vie', 'sáb', 'dom')
_MESES = ('ene', 'feb', 'mar', 'abr', 'may', 'jun', 'jul', 'ago', 'sep', 'oct', 'nov', 'dic')


def texto_proxima(dia, hora, hoy):
    """'hoy 2:00 p. m.', 'mañana 9:00 a. m.' o 'sáb 26 dic 9:00 a. m.'"""
    h, m = (int(x) for x in hora.split(':'))
    # Espacios duros (\xa0): en el celular la hora no se parte en dos renglones.
    reloj = f"{h % 12 or 12}:{m:02d}\xa0{'p' if h >= 12 else 'a'}.\xa0m."
    delta = (dia - hoy).days
    if delta == 0:
        cuando = 'hoy'
    elif delta == 1:
        cuando = 'mañana'
    else:
        cuando = f'{_DIAS[dia.weekday()]} {dia.day} {_MESES[dia.month - 1]}'
    return f'{cuando} {reloj}'


def estado_agenda(barber, *, now=None, shop_days=None):
    """Estado que ve el barbero en el panel, sacado de su agenda real (spec 010).

    - 'activo': tiene alguna hora libre en los próximos 7 días;
    - 'sin_agenda': recibe reservas, pero no tiene horas libres en 7 días;
    - 'inactivo': su perfil está oculto (`is_available=False`).

    Mide igual que `/reservar/` (mismo servicio de referencia y mismos 14 días
    para la próxima hora). `shop_days`, si se pasa, debe cubrir esos 14 días.
    """
    from .ranking import reference_service

    if not barber.is_available:
        return {'estado': 'inactivo', 'proxima': None}
    now_local = timezone.localtime(now) if now is not None else timezone.localtime()
    hoy = now_local.date()
    libre = next_free_slot(barber, reference_service(barber), horizon_days=AGENDA_HORIZONTE,
                           now=now_local, shop_days=shop_days)
    if libre is None:
        return {'estado': 'sin_agenda', 'proxima': None}
    dia, hora = libre
    return {
        'estado': 'activo' if (dia - hoy).days < AGENDA_DIAS else 'sin_agenda',
        'proxima': texto_proxima(dia, hora, hoy),
    }


def upcoming_load(barber, *, days=7, today=None):
    """Citas activas (pending/confirmed) de la silla del barbero entre hoy y
    hoy + `days` - 1. Cuenta los dos perfiles de la misma persona (spec 005)."""
    from apps.bookings.models import Booking

    today = today or timezone.localdate()
    last = today + timedelta(days=max(days, 1) - 1)
    return Booking.objects.filter(
        barber_id__in=barber.silla_ids(), date__range=(today, last),
        status__in=ACTIVE_STATUSES,
    ).count()
