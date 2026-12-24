"""Barber views — public and admin APIs."""
import logging
from datetime import datetime, timedelta, time as dt_time

from rest_framework import generics, status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.parsers import MultiPartParser, FormParser, JSONParser

from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.views.decorators.http import require_POST
from django.shortcuts import render, get_object_or_404, redirect
from django.utils import timezone
from django.http import JsonResponse
from apps.users.permissions import IsAdminOrAbove, IsBarberOrAbove, IsBatmanOrSuperadmin, IsAdminOrAboveWithWriteBatman
from apps.bookings.models import Booking
from apps.services.models import Service
from .models import Barber, GalleryImage, Reel, BarberUnavailability, BarberWorkHours
from .serializers import BarberListSerializer, BarberAdminSerializer, GalleryImageSerializer, ReelSerializer
# Spec 005: horario y bloqueos de un independiente → solo el dueño y soporte.
from apps.independientes.permissions import HorarioDelBarbero

logger = logging.getLogger(__name__)


# ─── Validación de archivos subidos (SEC-12) ─────────────
# Reel.video usa RawMediaCloudinaryStorage (omite la validación de Pillow),
# por lo que aquí validamos extensión y tamaño antes de guardar en las vistas
# admin de galería y reels.
_IMAGE_EXTENSIONS = ('jpg', 'jpeg', 'png', 'webp')
_IMAGE_MAX_BYTES = 5 * 1024 * 1024      # 5 MB
_VIDEO_EXTENSIONS = ('mp4', 'mov', 'webm')
_VIDEO_MAX_BYTES = 50 * 1024 * 1024     # 50 MB


def _validate_upload(uploaded_file, allowed_extensions, max_bytes, kind_label):
    """Valida extensión y tamaño de un archivo subido.

    Devuelve un mensaje de error (str) si es inválido, o None si es válido.
    """
    if uploaded_file is None:
        return None

    name = (getattr(uploaded_file, 'name', '') or '')
    ext = name.rsplit('.', 1)[-1].lower() if '.' in name else ''
    if ext not in allowed_extensions:
        permitidas = ', '.join(allowed_extensions)
        return f'Formato de {kind_label} no permitido. Use: {permitidas}.'

    size = getattr(uploaded_file, 'size', 0) or 0
    if size > max_bytes:
        mb = max_bytes // (1024 * 1024)
        return f'El {kind_label} supera el tamaño máximo permitido ({mb} MB).'

    return None


# ─── Public ──────────────────────────────────────────────

class BarberPublicListView(generics.ListAPIView):
    """GET /api/barbers/ — lista pública de barberos activos."""
    queryset = Barber.objects.filter(is_available=True).prefetch_related('specialties')
    serializer_class = BarberListSerializer
    permission_classes = [AllowAny]
    pagination_class = None

    def get_queryset(self):
        qs = super().get_queryset()
        # Spec 005: los selectores del panel piden ?panel=1 y ahí el
        # independiente no aparece para el local (en la web pública sí).
        if self.request.query_params.get('panel'):
            from apps.independientes.acceso import barberos_visibles
            qs = barberos_visibles(self.request.user, qs)
        return qs


@api_view(['GET'])
@permission_classes([AllowAny])
def barber_availability_view(request, barber_id):
    """
    GET /api/barbers/{id}/availability/?date=YYYY-MM-DD[&service_id=N]
    Devuelve los slots del día con su estado de disponibilidad.
    Si se pasa service_id, tiene en cuenta la duración del servicio para
    marcar como no disponibles los slots donde no cabe el servicio completo.
    """
    date_str = request.query_params.get('date')
    if not date_str:
        return Response({'error': 'Parámetro date requerido (YYYY-MM-DD)'},
                        status=status.HTTP_400_BAD_REQUEST)

    try:
        target_date = datetime.strptime(date_str, '%Y-%m-%d').date()
    except ValueError:
        return Response({'error': 'Formato de fecha inválido. Use YYYY-MM-DD'},
                        status=status.HTTP_400_BAD_REQUEST)

    try:
        barber = Barber.objects.get(pk=barber_id, is_available=True)
    except Barber.DoesNotExist:
        return Response({'error': 'Barbero no encontrado'},
                        status=status.HTTP_404_NOT_FOUND)

    # Servicio elegido (opcional): define la duración a reservar.
    svc = None
    service_id = request.query_params.get('service_id')
    if service_id:
        try:
            svc = Service.objects.get(pk=service_id)
        except Service.DoesNotExist:
            svc = None

    # El cálculo vive en apps/barbers/availability.py (spec 007): ventana del
    # día (horario, festivos, "a elección", horario especial del local), citas
    # de toda la silla, bloqueos y horas ya pasadas. Respuesta sin cambios.
    from .availability import day_slots
    result = day_slots(barber, target_date, svc)
    if result['day_off']:
        return Response({
            'barber_id': barber.id,
            'barber_name': barber.display_name,
            'date': date_str,
            'day_off': True,
            'slots': [],
        })

    return Response({
        'barber_id': barber.id,
        'barber_name': barber.display_name,
        'date': date_str,
        'day_off': False,
        'availability_status': result['availability_status'],
        'available_count': result['available_count'],
        'total_slots': result['total_slots'],
        'slots': result['slots'],
        'service_duration': result['service_duration'],
        'slots_needed': result['slots_needed'],
    })


# ─── Admin ───────────────────────────────────────────────

class BarberAdminListCreateView(generics.ListCreateAPIView):
    """GET/POST /api/admin/barbers/ — lista con stats y crear barbero."""
    queryset = Barber.objects.all().select_related(
        # `cuenta_protegida` (spec 005, P-10) mira perfil y socio de cada cuenta.
        'user__profile', 'user__partner_profile', 'misma_persona_de',
    ).prefetch_related(
        'specialties', 'service_commissions__service',
        'service_commissions__updated_by', 'service_commissions__created_by',
    )
    serializer_class = BarberAdminSerializer
    permission_classes = [IsAdminOrAboveWithWriteBatman]
    parser_classes = [MultiPartParser, FormParser, JSONParser]
    pagination_class = None

    def get_queryset(self):
        # Spec 005 (CA-24): el modal del local no lista al independiente.
        from apps.independientes.acceso import barberos_visibles, es_soporte
        qs = barberos_visibles(self.request.user, super().get_queryset())
        # Soporte sí ve al independiente: la ficha vieja del local enlazada a
        # él (oculta, con todo su historial) no se repite en la lista, así
        # sale un solo Cristian (Juan, 15-dic-2026). No se borra nada: el
        # detalle por id sigue abriendo y, si el local vuelve a estar
        # disponible (deshacer el perfil), reaparece. Los socios no ven al
        # independiente y siguen viendo la ficha del local.
        if es_soporte(self.request.user):
            qs = qs.exclude(misma_persona_de__isnull=False, is_available=False)
        return qs

    def get_serializer_context(self):
        # Spec 007 (CA-26): la lista trae `sin_horas_7d` (insignia "Sin horas
        # libres en 7 días"). El horario especial del local se carga una vez.
        context = super().get_serializer_context()
        if self.request.method == 'GET':
            from datetime import timedelta as _td
            from apps.bookings.models import BlockedDate
            from .availability import AGENDA_HORIZONTE
            hoy = timezone.localdate()
            context['con_sin_horas'] = True
            context['shop_days'] = {b.date: b for b in BlockedDate.objects.filter(
                date__range=(hoy, hoy + _td(days=AGENDA_HORIZONTE - 1)))}
        return context

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        barber = serializer.save()
        # Retornar credenciales generadas junto con los datos del barbero
        response_data = serializer.data
        response_data = dict(response_data)
        response_data['created_username'] = getattr(barber, '_created_username', barber.user.username)
        response_data['created_password'] = getattr(barber, '_created_password', '')
        # SEC-15: la contraseña se muestra UNA sola vez. No se registra en logs
        # ni se puede volver a consultar; el admin debe copiarla ahora.
        response_data['password_is_one_time'] = True
        response_data['password_notice'] = (
            'Esta contraseña se muestra una única vez. Cópiala y compártela de '
            'forma segura con el barbero; no podrá recuperarse después.'
        )
        return Response(response_data, status=status.HTTP_201_CREATED)


