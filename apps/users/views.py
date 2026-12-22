"""User authentication views and admin panel page views."""
from django.shortcuts import render, redirect
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.http import HttpResponseForbidden, JsonResponse
from django.views.decorators.http import require_POST

from .decorators import staff_required, admin_required, role_required


def admin_login_view(request):
    """Custom login page with Área 30 branding."""
    if request.user.is_authenticated:
        return redirect('admin_dashboard')

    error = None
    if request.method == 'POST':
        username = request.POST.get('username', '').strip().lower()
        # No manipular la contraseña: un .strip() rechazaría claves que empiezan
        # o terminan con espacios (válidas). Se toma tal cual la ingresa el usuario.
        password = request.POST.get('password', '')
        user = authenticate(request, username=username, password=password)
        if user is not None:
            login(request, user)
            # Redirect based on role
            profile = getattr(user, 'profile', None)
            if profile and profile.is_barber and not profile.is_admin:
                return redirect('admin_barber_agenda')
            return redirect('admin_dashboard')
        else:
            error = 'Credenciales inválidas'

    return render(request, 'admin/login.html', {'error': error})


def admin_logout_view(request):
    logout(request)
    return redirect('admin_login')


@require_POST
@login_required(login_url='admin_login')
def cambiar_panel_view(request):
    """Interruptor "Administrador / Barbero" de Cristian (spec 008): cambia la
    sesión entre sus dos cuentas enlazadas. Cualquier otra sesión recibe 403."""
    from apps.independientes.cambio_panel import cambiar_panel
    destino = cambiar_panel(request)
    if destino is None:
        return HttpResponseForbidden('Esta cuenta no puede cambiar de panel.')
    return redirect(destino)


@staff_required
def admin_dashboard_view(request):
    """Dashboard principal — inyecta KPIs reales del día o la fecha seleccionada."""
    from apps.bookings.models import Booking
    from apps.cashflow.models import Sale
    from django.db.models import Sum, Count
    from django.utils import timezone
    import datetime

    profile = getattr(request.user, 'profile', None)
    # Spec 005: el inicio sale de la plata del local; el independiente va a su agenda.
    from apps.independientes.acceso import perfil_independiente
    if perfil_independiente(request.user) is not None:
        return redirect('admin_barber_agenda')
    
    date_str = request.GET.get('date')
    if date_str:
        try:
            today = datetime.datetime.strptime(date_str, '%Y-%m-%d').date()
        except ValueError:
            today = timezone.localtime(timezone.now()).date()
    else:
        today = timezone.localtime(timezone.now()).date()

    # Calculate dates for navigation
    prev_date = today - datetime.timedelta(days=1)
    next_date = today + datetime.timedelta(days=1)
    is_today = (today == timezone.localtime(timezone.now()).date())

    base = Booking.objects.del_local()   # spec 005: el inicio es del local
    is_barber_only = profile and profile.is_barber and not profile.is_admin
    barber_profile = getattr(request.user, 'barber_profile', None) if is_barber_only else None
    if is_barber_only:
        base = base.filter(barber=barber_profile) if barber_profile else base.none()

    today_bookings = base.filter(date=today)
    today_completed = today_bookings.filter(status='completed').count()
    today_pending = today_bookings.filter(status__in=['pending', 'confirmed']).count()

    # Revenue today from Sales model (more accurate).
    # Solo contamos las ventas APROBADAS para que coincida con lo que muestra
    # Caja / Cierre Diario — antes el dashboard sumaba pendientes de aprobar,
    # generando discrepancias "a veces hay más, a veces menos plata".
    # Para un barbero, además restringimos a sus propias ventas.
    today_sales = Sale.objects.filter(
        created_at__date=today,
        approval_status=Sale.STATUS_APPROVED,
    )
    if is_barber_only:
        today_sales = today_sales.filter(barber=barber_profile) if barber_profile else today_sales.none()
    today_revenue = float(today_sales.aggregate(t=Sum('final_price'))['t'] or 0)
    today_tips = float(today_sales.aggregate(t=Sum('tip_amount'))['t'] or 0)

    # Top barber today
    top_today = (
        today_bookings.filter(status='completed')
        .values('barber__display_name')
        .annotate(cuts=Count('id'))
        .order_by('-cuts')
        .first()
    )

    # Barbero: sus cifras salen de compute_barber_stats (día del SERVICIO, no
    # del cobro; vendido vs ganado), igual que en "Mis Estadísticas". Antes este
    # tablero sumaba las ventas por fecha de cobro y una cita cobrada al día
    # siguiente desaparecía de su día.
    barber_day = None
    if is_barber_only and barber_profile:
        from apps.analytics.barber_stats import compute_barber_stats
        same_day_last_week = today - datetime.timedelta(days=7)
        # Solo lo que gana el barbero: lo vendido no se le muestra.
        stats = compute_barber_stats(
            barber_profile, today, today, include_detail=False,
            prev_start=same_day_last_week, prev_end=same_day_last_week,
            include_sales_amounts=False,
        )
        fmt = lambda v: f'{v:,.0f}'.replace(',', '.')
        t = stats['totals']
        barber_day = {
            'earned': fmt(t['earned']),
            'avg_earned': fmt(t['avg_earned']),
            'commission': fmt(t['commission']),
            'tips': fmt(t['tips']),
            'services': t['services'],
            'paid_later': t['paid_later'],
            'pending_count': t['pending_count'],
            'commission_pct': f"{stats['barber']['commission_percentage']:g}",
            # "50% (60% en Color y Keratina)" si tiene excepciones por servicio.
            'commission_label': stats['barber']['commission_label'],
            'delta_earned': stats['previous']['delta']['earned'],
            'delta_up': (stats['previous']['delta']['earned'] or 0) > 0,
            'prev_label': same_day_last_week.strftime('%d/%m'),
        }

    pending_approvals_count = 0
    # Solo quienes pueden confirmar ventas (operational_admin/superadmin) ven el
    # panel de aprobaciones; el rol 'admin' recibía 403 del backend y el panel
    # quedaba roto.
    if profile and profile.role in ('operational_admin', 'superadmin'):
        pending_approvals_count = Sale.objects.filter(approval_status=Sale.STATUS_PENDING, included_in_daily_close__isnull=True).count()

    context = {
        'user_role': profile.role if profile else 'unknown',
        'user_name': request.user.get_full_name() or request.user.username,
        'active_section': 'dashboard',
        'today': today,
        'today_str': today.strftime('%Y-%m-%d'),
        'prev_date': prev_date.strftime('%Y-%m-%d'),
        'next_date': next_date.strftime('%Y-%m-%d'),
        'is_today': is_today,
        'today_completed': today_completed,
        'today_pending': today_pending,
        'today_revenue': today_revenue,
        'today_tips': today_tips,
        'top_barber_today': top_today['barber__display_name'] if top_today else '—',
        'pending_approvals_count': pending_approvals_count,
        'barber_day': barber_day,
    }
    return render(request, 'admin/dashboard.html', context)


