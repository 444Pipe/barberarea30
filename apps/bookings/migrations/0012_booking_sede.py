from django.db import migrations, models


def llenar_sede(apps, schema_editor):
    """La sede de cada cita existente: la de su servicio (cada sede tiene su
    carta); sin servicio, la base de su barbero; si no, Restrepo."""
    Booking = apps.get_model('bookings', 'Booking')
    Service = apps.get_model('services', 'Service')
    Barber = apps.get_model('barbers', 'Barber')
    for sede in Service.objects.exclude(sede='restrepo').values_list('sede', flat=True).distinct():
        ids = list(Service.objects.filter(sede=sede).values_list('id', flat=True))
        Booking.objects.filter(sede='', service_id__in=ids).update(sede=sede)
    for sede in Barber.objects.exclude(sede='restrepo').values_list('sede', flat=True).distinct():
        ids = list(Barber.objects.filter(sede=sede).values_list('id', flat=True))
        Booking.objects.filter(sede='', service__isnull=True, barber_id__in=ids).update(sede=sede)
    Booking.objects.filter(sede='').update(sede='restrepo')


class Migration(migrations.Migration):

    dependencies = [
        ('bookings', '0011_booking_marketing_opt_in'),
        ('barbers', '0018_barbertransfer'),
        ('services', '0007_service_sede'),
    ]

    operations = [
        migrations.AddField(
            model_name='booking',
            name='sede',
            field=models.CharField(blank=True, db_index=True, default='', max_length=20),
        ),
        migrations.RunPython(llenar_sede, migrations.RunPython.noop),
    ]
