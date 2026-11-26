from django.db import migrations, models


class Migration(migrations.Migration):
    """Sede del barbero (Restrepo / Cumaral). Todos los existentes quedan en Restrepo."""

    dependencies = [
        ('barbers', '0016_cristian_custom_hours_mode'),
    ]

    operations = [
        migrations.AddField(
            model_name='barber',
            name='sede',
            field=models.CharField(
                choices=[('restrepo', 'Restrepo'), ('cumaral', 'Cumaral')],
                db_index=True, default='restrepo',
                help_text='Sede donde atiende el barbero', max_length=20,
            ),
        ),
    ]
