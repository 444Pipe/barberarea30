"""Permiso DRF de la contabilidad independiente (spec 005, design §3.4)."""
from rest_framework.permissions import SAFE_METHODS, BasePermission

from .acceso import es_soporte, perfil_independiente


class EsDuenoIndependienteOSoporte(BasePermission):
    """El dueño del perfil independiente: todo. Soporte: solo lectura (P-3,
    propuesta base: soporte ve los cobros y gastos, no los corrige). El resto,
    incluidos los socios: 403."""

    message = 'Esta sección es solo del perfil independiente.'

    def has_permission(self, request, view):
        user = request.user
        if perfil_independiente(user) is not None:
            return True
        if es_soporte(user):
            return request.method in SAFE_METHODS
        return False


class HorarioDelBarbero(BasePermission):
    """Horario y bloqueos de `/api/admin/barbers/<barber_id>/…` (spec 005, CA-05).

    - Barbero del local: los admins de siempre (`IsAdminOrAbove`).
    - Barbero independiente: solo el dueño y soporte; para el local no existe
      (404, sin revelar nada).
    """

    def has_permission(self, request, view):
        from rest_framework.exceptions import NotFound
        from apps.barbers.models import Barber
        from apps.users.permissions import IsAdminOrAbove
        from .acceso import puede_ver_privado

        barber_id = (getattr(view, 'kwargs', None) or {}).get('barber_id')
        barber = Barber.objects.filter(pk=barber_id).first() if barber_id else None
        if barber is not None and barber.es_independiente:
            if puede_ver_privado(request.user, barber):
                return True
            raise NotFound()
        return IsAdminOrAbove().has_permission(request, view)
