"""Sedes y traslados de barberos (panel). Spec: `.specs/traslados-sedes/`.

- /api/admin/sedes/                         GET (personal) · POST (socios)
- /api/admin/sedes/<id>/                    PATCH (socios)
- /api/admin/barbers/<id>/transfers/        GET · POST   (admin, operativo, socios)
- /api/admin/barbers/<id>/transfers/<tid>/  DELETE
- /api/admin/barbers/<id>/transfers/home/   POST  {barbershop_id} → sede base
"""
from datetime import datetime, timedelta

from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import SAFE_METHODS, BasePermission
from rest_framework.response import Response

from apps.bookings.models import Booking
from apps.users.models import Barbershop
from apps.users.permissions import IsAdminOrAbove, IsBarberOrAbove, IsSuperAdmin
from .models import Barber, BarberTransfer

MAX_RANGE_DAYS = 365
ACTIVE = ('pending', 'confirmed')


class _SedesPermission(BasePermission):
    """Leer: cualquier persona del panel. Crear/editar: solo socios."""
    def has_permission(self, request, view):
        if request.method in SAFE_METHODS:
            return IsBarberOrAbove().has_permission(request, view)
        return IsSuperAdmin().has_permission(request, view)


def _sede_json(shop, main_id=None, barbers_count=None):
    data = {
        'id': shop.id,
        'name': shop.name,
        'city': shop.city,
        'label': shop.label,
        'address': shop.address,
        'whatsapp': shop.whatsapp,
        'is_active': shop.is_active,
        'is_main': shop.id == main_id,
    }
    if barbers_count is not None:
        data['barbers_count'] = barbers_count
    return data


def _active_sedes():
    from django.db.models import Count
    main = Barbershop.main()
    main_id = main.id if main else None
    qs = (Barbershop.objects.filter(is_active=True)
          .annotate(n=Count('barbers')).order_by('id'))
    return [_sede_json(s, main_id, s.n) for s in qs]


@api_view(['GET', 'POST'])
@permission_classes([_SedesPermission])
def sedes_list(request):
    if request.method == 'GET':
        return Response(_active_sedes())

    city = (request.data.get('city') or '').strip()[:60]
    if not city:
        return Response({'error': 'Escribe la ciudad de la sede (ej. Cumaral).'},
                        status=status.HTTP_400_BAD_REQUEST)
    if Barbershop.objects.filter(is_active=True, city__iexact=city).exists():
        return Response({'error': f'Ya existe la sede {city}.'},
                        status=status.HTTP_400_BAD_REQUEST)
    shop = Barbershop.objects.create(
        city=city,
        name=(request.data.get('name') or '').strip()[:200] or f'Área 30 {city}',
        address=(request.data.get('address') or '').strip()[:300],
        whatsapp=(request.data.get('whatsapp') or '').strip()[:20],
    )
    main = Barbershop.main()
    return Response(_sede_json(shop, main.id if main else None, 0),
                    status=status.HTTP_201_CREATED)


@api_view(['PATCH'])
@permission_classes([IsSuperAdmin])
def sedes_detail(request, pk):
    shop = get_object_or_404(Barbershop, pk=pk)
    data = request.data
    main = Barbershop.main()

    if 'city' in data:
        city = (data.get('city') or '').strip()[:60]
        if not city:
            return Response({'error': 'La ciudad no puede quedar vacía.'},
                            status=status.HTTP_400_BAD_REQUEST)
        if Barbershop.objects.filter(is_active=True, city__iexact=city).exclude(pk=shop.pk).exists():
            return Response({'error': f'Ya existe la sede {city}.'},
                            status=status.HTTP_400_BAD_REQUEST)
        shop.city = city
    for field, limit in (('name', 200), ('address', 300), ('whatsapp', 20)):
        if field in data:
            setattr(shop, field, (data.get(field) or '').strip()[:limit])

    if 'is_active' in data:
        value = data.get('is_active')
        if not isinstance(value, bool):
            return Response({'error': 'is_active debe ser true o false.'},
                            status=status.HTTP_400_BAD_REQUEST)
        if not value and shop.is_active:
            if main and shop.pk == main.pk:
                return Response({'error': 'La sede principal no se puede desactivar.'},
                                status=status.HTTP_400_BAD_REQUEST)
            based = list(Barber.objects.filter(barbershop=shop).values_list('display_name', flat=True))
            if based:
                return Response({'error': (
                    f'Primero cambia la sede base de: {", ".join(based)}.'
                )}, status=status.HTTP_400_BAD_REQUEST)
            if shop.incoming_transfers.filter(date_to__gte=timezone.localdate()).exists():
                return Response({'error': 'Tiene traslados programados. Quítalos primero.'},
                                status=status.HTTP_400_BAD_REQUEST)
        shop.is_active = value

    shop.save()
    main = Barbershop.main()
    return Response(_sede_json(shop, main.id if main else None,
                               Barber.objects.filter(barbershop=shop).count()))


