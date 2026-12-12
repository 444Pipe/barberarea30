from django.contrib import admin
from .models import Service


@admin.register(Service)
class ServiceAdmin(admin.ModelAdmin):
    """Spec 005 (T7.4): un servicio no puede ser exclusivo de un barbero
    independiente (sus citas no son del local)."""

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if db_field.name == 'exclusive_barber':
            from apps.barbers.models import Barber
            kwargs['queryset'] = Barber.objects.locales()
        return super().formfield_for_foreignkey(db_field, request, **kwargs)
