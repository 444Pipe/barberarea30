"""Context processors disponibles globalmente en todos los templates."""

# Cuentas de soporte técnico: tienen rol superadmin (acceso total), pero en el
# panel deben verse como "Soporte", no como un socio más. `soporte` lo crea
# `createsoporte` y `soporte_tecnico` lo crea seed.py.
# Spec 005: quién ES soporte (ve lo privado del perfil independiente) lo decide
# `es_soporte()` con `settings.SOPORTE_USERNAMES` (hoy solo `soporte`, P-1b).
# Esta lista solo pinta la insignia: `soporte_tecnico` se sigue viendo como
# "Soporte", pero no tiene acceso a lo privado.
SUPPORT_USERNAMES = frozenset({'soporte', 'soporte_tecnico'})

# Rol → (clave de color en admin.css, etiqueta visible).
_ROLE_BADGES = {
    'superadmin': ('socio', 'Socio'),
    'operational_admin': ('operativo', 'Admin operativo'),
    'admin': ('admin', 'Administrador'),
    'barber': ('barbero', 'Barbero'),
}


def admin_role_badge(request):
    """Insignia del perfil que el panel muestra bajo el nombre del usuario.

    Devuelve `panel_role` = {'key', 'label', 'also_barber'}; `also_barber`
    marca a un socio o admin que además tiene agenda de barbero (Cristian).
    Sin usuario del panel no devuelve nada: el sitio público no la usa.
    """
    user = getattr(request, 'user', None)
    if not user or not user.is_authenticated:
        return {}
    profile = getattr(user, 'profile', None)
    if not profile:
        return {}

    # Spec 005: el perfil independiente tiene su propio menú (Mi agenda, Mi
    # caja, Mis gastos, Resumen), nada del local, y su propia insignia.
    from apps.independientes.acceso import es_soporte, perfil_independiente
    indep = perfil_independiente(user)
    soporte = es_soporte(user)

    if soporte or user.username in SUPPORT_USERNAMES:
        key, label = 'soporte', 'Soporte'
    elif indep is not None:
        key, label = 'independiente', 'Independiente'
    else:
        key, label = _ROLE_BADGES.get(profile.role, ('barbero', profile.get_role_display()))

    also_barber = key not in ('barbero', 'independiente') and hasattr(user, 'barber_profile')
    # Spec 008: interruptor "Administrador / Barbero" (solo Cristian).
    from apps.independientes.cambio_panel import agenda_del_interruptor, interruptor
    return {
        'panel_switch': interruptor(request),
        # Función: solo se calcula si la plantilla la pinta (spec 010).
        'panel_agenda': lambda: agenda_del_interruptor(request),
        'panel_role': {'key': key, 'label': label, 'also_barber': also_barber},
        'es_independiente': indep is not None,
        'barbero_independiente_id': indep.pk if indep is not None else None,
        'es_soporte': soporte,
    }


def admin_badges(request):
    """Inyecta contadores que el sidebar del admin usa como badges.

    Calcula los valores solo si hay un usuario autenticado con rol
    operacional o superior; en cualquier otro caso devuelve un dict
    con 0 para evitar cualquier consulta a la BD.
    """
    user = getattr(request, 'user', None)
    if not user or not user.is_authenticated:
        return {'pending_approvals_count': 0, 'unclosed_services_count': 0}

    profile = getattr(user, 'profile', None)
    if not profile or profile.role not in ('admin', 'operational_admin', 'superadmin'):
        return {'pending_approvals_count': 0, 'unclosed_services_count': 0}

    try:
        from apps.cashflow.models import Sale
        count = Sale.objects.filter(
            approval_status=Sale.STATUS_PENDING,
            included_in_daily_close__isnull=True,
        ).count()
    except Exception:
        count = 0

    # Citas de hoy sin checkout hace +3h (pocas filas: solo las de hoy).
    try:
        from apps.cashflow.alerts import get_unclosed_bookings
        unclosed_count = len(get_unclosed_bookings())
    except Exception:
        unclosed_count = 0

    return {
        'pending_approvals_count': count,
        'unclosed_services_count': unclosed_count,
    }
