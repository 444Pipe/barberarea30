"""Orden de los barberos en `/reservar/` (spec 007, design §2.B).

Juan, 21-dic-2026: "que salgan todos los barberos, los que tengan la agenda
más próxima libre y menos servicios, de primeras". Clave, en este orden:

  0. tiene alguna hora libre en 14 días (sí antes que no);
  1. día de la próxima hora libre, el más pronto primero;
  2. menos citas activas (pending/confirmed) de hoy a +6 días (P-1), contando
     los dos perfiles de la misma persona;
  3. hora de la próxima hora libre, la más temprana primero;
  4. rotación diaria por id: cambia cada día y es igual para todos ese día,
     así nadie queda siempre último por su nombre, su id o `display_order`.

Nunca oculta a nadie (I-32): los que no tienen horas van al final y la web
los muestra con "Sin horarios esta semana". El conteo de citas NO sale en la
respuesta pública (CA-12). `display_order` ya no se usa aquí.
"""
from datetime import timedelta

from django.utils import timezone

from apps.barbers.images import avatar_thumb

HORIZON_DAYS = 14
LOAD_DAYS = 7


MIN_REFERENCE_MINUTES = 30


def reference_service(barber, offered=None):
    """Servicio con el que se mide la "próxima hora libre" cuando el cliente
    todavía no eligió: el reservable (no "a consulta") más corto que presta
    **de al menos 30 min**, con su duración efectiva (Frank, 2 h). Así la hora
    que sale en la tarjeta sirve para un corte (Silver, 60 min) y no solo para
    un complemento corto como Diseño de cejas (15) o de barba (20), que podría
    caber en un hueco donde no cabe un corte. Si solo presta servicios cortos,
    el más corto de todos. None si no presta ninguno: se mide con un bloque de
    30 min (Frank, 2 h igual)."""
    from apps.bookings.validators import services_for

    if offered is None:
        offered = services_for(barber)
    bookable = [s for s in offered if not s.requires_consultation]
    if not bookable:
        return None
    key = lambda s: (barber.effective_duration_minutes(s), s.display_order, s.id)  # noqa: E731
    main = [s for s in bookable if barber.effective_duration_minutes(s) >= MIN_REFERENCE_MINUTES]
    return min(main or bookable, key=key)


def _rotation(ids, today):
    ordered = sorted(ids)
    if not ordered:
        return {}
    k = today.toordinal() % len(ordered)
    return {bid: i for i, bid in enumerate(ordered[k:] + ordered[:k])}


def booking_ranking(*, now=None, service=None):
    """Barberos de la web en orden, como dicts listos para el JSON.

    Barberos: `is_available=True`, incluido el perfil independiente (no usa
    `.locales()`). Con `service`, solo los que lo prestan, y la próxima hora
    libre se mide con ese servicio si se puede reservar.
    """
    from apps.bookings.models import BlockedDate, Booking
    from apps.bookings.validators import barber_offers, offered_service_ids
    from apps.services.models import Service
    from .availability import ACTIVE_STATUSES, next_free_slot
    from .models import Barber

    now_local = timezone.localtime(now) if now is not None else timezone.localtime()
    today = now_local.date()

    barbers = list(Barber.objects.filter(is_available=True).prefetch_related('specialties'))
    active = list(Service.objects.filter(is_active=True).order_by('display_order', 'name'))
    shop_days = {b.date: b for b in BlockedDate.objects.filter(
        date__range=(today, today + timedelta(days=HORIZON_DAYS - 1)))}

    rows = []
    for b in barbers:
        ids = offered_service_ids(b)
        offered = [s for s in active if barber_offers(b, s, ids)]
        if service is not None and not barber_offers(b, service, ids):
            continue
        rows.append((b, offered))

    # Carga de los próximos 7 días, con una sola consulta para todas las sillas.
    sillas = {b.id: b.silla_ids() for b, _ in rows}
    all_ids = set().union(*sillas.values()) if sillas else set()
    counts = {}
    for bid in Booking.objects.filter(
        barber_id__in=all_ids, status__in=ACTIVE_STATUSES,
        date__range=(today, today + timedelta(days=LOAD_DAYS - 1)),
    ).values_list('barber_id', flat=True):
        counts[bid] = counts.get(bid, 0) + 1

    rot = _rotation([b.id for b, _ in rows], today)
    ranked = []
    for b, offered in rows:
        if service is not None and not service.requires_consultation:
            ref = service
        else:
            ref = reference_service(b, offered)
        nf = next_free_slot(b, ref, horizon_days=HORIZON_DAYS, now=now_local, shop_days=shop_days)
        load = sum(counts.get(i, 0) for i in sillas[b.id])
        if nf:
            key = (0, nf[0].toordinal(), load, nf[1], rot[b.id])
        else:
            key = (1, 0, 0, '', rot[b.id])
        ranked.append((key, {
            'id': b.id,
            'nombre': b.display_name,
            'avatar': avatar_thumb(b),   # miniatura: las originales pesan hasta 6 MB
            'bio': b.bio or '',
            'independiente': b.es_independiente,
            'proxima': {'date': nf[0].isoformat(), 'time': nf[1]} if nf else None,
            'servicios': [s.id for s in offered],
            # Solo los que duran distinto con él (spec 011)
            'duraciones': {s.id: b.effective_duration_minutes(s) for s in offered
                           if s.slug in (b.service_durations or {})},
        }))
    ranked.sort(key=lambda item: item[0])
    return [row for _, row in ranked]
