"""La sede Cumaral no se abrió (dic-2026): se borra todo lo suyo y el sistema
vuelve a ser de una sola barbería.

Esta migración SOLO limpia datos. Las columnas `sede` las quitan bookings 0014,
services 0008 y barbers 0019, cada una en su propia migración: en PostgreSQL
borrar filas y hacer ALTER TABLE sobre la misma tabla en una sola transacción
falla ("pending trigger events", por las FK diferidas que apuntan a la cita).

- Citas de Cumaral: se borran. Nunca entraron a caja (process_checkout las
  rechazaba), pero por si acaso una tuviera venta NO se toca: borrar la cita
  borraría la venta en cascada.
- Servicios de Cumaral (la carta de cuatro): se borran. Si una cita que quedó
  los usa, queda sin servicio (SET_NULL), como cualquier servicio borrado.
- Barberos con sede base Cumaral: se desactivan (no se borran: borrar un
  barbero borra en cascada su historial). Así no aparecen de pronto en la web.
  Salvo el que tenga un traslado a Restrepo: ese sí trabaja aquí y sigue activo.
"""
from django.db import migrations


def limpiar_cumaral(apps, schema_editor):
    Booking = apps.get_model('bookings', 'Booking')
    Service = apps.get_model('services', 'Service')
    Barber = apps.get_model('barbers', 'Barber')

    servicios = list(Service.objects.filter(sede='cumaral').values_list('id', flat=True))
    citas = (
        Booking.objects.filter(sede='cumaral') | Booking.objects.filter(service_id__in=servicios)
    ).filter(sale__isnull=True)
    n_citas = citas.count()
    citas.delete()
    Service.objects.filter(id__in=servicios).delete()
    de_cumaral = (Barber.objects.filter(sede='cumaral', is_available=True)
                  .exclude(transfers__sede='restrepo').values_list('id', flat=True))
    n_barberos = Barber.objects.filter(id__in=list(de_cumaral)).update(is_available=False)
    if n_citas or servicios or n_barberos:
        print(f'\n  Cumaral: {n_citas} citas y {len(servicios)} servicios borrados, '
              f'{n_barberos} barberos desactivados.')


class Migration(migrations.Migration):

    dependencies = [
        ('bookings', '0012_booking_sede'),
        ('barbers', '0018_barbertransfer'),
        ('services', '0007_service_sede'),
        ('cashflow', '0017_expense_types_materials_barber_payment'),
    ]

    operations = [
        migrations.RunPython(limpiar_cumaral, migrations.RunPython.noop),
    ]
