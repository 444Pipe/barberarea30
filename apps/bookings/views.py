"""Bookings views — public creation and admin CRUD with filters."""
import csv
import logging
from datetime import datetime

from django.http import HttpResponse, Http404
from django.db import transaction
from django.db.models import Count
from django.utils import timezone
from django.core.signing import Signer, BadSignature
from django.shortcuts import render, get_object_or_404, redirect
from django.contrib import messages

from rest_framework import generics, status
from rest_framework.decorators import api_view, permission_classes, authentication_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from apps.users.permissions import IsAdminOrAbove, IsBarberOrAbove, IsBatmanOrSuperadmin
from apps.users.decorators import staff_required
from apps.barbers.models import Barber
from apps.barbers.models import BarberUnavailability
from apps.services.models import Service
from .models import Booking, BlockedDate
from .serializers import BookingCreateSerializer, BookingAdminSerializer, BlockedDateSerializer

logger = logging.getLogger(__name__)


# ─── Public ──────────────────────────────────────────────
from django.views.generic import TemplateView

class HomeView(TemplateView):
    """Renderiza la página principal con el listado de profesionales dinámico."""
    template_name = 'public/index.html'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        # Obtenemos los barberos disponibles y los ordenamos
        context['barbers'] = Barber.objects.filter(is_available=True).order_by('display_order', 'display_name')
        return context

def reservar_redirect_view(request):
    """La vieja /booking/ (y /reservar sin barra) → página /reservar/.

    Conserva los parámetros (servicio, barbero) para que un enlace de Google o
    de una historia llegue con el servicio ya elegido. El #ancla de los enlaces
    viejos (/booking/#gold-exclusive) la conserva el navegador en la redirección.
    """
    qs = request.GET.urlencode()
    return redirect('/reservar/' + (f'?{qs}' if qs else ''))


@api_view(['GET'])
@authentication_classes([])
@permission_classes([AllowAny])
def public_blocked_dates_list(request):
    """GET /api/blocked-dates/ — listar fechas bloqueadas para el frontend."""
    try:
        # BIZ-11: usar la fecha local (America/Bogota), no la UTC. Con timezone.now()
        # la fecha "avanzaba" de noche y el bloqueo de "hoy" desaparecía del listado.
        blocked = BlockedDate.objects.filter(date__gte=timezone.localdate())
        serializer = BlockedDateSerializer(blocked, many=True)
        return Response(serializer.data)
    except Exception:
        # SEC-11: no exponer el traceback en la respuesta. Se registra en el log
        # del servidor y al cliente se le devuelve un mensaje genérico.
        from django.http import JsonResponse
        logger.exception('Error al listar fechas bloqueadas públicas')
        return JsonResponse({
            'ok': False,
            'error': 'No se pudieron cargar las fechas bloqueadas.',
        }, status=500)


def _slot_problem(barber, service, req_d, req_t, *, is_walk_in):
    """Revisa si `barber` puede tomar el servicio en req_d/req_t.

    Devuelve None si está libre, o una tupla (tipo, mensaje) con tipo:
      'conflict' → local cerrado (BlockedDate) o cruce con otra cita (firme)
      'schedule' → fuera del horario del barbero (los walk-in están exentos)
      'block'    → cae sobre un bloqueo de inactividad del barbero
    Es el ÚNICO chequeo de la creación: se usa al elegir barbero y otra vez
    dentro de la transacción, ya con el barbero bloqueado con select_for_update.
    """
    from datetime import datetime as _dt, timedelta as _td
    from .validators import check_booking_conflict, closing_problem, unavailability_conflict

    dur = barber.effective_duration_minutes(service)
    err = check_booking_conflict(
        barber=barber, date=req_d, time=req_t,
        duration_minutes=dur, check_unavailability=False,
    )
    if err:
        return ('conflict', err)

    # Servicios que deben terminar antes del cierre (Keratina): también en
    # walk-in, que no revisa el horario.
    late = closing_problem(barber, service, req_d, req_t, dur)
    if late:
        return ('schedule', late)

    # Horario del barbero (festivo → dominical, horario de trabajo, "a
    # elección"), recortado por el horario especial del local si lo hay: un día
    # con horario especial ya no deja reservar a quien descansa. Los walk-in
    # (presenciales) quedan exentos: registran algo que está pasando en el local.
    if not is_walk_in:
        req_end = _dt.combine(req_d, req_t) + _td(minutes=barber.occupied_minutes(dur))
        violation = barber.window_violation(
            req_d, req_t, req_end.time(), window=barber.window_for_service(req_d, service),
        )
        if violation:
            return ('schedule', violation)

    block = unavailability_conflict(barber, req_d, req_t, dur)
    if block:
        return ('block', block)
    return None


def _es_cita_indep(booking):
    return bool(booking.barber_id and booking.barber.es_independiente)


def _evento_cita(booking, request, accion, **datos):
    """Spec 005: lo que pasa con una cita del independiente va a SU bitácora
    privada, nunca al AuditLog del local. Si la crea soporte, queda dicho."""
    from apps.independientes.acceso import es_soporte
    from apps.independientes.services import registrar_evento
    user = getattr(request, 'user', None) if request is not None else None
    if accion == 'cita_creada' and es_soporte(user):
        accion = 'cita_creada_por_soporte'
    registrar_evento(booking.barber, user, accion, booking.pk, **datos)


def _es_dueno_indep(user, barber):
    from apps.independientes.acceso import es_dueno
    return es_dueno(user, barber)


def _bloquear_silla(barber):
    """select_for_update de todos los Barber de la misma persona, por id."""
    list(Barber.objects.select_for_update().filter(id__in=sorted(barber.silla_ids())).order_by('id'))


def _cita_repetida(data, req_d):
    """Aviso si ese celular ya tiene una cita activa ese día, o None.

    La hora solo se dice si también coincide el nombre: esto es público y no
    debe servir para averiguar a qué hora va otra persona. Tampoco dice con quién.
    """
    from apps.clients.loyalty import phone_key

    clave = phone_key(str(data.get('client_phone') or ''))
    if len(clave) < 7:
        return None
    citas = [
        (nombre, hora) for nombre, telefono, hora in
        Booking.objects.filter(date=req_d, status__in=['pending', 'confirmed'])
        .order_by('time').values_list('client_name', 'client_phone', 'time')
        if phone_key(telefono) == clave
    ]
    if not citas:
        return None
    nombre = ' '.join(str(data.get('client_name') or '').split()).casefold()
    for otro, hora in citas:
        if ' '.join(otro.split()).casefold() == nombre:
            return f"Ya tienes una cita ese día a las {hora.strftime('%I:%M %p').lstrip('0')}. ¿Esta es para otra persona?"
    return 'Ya hay una cita ese día con este celular. ¿Esta es para otra persona?'


