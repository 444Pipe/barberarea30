"""API de la contabilidad independiente: `/api/admin/independiente/…`
(spec 005, design §3.4). Sesión + CSRF; permiso `EsDuenoIndependienteOSoporte`.

- El dueño trabaja siempre sobre SU perfil (no se le acepta `?barber=`).
- Soporte solo lee (P-3) y elige el perfil con `?barber=<id>`; sin él, el
  único independiente que haya. Sus consultas quedan en la bitácora privada.
- Un objeto de otro perfil responde 404.
"""
from datetime import date

from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.response import Response

from apps.barbers.models import Barber

from . import services
from .acceso import es_soporte, perfil_independiente
from .models import CobroIndependiente, EventoIndependiente, GastoIndependiente
from .permissions import EsDuenoIndependienteOSoporte


def _barbero(request):
    """El `Barber` independiente sobre el que actúa la petición."""
    propio = perfil_independiente(request.user)
    if propio is not None:
        return propio
    if es_soporte(request.user):
        qs = Barber.objects.filter(es_independiente=True)
        pedido = request.query_params.get('barber')
        if pedido:
            if not str(pedido).isdigit():
                raise Http404
            return get_object_or_404(qs, pk=pedido)
        barber = qs.order_by('id').first()
        if barber is None:
            raise Http404
        return barber
    raise Http404


def _rango(request):
    """`?desde=&hasta=` (AAAA-MM-DD). Por defecto: el mes en curso hasta hoy."""
    hoy = timezone.localdate()
    try:
        desde = date.fromisoformat(request.query_params.get('desde') or hoy.replace(day=1).isoformat())
        hasta = date.fromisoformat(request.query_params.get('hasta') or hoy.isoformat())
    except ValueError:
        raise _ErrorDeRango('Fecha inválida. Usa el formato AAAA-MM-DD.')
    if desde > hasta:
        desde, hasta = hasta, desde
    if (hasta - desde).days > 400:
        raise _ErrorDeRango('El rango máximo es de un año.')
    return desde, hasta


class _ErrorDeRango(ValueError):
    pass


def _pesos(valor):
    return int(valor or 0)


def _anotar_consulta(request, barber, que):
    if es_soporte(request.user) and perfil_independiente(request.user) is None:
        services.registrar_evento(barber, request.user, 'consulta_soporte', None, vista=que)


def _cobro_json(c):
    return {
        'id': c.id, 'fecha': c.fecha.isoformat(), 'cita_id': c.booking_id,
        'hora': c.booking.time.strftime('%H:%M') if c.booking_id and c.booking.time else '',
        'cliente': c.cliente_nombre, 'servicio': c.servicio_nombre,
        'precio': _pesos(c.precio), 'precio_reserva': _pesos(c.precio_reserva),
        'descuento': _pesos(c.descuento), 'propina': _pesos(c.propina), 'total': _pesos(c.total),
        'metodo': c.metodo, 'metodo_display': c.get_metodo_display(),
        'referencia': c.referencia, 'notas': c.notas,
        'anulado': c.anulado, 'motivo_anulacion': c.motivo_anulacion,
        'creado_en': timezone.localtime(c.creado_en).strftime('%Y-%m-%d %H:%M'),
    }


def _gasto_json(g):
    return {
        'id': g.id, 'fecha': g.fecha.isoformat(), 'categoria': g.categoria,
        'categoria_display': g.get_categoria_display(), 'descripcion': g.descripcion,
        'monto': _pesos(g.monto), 'metodo': g.metodo, 'metodo_display': g.get_metodo_display(),
        'anulado': g.anulado, 'motivo_anulacion': g.motivo_anulacion,
        'creado_en': timezone.localtime(g.creado_en).strftime('%Y-%m-%d %H:%M'),
    }


def _error(msg, code=status.HTTP_400_BAD_REQUEST):
    return Response({'ok': False, 'error': msg}, status=code)


@api_view(['GET'])
@permission_classes([EsDuenoIndependienteOSoporte])
def servicios_view(request):
    barber = _barbero(request)
    return Response({'servicios': [
        {'id': s.id, 'nombre': s.name, 'precio': _pesos(s.price),
         'duracion': barber.effective_duration_minutes(s)}
        for s in services.servicios_para(barber)
    ]})