def _independiente_a_su_agenda(request):
    """Spec 005: las páginas del local (Calendario, Reservas) no son del
    perfil independiente; lo mandan a su agenda."""
    from apps.independientes.acceso import perfil_independiente
    if perfil_independiente(request.user) is not None:
        return redirect('admin_barber_agenda')
    return None


@staff_required
def admin_calendar_view(request):
    fuera = _independiente_a_su_agenda(request)
    if fuera:
        return fuera
    context = {
        'user_role': getattr(request.user, 'profile', None) and request.user.profile.role,
        'user_name': request.user.get_full_name() or request.user.username,
        'active_section': 'calendar',
    }
    return render(request, 'admin/calendar.html', context)


from apps.cashflow.models import PaymentMethod


def _walkin_context(request):
    """Qué barbero puede elegir el usuario en el modal de walk-in.

    Los administradores (admin, operativo y socios) eligen cualquiera. Un
    barbero solo se lo registra a sí mismo (dic-2026): el modal le muestra solo
    su nombre, y sin perfil de barbero no ve el botón. El servidor
    (`admin_walkin_booking_view`) aplica la misma regla.
    """
    profile = getattr(request.user, 'profile', None)
    if profile and profile.is_admin:
        return {'walkin_solo_propio': False, 'walkin_barbero': None}
    return {
        'walkin_solo_propio': True,
        'walkin_barbero': getattr(request.user, 'barber_profile', None),
    }


@staff_required
def admin_bookings_view(request):
    fuera = _independiente_a_su_agenda(request)
    if fuera:
        return fuera
    payment_methods = PaymentMethod.objects.filter(is_active=True)
    profile = getattr(request.user, 'profile', None)
    context = {
        'user_role': profile.role if profile else '',
        'user_name': request.user.get_full_name() or request.user.username,
        'active_section': 'bookings',
        'payment_methods': payment_methods,
        **_walkin_context(request),
    }
    return render(request, 'admin/bookings.html', context)


@staff_required
def admin_mis_reservas_view(request):
    """Reservas Personales: reutiliza la página de reservas pero pre-filtrada al
    perfil de barbero del usuario (Frank). Solo muestra sus propias citas."""
    fuera = _independiente_a_su_agenda(request)
    if fuera:
        return fuera
    payment_methods = PaymentMethod.objects.filter(is_active=True)
    profile = getattr(request.user, 'profile', None)
    try:
        my_barber_id = request.user.barber_profile.id
    except Exception:
        my_barber_id = 0  # sin perfil de barbero → no muestra ninguna reserva
    context = {
        'user_role': profile.role if profile else '',
        'user_name': request.user.get_full_name() or request.user.username,
        'active_section': 'mis_reservas',
        'payment_methods': payment_methods,
        'only_my_bookings': True,
        'my_barber_id': my_barber_id,
        **_walkin_context(request),
    }
    return render(request, 'admin/bookings.html', context)


