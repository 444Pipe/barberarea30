from django.contrib import admin

from apps.independientes.acceso import es_soporte

from .models import Booking


@admin.register(Booking)
class BookingAdmin(admin.ModelAdmin):
    """Spec 005: las citas de un barbero independiente son privadas. En
    `/django-admin/` solo las ve soporte; los socios (superusuarios de Django)
    ven solo las del local y no pueden asignar una cita a un independiente."""

    def get_queryset(self, request):
        qs = super().get_queryset(request)
        if es_soporte(request.user):
            return qs
        return qs.del_local()

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if db_field.name == 'barber' and not es_soporte(request.user):
            from apps.barbers.models import Barber
            kwargs['queryset'] = Barber.objects.locales()
        return super().formfield_for_foreignkey(db_field, request, **kwargs)
