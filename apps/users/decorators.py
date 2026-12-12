"""Decorators for template-based views with role checks."""
from functools import wraps
from django.shortcuts import redirect
from django.contrib import messages


def role_required(*roles):
    """Decorator that checks if the logged-in user has one of the given roles.

    Si no está autenticado, manda a login. Si está autenticado pero le
    falta el rol, lo deja logueado y lo manda a su pantalla de inicio
    (dashboard para staff, agenda propia para barbero) con un mensaje
    de error — no le cierra la sesión.
    """
    def decorator(view_func):
        @wraps(view_func)
        def _wrapped(request, *args, **kwargs):
            if not request.user.is_authenticated:
                return redirect('admin_login')
            profile = getattr(request.user, 'profile', None)
            if not profile or profile.role not in roles:
                messages.error(request, 'No tienes permisos para acceder a esta sección.')
                if profile and profile.role == 'barber':
                    return redirect('admin_barber_agenda')
                return redirect('admin_dashboard')
            return view_func(request, *args, **kwargs)
        return _wrapped
    return decorator


def admin_required(view_func):
    """Shortcut: requires admin, operational_admin or superadmin role."""
    return role_required('admin', 'operational_admin', 'superadmin')(view_func)


def superadmin_required(view_func):
    """Shortcut: only superadmins (Camilo, Cristian)."""
    return role_required('superadmin')(view_func)


def operational_admin_required(view_func):
    """Shortcut: operational_admin (Frank) or superadmin."""
    return role_required('operational_admin', 'superadmin')(view_func)


def staff_required(view_func):
    """Shortcut: requires any staff role (barber, admin, operational_admin, superadmin)."""
    return role_required('barber', 'admin', 'operational_admin', 'superadmin')(view_func)


def permission_required(permission_name):
    """Decorator that checks a granular permission property on the user's profile."""
    def decorator(view_func):
        @wraps(view_func)
        def _wrapped(request, *args, **kwargs):
            if not request.user.is_authenticated:
                return redirect('admin_login')
            profile = getattr(request.user, 'profile', None)
            if not profile or not getattr(profile, permission_name, False):
                messages.error(request, 'No tienes permisos para realizar esta acción.')
                return redirect('admin_dashboard')
            return view_func(request, *args, **kwargs)
        return _wrapped
    return decorator


def independiente_required(view_func):
    """Spec 005: páginas del perfil independiente (Mi caja, Mis gastos,
    Resumen). Solo el dueño; cualquier otra cuenta vuelve a su inicio."""
    @wraps(view_func)
    def _wrapped(request, *args, **kwargs):
        if not request.user.is_authenticated:
            return redirect('admin_login')
        from apps.independientes.acceso import perfil_independiente
        if perfil_independiente(request.user) is None:
            messages.error(request, 'No tienes permisos para acceder a esta sección.')
            profile = getattr(request.user, 'profile', None)
            if profile and profile.role == 'barber':
                return redirect('admin_barber_agenda')
            return redirect('admin_dashboard')
        return view_func(request, *args, **kwargs)
    return _wrapped


def soporte_required(view_func):
    """Spec 005: páginas solo de soporte (`settings.SOPORTE_USERNAMES`)."""
    @wraps(view_func)
    def _wrapped(request, *args, **kwargs):
        if not request.user.is_authenticated:
            return redirect('admin_login')
        from apps.independientes.acceso import es_soporte
        if not es_soporte(request.user):
            from django.http import Http404
            raise Http404
        return view_func(request, *args, **kwargs)
    return _wrapped
