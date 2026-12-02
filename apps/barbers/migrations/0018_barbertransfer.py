from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
        ('barbers', '0017_barber_sede'),
    ]

    operations = [
        migrations.AlterField(
            model_name='barber',
            name='sede',
            field=models.CharField(choices=[('restrepo', 'Restrepo'), ('cumaral', 'Cumaral')], db_index=True, default='restrepo', help_text='Sede base del barbero (donde trabaja normalmente)', max_length=20),
        ),
        migrations.CreateModel(
            name='BarberTransfer',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('sede', models.CharField(choices=[('restrepo', 'Restrepo'), ('cumaral', 'Cumaral')], help_text='Sede donde atiende esos días', max_length=20)),
                ('date_from', models.DateField()),
                ('date_to', models.DateField()),
                ('weekdays', models.JSONField(blank=True, default=list)),
                ('every_weeks', models.PositiveSmallIntegerField(default=1)),
                ('note', models.CharField(blank=True, max_length=255)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('barber', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='transfers', to='barbers.barber')),
                ('created_by', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='+', to=settings.AUTH_USER_MODEL)),
            ],
            options={
                'verbose_name': 'Traslado de sede',
                'verbose_name_plural': 'Traslados de sede',
                'ordering': ['date_from', 'id'],
            },
        ),
    ]
