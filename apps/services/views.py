import logging

from rest_framework import generics
from rest_framework.permissions import AllowAny
from django.http import JsonResponse
from .models import Service
from .serializers import ServiceSerializer

logger = logging.getLogger(__name__)


from django.utils.text import slugify
from apps.users.permissions import IsSuperAdminOrReadOnly

class ServiceListView(generics.ListCreateAPIView):
    """GET /api/services/ — lista pública, POST crea nuevo servicio (solo superadmin)."""
    queryset = Service.objects.filter(is_active=True).order_by('price')
    serializer_class = ServiceSerializer
    permission_classes = [IsSuperAdminOrReadOnly]
    pagination_class = None

    def perform_create(self, serializer):
        name = serializer.validated_data.get('name', '')
        base_slug = slugify(name)
        slug = base_slug
        counter = 1
        while Service.objects.filter(slug=slug).exists():
            slug = f"{base_slug}-{counter}"
            counter += 1
        
        serializer.save(slug=slug)


class ServiceDetailView(generics.RetrieveUpdateDestroyAPIView):
    """GET/PUT/DELETE /api/services/{id}/ — escritura solo superadmin."""
    queryset = Service.objects.filter(is_active=True)
    serializer_class = ServiceSerializer
    permission_classes = [IsSuperAdminOrReadOnly]

from django.core.serializers.json import DjangoJSONEncoder

def obtener_servicios_nativos(request):
    """Endpoint nativo de servicios para JS Vanilla.

    GET /api/servicios-nativos/[?sede=restrepo|cumaral|todas]

    Cada sede tiene su carta. Sin `sede` devuelve solo la de la sede principal
    (Restrepo): es lo que esperan el inicio y cualquier página vieja en caché.
    `/reservar/` y `/services/` piden `?sede=todas` y filtran por la sede que
    elija el cliente.
    """
    try:
        from django.db.models import F
        from apps.barbers.sedes import SEDE_PRINCIPAL, sede_valida
        qs = Service.objects.filter(is_active=True)
        pedido = (request.GET.get('sede') or '').strip().lower()
        if pedido != 'todas':
            qs = qs.filter(sede=sede_valida(pedido) or SEDE_PRINCIPAL)
        # `exclusive_sede`: sede del barbero exclusivo (los servicios de dama son de
        # Frank). Respaldo de `sede` para que un exclusivo no salga en otra sede.
        servicios = list(qs.order_by('price').values(
            'id', 'name', 'price', 'duration_minutes', 'description',
            'exclusive_barber_id', 'requires_consultation', 'sede',
            exclusive_sede=F('exclusive_barber__sede'),
        ))
        return JsonResponse({'servicios': servicios}, safe=False, encoder=DjangoJSONEncoder)
    except Exception:
        logger.exception('Error al obtener los servicios nativos')
        return JsonResponse({'error': 'No se pudieron obtener los servicios.'}, status=500)
