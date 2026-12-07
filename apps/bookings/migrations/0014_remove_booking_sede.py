"""Sin sede en las citas (Cumaral no se abrió, dic-2026). Va aparte de 0013,
que borra las citas de Cumaral: en PostgreSQL no se puede borrar filas y hacer
ALTER TABLE sobre la misma tabla en una sola transacción."""
from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ('bookings', '0013_quitar_sede_cumaral'),
    ]

    operations = [
        migrations.RemoveField(model_name='booking', name='sede'),
    ]
