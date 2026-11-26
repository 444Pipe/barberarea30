from django.db import migrations, models


class Migration(migrations.Migration):
    """Sede de cada servicio. Los existentes quedan en Restrepo; los de Cumaral
    los crea el seed (seed.py / seed_services), que corre en cada arranque."""

    dependencies = [
        ('services', '0006_create_color_service'),
    ]

    operations = [
        migrations.AddField(
            model_name='service',
            name='sede',
            field=models.CharField(
                choices=[('restrepo', 'Restrepo'), ('cumaral', 'Cumaral')],
                db_index=True, default='restrepo',
                help_text='Sede donde se ofrece este servicio', max_length=20,
            ),
        ),
    ]