def _create_booking(request, data, *, is_walk_in, force=False):
    """Crea una reserva. Lo comparten el sitio público y el walk-in del panel.

    Todas las validaciones pasan por `_slot_problem`. Si la fecha u hora no se
    pueden leer se responde 400: antes un formato raro hacía que se saltaran
    TODOS los chequeos de bloqueo (un `except Exception` dejaba pasar la cita).
    """
    from .validators import parse_booking_date, parse_booking_time

    override_block_note = None
    if is_walk_in:
        data['client_name'] = data.get('client_name') or 'Cliente General'
        data['privacy_accepted'] = True  # Walk-in creado por el personal
    elif str(data.get('privacy_accepted', '')).lower() != 'true':
        return Response({'error': 'Debe aceptar los términos y condiciones (Habeas Data).'}, status=400)
    # El flag lo decide el endpoint, nunca el cliente.
    data['is_walk_in'] = is_walk_in

    # 1. Validar servicio
    try:
        service = Service.objects.get(pk=data.get('service_id'), is_active=True)
    except (Service.DoesNotExist, ValueError, TypeError):
        return Response({'error': 'Servicio no válido'}, status=400)

    # 1b. Servicios "a consulta" (Color, Keratina) no se reservan online. En el
    #     walk-in del panel sí (Cristian, 21-dic-2026), con el precio acordado
    #     con el cliente: no tienen precio fijo. El exclusivo (solo Franko) lo
    #     sigue aplicando `exclusive_barber_problem` más abajo.
    agreed_price = None
    if service.requires_consultation and is_walk_in:
        import re
        from decimal import Decimal, InvalidOperation
        raw = data.get('agreed_price')
        if isinstance(raw, str):
            raw = re.sub(r'\D', '', raw)   # "$250.000" → "250000" (COP, sin centavos)
        try:
            agreed_price = Decimal(str(raw or 0)).quantize(Decimal('1'))
        except (InvalidOperation, ValueError):
            agreed_price = Decimal('0')
        if not agreed_price.is_finite() or agreed_price <= 0 or agreed_price >= Decimal('100000000'):
            return Response({
                'ok': False,
                'error': f'{service.name} no tiene precio fijo: escribe el precio acordado con el cliente.',
                'requires_agreed_price': True,
            }, status=400)
    elif service.requires_consultation:
        return Response({
            'error': (
                f'El servicio "{service.name}" es por consulta. '
                'Por favor contáctanos por WhatsApp para acordar fecha, '
                'precio y detalles.'
            ),
            'requires_consultation': True,
        }, status=400)

    # 1c. Fecha y hora: se parsean UNA vez. Si no se pueden leer → 400.
    try:
        req_d = parse_booking_date(data.get('date'))
        req_t = parse_booking_time(data.get('time'))
    except (ValueError, TypeError):
        return Response({
            'ok': False,
            'error': 'Fecha u hora inválida. Usa el formato AAAA-MM-DD y HH:MM.',
        }, status=400)
    data['date'] = req_d.strftime('%Y-%m-%d')
    data['time'] = req_t.strftime('%H:%M')

    # 2. "Cualquier barbero" vs barbero específico
    barber_id = data.get('barber_id')
    any_barber = not barber_id or str(barber_id).lower() == 'any'

    if any_barber:
        # Spec 005 (P-D4c): el perfil independiente nunca entra en "El primero libre".
        candidates = Barber.objects.locales().filter(is_available=True).order_by('display_order', 'id')
        if service.exclusive_barber:
            candidates = candidates.filter(id=service.exclusive_barber.id)
            if not candidates.exists():
                return Response({'error': 'El barbero asignado para este servicio exclusivo no está disponible.'}, status=400)
        # Spec 007: solo entre los que prestan ese servicio ("Servicios que presta").
        from .validators import barber_offers
        candidates = [b for b in candidates.prefetch_related('specialties')
                      if barber_offers(b, service)]
        if not candidates:
            return Response({'error': 'Ningún barbero disponible presta ese servicio.'}, status=400)
        # "El primero libre": entre los barberos SIN cruces, dentro de su
        # horario y SIN bloqueo, el que tenga MENOS citas ese día, para repartir
        # las reservas web (decisión del dueño, nov-2026; antes se llevaba todo
        # el primero de la lista). Empate → orden de siempre (display_order, id).
        # "Cualquiera" nunca fuerza sobre un bloqueo.
        free = [b for b in candidates
                if _slot_problem(b, service, req_d, req_t, is_walk_in=is_walk_in) is None]
        if not free:
            return Response({'error': 'No hay barberos disponibles en la franja horaria seleccionada.'}, status=400)
        load = dict(
            Booking.objects.filter(barber__in=free, date=req_d)
            .exclude(status='cancelled')
            .values_list('barber').annotate(n=Count('id'))
        )
        barber = min(free, key=lambda b: (load.get(b.id, 0), b.display_order, b.id))
    else:
        try:
            barber = Barber.objects.get(pk=barber_id, is_available=True)
        except (Barber.DoesNotExist, ValueError, TypeError):
            return Response({'error': 'Barbero no disponible'}, status=400)
        # Exclusivo (spec 002) y "Servicios que presta" (spec 007): una sola regla.
        from .validators import service_barber_problem
        not_his = service_barber_problem(service, barber)
        if not_his:
            return Response({'error': not_his}, status=400)

    # Mismo celular, mismo día: se avisa, no se bloquea (un papá reserva para él
    # y su hijo). Solo si la página sabe mostrar el aviso (`avisa_repetida`).
    if (not is_walk_in and str(data.get('avisa_repetida', '')).lower() == 'true'
            and str(data.get('confirma_repetida', '')).lower() != 'true'):
        aviso = _cita_repetida(data, req_d)
        if aviso:
            return Response({'ok': False, 'cita_repetida': True, 'error': aviso}, status=409)

    # ── Nivel 2: chequeo final + creación, serializados por barbero ─────────
    # BIZ-06: select_for_update dentro de la transacción ordena dos requests
    # concurrentes para el mismo barbero: el segundo espera el commit del
    # primero y su chequeo ya ve la reserva recién creada.
    with transaction.atomic():
        # Misma silla (spec 005): se bloquean TODOS los perfiles de la persona,
        # en orden de id (evita abrazos mortales), porque la restricción única
        # de la BD no ve el cruce entre dos Barber distintos.
        _bloquear_silla(barber)

        problem = _slot_problem(barber, service, req_d, req_t, is_walk_in=is_walk_in)
        if problem is not None:
            kind, msg = problem
            if kind == 'block' and is_walk_in and not any_barber:
                # Walk-in (personal del panel, con sesión): puede forzar sobre
                # el bloqueo con confirmación previa (force=true).
                if not force:
                    return Response({
                        'ok': False,
                        'requires_override': True,
                        'warning': msg + ' ¿Deseas agendarlo de todos modos?',
                    }, status=409)
                override_block_note = msg
            elif kind == 'block':
                return Response({'ok': False, 'error': msg + ' Por favor elige otra hora.'}, status=409)
            else:
                return Response({'ok': False, 'error': msg}, status=409)

        serializer = BookingCreateSerializer(data=data)
        if not serializer.is_valid():
            return Response({'ok': False, 'errors': serializer.errors}, status=400)

        booking = serializer.save(
            barber=barber,
            service=service,
            # Precio del servidor (I-2), salvo el acordado de un servicio a
            # consulta en walk-in (Color, Keratina), que no tiene precio fijo.
            price=agreed_price if agreed_price is not None else service.price,
            duration_minutes=barber.effective_duration_minutes(service),
        )

        # Si se agendó forzando sobre un bloqueo de inactividad, dejar constancia.
        if override_block_note:
            who = request.user.get_full_name() or request.user.username
            extra = (
                '⚠ Agendado manualmente sobre un bloqueo de inactividad del barbero '
                f'(por {who}).'
            )
            booking.notes = f'{booking.notes}\n{extra}'.strip() if booking.notes else extra
            booking.save(update_fields=['notes'])

    # Fuera de la transacción (ya commiteada): recién ahora se lanza el hilo de
    # correos, para que la consulta desde el otro hilo/conexión sí encuentre la
    # reserva. Antes, dentro del atomic, el correo podía correr antes del commit.
    import threading
    # Spec 005: la cita de un independiente no avisa al buzón del local (se
    # decide ANTES del hilo) y queda en su bitácora privada.
    aviso_al_local = not barber.es_independiente
    if barber.es_independiente:
        _evento_cita(booking, request, 'cita_creada', walk_in=is_walk_in)

    def send_emails_async():
        try:
            from .emails import send_booking_confirmation_email, send_admin_new_booking_notification, send_barber_new_booking_notification
            send_booking_confirmation_email(booking)
            # Enviar notificación al admin local directamente para evitar el reenviador de Hostinger
            if aviso_al_local:
                send_admin_new_booking_notification(booking)
            send_barber_new_booking_notification(booking)
        except Exception as e:
            print("Error enviando email:", e)
        finally:
            try:
                from django.db import connection
                connection.close()
            except Exception:
                pass

    threading.Thread(target=send_emails_async).start()

    return Response({
        'ok': True,
        'id': booking.id,
        'barber_assigned': barber.id,
        'barber_name': barber.display_name,
        # Duración REAL con ese barbero (Frank = 2 h): la usa "Agregar a mi
        # calendario" de /reservar/, que antes tomaba la del servicio.
        'duration_minutes': booking.duration_minutes,
        'message': 'Reserva creada exitosamente'
    }, status=201)


