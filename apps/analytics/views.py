"""Analytics API — stats computed from booking data."""
from collections import defaultdict
from django.utils import timezone as tz

from django.db.models import Sum, Count, Avg

from rest_framework.decorators import api_view, permission_classes
from rest_framework.response import Response

from apps.users.permissions import IsAdminOrAbove, IsBarberOrAbove
from apps.bookings.models import Booking
from apps.barbers.models import Barber


@api_view(['GET'])
@permission_classes([IsBarberOrAbove])
def revenue_stats_view(request):
    """
    GET /api/admin/stats/revenue/?period=month&barber=1
    Ingresos por período, filtrable por barbero.

    El ingreso se basa en Sale.final_price de ventas APROBADAS (misma
    dimensión que usan Caja y el dashboard). Antes se sumaba Booking.price de
    reservas 'completed', lo que producía cifras distintas a las de caja.
    """
    from apps.cashflow.models import Sale

    profile = getattr(request.user, 'profile', None)
    # Lo vendido (lo que pagan los clientes) no se le muestra al barbero: él
    # ve solo lo que gana, en /api/admin/stats/barber/.
    if profile and profile.is_barber and not profile.is_admin:
        return Response({'error': 'Disponible solo para administradores.'}, status=403)
    queryset = Sale.objects.filter(approval_status=Sale.STATUS_APPROVED)

    barber_id = request.query_params.get('barber')
    if barber_id:
        # Spec 005: el perfil independiente no tiene estadísticas del local.
        from apps.barbers.models import Barber
        if Barber.objects.filter(pk=barber_id if str(barber_id).isdigit() else None,
                                 es_independiente=True).exists():
            return Response({'error': 'Barbero no encontrado.'}, status=404)
        queryset = queryset.filter(barber_id=barber_id)

    # Group by month (dimensión temporal: fecha de la venta)
    monthly = defaultdict(int)
    for s in queryset:
        key = tz.localtime(s.created_at).strftime('%Y-%m')
        monthly[key] += int(s.final_price)

    sorted_keys = sorted(monthly.keys())
    result = [{'month': k, 'revenue': monthly[k]} for k in sorted_keys]

    # Summary
    total = sum(monthly.values())
    return Response({
        'total_revenue': total,
        'months': result,
    })


@api_view(['GET'])
@permission_classes([IsBarberOrAbove])
def services_stats_view(request):
    """GET /api/admin/stats/services/ — servicios más vendidos."""
    profile = getattr(request.user, 'profile', None)
    if profile and profile.is_barber and not profile.is_admin:
        return Response({'error': 'Disponible solo para administradores.'}, status=403)
    queryset = Booking.objects.del_local().filter(status='completed')   # spec 005

    services = (
        queryset.values('service__name')
        .annotate(count=Count('id'), revenue=Sum('price'))
        .order_by('-count')[:10]
    )

    return Response(list(services))


@api_view(['GET'])
@permission_classes([IsAdminOrAbove])
def barber_performance_view(request):
    """GET /api/admin/stats/barbers/performance/ — rendimiento por barbero."""
    barbers = Barber.objects.locales()   # spec 005: sin el independiente
    result = []

    for barber in barbers:
        completed = Booking.objects.filter(barber=barber, status='completed')
        stats = completed.aggregate(
            total_revenue=Sum('price'),
            total_bookings=Count('id'),
            avg_ticket=Avg('price'),
        )
        unique_clients = completed.values('client_phone').distinct().count()

        result.append({
            'id': barber.id,
            'name': barber.display_name,
            'color': barber.color_tag,
            'avatar': barber.avatar.url if barber.avatar else None,
            'total_bookings': stats['total_bookings'] or 0,
            'total_revenue': stats['total_revenue'] or 0,
            'avg_ticket': round(stats['avg_ticket'] or 0),
            'unique_clients': unique_clients,
        })

    result.sort(key=lambda x: x['total_revenue'], reverse=True)
    return Response(result)