@api_view(['POST'])
@permission_classes([EsDuenoIndependienteOSoporte])
def reservas_view(request):
    """POST `reservas/` {activas: bool} — "Pausar / Reactivar reservas" (spec 010).

    Usa el mismo interruptor de siempre (`is_available`): en pausa sale de la
    web y no recibe citas nuevas; las que ya tiene, su caja y su horario no
    cambian. Solo el dueño: soporte lo maneja desde la ficha.
    """
    barber = perfil_independiente(request.user)
    if barber is None:
        raise Http404
    activas = request.data.get('activas')
    if not isinstance(activas, bool):
        return _error('activas debe ser true o false.')
    # Si soporte deshizo el perfil (volvió a mostrar la ficha del local),
    # reactivar aquí dejaría a la misma persona dos veces en la web.
    if activas and barber.misma_persona_id and barber.misma_persona.is_available:
        return _error('Tu ficha del local está activa. Escríbele a soporte para cambiarlo.')
    if barber.is_available != activas:
        barber.is_available = activas
        barber.save(update_fields=['is_available'])
        services.registrar_evento(
            barber, request.user, 'reservas_reactivadas' if activas else 'reservas_pausadas')
    from apps.barbers.availability import ACTIVE_STATUSES, estado_agenda
    return Response({
        'ok': True,
        'agenda': estado_agenda(barber),
        'citas_pendientes': barber.bookings.filter(
            date__gte=timezone.localdate(), status__in=ACTIVE_STATUSES).count(),
    })


@api_view(['GET'])
@permission_classes([EsDuenoIndependienteOSoporte])
def citas_por_cobrar_view(request):
    barber = _barbero(request)
    _anotar_consulta(request, barber, 'citas_por_cobrar')
    cobrables = set(services.servicios_para(barber).values_list('id', flat=True))
    citas = []
    for b in services.citas_por_cobrar(barber):
        vigente = _pesos(b.service.price) if b.service_id else 0
        citas.append({
            'id': b.id, 'fecha': b.date.isoformat(), 'hora': b.time.strftime('%H:%M'),
            'cliente': b.client_name, 'telefono': b.client_phone,
            'servicio': b.service.name if b.service_id else '',
            'precio': vigente, 'precio_reserva': _pesos(b.price),
            'precio_difiere': vigente != _pesos(b.price),
            'cobrable': b.service_id in cobrables,
            'estado': b.status,
        })
    return Response({'citas': citas})


@api_view(['GET', 'POST'])
@permission_classes([EsDuenoIndependienteOSoporte])
def cobros_view(request):
    barber = _barbero(request)
    if request.method == 'POST':
        from apps.bookings.models import Booking
        cita_id = request.data.get('booking_id') or request.data.get('cita_id')
        if not str(cita_id or '').isdigit():
            return _error('Elige la cita que vas a cobrar.')
        booking = Booking.objects.filter(pk=cita_id, barber=barber).first()
        if booking is None:
            return _error('Cita no encontrada.', status.HTTP_404_NOT_FOUND)
        try:
            cobro = services.cobrar(
                barber=barber, booking=booking, user=request.user,
                descuento=request.data.get('descuento', 0), propina=request.data.get('propina', 0),
                metodo=(request.data.get('metodo') or 'efectivo').strip(),
                referencia=request.data.get('referencia', ''), notas=request.data.get('notas', ''),
            )
        except services.ErrorIndependiente as e:
            return _error(str(e))
        return Response({'ok': True, 'cobro': _cobro_json(cobro)}, status=status.HTTP_201_CREATED)

    try:
        desde, hasta = _rango(request)
    except _ErrorDeRango as e:
        return _error(str(e))
    _anotar_consulta(request, barber, 'cobros')
    qs = (CobroIndependiente.objects.filter(barber=barber, fecha__gte=desde, fecha__lte=hasta)
          .select_related('booking'))
    return Response({'desde': desde.isoformat(), 'hasta': hasta.isoformat(),
                     'cobros': [_cobro_json(c) for c in qs.order_by('-fecha', '-creado_en')]})


@api_view(['POST'])
@permission_classes([EsDuenoIndependienteOSoporte])
def anular_cobro_view(request, cobro_id):
    barber = _barbero(request)
    cobro = get_object_or_404(CobroIndependiente, pk=cobro_id, barber=barber)
    try:
        cobro, aviso = services.anular_cobro(cobro=cobro, user=request.user,
                                             motivo=request.data.get('motivo', ''))
    except services.ErrorIndependiente as e:
        return _error(str(e))
    return Response({'ok': True, 'cobro': _cobro_json(cobro), 'aviso': aviso})