@staff_required
def admin_barbers_view(request):
    # Spec 005: el perfil independiente entra solo a "Mi horario" (su modal de
    # bloqueos y horario); el resto de barberos sigue siendo de los admins.
    from apps.independientes.acceso import perfil_independiente
    propio = perfil_independiente(request.user)
    if propio is None and not request.user.profile.is_admin:
        messages.error(request, 'No tienes permisos para acceder a esta sección.')
        return redirect('admin_barber_agenda')
    context = {
        'user_role': request.user.profile.role,
        'user_name': request.user.get_full_name() or request.user.username,
        'active_section': 'my_hours' if propio else 'barbers',
        'solo_horario': propio is not None,
        'barbero_propio': propio,
    }
    return render(request, 'admin/barbers.html', context)


@staff_required
def admin_barber_agenda_view(request):
    """Vista personal del barbero — su propia agenda."""
    context = {
        'user_role': getattr(request.user, 'profile', None) and request.user.profile.role,
        'user_name': request.user.get_full_name() or request.user.username,
        'active_section': 'my_agenda',
    }
    return render(request, 'admin/barber_agenda.html', context)


@staff_required
def admin_barber_stats_view(request):
    """Mis Estadísticas — cuánto vende y cuánto gana el barbero (o el que elija un admin)."""
    # Spec 005: sale de las comisiones del local; el independiente tiene "Mis cortes".
    from apps.independientes.acceso import perfil_independiente
    if perfil_independiente(request.user) is not None:
        return redirect('admin_indep_cortes')
    context = {
        'user_role': getattr(request.user, 'profile', None) and request.user.profile.role,
        'user_name': request.user.get_full_name() or request.user.username,
        'active_section': 'my_stats',
    }
    return render(request, 'admin/barber_stats.html', context)


@admin_required
def admin_clients_view(request):
    context = {
        'user_role': request.user.profile.role,
        'user_name': request.user.get_full_name() or request.user.username,
        'active_section': 'clients',
    }
    return render(request, 'admin/clients.html', context)


@admin_required
def admin_loyalty_view(request):
    """Tarjeta de sellos (prueba): solo en el panel, el cliente aún no la ve."""
    profile = request.user.profile
    context = {
        'user_role': profile.role,
        'user_name': request.user.get_full_name() or request.user.username,
        'active_section': 'loyalty',
        'can_redeem': profile.can_confirm_sales,
        'can_configure': profile.can_manage_promotions,
    }
    return render(request, 'admin/loyalty.html', context)


@admin_required
def admin_charts_view(request):
    context = {
        'user_role': request.user.profile.role,
        'user_name': request.user.get_full_name() or request.user.username,
        'active_section': 'charts',
    }
    return render(request, 'admin/charts.html', context)


@role_required('superadmin', 'admin')
def admin_settings_view(request):
    context = {
        'user_role': request.user.profile.role,
        'user_name': request.user.get_full_name() or request.user.username,
        'active_section': 'settings',
        # Crear, editar y borrar servicios es solo de socios (la API ya lo
        # exige con IsSuperAdminOrReadOnly). El admin ve la lista sin botones.
        'puede_editar_servicios': request.user.profile.can_modify_prices,
    }
    return render(request, 'admin/settings.html', context)


@staff_required
def admin_gallery_view(request):
    context = {
        'user_role': request.user.profile.role,
        'user_name': request.user.get_full_name() or request.user.username,
        'active_section': 'gallery',
    }
    return render(request, 'admin/gallery.html', context)


@staff_required
def admin_reels_view(request):
    from apps.barbers.models import Barber
    barbers = Barber.objects.locales().filter(is_available=True)   # spec 005
    context = {
        'user_role': request.user.profile.role,
        'user_name': request.user.get_full_name() or request.user.username,
        'active_section': 'reels',
        'barbers': barbers,
    }
    return render(request, 'admin/reels.html', context)


from .decorators import operational_admin_required
from apps.cashflow.models import Sale, Expense, Commission, DailyClose
from django.db.models import Sum
from django.utils import timezone