@api_view(['GET'])
@permission_classes([IsAdminOrAbove])
def heatmap_view(request):
    """GET /api/admin/stats/heatmap/ — horas pico (día × hora)."""
    bookings = Booking.objects.del_local().exclude(status='cancelled')   # spec 005
    heatmap = defaultdict(lambda: defaultdict(int))

    for b in bookings:
        day = b.date.strftime('%A').lower()
        hour = b.time.hour
        heatmap[day][hour] += 1

    days = ['monday', 'tuesday', 'wednesday', 'thursday',
            'friday', 'saturday', 'sunday']
    result = []
    for day in days:
        for hour in range(7, 22):
            result.append({
                'day': day,
                'hour': hour,
                'count': heatmap[day][hour],
            })

    return Response(result)


@api_view(['GET'])
@permission_classes([IsBarberOrAbove])
def dashboard_stats_view(request):
    """GET /api/admin/stats/dashboard/ — KPIs para el dashboard."""
    from datetime import date, timedelta, datetime
    from django.utils import timezone

    profile = getattr(request.user, 'profile', None)
    
    date_str = request.query_params.get('date')
    if date_str:
        try:
            today = datetime.strptime(date_str, '%Y-%m-%d').date()
        except ValueError:
            today = timezone.localdate()
    else:
        today = timezone.localdate()
    week_start = today - timedelta(days=today.weekday())
    month_start = today.replace(day=1)

    base = Booking.objects.del_local()   # spec 005: el inicio es del local

    # Barbers see only their own
    if profile and profile.is_barber and not profile.is_admin:
        barber = getattr(request.user, 'barber_profile', None)
        base = base.filter(barber=barber) if barber else base.none()

    completed = base.filter(status='completed')

    # Revenue: contar solo ventas APROBADAS para que coincida con Caja.
    # Antes se sumaba Booking.price de las reservas 'completed', incluyendo
    # las que tenían Sale pendiente de aprobación (Frank aún no la confirmaba),
    # generando discrepancias con la vista de cashflow.
    from apps.cashflow.models import Sale
    sales_qs = Sale.objects.filter(approval_status=Sale.STATUS_APPROVED)
    if profile and profile.is_barber and not profile.is_admin:
        barber = getattr(request.user, 'barber_profile', None)
        sales_qs = sales_qs.filter(barber=barber) if barber else sales_qs.none()

    day_revenue = sales_qs.filter(created_at__date=today).aggregate(r=Sum('final_price'))['r'] or 0
    week_revenue = sales_qs.filter(created_at__date__gte=week_start).aggregate(r=Sum('final_price'))['r'] or 0
    month_revenue = sales_qs.filter(created_at__date__gte=month_start).aggregate(r=Sum('final_price'))['r'] or 0

    # Pending bookings
    pending_count = base.filter(status='pending').count()

    # Today's bookings for Kanban
    today_bookings = (
        base.filter(date=today)
        .select_related('barber', 'service', 'sale__payment_method')
        .order_by('time')
    )

    def _pago(booking):
        """Cómo se pagó la cita, o None si no tiene una venta vigente."""
        sale = getattr(booking, 'sale', None)
        if sale is None or sale.approval_status == Sale.STATUS_REJECTED:
            return None
        metodo = sale.payment_method
        # Sin método cuenta como efectivo, igual que en Caja.
        if metodo is None:
            return {'tipo': 'efectivo', 'nombre': 'Efectivo'}
        return {'tipo': metodo.slug, 'nombre': metodo.name}

    kanban = defaultdict(list)
    for b in today_bookings:
        barber_name = b.barber.display_name if b.barber else 'Sin asignar'
        kanban[barber_name].append({
            'id': b.id,
            'time': b.time.strftime('%I:%M %p'),
            'client': b.client_name,
            'phone': b.client_phone,
            'service': b.service.name if b.service else '',
            'status': b.status,
            'price': int(b.price),
            'pago': _pago(b),
        })

    # Cancel rate (this month)
    month_total = base.filter(date__gte=month_start).count()
    month_cancelled = base.filter(date__gte=month_start, status='cancelled').count()
    cancel_rate = round((month_cancelled / month_total * 100) if month_total else 0, 1)

    # Top barber this month
    top_barber = (
        completed.filter(date__gte=month_start)
        .values('barber__display_name')
        .annotate(count=Count('id'))
        .order_by('-count')
        .first()
    )

    is_barber_only = bool(profile and profile.is_barber and not profile.is_admin)
    if is_barber_only:
        # El barbero solo ve lo que gana (lo calcula su dashboard con
        # compute_barber_stats); ni lo vendido ni el precio de cada cita.
        for items in kanban.values():
            for item in items:
                item.pop('price', None)
                item.pop('pago', None)
    return Response({
        'revenue': None if is_barber_only else {
            'day': day_revenue,
            'week': week_revenue,
            'month': month_revenue,
        },
        'pending_count': pending_count,
        'cancel_rate': cancel_rate,
        'top_barber': top_barber['barber__display_name'] if top_barber else '-',
        'today_kanban': dict(kanban),
    })


