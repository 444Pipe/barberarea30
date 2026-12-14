"""Keratina a consulta + Frank 60 % en Keratina (specs 002 y 006, 11-dic-2026).

En el despliegue `migrate` corre ANTES de `seed.py`, así que cuando corrió
`barbers 0021_frank_60_color_keratina` la Keratina todavía no existía y Frank
se quedó sin su excepción del 60 % en ella. Esta migración la arregla una sola
vez:

1. Crea la Keratina oficial por slug si falta (a consulta, 240 min, precio 0,
   activa, debe terminar antes del cierre). Si ya existe no la toca: el
   catálogo de `seed.py` (`apps/services/catalog.py`) la deja como debe.
2. Crea la excepción de Frank al 60 % en Keratina si no existe. Nunca pisa una
   regla que ya esté (`get_or_create`) y sin Frank no hace nada.

No va en `seed.py` a propósito: si un socio borra la excepción desde el panel,
no debe volver en el siguiente arranque. Frank se reconoce por el nombre, con
el mismo criterio que `barbers 0021` y `cashflow.services.get_frank_barber`.
Va en la app `services` (no en `barbers`) para no chocar con otra rama que
agrega `barbers 0022`.
"""
from decimal import Decimal

from django.db import migrations


FRANK_PERCENTAGE = Decimal('60')

KERATINA_DEFAULTS = {
    'name': 'Keratina',
    'category': 'vip',
    'price': 0,
    'duration_minutes': 240,
    'description': (
        'Alisado con keratina para hombres y mujeres. El precio depende del largo '
        'y del estado del cabello, y el servicio toma unas 4 horas. Coordinamos '
        'el valor y la fecha contigo por WhatsApp.'
    ),
    'features': ['Valoración del cabello', 'Keratina profesional', 'Sellado y peinado'],
    'requires_consultation': True,
    'ends_before_close': True,
    'is_active': True,
    'display_order': 5,
}


def forwards(apps, schema_editor):
    Service = apps.get_model('services', 'Service')
    Barber = apps.get_model('barbers', 'Barber')
    Rule = apps.get_model('barbers', 'BarberServiceCommission')

    keratina, _ = Service.objects.get_or_create(slug='keratina', defaults=KERATINA_DEFAULTS)

    frank = Barber.objects.filter(display_name__icontains='frank').order_by('id').first()
    if frank is None:
        return
    Rule.objects.get_or_create(
        barber=frank, service=keratina,
        defaults={'percentage': FRANK_PERCENTAGE},
    )


class Migration(migrations.Migration):

    dependencies = [
        ('services', '0009_service_ends_before_close'),
        ('barbers', '0021_frank_60_color_keratina'),
    ]

    operations = [
        # Al revertir no se borra nada: la Keratina puede tener citas y ventas,
        # y la excepción la pueden haber cambiado los socios desde el panel.
        migrations.RunPython(forwards, migrations.RunPython.noop),
    ]
