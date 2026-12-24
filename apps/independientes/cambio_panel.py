"""Interruptor "Administrador / Barbero" del panel de Cristian (spec 008).

Cristian tiene dos cuentas desde la spec 005: la del local (`cristian.admin`,
socio) y la de su perfil independiente (`cristian.barber`), enlazadas porque el
`Barber` independiente apunta al del local con `misma_persona`.

El interruptor NO le abre lo privado a la cuenta del local: CAMBIA LA SESIÓN a
la otra cuenta. Así `acceso.py` (invariante I-5 de 005) no cambia: la plata del
independiente la sigue viendo solo la cuenta dueña (y soporte).

Seguridad (design §3):
- Solo hay interruptor si existe el enlace `misma_persona` con las dos cuentas
  activas. Hoy eso es únicamente Cristian (decisión D3 de Juan).
- De barbero a administrador solo se vuelve en una sesión que EMPEZÓ como
  administrador (`SESSION_ORIGEN`): la cuenta de barbero, que no es
  superusuario, no sirve para entrar sin clave a la de socio.
"""
import logging

from django.contrib.auth import login

from apps.barbers.models import Barber
from apps.independientes.acceso import perfil_independiente
from apps.independientes.services import registrar_evento

logger = logging.getLogger(__name__)

# id de la cuenta de administrador que abrió el modo Barbero en esta sesión
SESSION_ORIGEN = 'panel_origen'
BACKEND = 'django.contrib.auth.backends.ModelBackend'


def _activo(user):
    return bool(user is not None and getattr(user, 'is_authenticated', False) and user.is_active)


def _independiente_enlazado(user):
    """El `Barber` independiente activo enlazado a la ficha del local de `user`."""
    if not _activo(user):
        return None
    local = getattr(user, 'barber_profile', None)
    if local is None or local.es_independiente:
        return None
    return (Barber.objects
            .filter(es_independiente=True, misma_persona=local, user__is_active=True)
            .select_related('user').first())


def cuenta_barbero_de(user):
    """La cuenta del perfil independiente de la misma persona que `user`, o None."""
    indep = _independiente_enlazado(user)
    return indep.user if indep is not None else None


def cuenta_admin_de(user):
    """Si `user` es un independiente, la cuenta activa de su ficha del local, o None."""
    indep = perfil_independiente(user)
    if indep is None or not indep.misma_persona_id:
        return None
    local = indep.misma_persona
    admin = local.user if local.user_id else None
    return admin if _activo(admin) else None


def interruptor(request):
    """{'actual': 'administrador' | 'barbero'} si la sesión puede cambiar de panel, o None."""
    user = getattr(request, 'user', None)
    if not _activo(user):
        return None
    if cuenta_barbero_de(user) is not None:
        return {'actual': 'administrador'}
    admin = cuenta_admin_de(user)
    if admin is not None and request.session.get(SESSION_ORIGEN) == admin.pk:
        return {'actual': 'barbero'}
    return None


def agenda_del_interruptor(request):
    """Estado de la agenda (spec 010) del perfil independiente de quien tiene
    el interruptor, o None. Sale en todo el panel: si el cálculo falla, se
    registra y la página abre sin el letrero."""
    actual = interruptor(request)
    if actual is None:
        return None
    try:
        from apps.barbers.availability import estado_agenda
        indep = (_independiente_enlazado(request.user) if actual['actual'] == 'administrador'
                 else perfil_independiente(request.user))
        return estado_agenda(indep)
    except Exception:
        logger.exception('No se pudo calcular el estado de la agenda del independiente')
        return None


def cambiar_panel(request):
    """Cambia la sesión a la otra cuenta. Devuelve el nombre de la URL de
    destino, o None si esta sesión no puede cambiar (la vista responde 403)."""
    user = request.user
    barbero = cuenta_barbero_de(user)
    if barbero is not None:
        login(request, barbero, backend=BACKEND)
        # login() vacía la sesión al cambiar de usuario: el origen va después.
        request.session[SESSION_ORIGEN] = user.pk
        registrar_evento(barbero.barber_profile, barbero, 'cambio_de_panel',
                         a='barbero', desde=user.username)
        return 'admin_barber_agenda'

    admin = cuenta_admin_de(user)
    if admin is not None and request.session.get(SESSION_ORIGEN) == admin.pk:
        registrar_evento(user.barber_profile, user, 'cambio_de_panel',
                         a='administrador', hacia=admin.username)
        login(request, admin, backend=BACKEND)
        return 'admin_dashboard'
    return None
