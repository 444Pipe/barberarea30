from django.contrib import admin

from apps.independientes.acceso import es_soporte

from .models import Barber


@admin.register(Barber)
class BarberAdmin(admin.ModelAdmin):
    """Spec 005 (design §3.6). Para quien no sea soporte:

    - no aparece ningún barbero independiente;
    - `user`, `es_independiente` y `misma_persona` son de solo lectura (nadie
      se vuelve "dueño" de un perfil privado ni lo deja visible);
    - `is_available` es de solo lectura en el barbero del local enlazado a un
      independiente (CristianLocal no vuelve a la web por error).

    Soporte lo ve y lo cambia todo: así se deshace el perfil (design §3.2).
    """

    def get_queryset(self, request):
        qs = super().get_queryset(request)
        if es_soporte(request.user):
            return qs
        return qs.locales()

    def get_readonly_fields(self, request, obj=None):
        campos = list(super().get_readonly_fields(request, obj))
        if es_soporte(request.user):
            return campos
        campos += ['user', 'es_independiente', 'misma_persona']
        if obj is not None and obj.pk and Barber.objects.filter(misma_persona=obj).exists():
            campos.append('is_available')
        return campos
