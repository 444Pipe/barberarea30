"""Cuentas de acceso de los barberos (el `User` detrás de cada `Barber`).

Un barbero entra al panel con un usuario propio, enlazado a su perfil por
`Barber.user`. Borrar el perfil NO borra ese usuario (la cascada va al revés),
y antes quedaba una cuenta "huérfana": seguía entrando al panel pero sin
agenda ("Tu usuario no tiene un perfil de barbero asociado") y además dejaba
ocupado el nombre de usuario. Pasó en producción en dic-2026: se eliminó y se
volvió a crear a un barbero, y él siguió entrando con la cuenta vieja.

Reglas (todas pasan por aquí):
- Al eliminar un barbero, su cuenta se da de baja (`retirar_login`).
- Al crear o editar un barbero con el usuario de una cuenta huérfana, esa
  cuenta se le enlaza en vez de responder "ya está en uso" (`enlazar_login`).
- Nunca se toca una cuenta que no sea solo de barbero (socios, admin, Frank).
- La cuenta de un socio o del personal del panel no se renombra ni se le
  cambia la clave desde el modal de Barberos (`es_cuenta_protegida`, spec 005
  P-10: Camilo dejó `cristian.admin` como `cristian` y el seed creó otro).
- Un barbero con historial no se borra, se da de baja (`dar_de_baja_login`).
"""
from django.contrib.auth.models import User

# Mensaje del modal de Barberos para las cuentas protegidas (spec 005, P-10).
MENSAJE_CUENTA_PROTEGIDA = ('La cuenta de un socio o del personal del panel no se cambia '
                            'desde aquí: pídeselo a soporte.')


def es_login_de_barbero(user):
    """True si la cuenta es SOLO de barbero (no socio, admin ni operativo)."""
    if user is None or user.is_staff or user.is_superuser:
        return False
    profile = getattr(user, 'profile', None)
    return bool(profile and profile.role == 'barber')


def es_cuenta_protegida(user):
    """True si la cuenta es de un socio (fila `Partner`) o del personal del panel
    (staff, superusuario o cualquier rol que no sea solo barbero).

    El modal de Barberos no le cambia usuario ni clave, y dar de baja un barbero
    nunca la toca (spec 005, P-10). La maneja soporte (consola o /django-admin/).
    """
    if user is None:
        return False
    if not es_login_de_barbero(user):
        return True
    # Acceso inverso OneToOne: sin socio lanza RelatedObjectDoesNotExist (AttributeError).
    return getattr(user, 'partner_profile', None) is not None


def es_huerfano(user):
    """Cuenta de barbero que no tiene perfil de barbero enlazado."""
    return (es_login_de_barbero(user) and not es_cuenta_protegida(user)
            and getattr(user, 'barber_profile', None) is None)


def _marcar_baja(user):
    """Inactiva, sin contraseña y con el nombre de usuario liberado."""
    sufijo = f'__baja{user.pk}'
    user.username = user.username[:150 - len(sufijo)] + sufijo
    user.is_active = False
    user.set_unusable_password()
    user.save(update_fields=['username', 'is_active', 'password'])


def retirar_login(user):
    """Da de baja una cuenta de barbero sin borrarla (conserva auditoría).

    Queda inactiva, sin contraseña y con el nombre de usuario liberado para
    reutilizarlo. No hace nada si la cuenta no es solo de barbero o si todavía
    tiene un perfil enlazado. Devuelve True si la retiró.
    """
    if user is None or user.pk is None:
        return False
    user = User.objects.filter(pk=user.pk).first()   # estado fresco (sin perfil en caché)
    if user is None or not es_huerfano(user):
        return False
    _marcar_baja(user)
    return True


def dar_de_baja_login(user):
    """Como `retirar_login`, pero para la cuenta de un barbero que se oculta en
    vez de borrarse porque tiene historial (spec 005, P-10): la cuenta sigue
    enlazada a su perfil, así que no se exige que sea huérfana.

    Nunca toca la cuenta de un socio, admin u operativo. Idempotente: una
    cuenta ya dada de baja no se vuelve a renombrar. Devuelve True si la retiró.
    """
    if user is None or user.pk is None:
        return False
    user = User.objects.filter(pk=user.pk).first()
    if user is None or es_cuenta_protegida(user):
        return False
    if not user.is_active and user.username.endswith(f'__baja{user.pk}'):
        return False
    _marcar_baja(user)
    return True


def enlazar_login(barber, user, password=None):
    """Pasa el perfil `barber` a la cuenta huérfana `user` y retira la anterior."""
    anterior = barber.user
    if password:
        user.set_password(password)
    user.is_active = True
    user.save()
    barber.user = user
    barber.save(update_fields=['user'])
    if anterior is not None and anterior.pk != user.pk:
        retirar_login(anterior)
    return barber


def reconectar_login(username, nombre):
    """Reparación puntual: enlaza la cuenta huérfana `username` con el único
    barbero cuyo nombre contiene `nombre`. Idempotente; devuelve un texto con
    lo que hizo, o None si no había nada que reparar o el caso no es claro."""
    from .models import Barber

    user = User.objects.filter(username=username).first()
    if user is None or not es_huerfano(user):
        return None
    candidatos = list(Barber.objects.filter(display_name__icontains=nombre).select_related('user'))
    if len(candidatos) != 1:
        return None
    barber = candidatos[0]
    if not es_login_de_barbero(barber.user):
        return None
    anterior = barber.user.username
    enlazar_login(barber, user)
    return f'Cuenta "{username}" enlazada al barbero {barber.display_name} (antes "{anterior}", dada de baja).'