@operational_admin_required
def admin_cashflow_view(request):
    from apps.cashflow.models import Sale, Expense, Commission, DailyClose, InventorySale, PaymentMethod
    from apps.inventory.models import InventoryItem
    from django.db.models import Sum
    from django.utils import timezone
    today = timezone.localtime(timezone.now()).date()
    
    # Pendientes por cerrar
    pending_sales = Sale.objects.filter(included_in_daily_close__isnull=True)
    pending_expenses = Expense.objects.filter(included_in_daily_close__isnull=True)
    pending_inventory_sales = InventorySale.objects.filter(included_in_daily_close__isnull=True)
    
    # Solo consideramos las ventas aprobadas para las finanzas y comisiones
    approved_sales = pending_sales.filter(approval_status=Sale.STATUS_APPROVED)
    
    # Pendientes de aprobación (para notificaciones de Frank)
    pending_approvals_count = pending_sales.filter(approval_status=Sale.STATUS_PENDING).count()

    # Totales parciales
    total_sales = approved_sales.aggregate(t=Sum('final_price'))['t'] or 0
    total_inventory_sales = pending_inventory_sales.aggregate(t=Sum('total_price'))['t'] or 0
    total_tips = approved_sales.aggregate(t=Sum('tip_amount'))['t'] or 0
    total_expenses = pending_expenses.aggregate(t=Sum('amount'))['t'] or 0
    
    # Comisiones parciales
    commissions = Commission.objects.filter(sale__in=approved_sales)
    total_commissions = commissions.aggregate(t=Sum('commission_amount'))['t'] or 0

    # Ingreso neto con la fórmula ÚNICA (cashflow.services) para que coincida
    # con el detalle en vivo y el cierre diario. La comisión de Frank se
    # descuenta por separado (su propina es pass-through, no afecta el neto).
    from apps.cashflow import services as cashflow_services
    frank_commission = commissions.filter(
        barber__display_name__icontains='frank'
    ).aggregate(t=Sum('commission_amount'))['t'] or 0
    non_frank_commissions = total_commissions - frank_commission

    net_income = cashflow_services.compute_live_net_income(
        service_revenue=total_sales,
        inventory_revenue=total_inventory_sales,
        non_frank_commissions=non_frank_commissions,
        real_expenses=total_expenses,
        frank_commission=frank_commission,
    )

    # El historial de cierres ahora se carga vía JS filtrable
    # (GET /api/admin/cashflow/daily-closes/), ya no por contexto.

    # Data for inventory sales modal
    inventory_items = InventoryItem.objects.filter(is_active=True).order_by('category', 'name')
    payment_methods = PaymentMethod.objects.filter(is_active=True).order_by('name')

    # Control de caja (efectivo/transferencia) con historial desglosado y saldo
    # derivado de Frank. Es la parte más nueva, compleja y pesada (recorre las
    # ventas/egresos/pagos/movimientos del período). Si algo falla —un dato raro,
    # un timeout de la BD, o el hueco de esquema en la ventana de un deploy— NO se
    # debe tumbar toda la página de finanzas: se registra el traceback real (visible
    # en los logs de Railway) y la caja se muestra en un estado de "no disponible".
    cash_box = None
    frank_ledger = None
    cash_box_error = False
    try:
        cash_box = cashflow_services.compute_cash_box_detail()
        frank_ledger = cashflow_services.compute_frank_ledger()
    except Exception:
        cash_box_error = True
        import logging as _logging, traceback as _traceback
        _logging.getLogger(__name__).error(
            "Fallo calculando el control de caja en /admin-panel/cashflow/:\n%s",
            _traceback.format_exc(),
        )
        # Estructura vacía con la MISMA forma para que el template no se rompa:
        # muestra todo en $0 y arriba se avisa que no se pudo cargar (ver logs).
        _empty_box = {
            'income': [], 'outflow': [], 'income_total': 0,
            'out_total': 0, 'opening': 0, 'balance': 0,
        }
        cash_box = {
            'period_start': None, 'period_start_label': None, 'last_cut': None,
            'cash': dict(_empty_box), 'transfer': dict(_empty_box),
        }
        frank_ledger = {'exists': False, 'balance': 0, 'suggested_payment': 0}

    context = {
        'user_role': request.user.profile.role,
        'user_name': request.user.get_full_name() or request.user.username,
        'active_section': 'cashflow',
        'today': today,
        'pending_sales_count': approved_sales.count() + pending_inventory_sales.count(),
        'pending_approvals_count': pending_approvals_count,
        # Jornada que sellaría el cierre. Entre medianoche y las 5 a.m. sigue
        # siendo la del día anterior, y se avisa en el encabezado.
        'business_date': cashflow_services.business_date(),
        'total_sales': total_sales,
        'total_inventory_sales': total_inventory_sales,
        'total_tips': total_tips,
        'total_expenses': total_expenses,
        'total_commissions': total_commissions,
        'net_income': net_income,
        'inventory_items': inventory_items,
        'payment_methods': payment_methods,
        'cash_box': cash_box,
        'frank_ledger': frank_ledger,
        'cash_box_error': cash_box_error,
    }
    return render(request, 'admin/cashflow.html', context)


