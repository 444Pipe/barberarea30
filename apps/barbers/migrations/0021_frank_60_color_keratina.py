"""Frank gana el 60 % en Color y Keratina (spec 006, Cristian 11-dic-2026).

Crea, una sola vez, las excepciones de comisión de Frank para los servicios
que existan: Color (slug oficial `color-cabello`; también `color` por si
existiera con ese slug) y Keratina (slug `keratina`, la crea la spec 002).
Si falta Frank o falta un servicio, no crea esa fila y no falla: un socio la
agrega desde Barberos → Frank → "Comisión por servicio".

No va en `seed.py` a propósito: una excepción que un socio borre desde el
panel volvería en el siguiente arranque. Tampoco pisa una excepción que ya
exista (`get_or_create`).

Frank se reconoce por el nombre, con el mismo criterio que
`cashflow.services.get_frank_barber`.
"""
from decimal import Decimal

from django.db import migrations


FRANK_PERCENTAGE = Decimal('60')
SLUGS = ('color-cabello', 'color', 'keratina')


def forwards(apps, schema_editor):
    Barber = apps.get_model('barbers', 'Barber')
    Service = apps.get_model('services', 'Service')
    Rule = apps.get_model('barbers', 'BarberServiceCommission')

    frank = Barber.objects.filter(display_name__icontains='frank').order_by('id').first()
    if frank is None:
        return
    for service in Service.objects.filter(slug__in=SLUGS):
        Rule.objects.get_or_create(
            barber=frank, service=service,
            defaults={'percentage': FRANK_PERCENTAGE},
        )


class Migration(migrations.Migration):

    dependencies = [
        ('barbers', '0020_barberservicecommission'),
        ('services', '0008_remove_service_sede'),
    ]

    operations = [
        # Al revertir no se borra nada: las excepciones pueden haberlas
        # cambiado los socios desde el panel.
        migrations.RunPython(forwards, migrations.RunPython.noop),
    ]
