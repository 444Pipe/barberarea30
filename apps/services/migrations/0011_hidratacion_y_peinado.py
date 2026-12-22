"""Hidratación y Peinado para eventos, a consulta y solo de Frank (spec 007).

En el despliegue `migrate` corre ANTES de `seed.py`, y `barbers 0023` los
necesita para dejar las listas de "Servicios que presta". Esta migración los
crea una sola vez por slug si faltan (activos, a consulta, precio 0, Frank
como exclusivo si existe). Si ya existen no los toca: el catálogo oficial
(`apps/services/catalog.py`) los deja como deben en cada arranque.

Frank se reconoce por el nombre, con el mismo criterio que `services 0010`.
No se crea excepción de comisión: si se cobran por "Servicio manual" van al %
del perfil de Frank. Si entran al 60 % lo decide la spec de comisiones (008).
"""
from django.db import migrations


NUEVOS = [
    {
        'slug': 'hidratacion',
        'name': 'Hidratación',
        'category': 'vip',
        'price': 0,
        'duration_minutes': 90,
        'description': (
            'Hidratación profunda para cabello de hombre o mujer, según el diagnóstico '
            'capilar. El precio depende del largo y del estado del cabello: lo '
            'coordinamos contigo por WhatsApp.'
        ),
        'features': ['Diagnóstico capilar', 'Hidratación profesional', 'Secado y estilismo'],
        'requires_consultation': True,
        'is_active': True,
        'display_order': 6,
    },
    {
        'slug': 'peinado-para-eventos',
        'name': 'Peinado para eventos',
        'category': 'vip',
        'price': 0,
        'duration_minutes': 120,
        'description': (
            'Peinados estructurados para grados, matrimonios y eventos. El precio '
            'depende del estilo y del largo del cabello: lo coordinamos contigo por '
            'WhatsApp.'
        ),
        'features': ['Asesoría de estilo', 'Peinado estructurado', 'Fijación de larga duración'],
        'requires_consultation': True,
        'is_active': True,
        'display_order': 7,
    },
]


def forwards(apps, schema_editor):
    Service = apps.get_model('services', 'Service')
    Barber = apps.get_model('barbers', 'Barber')

    frank = Barber.objects.filter(display_name__icontains='frank').order_by('id').first()
    for entry in NUEVOS:
        defaults = {k: v for k, v in entry.items() if k != 'slug'}
        if frank is not None:
            defaults['exclusive_barber'] = frank
        Service.objects.get_or_create(slug=entry['slug'], defaults=defaults)


class Migration(migrations.Migration):

    dependencies = [
        ('services', '0010_keratina_y_60_de_frank'),
        ('barbers', '0022_barber_independiente'),
    ]

    operations = [
        # Al revertir no se borra nada: pueden tener citas agendadas a mano.
        migrations.RunPython(forwards, migrations.RunPython.noop),
    ]