class BarberAdminDetailView(generics.RetrieveUpdateDestroyAPIView):
    """GET/PUT/DELETE /api/admin/barbers/{id}/"""
    queryset = Barber.objects.all()
    serializer_class = BarberAdminSerializer
    permission_classes = [IsAdminOrAboveWithWriteBatman]
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def get_queryset(self):
        # Spec 005 (CA-24): el detalle del independiente → 404 para el local.
        from apps.independientes.acceso import barberos_visibles
        return barberos_visibles(self.request.user, super().get_queryset())

    def destroy(self, request, *args, **kwargs):
        # Spec 005 (I-4): el independiente (con cobros) y el barbero del local
        # enlazado a él no se borran: se perdería historial. Se revisa primero
        # (sin borrar nada) para que sigan respondiendo 400 aunque tengan ventas.
        # Spec 005 (P-10, R-7): un barbero con ventas, comisiones, vales o pagos
        # tampoco se borra (la cascada cambiaba la caja): se da de baja → 200.
        from django.db import router
        from django.db.models import ProtectedError
        from django.db.models.deletion import Collector
        instance = self.get_object()
        try:
            Collector(using=router.db_for_write(Barber)).collect([instance])
            if instance.tiene_historial():
                return self._dar_de_baja(instance)
            self.perform_destroy(instance)
        except ProtectedError:
            return Response({'error': 'Este barbero tiene historial enlazado (perfil independiente, cobros '
                                      'o citas) y no se puede eliminar. Desactívalo en su lugar.'},
                            status=status.HTTP_400_BAD_REQUEST)
        return Response(status=status.HTTP_204_NO_CONTENT)

    def _dar_de_baja(self, instance):
        """Oculta al barbero (no recibe reservas), da de baja su cuenta si es
        solo de barbero y deja la línea en la bitácora. Nada se borra."""
        from apps.analytics.models import log_audit
        from .accounts import dar_de_baja_login, es_cuenta_protegida
        nombre = instance.display_name
        with transaction.atomic():
            estaba_disponible = instance.is_available
            if estaba_disponible:
                instance.is_available = False
                instance.save(update_fields=['is_available'])
            cuenta_retirada = dar_de_baja_login(instance.user)
            log_audit(
                user=self.request.user,
                action='update',
                obj=instance,
                changes={'is_available': [estaba_disponible, False]},
                request=self.request,
                extra_data={
                    'msg': (f'Eliminar barbero {nombre}: tiene historial, se dio de baja en vez de '
                            f'borrarlo{" (cuenta de acceso dada de baja)" if cuenta_retirada else ""}.'),
                    'dado_de_baja': True,
                    'cuenta_dada_de_baja': cuenta_retirada,
                },
            )
        if cuenta_retirada:
            cuenta = 'su cuenta de acceso se dio de baja'
        elif es_cuenta_protegida(instance.user):
            cuenta = 'su cuenta no se tocó (es de un socio o del personal)'
        else:
            cuenta = 'su cuenta de acceso ya estaba dada de baja'
        # Corto: el aviso del panel dura 5 segundos.
        mensaje = (f'{nombre} tiene ventas, comisiones, vales o pagos: no se eliminó. Quedó '
                   f'inactivo (no recibe reservas) y {cuenta}. Su historial se conserva.')
        return Response({'ok': True, 'dado_de_baja': True, 'mensaje': mensaje}, status=status.HTTP_200_OK)

    def perform_update(self, serializer):
        # Un cambio del % de comisión del perfil queda en la bitácora (spec 006;
        # antes no dejaba rastro). Aplica a los cobros siguientes. El perfil
        # independiente no tiene comisión (spec 005, T9.3).
        from apps.analytics.models import log_audit
        from .models import format_pct
        before = serializer.instance.commission_percentage
        barber = serializer.save()
        after = barber.commission_percentage
        if (before is not None and after is not None and before != after
                and not barber.es_independiente):
            log_audit(
                user=self.request.user,
                action='update',
                obj=barber,
                changes={'commission_percentage': [str(before), str(after)]},
                request=self.request,
                extra_data={'msg': (
                    f'Comisión del perfil de {barber.display_name}: '
                    f'{format_pct(before)}% → {format_pct(after)}%'
                )},
            )

    def perform_destroy(self, instance):
        # Borrar el perfil no borra su usuario: sin esto la cuenta seguía entrando
        # al panel sin agenda y dejaba ocupado el nombre de usuario.
        from django.db import transaction
        from .accounts import retirar_login
        user = instance.user
        with transaction.atomic():
            instance.delete()
            retirar_login(user)


@api_view(['GET'])
@permission_classes([IsAdminOrAbove])
def barber_stats_view(request, barber_id):
    """GET /api/admin/barbers/{id}/stats/ — estadísticas individuales."""
    try:
        # Spec 005: el independiente no existe para el local (404).
        from apps.independientes.acceso import barberos_visibles
        barber = barberos_visibles(request.user).get(pk=barber_id)
    except Barber.DoesNotExist:
        return Response({'error': 'Barbero no encontrado'}, status=404)

    from django.db.models import Sum, Count, Avg

    bookings = Booking.objects.filter(barber=barber)
    completed = bookings.filter(status='completed')

    stats = completed.aggregate(
        total_revenue=Sum('price'),
        total_bookings=Count('id'),
        avg_ticket=Avg('price'),
    )

    # Unique clients
    unique_clients = completed.values('client_phone').distinct().count()

    # Top services
    top_services = (
        completed.values('service__name')
        .annotate(count=Count('id'))
        .order_by('-count')[:5]
    )

    return Response({
        'barber_id': barber.id,
        'barber_name': barber.display_name,
        'total_revenue': stats['total_revenue'] or 0,
        'total_bookings': stats['total_bookings'] or 0,
        'avg_ticket': round(stats['avg_ticket'] or 0),
        'unique_clients': unique_clients,
        'top_services': list(top_services),
    })

