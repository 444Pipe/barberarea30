"""Quién puede ver y manejar los datos de un barbero independiente (spec 005).

Es el ÚNICO lugar que decide el acceso a lo privado (invariante I-5): las
vistas, los querysets del panel y `/django-admin/` llaman a estas funciones y
nunca comparan roles por su cuenta.

- **Dueño**: la cuenta enlazada al `Barber` independiente (Cristian con
  `cristian.barber`).
- **Soporte**: las cuentas de `settings.SOPORTE_USERNAMES` (hoy solo
  `soporte`, la que comparten Juan y Felipe de AF Web Estudio). Es una lista
  explícita en código versionado: NO depende del rol, de `is_superuser` ni de
  grupos, que un superusuario de Django podría darse a sí mismo.
- **El local**: todos los demás, incluidos los socios (Camilo y
  `cristian.admin`) aunque sean superadmin y superusuarios de Django.
"""
from django.conf import settings
from django.db.models import Q


def es_soporte(user):
    """True solo para las cuentas activas de `settings.SOPORTE_USERNAMES`."""
    if user is None or not getattr(user, 'is_authenticated', False):
        return False
    return bool(user.is_active and user.username in getattr(settings, 'SOPORTE_USERNAMES', ()))


def es_dueno(user, barber):
    """True si `user` es la cuenta activa del `Barber` independiente `barber`."""
    if barber is None or not barber.es_independiente:
        return False
    if user is None or not getattr(user, 'is_authenticated', False) or not user.is_active:
        return False
    return barber.user_id == user.pk


def puede_ver_privado(user, barber):
    """¿Puede `user` ver los datos de `barber`?

    Para los barberos del local siempre es True: ahí mandan los roles de
    siempre. Para un independiente, solo el dueño y soporte.
    """
    return (barber is None or not barber.es_independiente
            or es_dueno(user, barber) or es_soporte(user))


def puede_manejar_cita(user, booking):
    """RF-8: crear, reagendar o cancelar una cita del independiente es solo del
    dueño y de soporte (el cliente va por su enlace firmado). Las citas del
    local devuelven True: ahí deciden los roles de cada vista."""
    barber = booking.barber if booking.barber_id else None
    return puede_ver_privado(user, barber)


def perfil_independiente(user):
    """El `Barber` independiente de esta cuenta, o None."""
    if user is None or not getattr(user, 'is_authenticated', False) or not user.is_active:
        return None
    barber = getattr(user, 'barber_profile', None)
    if barber is not None and barber.es_independiente:
        return barber
    return None


def citas_visibles(user, qs):
    """Las citas de `qs` que puede ver `user`.

    Soporte: todas. Dueño: las del local que ya le dejaba ver su rol y las
    suyas. El local: sin ninguna del independiente (`del_local()`).
    """
    if es_soporte(user):
        return qs
    if perfil_independiente(user) is not None:
        return qs.filter(Q(barber__isnull=True) | Q(barber__es_independiente=False)
                         | Q(barber__user_id=user.pk))
    return qs.del_local()


def barberos_visibles(user, qs=None):
    """Los barberos de `qs` que puede ver `user` en el panel (selectores,
    modal de Barberos). Soporte ve todos; el dueño, los del local y el suyo;
    el local, solo los del local (`locales()`)."""
    if qs is None:
        from apps.barbers.models import Barber
        qs = Barber.objects.all()
    if es_soporte(user):
        return qs
    if perfil_independiente(user) is not None:
        return qs.filter(Q(es_independiente=False) | Q(user_id=user.pk))
    return qs.locales()


def cuentas_protegidas_q():
    """`Q` de las cuentas que solo soporte maneja en `/django-admin/`: las de
    `SOPORTE_USERNAMES` y las de los perfiles independientes (design §3.6)."""
    return (Q(username__in=list(getattr(settings, 'SOPORTE_USERNAMES', ())))
            | Q(barber_profile__es_independiente=True))


def es_cuenta_protegida(user):
    """True si `user` (una cuenta, no quien pide) es de soporte o independiente."""
    if user is None or user.pk is None:
        return False
    if user.username in getattr(settings, 'SOPORTE_USERNAMES', ()):
        return True
    barber = getattr(user, 'barber_profile', None)
    return bool(barber is not None and barber.es_independiente)