# ─── Traslados ───────────────────────────────────────────

def _transfer_json(t):
    who = (t.created_by.get_full_name() or t.created_by.username) if t.created_by else ''
    return {
        'id': t.id,
        'barbershop_id': t.barbershop_id,
        'sede_label': t.barbershop.label,
        'date_from': t.date_from.strftime('%Y-%m-%d'),
        'date_to': t.date_to.strftime('%Y-%m-%d'),
        'weekdays': t.weekdays or [],
        'every_weeks': t.every_weeks,
        'reason': t.reason,
        'created_by': who,
    }


def _booking_row(bk, sede_label):
    return {
        'id': bk.id,
        'date': bk.date.strftime('%Y-%m-%d'),
        'time': bk.time.strftime('%H:%M'),
        'client_name': bk.client_name,
        'client_phone': bk.client_phone,
        'service_name': bk.service.name if bk.service else '',
        'status': bk.status,
        'sede_before': sede_label,
    }


@api_view(['GET', 'POST'])
@permission_classes([IsAdminOrAbove])
def barber_transfers(request, barber_id):
    """GET: sede base, sedes y traslados vigentes. POST: nuevo traslado.

    Body: {barbershop_id, date_from, date_to, weekdays?: [0..6], every_weeks?: 1|2, reason?}
    Responde 201 con el traslado y `conflicts`: citas activas en días en que el
    barbero cambia de sede. No se cancelan ni se mueven (igual que los bloqueos).
    """
    barber = get_object_or_404(Barber.objects.select_related('barbershop'), pk=barber_id)
    today = timezone.localdate()

    if request.method == 'GET':
        items = (barber.transfers.filter(date_to__gte=today)
                 .select_related('barbershop', 'created_by'))
        home = barber.barbershop
        return Response({
            'home': {'id': home.id, 'label': home.label} if home else None,
            'sedes': _active_sedes(),
            'items': [_transfer_json(t) for t in items],
        })

    payload = request.data
    try:
        sede = Barbershop.objects.get(pk=int(payload.get('barbershop_id')), is_active=True)
    except (Barbershop.DoesNotExist, TypeError, ValueError):
        return Response({'error': 'Elige una sede válida.'}, status=status.HTTP_400_BAD_REQUEST)
    try:
        date_from = datetime.strptime(payload.get('date_from') or '', '%Y-%m-%d').date()
        date_to = datetime.strptime(payload.get('date_to') or '', '%Y-%m-%d').date()
    except ValueError:
        return Response({'error': 'Fechas inválidas (use YYYY-MM-DD).'},
                        status=status.HTTP_400_BAD_REQUEST)
    if date_from > date_to:
        return Response({'error': 'La fecha inicial debe ser anterior o igual a la final.'},
                        status=status.HTTP_400_BAD_REQUEST)
    if (date_to - date_from).days > MAX_RANGE_DAYS:
        return Response({'error': f'El rango no puede exceder {MAX_RANGE_DAYS} días.'},
                        status=status.HTTP_400_BAD_REQUEST)

    weekdays = payload.get('weekdays') or []
    if not isinstance(weekdays, list):
        return Response({'error': 'weekdays debe ser una lista (0=lunes … 6=domingo).'},
                        status=status.HTTP_400_BAD_REQUEST)
    try:
        weekdays = sorted({int(w) for w in weekdays if 0 <= int(w) <= 6})
    except (TypeError, ValueError):
        return Response({'error': 'weekdays inválidos.'}, status=status.HTTP_400_BAD_REQUEST)
    if len(weekdays) == 7:
        weekdays = []  # todos los días

    try:
        every_weeks = int(payload.get('every_weeks') or 1)
    except (TypeError, ValueError):
        every_weeks = 0
    if every_weeks not in (1, 2):
        return Response({'error': 'Repetir: 1 (todas las semanas) o 2 (una sí y otra no).'},
                        status=status.HTTP_400_BAD_REQUEST)

    transfer = BarberTransfer(
        barber=barber, barbershop=sede, date_from=date_from, date_to=date_to,
        weekdays=weekdays, every_weeks=every_weeks,
        reason=(payload.get('reason') or '').strip()[:255],
        created_by=request.user if request.user.is_authenticated else None,
    )
    days = [date_from + timedelta(days=i) for i in range((date_to - date_from).days + 1)]
    if not any(transfer.applies_to(d) for d in days):
        return Response({'error': 'Con esos días el traslado no cae en ninguna fecha del rango.'},
                        status=status.HTTP_400_BAD_REQUEST)

    # Sede de cada día ANTES del traslado, para avisar de las citas que quedan
    # en la sede equivocada.
    existing = list(barber.transfers.filter(date_from__lte=date_to, date_to__gte=date_from)
                    .select_related('barbershop'))
    conflicts = []
    for bk in (Booking.objects.filter(barber=barber, status__in=ACTIVE,
                                      date__range=(max(date_from, today), date_to))
               .select_related('service').order_by('date', 'time')):
        if not transfer.applies_to(bk.date):
            continue
        before = barber.sede_on(bk.date, existing)
        if before is not None and before.pk != sede.pk:
            conflicts.append(_booking_row(bk, before.label))

    transfer.save()
    data = _transfer_json(transfer)
    data['conflicts'] = conflicts
    return Response(data, status=status.HTTP_201_CREATED)