@api_view(['POST'])
@authentication_classes([])
@permission_classes([AllowAny])
def create_booking_view(request):
    """POST /api/bookings/ — reserva desde el sitio público.

    Nunca es walk-in ni puede forzar sobre un bloqueo, diga lo que diga el
    body: eso solo lo hace el personal desde /api/admin/bookings/walk-in/.
    """
    # BIZ-17: request.data puede ser un QueryDict inmutable (form-data).
    return _create_booking(request, request.data.copy(), is_walk_in=False)


@api_view(['POST'])
@permission_classes([IsBarberOrAbove])
def admin_walkin_booking_view(request):
    """POST /api/admin/bookings/walk-in/ — walk-in creado por el personal.

    Requiere sesión (y CSRF). Si el barbero elegido está bloqueado, responde
    409 con `requires_override`; reenviando con force=true se agenda encima
    (queda nota en la reserva con quién lo hizo).

    Un barbero solo registra walk-in A SU NOMBRE: Juan no le puede asignar un
    corte a Felipe (decisión del dueño, dic-2026). Asignarle el cliente a otro
    barbero, o dejar "Cualquier barbero", es de los administradores (admin,
    operativo y socios).
    """
    data = request.data.copy()
    profile = request.user.profile
    if not profile.is_admin:
        own = getattr(request.user, 'barber_profile', None)
        if own is None:
            return Response({
                'ok': False,
                'error': 'Tu usuario no tiene perfil de barbero. Pídele a un '
                         'administrador que registre el walk-in.',
            }, status=403)
        pedido = str(data.get('barber_id') or '').strip().lower()
        if pedido not in ('', 'any', str(own.id)):
            return Response({
                'ok': False,
                'error': 'Solo puedes registrar walk-in a tu nombre. Para asignarle '
                         'el cliente a otro barbero, pídeselo a un administrador.',
            }, status=403)
        data['barber_id'] = own.id
    else:
        # Spec 005 (CA-10): para el local el independiente no existe. Soporte sí
        # puede agendarle (RF-8).
        from apps.independientes.acceso import puede_ver_privado
        pedido = str(data.get('barber_id') or '').strip()
        destino = Barber.objects.filter(pk=pedido).first() if pedido.isdigit() else None
        if destino is not None and not puede_ver_privado(request.user, destino):
            return Response({'ok': False, 'error': 'Barbero no disponible'}, status=404)
    force = str(data.get('force', '')).lower() == 'true'
    return _create_booking(request, data, is_walk_in=True, force=force)


@api_view(['POST'])
@authentication_classes([])
@permission_classes([AllowAny])
def cancel_booking_view(request, signed_id):
    """POST /api/bookings/{token}/cancel/ - Cancela una cita si faltan > 2 horas.

    El identificador debe venir firmado (Signer) para impedir que se adivinen
    IDs secuenciales y se cancelen reservas ajenas.
    """
    signer = Signer()
    try:
        booking_id = signer.unsign(signed_id)
    except BadSignature:
        return Response({'error': 'Enlace inválido o caducado.'}, status=404)

    try:
        booking = Booking.objects.get(pk=booking_id)
    except Booking.DoesNotExist:
        return Response({'error': 'Reserva no encontrada'}, status=404)

    if not booking.can_cancel:
        return Response({'error': 'No se puede cancelar la cita con menos de 2 horas de anticipación.'}, status=400)
        
    booking.status = 'cancelled'
    booking.save()
    if _es_cita_indep(booking):
        _evento_cita(booking, None, 'cita_cancelada', por='cliente')
    
    return Response({'ok': True, 'message': 'Cita cancelada exitosamente.'})


@api_view(['POST'])
@authentication_classes([])
@permission_classes([AllowAny])
def add_review_view(request, signed_id):
    """POST /api/bookings/{token}/review/ - Envia calificación de 1 a 5 para barbero y local.

    El identificador debe venir firmado (Signer) para impedir que se inyecten
    reseñas en reservas ajenas iterando IDs secuenciales.
    """
    from .models import Review
    from django.db.models import Avg

    signer = Signer()
    try:
        booking_id = signer.unsign(signed_id)
    except BadSignature:
        return Response({'error': 'Enlace inválido o caducado.'}, status=404)

    try:
        booking = Booking.objects.get(pk=booking_id)
    except Booking.DoesNotExist:
        return Response({'error': 'Reserva no encontrada'}, status=404)

    if booking.status != 'completed':
        return Response({'error': 'Solo se pueden calificar servicios completados.'}, status=400)

    if hasattr(booking, 'review'):
        return Response({'error': 'Esta reserva ya tiene una calificación.'}, status=400)

    def _clamp_rating(value, default=5):
        try:
            return max(1, min(5, int(value)))
        except (TypeError, ValueError):
            return default

    barber_rating = _clamp_rating(request.data.get('barber_rating', 5))
    shop_rating = _clamp_rating(request.data.get('shop_rating', 5))
    comment = request.data.get('comment', '')

    review = Review.objects.create(
        booking=booking,
        barber_rating=barber_rating,
        shop_rating=shop_rating,
        comment=comment
    )

    # Actualizar promedio del barbero
    if booking.barber:
        reviews = Review.objects.filter(booking__barber=booking.barber)
        avg = reviews.aggregate(Avg('barber_rating'))['barber_rating__avg']
        booking.barber.rating = round(avg, 1)
        booking.barber.save()

    return Response({'ok': True, 'message': 'Calificación guardada exitosamente.'})

@api_view(['POST'])
@authentication_classes([])
@permission_classes([AllowAny])
def add_suggestion_view(request):
    """POST /api/suggestions/ - Guarda una sugerencia pública."""
    from .models import Suggestion
    
    name = request.data.get('name', '')
    email = request.data.get('email', '')
    message = request.data.get('message', '').strip()
    
    if not message:
        return Response({'error': 'El mensaje no puede estar vacío.'}, status=400)
        
    Suggestion.objects.create(name=name, email=email, message=message)
    return Response({'ok': True, 'message': 'Sugerencia enviada correctamente.'})


