"""Sin sede en los servicios: la sede Cumaral no se abrió (dic-2026). La carta
de Cumaral ya la borró bookings 0013, que por eso corre antes."""
from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ('services', '0007_service_sede'),
        ('bookings', '0013_quitar_sede_cumaral'),
    ]

    operations = [
        migrations.RemoveField(model_name='service', name='sede'),
    ]