from django.http import JsonResponse
import json

def obtener_barberos_nativos(request):
    """Endpoint nativo de barberos para JS Vanilla. GET /api/barberos-nativos/"""
    activos = (
        Barber.objects.filter(is_available=True)
        .prefetch_related('specialties').order_by('display_order', 'id')
    )
    barberos = []
    for b in activos:
        especialidades = ', '.join([s.name for s in b.specialties.all()])
        barberos.append({
            'id': b.id,
            'nombre': b.display_name,
            'especialidad': especialidades,
            'avatar': b.avatar.url if b.avatar else None,
            'independiente': b.es_independiente,   # spec 005: fuera de "El primero libre"
        })
    return JsonResponse({'barberos': barberos}, safe=False)


@api_view(['GET'])
@permission_classes([AllowAny])
def reserva_barberos_view(request):
    """GET /api/reserva/barberos/[?servicio=<id>] — barberos de `/reservar/`
    en el orden de la web (spec 007, design §2.B).

    `{"fecha", "horizonte_dias", "barberos": [{"id", "nombre", "avatar",
    "bio", "independiente", "proxima": {"date", "time"} | null, "servicios"}]}`.
    No expone cuántas citas tiene cada uno (CA-12). Caché de 60 s por minuto
    (CA-11): la reserva igual se vuelve a validar en el servidor.
    """
    from django.core.cache import cache
    from .ranking import HORIZON_DAYS, booking_ranking

    servicio = None
    raw = (request.query_params.get('servicio') or '').strip()
    if raw:
        servicio = (Service.objects.filter(pk=raw, is_active=True).first() if raw.isdigit()
                    else Service.objects.filter(slug=raw, is_active=True).first())
        if servicio is None:
            return Response({'error': 'Servicio no válido'}, status=status.HTTP_400_BAD_REQUEST)

    now = timezone.localtime()
    key = f'reserva:barberos:{servicio.id if servicio else "-"}:{now:%Y-%m-%d %H:%M}'
    data = cache.get(key)
    if data is None:
        data = {
            'fecha': now.date().isoformat(),
            'horizonte_dias': HORIZON_DAYS,
            'barberos': booking_ranking(now=now, service=servicio),
        }
        cache.set(key, data, 60)
    return Response(data)


def _servicios_payload(barber):
    """Lo que ven el GET y el PUT de /api/admin/barbers/<id>/servicios/."""
    from apps.bookings.validators import offered_service_ids

    marcados = offered_service_ids(barber)
    servicios = []
    for s in (Service.objects.filter(is_active=True).select_related('exclusive_barber')
              .order_by('display_order', 'name')):
        if s.requires_consultation:
            grupo = 'consulta'
        elif 'dama' in (s.slug or '').lower():
            grupo = 'dama'
        else:
            grupo = 'hombre'
        servicios.append({
            'id': s.id,
            'name': s.name,
            'slug': s.slug,
            'category': s.category,
            'requires_consultation': s.requires_consultation,
            'exclusive_barber_id': s.exclusive_barber_id,
            'exclusive_barber_name': s.exclusive_barber.display_name if s.exclusive_barber_id else None,
            'grupo': grupo,
        })
    return {'barber_id': barber.id, 'service_ids': sorted(marcados), 'servicios': servicios}


@api_view(['GET', 'PUT'])
@permission_classes([IsAdminOrAboveWithWriteBatman])
def barber_servicios_view(request, barber_id):
    """GET/PUT /api/admin/barbers/<id>/servicios/ — "Servicios que presta"
    (spec 007, design §2.C).

    PUT `{"service_ids": [..]}` (JSON). Lista vacía = presta todos los
    servicios. Mismo permiso y mismo alcance que la ficha (`BarberAdminDetailView`):
    leen admin, operativo y socios; escriben admin y socios; el independiente
    solo existe para soporte (404 para el local). Se separa del PUT de la ficha
    porque en multipart no se puede mandar una lista vacía.
    """
    from apps.independientes.acceso import barberos_visibles

    barber = barberos_visibles(request.user, Barber.objects.all()).filter(pk=barber_id).first()
    if barber is None:
        return Response({'error': 'Barbero no encontrado'}, status=status.HTTP_404_NOT_FOUND)

    if request.method == 'GET':
        return Response(_servicios_payload(barber))

    ids = request.data.get('service_ids') if hasattr(request.data, 'get') else None
    if not isinstance(ids, list):
        return Response({'error': 'Envía service_ids como una lista de ids.'},
                        status=status.HTTP_400_BAD_REQUEST)
    try:
        ids = {int(i) for i in ids}
    except (TypeError, ValueError):
        return Response({'error': 'service_ids debe tener solo números.'},
                        status=status.HTTP_400_BAD_REQUEST)
    validos = set(Service.objects.filter(pk__in=ids, is_active=True).values_list('id', flat=True))
    if ids - validos:
        return Response({'error': 'Hay servicios que no existen o no están activos: '
                                  + ', '.join(str(i) for i in sorted(ids - validos))},
                        status=status.HTTP_400_BAD_REQUEST)

    from apps.bookings.validators import offered_service_ids
    antes = sorted(offered_service_ids(barber))
    with transaction.atomic():
        barber.specialties.set(sorted(ids))
    barber = Barber.objects.prefetch_related('specialties').get(pk=barber.pk)
    despues = sorted(offered_service_ids(barber))
    if antes != despues:
        nombres = dict(Service.objects.filter(pk__in=set(antes) | set(despues)).values_list('id', 'name'))
        entran = [nombres[i] for i in despues if i not in antes]
        salen = [nombres[i] for i in antes if i not in despues]
        resumen = ', '.join(nombres[i] for i in despues) if despues else 'todos los servicios'
        if barber.es_independiente:
            # Spec 005: lo del independiente va a su bitácora privada.
            from apps.independientes.services import registrar_evento
            registrar_evento(barber, request.user, 'servicios_editados', barber.pk,
                             antes=antes, despues=despues, entran=entran, salen=salen)
        else:
            from apps.analytics.models import log_audit
            log_audit(
                user=request.user, action='update', obj=barber,
                changes={'specialties': [antes, despues]}, request=request,
                extra_data={
                    'msg': f'Servicios que presta {barber.display_name}: {resumen}',
                    'entran': entran, 'salen': salen,
                },
            )
    return Response(_servicios_payload(barber))


