"""Sin sedes ni traslados: la sede Cumaral no se abrió (dic-2026). Los barberos
de Cumaral ya los desactivó bookings 0013, que por eso corre antes."""
from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ('barbers', '0018_barbertransfer'),
        ('bookings', '0013_quitar_sede_cumaral'),
    ]

    operations = [
        migrations.DeleteModel(name='BarberTransfer'),
        migrations.RemoveField(model_name='barber', name='sede'),
    ]