@api_view(['GET'])
@authentication_classes([])
@permission_classes([AllowAny])
def public_reviews_view(request):
    """GET /api/reviews/ — Retorna las reseñas públicas (barber_rating >= 4) para el index."""
    from .models import Review
    reviews = Review.objects.select_related(
        'booking__barber', 'booking__service'
    ).filter(
        is_public=True, barber_rating__gte=4
    ).exclude(booking__barber__es_independiente=True).order_by('-created_at')[:6]   # spec 005 (defensivo)

    data = []
    for r in reviews:
        barber_name = None
        if r.booking.barber:
            barber_name = r.booking.barber.display_name
        data.append({
            'client_name': r.booking.client_name,
            'barber_name': barber_name,
            'service_name': r.booking.service.name if r.booking.service else None,
            'barber_rating': r.barber_rating,
            'shop_rating': r.shop_rating,
            'comment': r.comment,
            'date': timezone.localtime(r.created_at).strftime('%d %b %Y'),
        })
    return Response({'reviews': data})

# ─── Admin ───────────────────────────────────────────────

@api_view(['GET'])
@permission_classes([IsBarberOrAbove])
def admin_my_agenda_view(request):
    """GET /api/admin/my-agenda/?start=YYYY-MM-DD&end=YYYY-MM-DD[&barber=ID]

    Todo lo que necesita la agenda del barbero, día por día: horario de
    atención (con festivos → horario dominical), cierres del local, bloqueos de
    inactividad, citas con su hora de FIN real (Frank = 2h) y totales.

    El barbero ve su propia agenda. Admin, operativo y superadmin pueden pedir
    la de cualquiera con ?barber=ID (y reciben la lista para elegir).
    """
    from datetime import datetime as _dt, timedelta as _td
    from apps.barbers.access import BarberAccessError, resolve_target_barber
    from .holidays import holiday_name

    try:
        barber, is_admin, barbers = resolve_target_barber(request)
    except BarberAccessError as exc:
        return Response({'error': exc.message}, status=exc.status)

    today = timezone.localdate()
    try:
        start = _dt.strptime(request.query_params.get('start', ''), '%Y-%m-%d').date()
    except ValueError:
        start = today
    try:
        end = _dt.strptime(request.query_params.get('end', ''), '%Y-%m-%d').date()
    except ValueError:
        end = start
    if end < start:
        end = start
    if (end - start).days > 41:
        end = start + _td(days=41)

    bookings_by_day = {}
    for bk in Booking.objects.filter(
        barber=barber, date__range=(start, end)
    ).select_related('service').order_by('date', 'time'):
        bookings_by_day.setdefault(bk.date, []).append(bk)

    blocks_by_day = {}
    for u in BarberUnavailability.objects.filter(barber=barber, date__range=(start, end)):
        blocks_by_day.setdefault(u.date, []).append(u)

    shop_blocks = {
        bd.date: bd for bd in BlockedDate.objects.filter(date__range=(start, end))
    }
    work_hours = list(barber.work_hours.filter(date_from__lte=end, date_to__gte=start))

    # Lo que gana el barbero por cita: real si ya se cobró (comisión + propina),
    # estimado (precio × su %) si falta. El barbero ve solo esto, no el precio
    # ni el "valor del día" (decisión del dueño, oct-2026).
    from decimal import Decimal
    from apps.cashflow.models import Commission
    earned_by_booking = dict(
        Commission.objects.filter(
            sale__booking__barber=barber,
            sale__booking__date__range=(start, end),
        ).exclude(sale__approval_status='rejected')
        .values_list('sale__booking_id', 'total_earnings')
    )
    if barber.es_independiente:
        # Spec 005: el independiente gana el total de su cobro (o, si no ha
        # cobrado, el precio vigente del servicio); no hay comisión del local.
        from apps.independientes.models import CobroIndependiente
        earned_by_booking = dict(
            CobroIndependiente.objects.filter(
                barber=barber, anulado=False, booking__date__range=(start, end),
            ).values_list('booking_id', 'total')
        )
    # El % del estimado sale de la misma regla que el cobro (spec 006): la
    # excepción por servicio del barbero (ej. Frank 60 % en Color) o su perfil.
    from apps.cashflow.services import commission_rules_for, resolve_commission_rate
    rules = commission_rules_for(barber)
    show_sold = is_admin

    def hhmm(t):
        return t.strftime('%H:%M') if t else None

    def is_all_day(s, e):
        return s <= _dt.min.time() and e.hour == 23 and e.minute >= 59

    days = []
    cur = start
    while cur <= end:
        window = barber.day_window(cur, work_hours)
        day_blocks = sorted(blocks_by_day.get(cur, []), key=lambda u: u.start_time)
        block_ranges = [
            (_dt.combine(cur, u.start_time), _dt.combine(cur, u.end_time))
            for u in day_blocks
        ]

        items = []
        totals = {'active': 0, 'completed': 0, 'cancelled': 0, 'value': 0,
                  'earned': 0, 'to_earn': 0}
        for bk in bookings_by_day.get(cur, []):
            minutes = barber.occupied_minutes(bk.duration_minutes)
            bk_start = _dt.combine(cur, bk.time)
            bk_end = bk_start + _td(minutes=minutes)
            active = bk.status in ('pending', 'confirmed')
            if active:
                totals['active'] += 1
            elif bk.status == 'completed':
                totals['completed'] += 1
            else:
                totals['cancelled'] += 1
            if bk.status != 'cancelled':
                totals['value'] += int(bk.price or 0)
            earned = earned_by_booking.get(bk.id)
            estimate = None
            if earned is not None:
                totals['earned'] += int(earned)
            elif active and barber.es_independiente:
                estimate = int((bk.service.price if bk.service else bk.price) or 0)
                totals['to_earn'] += estimate
            elif active:
                pct = resolve_commission_rate(barber, bk.service_id, rules,
                                              manual=bk.manual_labor_cost is not None)[0] / Decimal('100')
                estimate = int((Decimal(bk.price or 0) * pct).quantize(Decimal('1')))
                totals['to_earn'] += estimate
            items.append({
                'id': bk.id,
                'client_name': bk.client_name,
                'client_phone': bk.client_phone,
                'client_email': bk.client_email,
                'service_name': bk.service.name if bk.service else '',
                'time': hhmm(bk.time),
                'end_time': bk_end.strftime('%H:%M'),
                'duration': minutes,
                'status': bk.status,
                'price': int(bk.price or 0),
                'earned': int(earned) if earned is not None else None,
                'earn_estimate': estimate,
                'notes': bk.notes,
                'is_walk_in': bk.is_walk_in,
                'completed_at': bk.completed_at.isoformat() if bk.completed_at else None,
                # Cita activa que cae dentro de un bloqueo del barbero.
                'in_block': active and any(
                    s < bk_end and e > bk_start for s, e in block_ranges
                ),
            })

        shop = shop_blocks.get(cur)
        days.append({
            'date': cur.strftime('%Y-%m-%d'),
            'weekday': cur.weekday(),
            'is_today': cur == today,
            'holiday': holiday_name(cur),
            'window': {
                'start': hhmm(window['start']),
                'end': hhmm(window['end']),
                'last_start': hhmm(window['last_start']),
                'source': window['source'],
                'reason': window.get('reason', ''),
            } if window else None,
            'shop_block': {
                'all_day': not (shop.start_time and shop.end_time),
                'start': hhmm(shop.start_time),
                'end': hhmm(shop.end_time),
                'description': shop.description,
            } if shop else None,
            'blocks': [{
                'id': u.id,
                'start': hhmm(u.start_time),
                'end': hhmm(u.end_time),
                'all_day': is_all_day(u.start_time, u.end_time),
                'reason': u.reason,
            } for u in day_blocks],
            'bookings': items,
            'totals': totals,
        })
        cur += _td(days=1)

    if not show_sold:
        # Vista del barbero: solo sus ingresos, sin precios ni valor vendido.
        for day in days:
            day['totals'].pop('value', None)
            for item in day['bookings']:
                item.pop('price', None)

    from apps.barbers.availability import estado_agenda
    agenda = estado_agenda(barber)
    return Response({
        'barber': {
            'id': barber.id,
            'name': barber.display_name,
            'color': barber.color_tag,
            'only_custom_hours': barber.only_custom_hours,
            'is_me': barber.user_id == request.user.id,
        },
        'can_pick_barber': is_admin,
        # Quien puede abrir/cerrar horarios ve el botón "Horario" en la agenda.
        # Spec 005: el independiente maneja su propio horario.
        'can_edit_hours': is_admin or _es_dueno_indep(request.user, barber),
        'independiente': barber.es_independiente,
        # Spec 007 (CA-26): "Los clientes no te pueden reservar en los
        # próximos 7 días" (sin ninguna hora libre en 7 días).
        'sin_horas_7d': agenda['estado'] == 'sin_agenda',
        # Spec 010: letrero Activo / Sin agenda / Inactivo del independiente.
        'agenda_independiente': agenda if barber.es_independiente else None,
        'show_sold': show_sold,
        'barbers': barbers,
        'start': start.strftime('%Y-%m-%d'),
        'end': end.strftime('%Y-%m-%d'),
        'days': days,
    })