# ─── Barber Unavailability ────────────────────────────────

@api_view(['GET', 'POST'])
@permission_classes([HorarioDelBarbero])
def barber_unavailability_list(request, barber_id):
    """
    GET  /api/admin/barbers/{id}/unavailability/ — lista bloqueos
         (?date_from=YYYY-MM-DD para omitir los ya pasados)
    POST /api/admin/barbers/{id}/unavailability/ — crear bloqueo
    Body JSON: {date, start_time, end_time, reason?}
    """
    barber = get_object_or_404(Barber, pk=barber_id)

    if request.method == 'GET':
        items = BarberUnavailability.objects.filter(barber=barber)
        date_from = request.query_params.get('date_from')
        if date_from:
            try:
                items = items.filter(
                    date__gte=datetime.strptime(date_from, '%Y-%m-%d').date()
                )
            except ValueError:
                return Response({'error': 'date_from inválido (use YYYY-MM-DD).'},
                                status=status.HTTP_400_BAD_REQUEST)
        data = [{
            'id': u.id,
            'date': u.date.strftime('%Y-%m-%d'),
            'start_time': u.start_time.strftime('%H:%M'),
            'end_time': u.end_time.strftime('%H:%M'),
            'all_day': _is_all_day_block(u),
            'reason': u.reason,
        } for u in items]
        return Response(data)

    # POST
    payload = request.data
    date_str = payload.get('date')
    start_str = payload.get('start_time')
    end_str = payload.get('end_time')
    reason = payload.get('reason', '')

    if not (date_str and start_str and end_str):
        return Response({'error': 'Faltan campos: date, start_time, end_time'},
                        status=status.HTTP_400_BAD_REQUEST)
    try:
        from datetime import date as _date, time as _time
        d = datetime.strptime(date_str, '%Y-%m-%d').date()
        s = datetime.strptime(start_str, '%H:%M').time()
        e = datetime.strptime(end_str, '%H:%M').time()
    except ValueError:
        return Response({'error': 'Formato incorrecto. Use YYYY-MM-DD y HH:MM'},
                        status=status.HTTP_400_BAD_REQUEST)

    if s >= e:
        return Response({'error': 'La hora de inicio debe ser anterior a la de fin'},
                        status=status.HTTP_400_BAD_REQUEST)

    # Detectar reservas activas que caigan dentro de la franja a bloquear.
    # No impedimos el bloqueo — solo devolvemos una advertencia para que el
    # barbero o admin contacte al cliente y reagende.
    block_start_dt = datetime.combine(d, s)
    block_end_dt = datetime.combine(d, e)
    conflicting = []
    for bk in Booking.objects.filter(
        barber=barber, date=d, status__in=['pending', 'confirmed']
    ).select_related('service'):
        bk_start = datetime.combine(d, bk.time)
        bk_end = bk_start + timedelta(minutes=barber.occupied_minutes(bk.duration_minutes))
        if block_start_dt < bk_end and block_end_dt > bk_start:
            conflicting.append(bk)

    u = BarberUnavailability.objects.create(
        barber=barber, date=d, start_time=s, end_time=e, reason=reason
    )

    response_data = {
        'id': u.id,
        'date': u.date.strftime('%Y-%m-%d'),
        'start_time': u.start_time.strftime('%H:%M'),
        'end_time': u.end_time.strftime('%H:%M'),
        'reason': u.reason,
    }
    if conflicting:
        detalles = ', '.join(
            f'{bk.client_name} a las {bk.time.strftime("%I:%M %p")}'
            for bk in conflicting
        )
        plural = 's' if len(conflicting) > 1 else ''
        response_data['warning'] = (
            f'Atención: ya hay {len(conflicting)} reserva{plural} agendada{plural} '
            f'con {barber.display_name} en esa franja '
            f'({s.strftime("%I:%M %p")}–{e.strftime("%I:%M %p")} del {d.strftime("%Y-%m-%d")}): '
            f'{detalles}. El bloqueo quedó aplicado, recuerda contactar al cliente '
            f'para reagendar.'
        )
    return Response(response_data, status=status.HTTP_201_CREATED)


