# Spec 011 (Cristian, 27-dic-2026): en su perfil independiente, Silver Premium
# dura 40 min y Silver premium + Barba 60, con turnos cada 40 min. Los demás
# barberos y su ficha del local no cambian. Las citas ya creadas tampoco.

from django.core.validators import MinValueValidator
from django.db import migrations, models

DURACIONES = {'silver-premium': 40, 'silver-premium-barba': 60}


def tiempos_de_cristian(apps, schema_editor):
    Barber = apps.get_model('barbers', 'Barber')
    n = Barber.objects.filter(es_independiente=True, user__username='cristian.barber').update(
        service_durations=DURACIONES, slot_minutes=40)
    print(f'\n011: tiempos propios para {n} barbero(s) independiente(s).')


class Migration(migrations.Migration):

    dependencies = [
        ('barbers', '0024_porcentaje_servicio_manual'),
    ]

    operations = [
        migrations.AddField(
            model_name='barber',
            name='service_durations',
            field=models.JSONField(blank=True, default=dict, help_text='Duración propia por servicio: {"silver-premium": 40}'),
        ),
        migrations.AddField(
            model_name='barber',
            name='slot_minutes',
            field=models.PositiveSmallIntegerField(blank=True, help_text='Cada cuántos minutos ofrece turnos. Vacío: cada 30.', null=True, validators=[MinValueValidator(5)]),
        ),
        migrations.RunPython(tiempos_de_cristian, migrations.RunPython.noop),
    ]