@api_view(['GET'])
@permission_classes([IsBarberOrAbove])
def admin_bookings_list_view(request):
    """GET /api/admin/bookings/ — lista con filtros avanzados."""
    profile = getattr(request.user, 'profile', None)
    # Spec 005: el local no recibe las citas del independiente (CA-19).
    from apps.independientes.acceso import citas_visibles
    queryset = citas_visibles(request.user, Booking.objects.select_related('barber', 'service').all())

    # Barbers can only see their own bookings. Admins and operational_admins see all.
    if profile and profile.role not in ('admin', 'superadmin', 'operational_admin'):
        barber_profile = getattr(request.user, 'barber_profile', None)
        if barber_profile:
            queryset = queryset.filter(barber=barber_profile)
        else:
            queryset = queryset.none()

    # Filters
    has_filters = False

    barber_id = request.query_params.get('barber')
    if barber_id:
        queryset = queryset.filter(barber_id=barber_id)
        has_filters = True

    status_filter = request.query_params.get('status')
    if status_filter:
        queryset = queryset.filter(status=status_filter)
        has_filters = True

    service_id = request.query_params.get('service')
    if service_id:
        queryset = queryset.filter(service_id=service_id)
        has_filters = True

    date_from = request.query_params.get('date_from')
    if date_from:
        queryset = queryset.filter(date__gte=date_from)
        has_filters = True

    date_to = request.query_params.get('date_to')
    if date_to:
        queryset = queryset.filter(date__lte=date_to)
        has_filters = True

    search = request.query_params.get('search')
    if search:
        from django.db.models import Q
        queryset = queryset.filter(
            Q(client_name__icontains=search) | Q(client_phone__icontains=search)
        )
        has_filters = True

    # ADM-09: antes se truncaba siempre a 200 (queryset[:200]) perdiendo histórico
    # en silencio. Si hay CUALQUIER filtro aplicado devolvemos todo lo que matchea
    # (el usuario ya acotó la búsqueda); sin filtros elevamos el tope a 500. Se
    # mantiene una lista JSON plana para no romper el frontend (sin paginación DRF).
    if has_filters:
        serializer = BookingAdminSerializer(queryset, many=True, context={'request': request})
    else:
        serializer = BookingAdminSerializer(queryset[:500], many=True, context={'request': request})
    return Response(serializer.data)


def _editar_cita_independiente(request, booking):
    """PATCH/DELETE de una cita del independiente (spec 005, RF-8), por el dueño
    o soporte. Se puede cancelar o reactivar, cambiar datos del cliente, nota,
    fecha y hora (con el chequeo de silla y bloqueos). No se pasa a otro
    barbero, no se marca atendida aquí (se cobra en "Mi caja") y no se borra.
    Todo queda en su bitácora privada, no en el AuditLog del local."""
    if request.method == 'DELETE':
        return Response({'error': 'Las citas de la agenda independiente se cancelan, no se borran.'}, status=403)

    data = request.data
    if booking.status == 'completed':
        return Response({'error': 'Esta cita ya está cobrada. Para cambiarla, anula el cobro en "Mi caja".'},
                        status=400)
    if 'barber' in data and str(data.get('barber') or '') not in ('', str(booking.barber_id)):
        return Response({'ok': False, 'error': 'Una cita de la agenda independiente no se pasa a otro barbero.'},
                        status=400)
    if any(k in data for k in ('service', 'price')):
        return Response({'error': 'El servicio y el precio de esta cita no se cambian aquí.'}, status=400)

    old_status = booking.status
    new_status = data.get('status', old_status)
    if new_status == 'completed':
        return Response({'error': 'Las citas de la agenda independiente se cobran desde "Mi caja".'}, status=400)
    if new_status not in ('pending', 'confirmed', 'cancelled'):
        return Response({'error': 'Estado no válido.'}, status=400)

    antes = f'{booking.date} {booking.time}'
    booking.status = new_status
    for campo in ('notes', 'client_name', 'client_phone', 'client_email', 'date', 'time'):
        if campo in data:
            setattr(booking, campo, data[campo])

    changed_slot = any(k in data for k in ('date', 'time'))
    reactivating = old_status == 'cancelled' and new_status in ('pending', 'confirmed')
    if (changed_slot or reactivating) and new_status != 'cancelled':
        from .validators import check_booking_conflict
        err = check_booking_conflict(
            barber=booking.barber, date=booking.date, time=booking.time,
            duration_minutes=booking.duration_minutes or 60, exclude_booking_id=booking.pk,
        )
        if err:
            return Response({'ok': False, 'error': err}, status=409)
    booking.save()
    booking.refresh_from_db()

    if new_status == 'cancelled' and old_status != 'cancelled':
        _evento_cita(booking, request, 'cita_cancelada', por=request.user.username)
    elif changed_slot:
        _evento_cita(booking, request, 'cita_reagendada', antes=antes, despues=f'{booking.date} {booking.time}')
    else:
        _evento_cita(booking, request, 'cita_editada', campos=sorted(k for k in data.keys()))
    return Response(BookingAdminSerializer(booking, context={'request': request}).data)