@api_view(['POST'])
@permission_classes([HorarioDelBarbero])
def barber_unavailability_bulk_create(request, barber_id):
    """
    POST /api/admin/barbers/{id}/unavailability/bulk/

    Crea bloqueos en lote para un rango de fechas. Útil para
    vacaciones, descansos largos o ausencias programadas.

    Body JSON:
      {
        date_from: 'YYYY-MM-DD',         # inclusivo
        date_to:   'YYYY-MM-DD',         # inclusivo
        all_day:   true,                  # opcional, default false
        start_time: 'HH:MM',              # requerido si !all_day
        end_time:   'HH:MM',              # requerido si !all_day
        weekdays:  [0,1,2,3,4,5,6],       # opcional, lunes=0 .. domingo=6
        reason:    'Vacaciones',          # opcional
      }

    Devuelve: { created, total_conflicts, days_with_conflicts,
                warnings: [string...], summary_warning?: string }.
    """
    barber = get_object_or_404(Barber, pk=barber_id)
    payload = request.data

    df_str = payload.get('date_from')
    dt_str = payload.get('date_to')
    all_day = bool(payload.get('all_day'))
    weekdays = payload.get('weekdays')
    reason = (payload.get('reason') or '').strip()

    if not df_str or not dt_str:
        return Response({'error': 'Faltan date_from y date_to.'},
                        status=status.HTTP_400_BAD_REQUEST)

    try:
        date_from = datetime.strptime(df_str, '%Y-%m-%d').date()
        date_to = datetime.strptime(dt_str, '%Y-%m-%d').date()
    except ValueError:
        return Response({'error': 'Formato de fecha inválido (use YYYY-MM-DD).'},
                        status=status.HTTP_400_BAD_REQUEST)

    if date_from > date_to:
        return Response({'error': 'La fecha inicial debe ser anterior o igual a la final.'},
                        status=status.HTTP_400_BAD_REQUEST)

    if (date_to - date_from).days > 365:
        return Response({'error': 'El rango no puede exceder 365 días.'},
                        status=status.HTTP_400_BAD_REQUEST)

    if all_day:
        from datetime import time as _time
        s = _time(0, 0, 0)
        # 23:59:59 cierra el último minuto del día — antes usábamos 23:59:00
        # y una reserva a las 23:59 (con duración > 0) no se detectaba como
        # solape porque el chequeo es u_end > req_start (estricto).
        e = _time(23, 59, 59)
    else:
        s_str = payload.get('start_time')
        e_str = payload.get('end_time')
        if not s_str or not e_str:
            return Response({'error': 'Faltan start_time y end_time (o use all_day=true).'},
                            status=status.HTTP_400_BAD_REQUEST)
        try:
            s = datetime.strptime(s_str, '%H:%M').time()
            e = datetime.strptime(e_str, '%H:%M').time()
        except ValueError:
            return Response({'error': 'Formato de hora inválido (use HH:MM).'},
                            status=status.HTTP_400_BAD_REQUEST)
        if s >= e:
            return Response({'error': 'La hora desde debe ser anterior a la hora hasta.'},
                            status=status.HTTP_400_BAD_REQUEST)

    # Normalizar weekdays: si no viene o viene mal, asumir todos los días.
    if not isinstance(weekdays, list) or not weekdays:
        weekdays_set = {0, 1, 2, 3, 4, 5, 6}
    else:
        weekdays_set = set()
        for w in weekdays:
            try:
                wi = int(w)
                if 0 <= wi <= 6:
                    weekdays_set.add(wi)
            except (TypeError, ValueError):
                continue
        if not weekdays_set:
            return Response({'error': 'Selecciona al menos un día de la semana.'},
                            status=status.HTTP_400_BAD_REQUEST)

    # Iterar el rango y crear los bloqueos.
    created_ids = []
    conflicts_per_day = []
    cur = date_from
    one_day = timedelta(days=1)
    block_start_template_min = s.hour * 60 + s.minute
    block_end_template_min = e.hour * 60 + e.minute

    while cur <= date_to:
        if cur.weekday() not in weekdays_set:
            cur += one_day
            continue

        block_start_dt = datetime.combine(cur, s)
        block_end_dt = datetime.combine(cur, e)

        day_conflicts = []
        for bk in Booking.objects.filter(
            barber=barber, date=cur, status__in=['pending', 'confirmed']
        ):
            bk_start = datetime.combine(cur, bk.time)
            bk_end = bk_start + timedelta(minutes=barber.occupied_minutes(bk.duration_minutes))
            if block_start_dt < bk_end and block_end_dt > bk_start:
                day_conflicts.append(bk)

        u = BarberUnavailability.objects.create(
            barber=barber, date=cur, start_time=s, end_time=e, reason=reason
        )
        created_ids.append(u.id)

        if day_conflicts:
            names = ', '.join(
                f'{bk.client_name} ({bk.time.strftime("%I:%M %p")})'
                for bk in day_conflicts
            )
            conflicts_per_day.append({
                'date': cur.strftime('%d/%m/%Y'),
                'count': len(day_conflicts),
                'message': (
                    f'{cur.strftime("%d/%m/%Y")} ({len(day_conflicts)}): {names}'
                ),
            })

        cur += one_day

    total_conflicts = sum(c['count'] for c in conflicts_per_day)

    response_data = {
        'created': len(created_ids),
        'total_conflicts': total_conflicts,
        'days_with_conflicts': len(conflicts_per_day),
        'warnings': [c['message'] for c in conflicts_per_day],
    }
    if conflicts_per_day:
        response_data['summary_warning'] = (
            f'Se crearon {len(created_ids)} bloqueo(s). '
            f'{total_conflicts} reserva(s) en '
            f'{len(conflicts_per_day)} día(s) se cruzan con los bloqueos: contacta a los clientes para reagendar.'
        )
    return Response(response_data, status=status.HTTP_201_CREATED)


@api_view(['DELETE'])
@permission_classes([HorarioDelBarbero])
def barber_unavailability_delete(request, barber_id, unavail_id):
    """DELETE /api/admin/barbers/{id}/unavailability/{uid}/"""
    u = get_object_or_404(BarberUnavailability, pk=unavail_id, barber_id=barber_id)
    u.delete()
    return Response(status=status.HTTP_204_NO_CONTENT)


def _is_all_day_block(u):
    """Bloqueo de día completo: 00:00 → 23:59 (o 23:59:59)."""
    return u.start_time <= dt_time(0, 0) and u.end_time >= dt_time(23, 59)


@api_view(['POST'])
@permission_classes([HorarioDelBarbero])
def barber_unavailability_bulk_delete(request, barber_id):
    """POST /api/admin/barbers/{id}/unavailability/bulk-delete/  Body: {ids: [...]}

    Borra varios bloqueos de una vez (un rango completo, ej. vacaciones).
    Solo toca bloqueos de ESE barbero.
    """
    ids = request.data.get('ids')
    if not isinstance(ids, list) or not ids:
        return Response({'error': 'Envía la lista de ids a borrar.'},
                        status=status.HTTP_400_BAD_REQUEST)
    try:
        ids = [int(i) for i in ids]
    except (TypeError, ValueError):
        return Response({'error': 'ids inválidos.'}, status=status.HTTP_400_BAD_REQUEST)
    deleted, _ = BarberUnavailability.objects.filter(
        barber_id=barber_id, pk__in=ids
    ).delete()
    return Response({'deleted': deleted})


@api_view(['GET'])
@permission_classes([HorarioDelBarbero])
def barber_unavailability_conflicts(request, barber_id):
    """GET /api/admin/barbers/{id}/unavailability/conflicts/

    Citas ACTIVAS (pendientes/confirmadas) de hoy en adelante que caen dentro
    de un bloqueo del barbero (kind='block') o fuera de su horario de trabajo
    temporal (kind='hours'). Son las que hacen ver que "siguen agendando" con
    un barbero que no está: las que ya existían al crear el bloqueo/horario y
    las forzadas como walk-in. Hay que llamar al cliente y reagendar o cancelar.
    """
    from apps.bookings.validators import bookings_in_unavailability

    barber = get_object_or_404(Barber, pk=barber_id)
    today = timezone.localdate()
    data = [
        _conflict_row(barber, hit['booking'], 'block', hit['block'].created_at, block=hit['block'])
        for hit in bookings_in_unavailability(barber=barber, date_from=today)
    ]

    work_hours = list(barber.work_hours.filter(date_to__gte=today))
    if work_hours:
        seen = {row['id'] for row in data}
        for bk in Booking.objects.filter(
            barber=barber, date__gte=today, status__in=['pending', 'confirmed'],
        ).select_related('service').order_by('date', 'time'):
            wh = barber.work_hours_for(bk.date, work_hours)
            if bk.id in seen or wh is None:
                continue
            end = datetime.combine(bk.date, bk.time) + timedelta(
                minutes=barber.occupied_minutes(bk.duration_minutes)
            )
            if barber.window_violation(bk.date, bk.time, end.time()):
                data.append(_conflict_row(barber, bk, 'hours', wh.created_at, work_hours=wh))
        data.sort(key=lambda row: (row['date'], row['time']))
    return Response(data)


