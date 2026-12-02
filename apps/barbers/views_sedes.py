"""Traslados de barberos entre sedes (dic-2026).

GET/POST /api/admin/barbers/<id>/transfers/         lista y crea
DELETE   /api/admin/barbers/<id>/transfers/<tid>/   borra

Los programa quien administra (admin, operativo, socios), igual que los
horarios de trabajo; el barbero no. Un traslado NO cancela ni mueve citas: las
que quedan con el barbero en otra sede se devuelven en `conflicts` para que
alguien llame al cliente o las reasigne.
"""
from datetime import datetime, timedelta

from django.utils import timezone
from rest_framework.decorators import api_view, permission_classes
from rest_framework.response import Response

from apps.users.permissions import IsAdminOrAbove
from .models import Barber, BarberTransfer
from .sedes import SEDES, sede_nombre, sede_valida

MAX_DIAS = 365
DIAS = ['lunes', 'martes', 'miércoles', 'jueves', 'viernes', 'sábado', 'domingo']


def citas_fuera_de_sede(barber, desde=None):
    """Citas activas (de hoy en adelante) cuya sede no es donde el barbero
    atiende ese día. Aparecen cuando se programa un traslado, se borra uno o se
    cambia la sede base con citas ya agendadas."""
    from apps.bookings.models import Booking

    desde = desde or timezone.localdate()
    barber._traslados_cache = None          # leer los traslados recién guardados
    out = []
    qs = (Booking.objects.filter(barber=barber, date__gte=desde, status__in=['pending', 'confirmed'])
          .select_related('service').order_by('date', 'time'))
    for bk in qs:
        donde = barber.sede_on(bk.date)
        if bk.sede and bk.sede != donde:
            out.append({
                'id': bk.id,
                'date': bk.date.strftime('%Y-%m-%d'),
                'time': bk.time.strftime('%H:%M'),
                'client_name': bk.client_name,
                'client_phone': bk.client_phone,
                'service_name': bk.service.name if bk.service else '',
                'sede': bk.sede,
                'sede_label': sede_nombre(bk.sede),
                'barber_sede_label': sede_nombre(donde),
            })
    return out


def _transfer_json(t, hoy):
    fechas = t.dates()
    return {
        'id': t.id,
        'sede': t.sede,
        'sede_label': t.sede_label,
        'date_from': t.date_from.strftime('%Y-%m-%d'),
        'date_to': t.date_to.strftime('%Y-%m-%d'),
        'weekdays': t.weekdays or [],
        'every_weeks': t.every_weeks,
        'note': t.note,
        'days_count': len(fechas),
        'next_dates': [d.strftime('%Y-%m-%d') for d in fechas if d >= hoy][:6],
        'is_past': t.date_to < hoy,
    }


def _estado(barber):
    hoy = timezone.localdate()
    barber._traslados_cache = None
    vigentes = [t for t in barber.transfers.all() if t.date_to >= hoy]
    vigentes.sort(key=lambda t: (t.date_from, t.id))
    # Dónde atiende los próximos 14 días (para que quien programa lo vea de un vistazo).
    proximos = []
    for i in range(14):
        d = hoy + timedelta(days=i)
        s = barber.sede_on(d)
        proximos.append({'date': d.strftime('%Y-%m-%d'), 'sede': s, 'sede_label': sede_nombre(s),
                         'away': s != barber.sede})
    return {
        'barber': {'id': barber.id, 'name': barber.display_name,
                   'sede': barber.sede, 'sede_label': barber.sede_label,
                   'sede_today': barber.sede_on(hoy), 'sede_today_label': sede_nombre(barber.sede_on(hoy))},
        'sedes': [{'slug': s, 'nombre': info['nombre']} for s, info in SEDES.items()],
        'transfers': [_transfer_json(t, hoy) for t in vigentes],
        'next_days': proximos,
        'conflicts': citas_fuera_de_sede(barber, hoy),
    }


def _fecha(valor):
    return datetime.strptime(str(valor or ''), '%Y-%m-%d').date()


@api_view(['GET', 'POST'])
@permission_classes([IsAdminOrAbove])
def barber_transfers(request, barber_id):
    try:
        barber = Barber.objects.get(pk=barber_id)
    except Barber.DoesNotExist:
        return Response({'error': 'Barbero no encontrado'}, status=404)

    if request.method == 'GET':
        return Response(_estado(barber))

    data = request.data
    sede = sede_valida(data.get('sede'))
    if not sede:
        return Response({'error': 'Elige la sede a la que se traslada.'}, status=400)
    try:
        desde, hasta = _fecha(data.get('date_from')), _fecha(data.get('date_to'))
    except ValueError:
        return Response({'error': 'Fechas inválidas. Usa el formato AAAA-MM-DD.'}, status=400)
    hoy = timezone.localdate()
    if hasta < desde:
        return Response({'error': 'La fecha "desde" debe ser anterior o igual a "hasta".'}, status=400)
    if hasta < hoy:
        return Response({'error': 'El traslado ya pasó: la fecha "hasta" debe ser de hoy en adelante.'}, status=400)
    if (hasta - desde).days > MAX_DIAS:
        return Response({'error': f'Un traslado cubre máximo {MAX_DIAS} días. Divídelo en dos.'}, status=400)

    dias = data.get('weekdays') or []
    if isinstance(dias, str):
        dias = [x for x in dias.replace(',', ' ').split() if x != '']
    try:
        dias = sorted({int(x) for x in dias})
    except (TypeError, ValueError):
        return Response({'error': 'Días de la semana inválidos.'}, status=400)
    if any(d < 0 or d > 6 for d in dias):
        return Response({'error': 'Días de la semana inválidos.'}, status=400)
    if len(dias) == 7:
        dias = []
    try:
        cada = int(data.get('every_weeks') or 1)
    except (TypeError, ValueError):
        cada = 0
    if cada not in (1, 2):
        return Response({'error': 'La rotación solo puede ser cada semana o cada 2 semanas.'}, status=400)

    traslado = BarberTransfer(
        barber=barber, sede=sede, date_from=desde, date_to=hasta, weekdays=dias,
        every_weeks=cada, note=str(data.get('note') or '').strip()[:255],
        created_by=request.user,
    )
    if not traslado.dates():
        return Response({
            'error': 'Con esas fechas y esos días el traslado no cae en ningún día. Revisa el rango.'
        }, status=400)
    traslado.save()

    try:
        from apps.analytics.models import log_audit
        log_audit(user=request.user, action='create', obj=traslado, request=request, changes={},
                  extra_data={'msg': f'Trasladó a {barber.display_name} a {traslado.sede_label} '
                                     f'del {desde:%d/%m/%Y} al {hasta:%d/%m/%Y}'})
    except Exception:
        pass

    estado = _estado(barber)
    estado['created'] = traslado.id
    return Response(estado, status=201)


@api_view(['DELETE'])
@permission_classes([IsAdminOrAbove])
def barber_transfer_delete(request, barber_id, transfer_id):
    try:
        barber = Barber.objects.get(pk=barber_id)
    except Barber.DoesNotExist:
        return Response({'error': 'Barbero no encontrado'}, status=404)
    borrados, _ = BarberTransfer.objects.filter(pk=transfer_id, barber=barber).delete()
    if not borrados:
        return Response({'error': 'Traslado no encontrado'}, status=404)
    return Response(_estado(barber))