@operational_admin_required
def admin_expenses_view(request):
    """Todas las salidas de dinero, no solo los egresos.

    Antes esta pantalla listaba únicamente el modelo `Expense`, así que los
    vales, las liquidaciones a barberos y los retiros no aparecían por ningún
    lado. El dueño veía un "Debe haber" en la caja que no lograba reconstruir
    aquí, y la diferencia parecía plata perdida.

    Ahora cuelga de `compute_outflows`, la misma función que alimenta la
    tarjeta de caja: con `period=caja` los dos totales son el mismo número por
    construcción (lo verifica ConciliacionTests).

    Parámetros GET:
      period      caja (desde el último corte) | rango | recientes
      date_from   / date_to   solo con period=rango, sobre la fecha del egreso
      source      cash | transfer
      category    cualquiera de OUTFLOW_CATEGORIES
    """
    from datetime import datetime
    from apps.cashflow import services as cashflow_services
    from apps.cashflow.models import Expense

    def _parse(value):
        try:
            return datetime.strptime(value, '%Y-%m-%d').date()
        except (ValueError, TypeError):
            return None

    date_from = _parse(request.GET.get('date_from'))
    date_to = _parse(request.GET.get('date_to'))
    source = request.GET.get('source') or ''
    category = request.GET.get('category') or ''
    if source not in ('cash', 'transfer'):
        source = ''
    if category not in dict(cashflow_services.OUTFLOW_CATEGORIES):
        category = ''

    # El período por defecto es el de la caja: es el que hace que este total y
    # el "Debe haber" hablen del mismo dinero. Un rango de fechas explícito
    # gana, porque quien lo escribe está buscando otra cosa.
    period = request.GET.get('period') or ''
    if period not in ('caja', 'rango', 'recientes'):
        period = 'rango' if (date_from or date_to) else 'caja'
    if period != 'rango':
        date_from = date_to = None

    period_start = None
    last_cut = None
    try:
        period_start, _oc, _ot = cashflow_services.cash_period_bounds()
        last_cut = cashflow_services.current_cash_cut()
        rows = cashflow_services.compute_outflows(
            source=source or None,
            category=category or None,
            date_from=date_from,
            date_to=date_to,
            use_cash_period=(period == 'caja'),
        )
        # "Últimas 50" recorta ANTES de sumar: el total que se muestra encima
        # de la tabla tiene que ser el de las filas que se ven, no el del
        # histórico entero.
        if period == 'recientes':
            rows = rows[:50]
        summary = cashflow_services.summarize_outflows(rows)
        box = cashflow_services.compute_cash_box()
        outflows_error = False
    except Exception:
        # Misma política que la tarjeta de caja: un dato raro no debe tumbar la
        # página entera. Se avisa arriba y el traceback queda en los logs.
        import logging as _logging, traceback as _traceback
        _logging.getLogger(__name__).error(
            "Fallo listando las salidas en /admin-panel/expenses/:\n%s",
            _traceback.format_exc(),
        )
        rows, summary, box = [], {'total': 0, 'by_source': {}, 'by_category': []}, {}
        outflows_error = True

    # Cuadre contra la caja: solo tiene sentido cuando se está mirando
    # exactamente el período de la caja y sin filtros que recorten la lista.
    cuadre = None
    if period == 'caja' and not category and not outflows_error:
        esperado_cash = box.get('cash_out', 0)
        esperado_transfer = box.get('transfer_out', 0)
        if source == 'cash':
            esperado, obtenido = esperado_cash, summary['by_source'].get('cash', 0)
        elif source == 'transfer':
            esperado, obtenido = esperado_transfer, summary['by_source'].get('transfer', 0)
        else:
            esperado = esperado_cash + esperado_transfer
            obtenido = summary['total']
        cuadre = {
            'esperado': esperado,
            'obtenido': obtenido,
            'ok': esperado == obtenido,
            'diferencia': obtenido - esperado,
        }

    rows_visibles = rows

    period_label = {
        'caja': (
            f'Desde el corte del {timezone.localtime(period_start).strftime("%d/%m/%Y %I:%M %p")}'
            if period_start else 'Todo el histórico (nunca se ha hecho un corte)'
        ),
        'recientes': 'Últimas 50 salidas registradas',
        'rango': 'Rango de fechas elegido',
    }[period]

    role = request.user.profile.role
    tipos_permitidos = [
        (key, label) for key, label in Expense.EXPENSE_TYPES
        if key in cashflow_services.allowed_expense_types(role)
    ]

    context = {
        'user_role': role,
        'user_name': request.user.get_full_name() or request.user.username,
        'active_section': 'expenses',
        'rows': rows_visibles,
        'rows_total': len(rows),
        'summary': summary,
        'cuadre': cuadre,
        'outflows_error': outflows_error,
        'period': period,
        'period_label': period_label,
        'last_cut': last_cut,
        'source': source,
        'category': category,
        'categories': cashflow_services.OUTFLOW_CATEGORIES,
        'expense_types': tipos_permitidos,
        'date_from_str': date_from.strftime('%Y-%m-%d') if date_from else '',
        'date_to_str': date_to.strftime('%Y-%m-%d') if date_to else '',
    }
    return render(request, 'admin/expenses.html', context)


@operational_admin_required
def admin_inventory_view(request):
    from apps.inventory.models import InventoryItem
    items = InventoryItem.objects.all().order_by('category', 'name')
    
    # Calculate stats
    low_stock_count = sum(1 for item in items if item.is_low_stock)
    
    context = {
        'user_role': request.user.profile.role,
        'user_name': request.user.get_full_name() or request.user.username,
        'active_section': 'inventory',
        'items': items,
        'low_stock_count': low_stock_count,
    }
    return render(request, 'admin/inventory.html', context)