def _conflict_row(barber, bk, kind, rule_created_at, block=None, work_hours=None):
    end = datetime.combine(bk.date, bk.time) + timedelta(
        minutes=barber.occupied_minutes(bk.duration_minutes)
    )
    row = {
        'id': bk.id,
        'kind': kind,
        'client_name': bk.client_name,
        'client_phone': bk.client_phone,
        'service_name': bk.service.name if bk.service else '',
        'date': bk.date.strftime('%Y-%m-%d'),
        'time': bk.time.strftime('%H:%M'),
        'end_time': end.strftime('%H:%M'),
        'status': bk.status,
        'is_walk_in': bk.is_walk_in,
        'forced': 'bloqueo de inactividad' in (bk.notes or ''),
        'created_before_block': bk.created_at < rule_created_at,
    }
    if block is not None:
        row['block'] = {
            'start_time': block.start_time.strftime('%H:%M'),
            'end_time': block.end_time.strftime('%H:%M'),
            'all_day': _is_all_day_block(block),
            'reason': block.reason,
        }
    if work_hours is not None:
        row['work_hours'] = {
            'start_time': work_hours.start_time.strftime('%H:%M'),
            'end_time': work_hours.end_time.strftime('%H:%M'),
        }
    return row


# ─── Horario de trabajo temporal ──────────────────────────

def _work_hours_json(wh):
    return {
        'id': wh.id,
        'date_from': wh.date_from.strftime('%Y-%m-%d'),
        'date_to': wh.date_to.strftime('%Y-%m-%d'),
        'weekdays': wh.weekdays or [],
        'start_time': wh.start_time.strftime('%H:%M'),
        'end_time': wh.end_time.strftime('%H:%M'),
        'reason': wh.reason,
    }


