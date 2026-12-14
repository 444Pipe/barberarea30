from rest_framework import serializers
from .models import Service


class ServiceSerializer(serializers.ModelSerializer):
    slug = serializers.SlugField(read_only=True)
    # ¿Está en la lista oficial (apps/services/catalog.py)? Los que no, se
    # desactivan en el siguiente despliegue: Configuración lo avisa (spec 002).
    is_official = serializers.SerializerMethodField()

    class Meta:
        model = Service
        fields = ['id', 'name', 'slug', 'description', 'price',
                  'duration_minutes', 'features', 'is_popular',
                  'requires_consultation', 'is_official']

    def get_is_official(self, obj):
        from .catalog import is_official
        return is_official(obj)