@api_view(['GET', 'PATCH', 'DELETE'])
@permission_classes([IsBarberOrAbove])
def admin_booking_detail_view(request, booking_id):
    """GET/PATCH/DELETE /api/admin/bookings/{id}/"""
    try:
        booking = Booking.objects.select_related('barber', 'service').get(pk=booking_id)
    except Booking.DoesNotExist:
        return Response({'error': 'Reserva no encontrada'}, status=404)

    # Spec 005 (CA-10): una cita del independiente es solo de él y de soporte.
    if _es_cita_indep(booking):
        from apps.independientes.acceso import puede_manejar_cita
        if not puede_manejar_cita(request.user, booking):
            return Response({'error': 'Reserva no encontrada'}, status=404)
        if request.method != 'GET':
            return _editar_cita_independiente(request, booking)

    # Barber can only modify their own bookings. Admins and operational_admins can modify all.
    profile = getattr(request.user, 'profile', None)
    if profile and profile.role not in ('admin', 'superadmin', 'operational_admin'):
        barber_profile = getattr(request.user, 'barber_profile', None)
        if booking.barber != barber_profile:
            return Response({'error': 'Sin permisos'}, status=403)

    if request.method == 'GET':
        serializer = BookingAdminSerializer(booking, context={'request': request})
        return Response(serializer.data)

    elif request.method == 'PATCH':
        data = request.data

        # Track status changes
        old_status = booking.status
        new_status = data.get('status', old_status)
        # Spec 007: "Servicios que presta" solo se revisa si cambia el barbero o
        # el servicio (el panel manda los dos en cada edición).
        old_barber_service = (str(booking.barber_id), str(booking.service_id))

        if old_status == 'completed':
            if not (profile and profile.is_superadmin):
                return Response({'error': 'Esta reserva ya está pagada y bloqueada. No se permiten cambios.'}, status=403)

        if new_status != old_status:
            # Cancelar/reactivar reservas: superadmin y admin operativo (Frank).
            # Marcar como completada queda reservado a superadmin (ligado a ventas/comisiones).
            can_change_status = profile and (profile.is_superadmin or profile.is_operational_admin)
            if not can_change_status:
                return Response({'error': 'Solo los super administradores y el admin operativo pueden cambiar el estado de la reserva.'}, status=403)
            if new_status == 'completed' and not profile.is_superadmin:
                return Response({'error': 'Solo los super administradores pueden marcar una reserva como completada.'}, status=403)

        if new_status == 'completed' and old_status != 'completed':
            booking.completed_at = timezone.now()
            # Update barber's total cuts
            if booking.barber:
                booking.barber.total_cuts += 1
                booking.barber.save(update_fields=['total_cuts'])

        # Edición de campos básicos: permitida a superadmin y operational_admin (Frank)
        is_operational_or_super = profile and profile.role in ('superadmin', 'operational_admin')

        # ADM-06: si un rol sin permiso intenta editar la fecha/hora u otros datos
        # sensibles de la reserva, no los ignoramos en silencio (devolvería 200 y
        # dejaría la UI desincronizada): respondemos 403 explícito.
        restricted_fields = (
            'barber', 'date', 'time', 'client_name',
            'client_phone', 'client_email', 'service', 'price',
        )
        if not is_operational_or_super and any(k in data for k in restricted_fields):
            return Response({
                'error': 'No tienes permiso para modificar la fecha, hora o los datos de la reserva.'
            }, status=403)

        if 'status' in data:
            booking.status = data['status']
        if 'barber' in data and is_operational_or_super:
            # Spec 005: una cita nunca se pasa a un barbero que no recibe citas
            # nuevas (oculto, como Cristian del local) ni a un independiente.
            nuevo = data['barber']
            if nuevo not in (None, '') and str(nuevo) != str(booking.barber_id):
                destino = Barber.objects.filter(pk=nuevo).first() if str(nuevo).isdigit() else None
                if destino is None or not destino.is_available or destino.es_independiente:
                    return Response({'ok': False, 'error': (
                        'Ese barbero no recibe citas nuevas. Elige otro barbero.')}, status=400)
            booking.barber_id = data['barber']
        if 'notes' in data:
            booking.notes = data['notes']
        if 'date' in data and is_operational_or_super:
            booking.date = data['date']
        if 'time' in data and is_operational_or_super:
            booking.time = data['time']
        if 'client_name' in data and is_operational_or_super:
            booking.client_name = data['client_name']
        if 'client_phone' in data and is_operational_or_super:
            booking.client_phone = data['client_phone']
        if 'client_email' in data and is_operational_or_super:
            booking.client_email = data['client_email']
        if 'service' in data and is_operational_or_super:
            booking.service_id = data['service']
        if 'price' in data and is_operational_or_super:
            booking.price = data['price']

        # Si se está cambiando fecha, hora o barbero, validar bloqueos/inactividad.
        # Cancelaciones nunca se validan (un admin debe poder cancelar siempre).
        changed_slot = is_operational_or_super and any(
            k in data for k in ('date', 'time', 'barber', 'service')
        )
        # Keratina, Color… solo los hace su barbero exclusivo (spec 002): no se
        # le pueden pasar a otro barbero ni cambiar el servicio por uno de ellos.
        if is_operational_or_super and ('barber' in data or 'service' in data):
            from .validators import exclusive_barber_problem, service_barber_problem
            try:
                not_his = exclusive_barber_problem(booking.service, booking.barber)
                # Spec 007: tampoco se le pasa un servicio que no presta.
                cambio = (str(booking.barber_id), str(booking.service_id)) != old_barber_service
                if not not_his and cambio:
                    not_his = service_barber_problem(booking.service, booking.barber)
            except (Barber.DoesNotExist, Service.DoesNotExist, ValueError, TypeError):
                return Response({'ok': False, 'error': 'Barbero o servicio no válido.'}, status=400)
            if not_his:
                return Response({'ok': False, 'error': not_his}, status=400)
        # Recalcular duración efectiva si cambió barbero o servicio (Frank → 2h).
        if changed_slot and booking.barber:
            new_eff = booking.barber.effective_duration_minutes(booking.service)
            booking.duration_minutes = new_eff
            effective_dur_for_check = new_eff
        else:
            effective_dur_for_check = booking.duration_minutes or (
                booking.service.duration_minutes if booking.service else 60
            )
        # Reactivar una cita cancelada (o devolver una completada a activa) la
        # vuelve a poner en la agenda: se revisan bloqueos y cruces igual que al
        # crearla. Antes un PATCH {status:'confirmed'} no revisaba nada.
        reactivating = (
            old_status not in ('pending', 'confirmed')
            and booking.status in ('pending', 'confirmed')
        )
        if (changed_slot or reactivating) and booking.status not in ('cancelled', 'completed'):
            from .validators import check_booking_conflict
            err = check_booking_conflict(
                barber=booking.barber,
                date=booking.date,
                time=booking.time,
                duration_minutes=effective_dur_for_check,
                exclude_booking_id=booking.pk,
            )
            if err:
                return Response({'ok': False, 'error': err}, status=409)
        if changed_slot and booking.status not in ('cancelled', 'completed'):
            from .validators import closing_problem
            try:
                late = closing_problem(booking.barber, booking.service, booking.date,
                                       booking.time, effective_dur_for_check)
            except ValueError as exc:
                return Response({'ok': False, 'error': str(exc)}, status=400)
            if late:
                return Response({'ok': False, 'error': late}, status=409)

        booking.save()
        
        # Audit Log para cambios de estado (ej: cancelado)
        if new_status != old_status and profile and profile.is_admin:
            from apps.analytics.models import log_audit
            msg = f"Cambió el estado de la reserva de {booking.client_name} a {new_status}"
            log_audit(
                user=request.user,
                action='update',
                obj=booking,
                changes={'status': [old_status, new_status]},
                request=request,
                extra_data={'msg': msg}
            )
            
        serializer = BookingAdminSerializer(booking, context={'request': request})
        return Response(serializer.data)

    elif request.method == 'DELETE':
        if not (profile and profile.is_superadmin):
            return Response({'error': 'Solo los super administradores pueden eliminar reservas permanentemente.'}, status=403)
        booking.delete()
        return Response({'ok': True}, status=204)