@api_view(['GET', 'POST'])
@permission_classes([EsDuenoIndependienteOSoporte])
def gastos_view(request):
    barber = _barbero(request)
    if request.method == 'POST':
        try:
            gasto = services.registrar_gasto(
                barber=barber, user=request.user,
                fecha=request.data.get('fecha') or timezone.localdate().isoformat(),
                categoria=(request.data.get('categoria') or '').strip(),
                descripcion=request.data.get('descripcion', ''),
                monto=request.data.get('monto'),
                metodo=(request.data.get('metodo') or 'efectivo').strip(),
            )
        except services.ErrorIndependiente as e:
            return _error(str(e))
        return Response({'ok': True, 'gasto': _gasto_json(gasto)}, status=status.HTTP_201_CREATED)

    try:
        desde, hasta = _rango(request)
    except _ErrorDeRango as e:
        return _error(str(e))
    _anotar_consulta(request, barber, 'gastos')
    qs = GastoIndependiente.objects.filter(barber=barber, fecha__gte=desde, fecha__lte=hasta)
    return Response({'desde': desde.isoformat(), 'hasta': hasta.isoformat(),
                     'gastos': [_gasto_json(g) for g in qs.order_by('-fecha', '-creado_en')]})


@api_view(['POST'])
@permission_classes([EsDuenoIndependienteOSoporte])
def anular_gasto_view(request, gasto_id):
    barber = _barbero(request)
    gasto = get_object_or_404(GastoIndependiente, pk=gasto_id, barber=barber)
    try:
        gasto = services.anular_gasto(gasto=gasto, user=request.user,
                                      motivo=request.data.get('motivo', ''))
    except services.ErrorIndependiente as e:
        return _error(str(e))
    return Response({'ok': True, 'gasto': _gasto_json(gasto)})


def _resumen_json(r):
    def pesos_dict(d):
        return {k: _pesos(v) for k, v in d.items()}
    return {
        'desde': r['desde'].isoformat(), 'hasta': r['hasta'].isoformat(), 'agrupar': r['agrupar'],
        'totales': {k: (v if k == 'servicios' else _pesos(v)) for k, v in r['totales'].items()},
        'por_metodo': pesos_dict(r['por_metodo']),
        'gastos_por_metodo': pesos_dict(r['gastos_por_metodo']),
        'gastos_por_categoria': pesos_dict(r['gastos_por_categoria']),
        'efectivo_en_mano': _pesos(r['efectivo_en_mano']),
        'filas': [{k: (v if k in ('periodo', 'servicios') else _pesos(v)) for k, v in f.items()}
                  for f in r['filas']],
    }


@api_view(['GET'])
@permission_classes([EsDuenoIndependienteOSoporte])
def resumen_view(request):
    barber = _barbero(request)
    try:
        desde, hasta = _rango(request)
    except _ErrorDeRango as e:
        return _error(str(e))
    agrupar = 'mes' if request.query_params.get('agrupar') == 'mes' else 'dia'
    _anotar_consulta(request, barber, 'resumen')
    return Response(_resumen_json(services.resumen(barber, desde, hasta, agrupar)))


@api_view(['GET'])
@permission_classes([EsDuenoIndependienteOSoporte])
def exportar_csv_view(request):
    barber = _barbero(request)
    try:
        desde, hasta = _rango(request)
    except _ErrorDeRango as e:
        return _error(str(e))
    contenido = services.exportar_csv(barber, desde, hasta, request.user)
    resp = HttpResponse('﻿' + contenido, content_type='text/csv; charset=utf-8')
    resp['Content-Disposition'] = f'attachment; filename="mi-contabilidad-{desde}-a-{hasta}.csv"'
    resp['Cache-Control'] = 'no-store'
    return resp


@api_view(['GET'])
@permission_classes([EsDuenoIndependienteOSoporte])
def bitacora_view(request):
    barber = _barbero(request)
    _anotar_consulta(request, barber, 'bitacora')
    eventos = (EventoIndependiente.objects.filter(barber=barber)
               .select_related('user').order_by('-creado_en', '-id')[:200])
    return Response({'eventos': [{
        'id': e.id, 'accion': e.accion, 'accion_display': e.get_accion_display(),
        'quien': (e.user.username if e.user else 'cliente / sistema'),
        'objeto_id': e.objeto_id, 'datos': e.datos,
        'creado_en': timezone.localtime(e.creado_en).strftime('%Y-%m-%d %H:%M'),
    } for e in eventos]})
