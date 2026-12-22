# Spec 009 (Juan, 22-dic-2026): "si lo hace Frank, solo Frank, que sea el 60 %".
# Todo lo que Franko registra por Servicio manual se le paga al 60 % sobre el
# total. Antes, esos trabajos (balayage, alisados, "Golden blonde"…) quedaban
# al 50 % porque su nombre libre no coincidía con "Color" ni "Keratina".
# Solo cobros nuevos: las comisiones ya creadas no se tocan.

from decimal import Decimal

from django.db import migrations, models


def franko_al_60(apps, schema_editor):
    Barber = apps.get_model('barbers', 'Barber')
    frankos = Barber.objects.filter(display_name__icontains='frank', es_independiente=False)
    n = frankos.update(manual_service_percentage=Decimal('60'))
    print(f'\n009: Servicio manual al 60 % para {n} barbero(s) "Frank*".')


def deshacer(apps, schema_editor):
    Barber = apps.get_model('barbers', 'Barber')
    Barber.objects.update(manual_service_percentage=None)


class Migration(migrations.Migration):

    dependencies = [
        ('barbers', '0023_servicios_y_presentaciones'),
    ]

    operations = [
        migrations.AddField(
            model_name='barber',
            name='manual_service_percentage',
            field=models.DecimalField(blank=True, decimal_places=2, help_text='Porcentaje en Servicio manual (0-100). Vacío: el de su perfil.', max_digits=5, null=True),
        ),
        migrations.RunPython(franko_al_60, deshacer),
    ]