from .decorators import superadmin_required

@superadmin_required
def admin_reports_view(request):
    from django.utils import timezone
    now = timezone.localtime(timezone.now())
    context = {
        'user_role': request.user.profile.role,
        'user_name': request.user.get_full_name() or request.user.username,
        'active_section': 'reports',
        'current_year': now.year,
        'current_month': now.month,
    }
    return render(request, 'admin/reports.html', context)


@role_required('superadmin', 'admin')
def admin_audit_log_view(request):
    """Vista del Log de Auditoría. Solo accesible para superadmin y admin (batman).
    Frank (operational_admin) y barberos no tienen acceso."""
    context = {
        'user_role': request.user.profile.role,
        'user_name': request.user.get_full_name() or request.user.username,
        'active_section': 'audit_log',
    }
    return render(request, 'admin/audit_log.html', context)


@superadmin_required
def admin_reviews_view(request):
    """Vista del panel de encuestas y calificaciones de clientes."""
    from apps.bookings.models import Review
    from apps.barbers.models import Barber
    from django.db.models import Avg, Count
    
    barbers = Barber.objects.locales().filter(is_available=True).annotate(
        review_count=Count('bookings__review'),
        avg_rating=Avg('bookings__review__barber_rating')
    ).order_by('-avg_rating')
    
    # Spec 005: filtro defensivo, las reseñas de citas del independiente no son del local.
    reviews = Review.objects.select_related('booking__barber', 'booking__service').exclude(
        booking__barber__es_independiente=True).order_by('-created_at')[:50]
    
    context = {
        'user_role': request.user.profile.role,
        'user_name': request.user.get_full_name() or request.user.username,
        'active_section': 'reviews',
        'barbers': barbers,
        'reviews': reviews,
    }
    return render(request, 'admin/reviews.html', context)


