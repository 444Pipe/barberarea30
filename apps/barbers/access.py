"""¿De qué barbero son los datos que pide este usuario?

Lo comparten la agenda y las estadísticas del barbero: el barbero ve lo suyo;
admin, operativo y superadmin pueden pedir el de cualquiera con ?barber=ID y
reciben la lista para elegir.
"""
from .models import Barber


class BarberAccessError(Exception):
    def __init__(self, message, status):
        super().__init__(message)
        self.message = message
        self.status = status


def resolve_target_barber(request):
    """Devuelve (barber, is_admin, barbers_para_elegir) o lanza BarberAccessError.

    Spec 005: el perfil independiente no existe para el local (ni en la lista
    ni con ?barber=<id>, que responde 404); soporte sí lo ve.
    """
    from apps.independientes.acceso import barberos_visibles
    profile = getattr(request.user, 'profile', None)
    is_admin = bool(profile and profile.is_admin)
    own_barber = getattr(request.user, 'barber_profile', None)

    barber = own_barber
    requested = request.query_params.get('barber')
    if requested and is_admin:
        visibles = barberos_visibles(request.user)
        barber = visibles.filter(pk=requested).first() if str(requested).isdigit() else None
        if barber is None and str(requested).isdigit() and Barber.objects.filter(pk=requested).exists():
            raise BarberAccessError('Barbero no encontrado.', 404)
    elif requested and own_barber is not None and str(own_barber.pk) != str(requested):
        raise BarberAccessError('Solo puedes ver tus propios datos.', 403)

    barbers = []
    if is_admin:
        barbers = [
            {'id': b.id, 'name': b.display_name, 'color': b.color_tag}
            for b in barberos_visibles(request.user).order_by('display_order', 'id')
        ]
    if barber is None:
        if is_admin and barbers:
            barber = Barber.objects.get(pk=barbers[0]['id'])
        else:
            raise BarberAccessError(
                'Tu usuario no tiene un perfil de barbero asociado. Pídele a un administrador '
                'que lo enlace: en Barberos, editar tu perfil y escribir este usuario.', 400)
    return barber, is_admin, barbers
