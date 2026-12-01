"""Sedes: consolidación de las filas de barbería de antes de los traslados.

Hasta dic-2026 el sistema conocía una sola barbería, pero había dos filas que
eran la misma sede de Restrepo: `seed.py` crea "Area 30" (id=1) y
`seed_services` creaba "Área 30 Barber Club". Con sedes de verdad, esa fila
repetida saldría como una segunda sede.

Ver `.specs/traslados-sedes/design.md` (sección 6).
"""
from django.db import transaction

MAIN_CITY = 'Restrepo'
DUPLICATE_CITY = 'Restrepo (duplicada)'


def consolidate_legacy_sedes():
    """Deja una sola sede de Restrepo activa. Idempotente; nunca borra.

    - La principal (la más antigua) toma `city='Restrepo'` si no tiene ciudad.
    - Las demás filas SIN ciudad son de antes de este cambio (todas eran
      Restrepo): sus barberos y perfiles pasan a la principal y quedan
      inactivas. No se borran: `Barber.barbershop` es CASCADE.

    Devuelve (principal, cantidad de filas consolidadas).
    """
    from apps.barbers.models import Barber
    from .models import Barbershop, UserProfile

    main = Barbershop.objects.order_by('id').first()
    if main is None:
        return None, 0

    with transaction.atomic():
        changed = []
        if not main.city:
            main.city = MAIN_CITY
            changed.append('city')
        if not main.is_active:
            main.is_active = True
            changed.append('is_active')
        if changed:
            main.save(update_fields=changed)

        legacy = list(Barbershop.objects.filter(city='').exclude(pk=main.pk))
        for shop in legacy:
            Barber.objects.filter(barbershop=shop).update(barbershop=main)
            UserProfile.objects.filter(barbershop=shop).update(barbershop=main)
            shop.city = DUPLICATE_CITY
            shop.is_active = False
            shop.save(update_fields=['city', 'is_active'])
    return main, len(legacy)