@api_view(['GET'])
@permission_classes([IsBarberOrAbove])
def barber_stats_view(request):
    """GET /api/admin/stats/barber/?start=YYYY-MM-DD&end=YYYY-MM-DD[&barber=ID]

    Estadísticas del panel "Mis Estadísticas": vendido, ganado, servicios,
    comparación con el periodo anterior, serie por día/mes, top servicios,
    mejores días y detalle de ventas. Ver apps/analytics/barber_stats.py.
    """
    from datetime import datetime, timedelta
    from apps.barbers.access import BarberAccessError, resolve_target_barber
    from .barber_stats import compute_barber_stats

    try:
        barber, is_admin, barbers = resolve_target_barber(request)
    except BarberAccessError as exc:
        return Response({'error': exc.message}, status=exc.status)

    today = tz.localdate()
    try:
        start = datetime.strptime(request.query_params.get('start', ''), '%Y-%m-%d').date()
    except ValueError:
        start = today.replace(day=1)
    try:
        end = datetime.strptime(request.query_params.get('end', ''), '%Y-%m-%d').date()
    except ValueError:
        end = today
    if end < start:
        start, end = end, start
    if (end - start).days > 366:
        start = end - timedelta(days=366)

    try:
        prev_start = datetime.strptime(request.query_params.get('prev_start', ''), '%Y-%m-%d').date()
        prev_end = datetime.strptime(request.query_params.get('prev_end', ''), '%Y-%m-%d').date()
    except ValueError:
        prev_start = prev_end = None

    # El barbero solo ve lo que él gana; lo vendido es para admin/operativo/socios.
    data = compute_barber_stats(barber, start, end, prev_start=prev_start, prev_end=prev_end,
                                include_sales_amounts=is_admin)
    data['show_sold'] = is_admin
    data['can_pick_barber'] = is_admin
    data['barbers'] = barbers
    return Response(data)


from apps.analytics.models import AuditLog

@api_view(['GET'])
@permission_classes([IsAdminOrAbove])
def notifications_view(request):
    """GET /api/admin/notifications/ — ultimos movimientos para superadmins."""
    profile = getattr(request.user, 'profile', None)
    if not profile or not profile.is_superadmin:
        return Response({'error': 'Sin acceso a auditoría'}, status=403)

    logs = AuditLog.objects.all().order_by('-created_at')[:20]
    
    result = []
    for log in logs:
        if log.user:
            user_name = log.user.get_full_name() or log.user.username
        else:
            user_name = 'Sistema'
        msg = log.extra_data.get('msg', f"Realizó una acción: {log.get_action_display()}")

        result.append({
            'id': log.id,
            'user': user_name,
            'action': log.action,
            'message': msg,
            'time': tz.localtime(log.created_at).strftime('%d %b, %I:%M %p')
        })

    return Response(result)


@api_view(['GET'])
@permission_classes([IsAdminOrAbove])
def audit_log_api_view(request):
    """
    GET /api/admin/audit/logs/
    Devuelve el log completo de auditoría en JSON.
    Restringido a superadmin y admin (batman). Frank (operational_admin) y barberos no tienen acceso.
    """
    profile = getattr(request.user, 'profile', None)
    # Solo superadmin y admin (no operational_admin, no barber)
    if not profile or profile.role not in ('superadmin', 'admin'):
        return Response({'error': 'Acceso restringido. Solo administradores principales.'}, status=403)

    logs = AuditLog.objects.select_related('user').order_by('-created_at')[:500]

    result = []
    for log in logs:
        if log.user:
            user_name = log.user.get_full_name() or log.user.username
        else:
            user_name = 'Sistema'
        msg = log.extra_data.get('msg', f'Realizó: {log.get_action_display()}')
        result.append({
            'id':          log.id,
            'datetime':    tz.localtime(log.created_at).strftime('%d/%m/%Y  %I:%M:%S %p'),
            'user':        user_name,
            'action':      log.action,
            'model_name':  log.model_name,
            'object_id':   log.object_id,
            'object_repr': log.object_repr,
            'changes':     log.changes,
            'ip':          log.ip_address,
            'msg':         msg,
        })

    return Response(result)