@api_view(['POST'])
@permission_classes([IsBarberOrAbove])
def admin_reschedule_booking_view(request, booking_id):
    """POST /api/admin/bookings/{id}/reschedule/ — Reagendar fecha y/u hora de una reserva."""
    profile = getattr(request.user, 'profile', None)
    is_operational_or_super = profile and profile.role in ('superadmin', 'operational_admin')
    # Spec 005 (RF-8): la cita del independiente la reagendan él y soporte; para
    # el local no existe.
    cita_indep = Booking.objects.filter(pk=booking_id, barber__es_independiente=True).select_related('barber').first()
    if cita_indep is not None:
        from apps.independientes.acceso import puede_manejar_cita
        if not puede_manejar_cita(request.user, cita_indep):
            return Response({'error': 'Reserva no encontrada'}, status=404)
        is_operational_or_super = True
    if not is_operational_or_super:
        return Response({'error': 'Solo Franko y los super administradores pueden reagendar reservas.'}, status=403)

    try:
        booking = Booking.objects.select_related('barber', 'service').get(pk=booking_id)
    except Booking.DoesNotExist:
        return Response({'error': 'Reserva no encontrada'}, status=404)

    if booking.status == 'completed':
        return Response({'error': 'No se puede reagendar una reserva ya completada.'}, status=400)
    if booking.status == 'cancelled':
        return Response({'error': 'No se puede reagendar una reserva cancelada.'}, status=400)

    new_date = request.data.get('date', str(booking.date))
    new_time = request.data.get('time', booking.time.strftime('%H:%M'))

    from datetime import datetime as _dt, timedelta
    try:
        # Aceptar HH:MM o HH:MM:SS
        for fmt in ('%H:%M:%S', '%H:%M'):
            try:
                req_time = _dt.strptime(new_time, fmt).time()
                break
            except ValueError:
                continue
        else:
            raise ValueError(f'Hora inválida: {new_time}')
        req_date = _dt.strptime(new_date, '%Y-%m-%d').date()
        req_start = _dt.combine(req_date, req_time)
        _req_dur = booking.barber.occupied_minutes(booking.duration_minutes) if booking.barber else (booking.duration_minutes or 60)
        req_end = req_start + timedelta(minutes=_req_dur)
    except (ValueError, TypeError) as e:
        return Response({'error': f'Formato de fecha u hora inválido: {e}'}, status=400)

    # Validar bloqueo global del local (BlockedDate)
    try:
        blocked = BlockedDate.objects.get(date=req_date)
    except BlockedDate.DoesNotExist:
        blocked = None

    if blocked is not None:
        if not blocked.start_time or not blocked.end_time:
            desc = f' ({blocked.description})' if blocked.description else ''
            return Response({
                'ok': False,
                'error': (
                    f'El {new_date} la barbería está cerrada{desc}. '
                    f'No se puede reagendar a esa fecha.'
                )
            }, status=409)
        if req_time < blocked.start_time or req_end.time() > blocked.end_time \
                or req_end.date() != req_start.date():
            return Response({
                'ok': False,
                'error': (
                    f'El {new_date} solo se atiende de '
                    f'{blocked.start_time.strftime("%I:%M %p")} a '
                    f'{blocked.end_time.strftime("%I:%M %p")}. '
                    f'El nuevo horario no cabe en esa franja.'
                )
            }, status=409)
    if booking.barber:
        # Keratina: tiene que terminar antes del cierre, también el domingo.
        from .validators import closing_problem
        late = closing_problem(booking.barber, booking.service, req_date, req_time,
                               booking.duration_minutes)
        if late:
            return Response({'ok': False, 'error': late}, status=409)
        # Horario del barbero (festivo → dominical, horario de trabajo), recortado
        # por el horario especial del local: ese día tampoco se puede mover la
        # cita a un barbero que no atiende.
        violation = booking.barber.window_violation(
            req_date, req_time, req_end.time(),
            window=booking.barber.window_for_service(req_date, booking.service),
        )
        if violation:
            return Response({'ok': False, 'error': violation}, status=409)

    # Validar inactividad temporal del barbero (BarberUnavailability)
    if booking.barber:
        from apps.barbers.models import BarberUnavailability as _BU
        unavail_qs = _BU.objects.filter(barber=booking.barber, date=req_date)
        for ur_start, ur_end in unavail_qs.values_list('start_time', 'end_time'):
            ur_s = _dt.combine(req_date, ur_start)
            ur_e = _dt.combine(req_date, ur_end)
            if req_start < ur_e and req_end > ur_s:
                return Response({
                    'ok': False,
                    'error': (
                        f'{booking.barber.display_name} tiene un bloqueo de inactividad '
                        f'de {ur_start.strftime("%I:%M %p")} a {ur_end.strftime("%I:%M %p")} '
                        f'el {new_date}. Por favor elige otra hora.'
                    )
                }, status=409)

    # Validar conflictos de horario (overlap)
    # BIZ-06: el chequeo de solape y el guardado se serializan por barbero con
    # select_for_update dentro de una transacción para evitar la condición de
    # carrera entre dos reagendamientos concurrentes del mismo barbero.
    with transaction.atomic():
        if booking.barber:
            # Lock sobre el barbero (y su misma silla, spec 005) antes del chequeo de solape.
            _bloquear_silla(booking.barber)

            conflict_qs = Booking.objects.filter(
                barber_id__in=booking.barber.silla_ids(),
                date=req_date,
                status__in=['pending', 'confirmed'],
            ).exclude(pk=booking.pk)

            for bk in conflict_qs:
                # SQLite puede devolver strings en lugar de objetos date/time
                bk_d = bk.date if not isinstance(bk.date, str) else _dt.strptime(bk.date, '%Y-%m-%d').date()
                bk_t = bk.time if not isinstance(bk.time, str) else _dt.strptime(str(bk.time)[:5], '%H:%M').time()

                bk_start = _dt.combine(bk_d, bk_t)
                bk_end = bk_start + timedelta(
                    minutes=booking.barber.occupied_minutes_in_silla(bk.barber_id, bk.duration_minutes))
                if req_start < bk_end and req_end > bk_start:
                    return Response({
                        'ok': False,
                        'error': (
                            f'{booking.barber.display_name} ya tiene una cita que se cruza con las '
                            f'{new_time} el {new_date}. Por favor elige otra hora.'
                        )
                    }, status=409)

        old_date = str(booking.date)
        old_time = booking.time.strftime('%H:%M')

        booking.date = req_date
        booking.time = req_time
        booking.save(update_fields=['date', 'time'])

    # Registrar en auditoría (spec 005: la del independiente va a su bitácora)
    if cita_indep is not None:
        _evento_cita(booking, request, 'cita_reagendada', antes=f'{old_date} {old_time}',
                     despues=f'{new_date} {new_time}')
    elif profile and profile.is_admin:
        try:
            from apps.analytics.models import log_audit
            log_audit(
                user=request.user,
                action='update',
                obj=booking,
                changes={'date': [old_date, new_date], 'time': [old_time, new_time]},
                request=request,
                extra_data={'msg': f'Reagendó la cita de {booking.client_name} de {old_date} {old_time} → {new_date} {new_time}'}
            )
        except Exception:
            pass

    serializer = BookingAdminSerializer(booking, context={'request': request})
    return Response({'ok': True, 'booking': serializer.data})