@api_view(['GET', 'POST'])
@permission_classes([HorarioDelBarbero])
def barber_work_hours_list(request, barber_id):
    """
    GET  /api/admin/barbers/{id}/work-hours/ — horarios vigentes (de hoy en adelante)
    POST /api/admin/barbers/{id}/work-hours/ — "trabaja de X a Y entre tal y tal fecha"
    Body JSON: {date_from, date_to, start_time, end_time, weekdays?: [0..6], reason?}

    Es la alternativa al bloqueo: en vez de tapar las horas en que NO trabaja,
    se dice en cuáles SÍ. Fuera de esa franja la web no lo ofrece.
    """
    barber = get_object_or_404(Barber, pk=barber_id)

    if request.method == 'GET':
        items = barber.work_hours.filter(date_to__gte=timezone.localdate())
        return Response([_work_hours_json(wh) for wh in items])

    payload = request.data
    try:
        date_from = datetime.strptime(payload.get('date_from') or '', '%Y-%m-%d').date()
        date_to = datetime.strptime(payload.get('date_to') or '', '%Y-%m-%d').date()
    except ValueError:
        return Response({'error': 'Fechas inválidas (use YYYY-MM-DD).'},
                        status=status.HTTP_400_BAD_REQUEST)
    try:
        start = datetime.strptime(payload.get('start_time') or '', '%H:%M').time()
        end = datetime.strptime(payload.get('end_time') or '', '%H:%M').time()
    except ValueError:
        return Response({'error': 'Horas inválidas (use HH:MM).'},
                        status=status.HTTP_400_BAD_REQUEST)
    if date_from > date_to:
        return Response({'error': 'La fecha inicial debe ser anterior o igual a la final.'},
                        status=status.HTTP_400_BAD_REQUEST)
    if (date_to - date_from).days > 365:
        return Response({'error': 'El rango no puede exceder 365 días.'},
                        status=status.HTTP_400_BAD_REQUEST)
    if start >= end:
        return Response({'error': 'La hora de inicio debe ser anterior a la de fin.'},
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

    wh = BarberWorkHours.objects.create(
        barber=barber, date_from=date_from, date_to=date_to, weekdays=weekdays,
        start_time=start, end_time=end, reason=(payload.get('reason') or '').strip()[:255],
    )

    # Citas activas que quedan por fuera del nuevo horario (para avisar).
    outside = 0
    for bk in Booking.objects.filter(
        barber=barber, date__range=(max(date_from, timezone.localdate()), date_to),
        status__in=['pending', 'confirmed'],
    ):
        if not wh.applies_to(bk.date):
            continue
        bk_end = datetime.combine(bk.date, bk.time) + timedelta(
            minutes=barber.occupied_minutes(bk.duration_minutes)
        )
        if barber.window_violation(bk.date, bk.time, bk_end.time()):
            outside += 1

    data = _work_hours_json(wh)
    data['outside_count'] = outside
    return Response(data, status=status.HTTP_201_CREATED)


@api_view(['GET', 'POST'])
@permission_classes([HorarioDelBarbero])
def barber_work_hours_mode(request, barber_id):
    """GET/POST /api/admin/barbers/{id}/work-hours/mode/  Body: {only_custom_hours: bool}

    Modo "horario a elección": encendido, el barbero solo recibe reservas en
    los horarios de trabajo que él abra; apagado, rige su horario semanal.
    """
    barber = get_object_or_404(Barber, pk=barber_id)
    if request.method == 'POST':
        value = request.data.get('only_custom_hours')
        if not isinstance(value, bool):
            return Response({'error': 'only_custom_hours debe ser true o false.'},
                            status=status.HTTP_400_BAD_REQUEST)
        barber.only_custom_hours = value
        barber.save(update_fields=['only_custom_hours'])
    return Response({'only_custom_hours': barber.only_custom_hours})


@api_view(['DELETE'])
@permission_classes([HorarioDelBarbero])
def barber_work_hours_delete(request, barber_id, wh_id):
    """DELETE /api/admin/barbers/{id}/work-hours/{wid}/"""
    wh = get_object_or_404(BarberWorkHours, pk=wh_id, barber_id=barber_id)
    wh.delete()
    return Response(status=status.HTTP_204_NO_CONTENT)


# ─── Comisión por servicio (spec 006) ────────────────────
# "En ESTE servicio el barbero gana X %" (Frank: 60 % en Color y Keratina). Va
# sobre el total cobrado y aplica a los cobros desde que se guarda: lo ya
# cobrado no cambia. Ven: admin, operativo y socios. Cambian: solo socios.

def _commission_rules_payload(barber, request):
    from .models import BarberServiceCommission
    from .serializers import BarberServiceCommissionSerializer

    rules = (
        BarberServiceCommission.objects.filter(barber=barber)
        .select_related('service', 'updated_by', 'created_by')
    )
    profile = getattr(request.user, 'profile', None)
    return {
        'barber_id': barber.id,
        'barber_name': barber.display_name,
        'profile_percentage': float(barber.commission_percentage),
        'rules': BarberServiceCommissionSerializer(rules, many=True).data,
        'can_edit': bool(profile and profile.is_superadmin),
    }


def _pct_txt(value):
    from .models import format_pct
    return f'{format_pct(value)}%'


@api_view(['GET', 'POST'])
@permission_classes([IsAdminOrAbove])
def barber_commission_rules(request, barber_id):
    """GET/POST /api/admin/barbers/{id}/commission-rules/

    GET → `{profile_percentage, rules: [...], can_edit}`.
    POST `{service_id, percentage}` (solo socios) → crea o actualiza la
    excepción de ese servicio (una por barbero y servicio). 400 si el barbero
    o el servicio no existen o si el % no está entre 0 y 100.
    """
    from decimal import Decimal, InvalidOperation
    from django.db import transaction
    from apps.analytics.models import log_audit
    from apps.users.permissions import IsSuperAdmin
    from .models import BarberServiceCommission
    from .serializers import BarberServiceCommissionSerializer

    barber = Barber.objects.filter(pk=barber_id).first()
    if request.method == 'GET':
        if barber is None:
            return Response({'error': 'Barbero no encontrado'}, status=status.HTTP_404_NOT_FOUND)
        return Response(_commission_rules_payload(barber, request))

    if not IsSuperAdmin().has_permission(request, None):
        return Response({'error': 'Solo los socios pueden cambiar la comisión por servicio.'},
                        status=status.HTTP_403_FORBIDDEN)
    if barber is None:
        return Response({'error': 'El barbero no existe.'}, status=status.HTTP_400_BAD_REQUEST)

    try:
        service = Service.objects.get(pk=int(request.data.get('service_id')))
    except (TypeError, ValueError, Service.DoesNotExist):
        return Response({'error': 'El servicio no existe.'}, status=status.HTTP_400_BAD_REQUEST)

    raw = request.data.get('percentage')
    try:
        pct = Decimal(str(raw).strip().replace(',', '.'))
    except (InvalidOperation, ValueError):
        pct = None
    if raw in (None, '') or pct is None or not pct.is_finite() or pct < 0 or pct > 100:
        return Response({'error': 'El porcentaje tiene que estar entre 0 y 100.'},
                        status=status.HTTP_400_BAD_REQUEST)
    pct = pct.quantize(Decimal('0.01'))

    with transaction.atomic():
        # Serializa dos guardados del mismo barbero (PostgreSQL).
        Barber.objects.select_for_update().filter(pk=barber.pk).first()
        rule = BarberServiceCommission.objects.filter(barber=barber, service=service).first()
        created = rule is None
        if created:
            before = barber.commission_percentage
            rule = BarberServiceCommission.objects.create(
                barber=barber, service=service, percentage=pct,
                created_by=request.user, updated_by=request.user,
            )
            before_txt = f'{_pct_txt(before)} (perfil)'
        else:
            before = rule.percentage
            rule.percentage = pct
            rule.updated_by = request.user
            rule.save(update_fields=['percentage', 'updated_by', 'updated_at'])
            before_txt = _pct_txt(before)
        log_audit(
            user=request.user,
            action='create' if created else 'update',
            obj=rule,
            changes={
                'barber': barber.display_name,
                'service': service.name,
                'percentage': [str(before), str(pct)],
            },
            request=request,
            extra_data={'msg': (
                f'Comisión de {barber.display_name} en {service.name}: '
                f'{before_txt} → {_pct_txt(pct)}'
            )},
        )

    rule = BarberServiceCommission.objects.select_related(
        'service', 'updated_by', 'created_by').get(pk=rule.pk)
    return Response(BarberServiceCommissionSerializer(rule).data,
                    status=status.HTTP_201_CREATED if created else status.HTTP_200_OK)


@api_view(['DELETE'])
@permission_classes([IsAdminOrAbove])
def barber_commission_rule_delete(request, barber_id, rule_id):
    """DELETE /api/admin/barbers/{id}/commission-rules/{rule_id}/ (solo socios).

    Los cobros siguientes vuelven al % del perfil; lo ya cobrado no cambia.
    """
    from django.db import transaction
    from apps.analytics.models import log_audit
    from apps.users.permissions import IsSuperAdmin
    from .models import BarberServiceCommission

    if not IsSuperAdmin().has_permission(request, None):
        return Response({'error': 'Solo los socios pueden cambiar la comisión por servicio.'},
                        status=status.HTTP_403_FORBIDDEN)
    rule = get_object_or_404(
        BarberServiceCommission.objects.select_related('barber', 'service'),
        pk=rule_id, barber_id=barber_id,
    )
    profile_pct = rule.barber.commission_percentage
    with transaction.atomic():
        log_audit(
            user=request.user,
            action='delete',
            obj=rule,
            changes={
                'barber': rule.barber.display_name,
                'service': rule.service.name,
                'percentage': [str(rule.percentage), str(profile_pct)],
            },
            request=request,
            extra_data={'msg': (
                f'Comisión de {rule.barber.display_name} en {rule.service.name}: '
                f'{_pct_txt(rule.percentage)} → {_pct_txt(profile_pct)} (vuelve al perfil)'
            )},
        )
        rule.delete()
    return Response(status=status.HTTP_204_NO_CONTENT)


# ─── Gallery ─────────────────────────────────────────────

def _borrar_archivos(model, archivos):
    """Borra del almacenamiento (Cloudinary en producción, media/ en local)
    los archivos de un registro ya eliminado. Nunca levanta: si el
    almacenamiento falla, el registro ya se borró y el error queda en el log."""
    for campo, archivo in archivos:
        nombre = archivo.name
        # Si otra fila sigue mostrando el mismo archivo, no se toca.
        if model.objects.filter(**{campo: nombre}).exists():
            continue
        try:
            archivo.delete(save=False)
        except Exception:
            logger.exception('No se pudo borrar el archivo %s (%s.%s)', nombre, model.__name__, campo)


class _BorraArchivosAlEliminar:
    """Spec 003, P-5 (Juan, 11-dic-2026): borrar una foto o un reel desde el
    panel borra también su archivo. Antes solo se borraba la fila y el archivo
    se quedaba guardado en Cloudinary sin que nadie lo viera.

    El archivo se borra después del commit, así un error del almacenamiento
    nunca deja la fila a medias ni cambia la respuesta (204)."""
    campos_de_archivo = ()

    def perform_destroy(self, instance):
        model = type(instance)
        archivos = [(c, getattr(instance, c)) for c in self.campos_de_archivo if getattr(instance, c)]
        instance.delete()
        transaction.on_commit(lambda: _borrar_archivos(model, archivos))


class GalleryPublicListView(generics.ListAPIView):
    """GET /api/gallery/ — lista pública de imágenes."""
    queryset = GalleryImage.objects.select_related('barber').all()
    serializer_class = GalleryImageSerializer
    permission_classes = [AllowAny]
    pagination_class = None


class GalleryAdminListCreateView(generics.ListCreateAPIView):
    """GET/POST /api/admin/gallery/"""
    queryset = GalleryImage.objects.select_related('barber').all()
    serializer_class = GalleryImageSerializer
    permission_classes = [IsAdminOrAbove]
    parser_classes = [MultiPartParser, FormParser, JSONParser]
    pagination_class = None

    def create(self, request, *args, **kwargs):
        # SEC-12: validar la imagen antes de delegar en el serializer.
        error = _validate_upload(
            request.FILES.get('image'),
            _IMAGE_EXTENSIONS, _IMAGE_MAX_BYTES, 'imagen',
        )
        if error:
            return Response({'error': error}, status=status.HTTP_400_BAD_REQUEST)
        return super().create(request, *args, **kwargs)


class GalleryAdminDetailView(_BorraArchivosAlEliminar, generics.RetrieveUpdateDestroyAPIView):
    """GET/PUT/DELETE /api/admin/gallery/{id}/ — DELETE también borra el archivo."""
    campos_de_archivo = ('image',)
    queryset = GalleryImage.objects.all()
    serializer_class = GalleryImageSerializer
    permission_classes = [IsAdminOrAbove]
    parser_classes = [MultiPartParser, FormParser, JSONParser]


# ─── Reels ──────────────────────────────────────────────

class ReelPublicListView(generics.ListAPIView):
    """GET /api/reels/ — lista pública de reels activos."""
    queryset = Reel.objects.filter(is_active=True).select_related('barber')
    serializer_class = ReelSerializer
    permission_classes = [AllowAny]
    pagination_class = None


class ReelAdminListCreateView(generics.ListCreateAPIView):
    """GET/POST /api/admin/reels/ — lista completa y subir reel."""
    queryset = Reel.objects.all().select_related('barber')
    serializer_class = ReelSerializer
    permission_classes = [IsAdminOrAbove]
    parser_classes = [MultiPartParser, FormParser, JSONParser]
    pagination_class = None

    def create(self, request, *args, **kwargs):
        # SEC-12: validar el video (y la miniatura si viene) antes de guardar.
        # Reel.video usa RawMediaCloudinaryStorage y no pasa por Pillow.
        error = _validate_upload(
            request.FILES.get('video'),
            _VIDEO_EXTENSIONS, _VIDEO_MAX_BYTES, 'video',
        )
        if error:
            return Response({'error': error}, status=status.HTTP_400_BAD_REQUEST)
        thumb_error = _validate_upload(
            request.FILES.get('thumbnail'),
            _IMAGE_EXTENSIONS, _IMAGE_MAX_BYTES, 'miniatura',
        )
        if thumb_error:
            return Response({'error': thumb_error}, status=status.HTTP_400_BAD_REQUEST)
        return super().create(request, *args, **kwargs)


class ReelAdminDetailView(_BorraArchivosAlEliminar, generics.RetrieveUpdateDestroyAPIView):
    """GET/PUT/DELETE /api/admin/reels/{id}/ — DELETE también borra video y miniatura."""
    campos_de_archivo = ('video', 'thumbnail')
    queryset = Reel.objects.all()
    serializer_class = ReelSerializer
    permission_classes = [IsAdminOrAbove]
    parser_classes = [MultiPartParser, FormParser, JSONParser]


# ─── Dashboard Barberos (Panel Web) ──────────────────────

@login_required
def dashboard_barbero(request):
    """Vista para el panel privado del barbero.
    Lista sus reservas pendientes/confirmadas del día o futuras.
    """
    try:
        barbero = request.user.barber_profile
    except Barber.DoesNotExist:
        # En caso de que un admin u otro rol sin perfil de barbero ingrese
        return render(request, 'barberos/dashboard.html', {
            'error_perfil': True
        })

    # Citas asignadas al barbero en estado pendente o confirmado
    citas = Booking.objects.filter(
        barber=barbero,
        status__in=['pending', 'confirmed']
    ).order_by('date', 'time')

    profile = getattr(request.user, 'profile', None)
    es_operativo = bool(profile and profile.role in ('operational_admin', 'superadmin'))

    return render(request, 'barberos/dashboard.html', {
        'barbero': barbero,
        'citas': citas,
        'es_operativo': es_operativo,
    })


@login_required
def reservas_generales(request):
    """Apartado para el admin operativo (Frank): ver TODAS las reservas de todos
    los barberos y poder cancelarlas o reagendarlas.

    Reutiliza los endpoints existentes de /api/admin/bookings/ (que ya permiten al
    operational_admin ver todo, cancelar y reagendar). Acceso solo para el admin
    operativo o superadmin; cualquier otro barbero es redirigido a su agenda.
    """
    profile = getattr(request.user, 'profile', None)
    if not (profile and profile.role in ('operational_admin', 'superadmin')):
        return redirect('barbers_pages:dashboard_barbero')

    barbero = getattr(request.user, 'barber_profile', None)
    from apps.independientes.acceso import barberos_visibles
    barbers = barberos_visibles(request.user).order_by('display_name')   # spec 005

    return render(request, 'barberos/reservas_generales.html', {
        'barbero': barbero,
        'barbers': barbers,
    })


@login_required
def pagos_vales(request):
    """Apartado para el admin operativo (Frank): gestionar pagos y vales/adelantos
    de los barberos desde el área de barbero (sin entrar al panel admin completo).

    Reutiliza los endpoints de /api/admin/cashflow/barber-payments/ (que ya permiten
    al operational_admin ver, dar vales, anularlos y liquidar). Acceso solo para el
    admin operativo o superadmin; cualquier otro barbero es redirigido a su agenda.
    """
    profile = getattr(request.user, 'profile', None)
    if not (profile and profile.role in ('operational_admin', 'superadmin')):
        return redirect('barbers_pages:dashboard_barbero')

    barbero = getattr(request.user, 'barber_profile', None)
    return render(request, 'barberos/pagos_vales.html', {
        'barbero': barbero,
    })


@login_required
@require_POST
def finalizar_cita(request):
    """Endpoint llamado por el dashboard del barbero al finalizar una cita."""
    cita_id = request.POST.get('cita_id')
    observaciones = request.POST.get('observaciones', '').strip()
    
    if not observaciones:
        observaciones = 'Sin observaciones'

    cita = get_object_or_404(Booking, id=cita_id)

    # SEGURIDAD IDOR: validar que solo el barbero dueño de la cita pueda completarla.
    # Guardar contra None ANTES de desreferenciar cita.barber.user para no lanzar
    # AttributeError (500) en citas sin barbero asignado.
    barbero = getattr(request.user, 'barber_profile', None)
    if barbero is None or cita.barber is None or cita.barber.user != request.user:
        return JsonResponse({'ok': False, 'error': 'No autorizado para modificar esta cita'}, status=403)

    # No marcar 'completed': process_checkout (cashflow) rechaza reservas ya
    # 'completed' y la cita nunca podría facturarse (sin Sale, sin comisión).
    # Dejarla 'confirmed' la mantiene cobrable; completed_at registra la atención.
    cita.status = 'confirmed'
    cita.notes = observaciones

    # Fijar el timestamp de finalización para dejar constancia de que fue atendida
    cita.completed_at = timezone.now()

    cita.save()

    return JsonResponse({'ok': True})
