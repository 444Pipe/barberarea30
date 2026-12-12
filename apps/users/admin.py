from django import forms
from django.conf import settings
from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as DjangoUserAdmin
from django.contrib.auth.forms import UserChangeForm, UserCreationForm
from django.contrib.auth.models import User

from apps.independientes.acceso import cuentas_protegidas_q, es_cuenta_protegida, es_soporte

from .models import Barbershop, UserProfile

admin.site.register(Barbershop)


# ─── Spec 005 (design §3.6): los socios siguen siendo superusuarios de Django ──
# Para que la lista `SOPORTE_USERNAMES` resista, quien no sea soporte no ve ni
# toca las cuentas de soporte ni las del perfil independiente, y nadie puede
# crear o renombrar una cuenta con un nombre de soporte desde aquí.

def _nombre_de_soporte(username):
    nombres = {u.lower() for u in getattr(settings, 'SOPORTE_USERNAMES', ())}
    return (username or '').strip().lower() in nombres


class _SinNombreDeSoporte:
    def clean_username(self):
        username = super().clean_username() if hasattr(super(), 'clean_username') else self.cleaned_data.get('username')
        actual = getattr(self.instance, 'username', None)
        if _nombre_de_soporte(username) and (actual or '').lower() != (username or '').lower():
            raise forms.ValidationError('Ese nombre de usuario está reservado para soporte.')
        return username


class UsuarioCreationForm(_SinNombreDeSoporte, UserCreationForm):
    pass


class UsuarioChangeForm(_SinNombreDeSoporte, UserChangeForm):
    pass


admin.site.unregister(User)


@admin.register(User)
class UsuarioAdmin(DjangoUserAdmin):
    form = UsuarioChangeForm
    add_form = UsuarioCreationForm

    def get_queryset(self, request):
        qs = super().get_queryset(request)
        if es_soporte(request.user):
            return qs
        return qs.exclude(cuentas_protegidas_q())

    def _protegida_para(self, request, obj):
        return obj is not None and not es_soporte(request.user) and es_cuenta_protegida(obj)

    def has_change_permission(self, request, obj=None):
        if self._protegida_para(request, obj):
            return False
        return super().has_change_permission(request, obj)

    def has_delete_permission(self, request, obj=None):
        if self._protegida_para(request, obj):
            return False
        return super().has_delete_permission(request, obj)

    def has_view_permission(self, request, obj=None):
        if self._protegida_para(request, obj):
            return False
        return super().has_view_permission(request, obj)


@admin.register(UserProfile)
class UserProfileAdmin(admin.ModelAdmin):
    """Sin las cuentas de soporte ni las del independiente para el local:
    cambiarles el rol sería otra forma de apoderarse de ellas."""

    def get_queryset(self, request):
        qs = super().get_queryset(request)
        if es_soporte(request.user):
            return qs
        protegidas = User.objects.filter(cuentas_protegidas_q()).values('pk')
        return qs.exclude(user__in=protegidas)

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if db_field.name == 'user' and not es_soporte(request.user):
            kwargs['queryset'] = User.objects.exclude(cuentas_protegidas_q())
        return super().formfield_for_foreignkey(db_field, request, **kwargs)