@api_view(['GET'])
@permission_classes([IsAdminOrAbove])
def admin_bookings_export_csv(request):
    """GET /api/admin/bookings/export/ — exportar a CSV."""
    from apps.independientes.acceso import citas_visibles
    bookings = citas_visibles(request.user, Booking.objects.select_related('barber', 'service').all())

    # BIZ-17: incluir 'operational_admin' (Frank) junto a admin/superadmin para que
    # exporte todo lo que ve en el listado JSON (allí ya ve todas las reservas).
    profile = getattr(request.user, 'profile', None)
    if profile and profile.role not in ('admin', 'superadmin', 'operational_admin'):
        barber_profile = getattr(request.user, 'barber_profile', None)
        if barber_profile:
            bookings = bookings.filter(barber=barber_profile)
        else:
            bookings = bookings.none()

    # Aplicar mismos filtros que la lista
    barber_id = request.query_params.get('barber')
    if barber_id:
        bookings = bookings.filter(barber_id=barber_id)
    status_filter = request.query_params.get('status')
    if status_filter:
        bookings = bookings.filter(status=status_filter)
    date_from = request.query_params.get('date_from')
    if date_from:
        bookings = bookings.filter(date__gte=date_from)
    date_to = request.query_params.get('date_to')
    if date_to:
        bookings = bookings.filter(date__lte=date_to)

    response = HttpResponse(content_type='text/csv')
    response['Content-Disposition'] = 'attachment; filename="reservas_area30.csv"'

    writer = csv.writer(response)
    writer.writerow(['ID', 'Cliente', 'Teléfono', 'Email', 'Servicio', 'Barbero',
                     'Fecha', 'Hora', 'Precio', 'Estado', 'Creado'])

    for b in bookings:
        writer.writerow([
            b.id,
            b.client_name,
            b.client_phone,
            b.client_email,
            b.service.name if b.service else '',
            b.barber.display_name if b.barber else '',
            b.date.strftime('%Y-%m-%d'),
            b.time.strftime('%I:%M %p'),
            b.price,
            b.get_status_display(),
            timezone.localtime(b.created_at).strftime('%Y-%m-%d %I:%M %p'),
        ])

    return response


@api_view(['DELETE'])
@permission_classes([IsBatmanOrSuperadmin])
def admin_delete_all_bookings_view(request):
    """DELETE /api/admin/bookings/bulk-delete/ — Eliminar todas las reservas."""
    return Response({'error': 'La eliminación masiva de reservas ha sido deshabilitada para preservar el historial de clientes de forma permanente.'}, status=403)


# ─── Admin Blocked Dates ─────────────────────────────────

@api_view(['GET', 'POST'])
@permission_classes([IsAdminOrAbove])
def admin_blocked_dates_view(request):
    """GET/POST /api/admin/blocked-dates/"""
    if request.method == 'GET':
        blocked = BlockedDate.objects.all().order_by('-date') # Recientes primero
        serializer = BlockedDateSerializer(blocked, many=True)
        return Response(serializer.data)
    
    elif request.method == 'POST':
        serializer = BlockedDateSerializer(data=request.data)
        if serializer.is_valid():
            serializer.save()
            return Response(serializer.data, status=201)
        return Response(serializer.errors, status=400)


@api_view(['DELETE'])
@permission_classes([IsAdminOrAbove])
def admin_blocked_date_detail_view(request, pk):
    """DELETE /api/admin/blocked-dates/{id}/"""
    try:
        blocked = BlockedDate.objects.get(pk=pk)
        blocked.delete()
        return Response({'ok': True}, status=204)
    except BlockedDate.DoesNotExist:
        return Response({'error': 'No encontrado'}, status=404)


# ─── Public Client Booking Detail ──────────────────────────────────────────────

def client_booking_detail_view(request, signed_id):
    """
    Muestra los detalles de una reserva al cliente y permite cancelarla.
    Usa URLs firmadas para evitar que se adivinen IDs de otras personas.
    """
    from django.core.signing import Signer, BadSignature
    from django.shortcuts import render, get_object_or_404, redirect
    from django.http import Http404
    from django.contrib import messages

    signer = Signer()
    try:
        booking_id = signer.unsign(signed_id)
    except BadSignature:
        raise Http404("Enlace inválido o caducado.")
        
    booking = get_object_or_404(Booking, id=booking_id)
    
    if request.method == 'POST':
        action = request.POST.get('action')
        if action == 'cancel':
            if booking.can_cancel and _es_cita_indep(booking):
                # Spec 005: sin AuditLog ni correo al local; queda en su bitácora
                # privada (él no tiene correo: lo ve en su agenda).
                booking.status = 'cancelled'
                booking.save()
                _evento_cita(booking, None, 'cita_cancelada', por='cliente')
                messages.success(request, "Tu reserva ha sido cancelada correctamente. Ya notificamos a tu barbero.")
            elif booking.can_cancel:
                booking.status = 'cancelled'
                booking.save()
                
                # Registrar en auditoría (aparece en el panel de notificaciones del admin)
                from apps.analytics.models import AuditLog
                AuditLog.objects.create(
                    user=None,  # Cliente anónimo
                    action='update',
                    model_name='Booking',
                    object_id=booking.id,
                    object_repr=str(booking),
                    changes={'status': ['pending/confirmed', 'cancelled']},
                    extra_data={
                        'msg': f'⚠️ {booking.client_name} canceló su reserva del {booking.date} a las {booking.time} con {booking.barber.display_name if booking.barber else "barbero"}.'
                    }
                )
                
                import threading
                def send_cancellation_emails_async(bk_id):
                    try:
                        from django.db import connection
                        from apps.bookings.models import Booking
                        bk = Booking.objects.get(pk=bk_id)
                        
                        from apps.bookings.emails import send_barber_cancellation_notification, _send_html_email
                        from django.conf import settings
                        send_barber_cancellation_notification(bk)
                        
                        # Usar directamente el correo del local para evitar reenvíos masivos de Hostinger
                        admin_emails = ['localarea30barberclub@gmail.com']
                        if admin_emails:
                            from django.core.mail import send_mail
                            from django.conf import settings as dj_settings
                            try:
                                send_mail(
                                    subject=f'⚠️ Cliente canceló cita — {bk.client_name}',
                                    message=(
                                        f'{bk.client_name} ha cancelado su reserva.\n'
                                        f'Fecha: {bk.date}\n'
                                        f'Hora: {bk.time}\n'
                                        f'Servicio: {bk.service.name if bk.service else "-"}\n'
                                        f'Barbero: {bk.barber.display_name if bk.barber else "-"}\n\n'
                                        f'Ingresa al panel para verificar.'
                                    ),
                                    from_email=dj_settings.DEFAULT_FROM_EMAIL,
                                    recipient_list=admin_emails,
                                    fail_silently=True,
                                )
                            except Exception:
                                pass
                    except Exception as e:
                        print("Error enviando correos de cancelación:", e)
                    finally:
                        try:
                            from django.db import connection
                            connection.close()
                        except Exception:
                            pass
                            
                threading.Thread(target=send_cancellation_emails_async, args=(booking.id,)).start()
                
                messages.success(request, "Tu reserva ha sido cancelada correctamente. Ya notificamos a tu barbero.")
            else:
                messages.error(request, "No puedes cancelar esta reserva. La cita ya pasó o está completada/cancelada.")
                
        return redirect('client_booking_detail', signed_id=signed_id)

    context = {
        'booking': booking,
    }
    return render(request, 'public/booking_detail.html', context)



@api_view(['DELETE'])
@permission_classes([IsAdminOrAbove])
def admin_delete_review_view(request, pk):
    """DELETE /api/admin/reviews/{id}/ — Elimina una reseña individual."""
    from .models import Review
    from django.db.models import Avg
    try:
        review = Review.objects.select_related('booking__barber').get(pk=pk)
        barber = review.booking.barber if review.booking else None
        review.delete()
        # Recalculate barber's average after deletion
        if barber:
            reviews_remaining = Review.objects.filter(booking__barber=barber)
            avg = reviews_remaining.aggregate(Avg('barber_rating'))['barber_rating__avg']
            barber.rating = round(avg, 1) if avg else 0
            barber.save()
        return Response({'ok': True}, status=204)
    except Review.DoesNotExist:
        return Response({'error': 'Reseña no encontrada'}, status=404)