@api_view(['GET'])
@permission_classes([IsAdminOrAbove])
def monthly_report_view(request):
    """
    GET /api/admin/reports/monthly/?year=2026&month=4
    Reporte financiero mensual consolidado — solo superadmins.
    """
    from apps.users.permissions import IsSuperAdmin
    from apps.cashflow.models import Sale, Commission, Expense, DailyClose
    from apps.barbers.models import Barber
    from django.db.models import Sum, Count
    from django.utils import timezone
    import datetime

    profile = getattr(request.user, 'profile', None)
    if not profile or not profile.is_superadmin:
        return Response({'error': 'Acceso restringido a SuperAdmins.'}, status=403)

    now = timezone.localtime(timezone.now())
    year = int(request.query_params.get('year', now.year))
    month = int(request.query_params.get('month', now.month))

    # Date range
    first_day = datetime.date(year, month, 1)
    if month == 12:
        last_day = datetime.date(year + 1, 1, 1) - datetime.timedelta(days=1)
    else:
        last_day = datetime.date(year, month + 1, 1) - datetime.timedelta(days=1)

    # Sales in range — solo APROBADAS (las pendientes pueden ser rechazadas)
    sales = Sale.objects.filter(
        created_at__date__gte=first_day,
        created_at__date__lte=last_day,
        approval_status=Sale.STATUS_APPROVED,
    )
    totals = sales.aggregate(
        total_sales=Sum('final_price'),
        total_tips=Sum('tip_amount'),
        total_discounts=Sum('discount_amount'),
    )

    # Comisiones. Para el net_income seguimos el MISMO criterio robusto que el
    # panel ROI (apps/roi/services.py): SIEMPRE contar la Commission de Frank
    # como costo y EXCLUIR el Expense "Pago Diario: Franko" del cómputo (ese
    # gasto solo existe tras el cierre diario; contarlo además de la comisión
    # duplicaría el costo, y para ventas del mes aún no cerradas ni siquiera
    # existe → antes se subestimaba el costo de Frank y se sobreestimaba el net).
    from apps.roi.services import FRANK_DAILY_EXPENSE_DESC
    commissions = Commission.objects.filter(sale__in=sales)
    non_frank_commissions = commissions.exclude(barber__display_name__icontains='frank')
    total_commissions = non_frank_commissions.aggregate(t=Sum('commission_amount'))['t'] or 0
    # Para mostrar la "torta total" (y para el net) sí sumamos TODAS, Frank incluido.
    total_commissions_all = commissions.aggregate(t=Sum('commission_amount'))['t'] or 0

    # Expenses in range
    expenses = Expense.objects.filter(date__gte=first_day, date__lte=last_day)
    total_expenses = expenses.aggregate(t=Sum('amount'))['t'] or 0

    # Las propinas que Frank cobra dentro de su "Pago Diario" son pass-through
    # (cliente→barbero), no son gasto de la empresa.
    frank_commissions_qs = commissions.filter(barber__display_name__icontains='frank')
    frank_tips = frank_commissions_qs.aggregate(t=Sum('tip_amount'))['t'] or 0
    frank_comm_only = frank_commissions_qs.aggregate(t=Sum('commission_amount'))['t'] or 0
    # Pago diario que se le hace a Frank vía Expense (comisión + propinas).
    frank_payout = float(frank_comm_only) + float(frank_tips)

    # Egresos para el net: EXCLUIR el "Pago Diario: Franko" (evita doble-conteo
    # con la Commission de Frank, que sí cargamos abajo). Igual que ROI.
    # Igual que el ROI: se descuenta el pago diario AUTOMÁTICO de Frank (ya
    # está en su Commission), no la categoría completa. Un bono a un barbero es
    # gasto real y tiene que bajar el neto.
    expenses_for_net = float(
        expenses.exclude(description__startswith=FRANK_DAILY_EXPENSE_DESC)
        .aggregate(t=Sum('amount'))['t'] or 0
    )
    # Egresos NO relacionados con el pago a Frank (más útil para el KPI).
    expenses_non_frank = float(total_expenses) - frank_payout

    # Net income — criterio ROI: bruto − TODAS las comisiones (Frank incluido)
    # − egresos sin el "Pago Diario: Franko".
    total_income = float(totals['total_sales'] or 0)
    net_income = total_income - float(total_commissions_all) - expenses_for_net

    # Daily closes for the month
    daily_closes = DailyClose.objects.filter(date__gte=first_day, date__lte=last_day).order_by('date')
    closes_data = [{
        'date': dc.date.strftime('%d/%m/%Y'),
        'net_income': float(dc.net_income),
        'total_sales': float(dc.total_sales),
        'total_commissions': float(dc.total_commissions),
        'total_expenses': float(dc.total_expenses),
        'is_verified': dc.is_verified,
        'closed_by': ((dc.closed_by.get_full_name() or dc.closed_by.username) if dc.closed_by else 'N/A'),
    } for dc in daily_closes]

    # Barber ranking for the month
    barber_ranking = []
    for barber in Barber.objects.locales():   # spec 005
        barber_sales = sales.filter(barber=barber)
        barber_commissions = commissions.filter(barber=barber)
        b_income = float(barber_sales.aggregate(t=Sum('final_price'))['t'] or 0)
        b_commission = float(barber_commissions.aggregate(t=Sum('total_earnings'))['t'] or 0)
        b_cuts = barber_sales.count()
        if b_cuts > 0:
            barber_ranking.append({
                'name': barber.display_name,
                'color': barber.color_tag,
                'cuts': b_cuts,
                'generated': b_income,
                'earned': b_commission,
            })
    barber_ranking.sort(key=lambda x: x['generated'], reverse=True)

    # Desglose por categoria: es la pregunta que el dueno hace cada mes
    # ("cuanto en materiales, cuanto en el dia a dia, cuanto en barberos").
    # Se arma sobre EXPENSE_TYPES para que un tipo nuevo aparezca solo.
    by_type_raw = dict(
        expenses.values_list('expense_type').annotate(t=Sum('amount'))
    )
    expenses_by_type = [
        {
            'key': key,
            'label': label,
            'amount': float(by_type_raw.get(key) or 0),
        }
        for key, label in Expense.EXPENSE_TYPES
    ]
    # Red de seguridad: si aparece un tipo que no esta en EXPENSE_TYPES (una
    # fila vieja, un valor escrito a mano), se muestra igual en vez de
    # desaparecer del total.
    conocidos = {k for k, _ in Expense.EXPENSE_TYPES}
    for key, monto in by_type_raw.items():
        if key not in conocidos:
            expenses_by_type.append({
                'key': key, 'label': key or 'Sin tipo', 'amount': float(monto or 0),
            })

    return Response({
        'period': f"{first_day.strftime('%B %Y')}",
        'year': year,
        'month': month,
        'expenses_by_type': expenses_by_type,
        'kpis': {
            'total_sales': total_income,
            'total_tips': float(totals['total_tips'] or 0),
            'total_discounts': float(totals['total_discounts'] or 0),
            # Comisiones del EQUIPO (no incluye a Frank — su pago diario
            # ya está dentro de total_expenses como "Pago Diario: Franko").
            # Antes este valor incluía a Frank y, sumado mentalmente con
            # total_expenses, double-conteaba su comisión.
            'total_commissions': float(total_commissions),
            'frank_payout': frank_payout,
            'total_expenses': float(total_expenses),
            'total_expenses_non_frank': expenses_non_frank,
            'net_income': net_income,
            'total_transactions': sales.count(),
        },
        'daily_closes': closes_data,
        'barber_ranking': barber_ranking,
    })