@api_view(['DELETE'])
@permission_classes([IsAdminOrAbove])
def barber_transfer_delete(request, barber_id, transfer_id):
    transfer = get_object_or_404(BarberTransfer, pk=transfer_id, barber_id=barber_id)
    transfer.delete()
    return Response(status=status.HTTP_204_NO_CONTENT)


@api_view(['POST'])
@permission_classes([IsAdminOrAbove])
def barber_home_sede(request, barber_id):
    """Cambia la sede base. Avisa de las citas futuras que cambian de sede
    (las de días sin traslado)."""
    barber = get_object_or_404(Barber.objects.select_related('barbershop'), pk=barber_id)
    try:
        sede = Barbershop.objects.get(pk=int(request.data.get('barbershop_id')), is_active=True)
    except (Barbershop.DoesNotExist, TypeError, ValueError):
        return Response({'error': 'Elige una sede válida.'}, status=status.HTTP_400_BAD_REQUEST)

    old = barber.barbershop
    conflicts = []
    if old is None or old.pk != sede.pk:
        today = timezone.localdate()
        transfers = list(barber.transfers.filter(date_to__gte=today).select_related('barbershop'))
        for bk in (Booking.objects.filter(barber=barber, status__in=ACTIVE, date__gte=today)
                   .select_related('service').order_by('date', 'time')):
            if barber.transfer_on(bk.date, transfers) is None:
                conflicts.append(_booking_row(bk, old.label if old else ''))
        barber.barbershop = sede
        barber.save(update_fields=['barbershop'])

    return Response({
        'home': {'id': sede.id, 'label': sede.label},
        'conflicts': conflicts,
    })
