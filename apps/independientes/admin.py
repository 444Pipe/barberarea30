"""Spec 005 (design §3.6): la contabilidad del perfil independiente en
`/django-admin/` solo la ve soporte, y en solo lectura (P-3, propuesta base:
soporte consulta, no escribe). Los socios, aunque sean superusuarios de
Django, ni ven el módulo."""
from django.contrib import admin

from .acceso import es_soporte
from .models import CobroIndependiente, EventoIndependiente, GastoIndependiente


class SoloSoporteLectura(admin.ModelAdmin):
    def has_module_permission(self, request):
        return es_soporte(request.user)

    def has_view_permission(self, request, obj=None):
        return es_soporte(request.user)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(CobroIndependiente)
class CobroIndependienteAdmin(SoloSoporteLectura):
    list_display = ('fecha', 'barber', 'cliente_nombre', 'servicio_nombre', 'total', 'metodo', 'anulado')
    list_filter = ('anulado', 'metodo')


@admin.register(GastoIndependiente)
class GastoIndependienteAdmin(SoloSoporteLectura):
    list_display = ('fecha', 'barber', 'categoria', 'descripcion', 'monto', 'metodo', 'anulado')
    list_filter = ('anulado', 'categoria')


@admin.register(EventoIndependiente)
class EventoIndependienteAdmin(SoloSoporteLectura):
    list_display = ('creado_en', 'barber', 'accion', 'user', 'objeto_id')
    list_filter = ('accion',)