@operational_admin_required
def admin_manual_service_view(request):
    from apps.bookings.models import Booking
    from apps.services.models import Service
    from apps.barbers.models import Barber
    import json
    import uuid
    from django.utils.text import slugify
    
    if request.method == 'POST':
        try:
            data = json.loads(request.body)
            client_name = data.get('client_name', 'Cliente General')
            date = data.get('date')
            time = data.get('time')
            duration_minutes = int(data.get('duration_minutes', 60))
            manual_labor_cost = data.get('manual_labor_cost', 0)
            manual_materials_cost = data.get('manual_materials_cost', 0)
            
            description = data.get('description', '')
            materials_list = data.get('materials_list', [])
            barber_id = data.get('barber_id')
            custom_service_name = data.get('service_name', 'Servicio Manual').strip()
            if not custom_service_name:
                custom_service_name = 'Servicio Manual'
            
            # Resolver el barbero a partir del id que mandó el frontend.
            # Si el id no resuelve, NO caer silenciosamente a Frank — devolver
            # un error explícito para que el operador corrija. Si no se mandó
            # id, usar Frank por defecto (era la intención original).
            barber = None
            if barber_id:
                barber = Barber.objects.filter(id=barber_id).first()
                if not barber:
                    return JsonResponse({
                        'error': (
                            f'No existe ningún barbero con id={barber_id}. '
                            f'Refresca la página y vuelve a seleccionarlo en la lista.'
                        )
                    }, status=400)
                # Spec 005: ni a un barbero oculto (Cristian del local ya no
                # recibe citas nuevas) ni a un independiente.
                if not barber.is_available or barber.es_independiente:
                    return JsonResponse({
                        'error': 'Ese barbero no recibe citas nuevas. Elige otro barbero.'
                    }, status=400)
            else:
                # Default histórico: Servicio Manual es de Frank.
                barber = Barber.objects.filter(user__first_name__icontains='frank').first()
                if not barber:
                    barber = Barber.objects.filter(display_name__icontains='frank').first()
                if not barber:
                    barber = getattr(request.user, 'barber_profile', None)

            # Buscamos o creamos el servicio personalizado. Si hay varios con el
            # mismo nombre gana el ACTIVO (el oficial): "Keratina" escrita tal
            # cual usa la Keratina oficial aunque exista una manual vieja e
            # inactiva con ese nombre (spec 002, T4.6).
            service = (Service.objects.filter(name__iexact=custom_service_name)
                       .order_by('-is_active', 'id').first())
            if not service:
                base_slug = slugify(custom_service_name) or 'servicio-manual'
                unique_slug = f"{base_slug}-{uuid.uuid4().hex[:6]}"
                is_frank = 'frank' in (barber.display_name.lower() if barber else '')
                service = Service.objects.create(
                    name=custom_service_name,
                    slug=unique_slug,
                    category='vip' if is_frank else 'individual',
                    price=0,
                    duration_minutes=duration_minutes,
                    is_active=False  # Oculto del agendamiento público
                )

            # The base price can just be labor + materials, but we also save the manual ones
            total_price = float(manual_labor_cost) + float(manual_materials_cost)

            notes = f'{custom_service_name} creado manualmente por admin.'
            if description:
                notes += f'\n\nDescripción del trabajo:\n{description}'
            
            if materials_list:
                notes += '\n\nMateriales Utilizados:'
                for mat in materials_list:
                    mat_price = float(mat.get('price', 0))
                    notes += f"\n- {mat.get('name', 'Material')}: ${mat_price:,.0f}".replace(',', '.')

            # Keratina, Color… solo los hace su barbero exclusivo (spec 002).
            # No se puede forzar: es quién sabe hacer el servicio.
            # Spec 007 (P-8): tampoco un servicio del catálogo que el barbero no
            # presta ("Servicios que presta"). Un servicio nuevo escrito a mano
            # nace inactivo y no lo limita la lista.
            from apps.bookings.validators import closing_problem, service_barber_problem
            not_his = service_barber_problem(service, barber)
            if not_his:
                return JsonResponse({'error': not_his}, status=400)

            # La duración sale del servicio (Keratina = 4 h fijas, Color = 2 h),
            # no del formulario; Frank ocupa mínimo 2 h por servicio. Un servicio
            # nuevo se crea con la duración enviada.
            effective_duration = (
                barber.effective_duration_minutes(service)
                if barber is not None else duration_minutes
            )

            # Keratina tiene que terminar antes del cierre, también el domingo
            # (último inicio 3:00 p. m.). Tampoco se puede forzar.
            late = closing_problem(barber, service, date, time, effective_duration)
            if late:
                return JsonResponse({'error': late}, status=409)

            # Validar bloqueos antes de crear. Como en el walk-in, el bloqueo de
            # inactividad del BARBERO se puede forzar (con confirmación previa); el
            # local cerrado y el cruce con otra cita siguen siendo bloqueos firmes.
            from apps.bookings.validators import check_booking_conflict
            force = bool(data.get('force'))
            override_block_note = None
            err = check_booking_conflict(
                barber=barber, date=date, time=time,
                duration_minutes=effective_duration,
            )
            if err:
                hard_err = check_booking_conflict(
                    barber=barber, date=date, time=time,
                    duration_minutes=effective_duration,
                    check_unavailability=False,
                )
                if hard_err:
                    # Bloqueo firme (local cerrado o cruce con otra cita): no se fuerza.
                    return JsonResponse({'error': hard_err}, status=409)
                # El único bloqueo es la inactividad del barbero → se puede forzar.
                if not force:
                    return JsonResponse({
                        'requires_override': True,
                        'warning': err + ' ¿Deseas agendarlo de todos modos?',
                    }, status=409)
                override_block_note = err

            if override_block_note:
                notes = notes.rstrip() + '\n\n⚠ Agendado manualmente sobre un bloqueo de inactividad del barbero.'

            booking = Booking.objects.create(
                client_name=client_name,
                barber=barber,
                service=service,
                date=date,
                time=time,
                duration_minutes=effective_duration,
                price=total_price,
                manual_labor_cost=manual_labor_cost,
                manual_materials_cost=manual_materials_cost,
                status='confirmed',
                is_walk_in=True,
                notes=notes.strip()
            )

            return JsonResponse({'success': True, 'booking_id': booking.id})
        except Exception as e:
            import traceback
            traceback.print_exc()
            return JsonResponse({'error': str(e)}, status=400)

    barbers = Barber.objects.locales().filter(is_available=True)
    # Servicios activos que el formulario reconoce por nombre (spec 002): fija
    # su duración (Keratina 4 h, Color 2 h) y avisa si se elige a un barbero
    # que no es el exclusivo. Los "a consulta" se sugieren al escribir.
    known_services = [
        {'name': s.name, 'duration': s.duration_minutes,
         'consult': s.requires_consultation, 'ends_before_close': s.ends_before_close,
         'exclusive_id': s.exclusive_barber_id,
         'exclusive_name': s.exclusive_barber.display_name if s.exclusive_barber else ''}
        for s in Service.objects.filter(is_active=True).select_related('exclusive_barber')
        .order_by('display_order', 'name')
    ]
    # Excepciones de comisión por servicio (spec 006): si el nombre escrito es
    # el de un servicio con excepción para el barbero elegido (ej. "Color" de
    # Frank), la página avisa que va sobre el total y no 50/50.
    from apps.barbers.models import BarberServiceCommission
    commission_rules = [
        {'barber_id': r.barber_id, 'barber_name': r.barber.display_name,
         'service_name': r.service.name, 'percentage': float(r.percentage)}
        for r in BarberServiceCommission.objects.select_related('barber', 'service')
    ]
    context = {
        'user_role': request.user.profile.role,
        'user_name': request.user.get_full_name() or request.user.username,
        'active_section': 'manual_service',
        'barbers': barbers,
        'commission_rules': commission_rules,
        'known_services': known_services,
    }
    return render(request, 'admin/manual_service.html', context)


# ── Perfil independiente (spec 005) ──────────────────────────────────────
from .decorators import independiente_required  # noqa: E402


def _contexto_independiente(request, seccion):
    return {
        'user_role': request.user.profile.role,
        'user_name': request.user.get_full_name() or request.user.username,
        'active_section': seccion,
    }


@independiente_required
def admin_indep_caja_view(request):
    """Mi caja: citas por cobrar, cliente sin cita y cobros del mes."""
    return render(request, 'admin/indep_caja.html', _contexto_independiente(request, 'indep_caja'))


@independiente_required
def admin_indep_gastos_view(request):
    return render(request, 'admin/indep_gastos.html', _contexto_independiente(request, 'indep_gastos'))


@independiente_required
def admin_indep_cortes_view(request):
    """Mis cortes: lo cobrado por día, semana, mes, año o entre dos fechas
    (Juan, 13-dic-2026; reemplaza "Resumen"). Sin ROI: el independiente no
    registra inversiones y el ROI del local no es suyo."""
    return render(request, 'admin/indep_cortes.html', _contexto_independiente(request, 'indep_cortes'))


@independiente_required
def admin_indep_resumen_view(request):
    """La dirección vieja de "Resumen" lleva a Mis cortes."""
    return redirect('admin_indep_cortes')


# ── Soporte: perfiles independientes (spec 005, T6.5) ─────────────────────
from .decorators import soporte_required  # noqa: E402


def _cop(valor):
    v = int(valor or 0)
    return ('-$' if v < 0 else '$') + f'{abs(v):,}'.replace(',', '.')


@soporte_required
def admin_soporte_independientes_view(request):
    """Página de soporte: los perfiles independientes, su resumen, sus últimos
    cobros y gastos y su bitácora. Solo lectura (P-3, propuesta base). Cada
    visita queda en la bitácora privada del perfil (`consulta_soporte`)."""
    from datetime import date as _date, timedelta

    from django.http import Http404

    from apps.barbers.models import Barber
    from apps.independientes import services as indep_services
    from apps.independientes.models import (
        CobroIndependiente, EventoIndependiente, GastoIndependiente,
    )

    perfiles = list(Barber.objects.filter(es_independiente=True)
                    .select_related('user', 'misma_persona').order_by('id'))
    elegido = None
    pedido = request.GET.get('barber', '')
    if pedido:
        if not pedido.isdigit():
            raise Http404
        elegido = next((b for b in perfiles if b.pk == int(pedido)), None)
        if elegido is None:
            raise Http404
    elif perfiles:
        elegido = perfiles[0]

    hoy = timezone.localdate()
    try:
        desde = _date.fromisoformat(request.GET.get('desde') or hoy.replace(day=1).isoformat())
        hasta = _date.fromisoformat(request.GET.get('hasta') or hoy.isoformat())
    except ValueError:
        desde, hasta = hoy.replace(day=1), hoy
    if desde > hasta:
        desde, hasta = hasta, desde
    if (hasta - desde).days > 400:
        desde = hasta - timedelta(days=400)

    contexto = {
        'user_role': request.user.profile.role,
        'user_name': request.user.get_full_name() or request.user.username,
        'active_section': 'soporte_independientes',
        'perfiles': perfiles,
        'elegido': elegido,
        'desde': desde.isoformat(),
        'hasta': hasta.isoformat(),
    }
    if elegido is not None:
        indep_services.registrar_evento(elegido, request.user, 'consulta_soporte', None,
                                        vista='pagina_soporte',
                                        desde=desde.isoformat(), hasta=hasta.isoformat())
        r = indep_services.resumen(elegido, desde, hasta)
        tot = r['totales']
        contexto['kpis'] = [
            ('Servicios cobrados', tot['servicios']),
            ('Ingresos', _cop(tot['ingresos'])),
            ('Gastos', _cop(tot['gastos'])),
            ('Neto', _cop(tot['neto'])),
            ('Efectivo en mano', _cop(r['efectivo_en_mano'])),
        ]
        contexto['cobros'] = [{
            'fecha': c.fecha, 'cliente': c.cliente_nombre, 'servicio': c.servicio_nombre,
            'total': _cop(c.total), 'metodo': c.get_metodo_display(), 'anulado': c.anulado,
        } for c in CobroIndependiente.objects.filter(
            barber=elegido, fecha__gte=desde, fecha__lte=hasta).order_by('-fecha', '-id')[:50]]
        contexto['gastos'] = [{
            'fecha': g.fecha, 'descripcion': g.descripcion, 'categoria': g.get_categoria_display(),
            'monto': _cop(g.monto), 'metodo': g.get_metodo_display(), 'anulado': g.anulado,
        } for g in GastoIndependiente.objects.filter(
            barber=elegido, fecha__gte=desde, fecha__lte=hasta).order_by('-fecha', '-id')[:50]]
        contexto['eventos'] = list(EventoIndependiente.objects.filter(barber=elegido)
                                   .select_related('user').order_by('-creado_en', '-id')[:50])
    return render(request, 'admin/soporte_independientes.html', contexto)

