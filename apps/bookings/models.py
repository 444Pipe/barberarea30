from django.db import models
from django.core.exceptions import ValidationError
from django.utils import timezone
from datetime import timedelta, datetime

from apps.barbers.models import Barber
from apps.services.models import Service


class Booking(models.Model):
    """Reserva de cita."""
    STATUS_CHOICES = [
        ('pending', 'Pendiente'),
        ('confirmed', 'Confirmado'),
        ('completed', 'Completado'),
        ('cancelled', 'Cancelado'),
    ]

    client_name = models.CharField(max_length=150)
    client_phone = models.CharField(max_length=20, blank=True)
    client_email = models.EmailField(blank=True)
    is_walk_in = models.BooleanField(default=False, 
        help_text='Cliente presencial sin reserva previa (ej. Cliente General)')
    privacy_accepted = models.BooleanField(default=False,
        help_text='Aceptación obligatoria de políticas de privacidad y tratamiento de datos')
    # Casilla aparte y opcional del panel de reserva (nov-2026). Antes las
    # promociones iban dentro del texto de privacy_accepted; ahora son un sí
    # explícito, y reservar no obliga a recibirlas.
    marketing_opt_in = models.BooleanField(default=False,
        help_text='El cliente pidió recibir promociones por WhatsApp')

    barber = models.ForeignKey(
        Barber, on_delete=models.SET_NULL,
        null=True, blank=True, related_name='bookings',
        help_text='Puede quedar vacío inicialmente si eligen "Cualquier barbero"'
    )
    service = models.ForeignKey(
        Service, on_delete=models.SET_NULL,
        null=True, related_name='bookings'
    )
    date = models.DateField()
    time = models.TimeField()
    duration_minutes = models.IntegerField(default=60)
    status = models.CharField(
        max_length=20, choices=STATUS_CHOICES, default='pending'
    )
    notes = models.TextField(blank=True)
    price = models.DecimalField(max_digits=10, decimal_places=0)
    # Valores manuales para servicios especiales (Ej: Frank)
    manual_labor_cost = models.DecimalField(max_digits=10, decimal_places=0, null=True, blank=True)
    manual_materials_cost = models.DecimalField(max_digits=10, decimal_places=0, null=True, blank=True)
    
    # Sede de la cita (dic-2026: columna; antes se deducía del barbero). Se
    # guarda porque un barbero se traslada entre sedes y su sede de hoy no dice
    # dónde fue una cita vieja. Cada sede tiene su carta, así que la sede de la
    # cita es la de su SERVICIO. De esto cuelga si se cobra en caja o no.
    sede = models.CharField(max_length=20, blank=True, default='', db_index=True)

    survey_sent = models.BooleanField(default=False)
    reminder_sent = models.BooleanField(default=False)
    # Alerta interna "servicio sin cerrar" (~3h después de la cita sin checkout).
    close_alert_sent = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    completed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = 'Reserva'
        verbose_name_plural = 'Reservas'
        ordering = ['-date', '-time']
        constraints = [
            models.UniqueConstraint(
                fields=['barber', 'date', 'time'],
                condition=models.Q(status__in=['pending', 'confirmed']),
                name='unique_active_booking_barber_date_time',
            ),
        ]

    def clean(self):
        """Validación a nivel de modelo: impide el doble agendamiento de un barbero mediante overlaps."""
        if self.barber and self.date and self.time:
            from datetime import datetime, timedelta
            req_start = datetime.combine(self.date, self.time)
            req_end = req_start + timedelta(minutes=self.barber.occupied_minutes(self.duration_minutes))

            conflict_qs = Booking.objects.filter(
                barber=self.barber,
                date=self.date,
                status__in=['pending', 'confirmed'],
            )
            if self.pk:  # Excluir la propia instancia en caso de edición
                conflict_qs = conflict_qs.exclude(pk=self.pk)

            has_conflict = False
            for bk in conflict_qs:
                bk_start = datetime.combine(bk.date, bk.time)
                bk_end = bk_start + timedelta(minutes=self.barber.occupied_minutes(bk.duration_minutes))
                if req_start < bk_end and req_end > bk_start:
                    has_conflict = True
                    break
                    
            if has_conflict:
                raise ValidationError(
                    f'{self.barber.display_name} ya tiene una cita activa que se cruza con las '
                    f'{self.time.strftime("%I:%M %p")} el {self.date.strftime("%d/%m/%Y")}. '
                    f'Por favor elige otro horario.'
                )

            # Bloqueo de inactividad del barbero: solo al dejar la cita ACTIVA en
            # una franja nueva (crear, mover o reactivar). Una cita que ya estaba
            # ahí debe poder editarse o cancelarse aunque luego la cubra un bloqueo.
            if self.status in ('pending', 'confirmed'):
                previous = None
                if self.pk:
                    previous = Booking.objects.filter(pk=self.pk).values(
                        'barber_id', 'date', 'time', 'status'
                    ).first()
                slot_is_new = previous is None or (
                    previous['barber_id'] != self.barber_id
                    or previous['date'] != self.date
                    or previous['time'] != self.time
                    or previous['status'] not in ('pending', 'confirmed')
                )
                if slot_is_new:
                    from .validators import unavailability_conflict
                    err = unavailability_conflict(
                        self.barber, self.date, self.time, self.duration_minutes
                    )
                    if err:
                        raise ValidationError(err)

    def resolver_sede(self):
        """Sede que le corresponde: la del servicio (cada sede tiene su carta);
        sin servicio, donde atiende el barbero ese día; sin barbero, la principal."""
        from apps.barbers.sedes import SEDE_PRINCIPAL, sede_valida
        if self.service_id and self.service is not None:
            return sede_valida(self.service.sede) or SEDE_PRINCIPAL
        if self.barber_id and self.barber is not None and self.date:
            return self.barber.sede_on(self.date)
        return SEDE_PRINCIPAL

    def save(self, *args, **kwargs):
        if not self.sede:
            self.sede = self.resolver_sede()
            if kwargs.get('update_fields') is not None:
                kwargs['update_fields'] = set(kwargs['update_fields']) | {'sede'}
        super().save(*args, **kwargs)

    @property
    def sede_label(self):
        from apps.barbers.sedes import sede_nombre
        return sede_nombre(self.sede)

    @property
    def sede_direccion(self):
        from apps.barbers.sedes import SEDES
        return SEDES[self.sede]['direccion'] if self.sede in SEDES else ''

    @property
    def barber_fuera_de_sede(self):
        """True si el barbero asignado NO atiende en la sede de la cita ese día
        (se le programó un traslado después de reservar): hay que llamar al cliente."""
        return bool(self.barber_id and self.barber and self.sede
                    and self.barber.sede_on(self.date) != self.sede)

    @property
    def uses_cashflow(self):
        """¿Esta cita se cobra en caja? Las de una sede sin caja (Cumaral) no:
        son solo agenda y se cierran con "Atendida", sin venta ni comisión."""
        from apps.barbers.sedes import sede_usa_caja
        return sede_usa_caja(self.sede)

    @property
    def phone_digits(self):
        """Teléfono del cliente solo con dígitos, con 57 si es un celular local
        de 10 dígitos. Para armar enlaces tel:+… y wa.me/… en las plantillas."""
        import re
        digits = re.sub(r'[^0-9]', '', self.client_phone or '')
        if len(digits) == 10 and not digits.startswith('57'):
            digits = '57' + digits
        return digits

    def __str__(self):
        return f'{self.client_name} — {self.service} ({self.date} {self.time})'

    @property
    def can_cancel(self):
        """Se puede cancelar solo con al menos 2 horas de anticipación y si no está completada ni cancelada."""
        if self.status in ['completed', 'cancelled']:
            return False

        # Combine date and time
        booking_datetime = timezone.make_aware(
            datetime.combine(self.date, self.time),
            timezone.get_current_timezone()
        )
        # No permitir cancelar con menos de 2 horas de anticipación (ni una vez pasada la cita)
        return timezone.now() <= booking_datetime - timedelta(hours=2)


class Review(models.Model):
    """Calificación dual: Barbero y Local (Área 30)."""
    booking = models.OneToOneField(
        Booking, on_delete=models.CASCADE, related_name='review'
    )
    # Calificación 1 a 5
    barber_rating = models.PositiveSmallIntegerField(default=5)
    shop_rating = models.PositiveSmallIntegerField(default=5)
    comment = models.TextField(blank=True)
    is_public = models.BooleanField(default=False, 
        help_text='Determina si se muestra en el frontend (ej. solo >= 4 estrellas)')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'Reseña / Calificación'
        verbose_name_plural = 'Reseñas'
        ordering = ['-created_at']

    def __str__(self):
        return f'Review {self.booking.client_name} - Barbero: {self.barber_rating}, Local: {self.shop_rating}'

    def save(self, *args, **kwargs):
        # Auto-aprobar reseñas de 4 o más estrellas para el frontend público
        if self.barber_rating >= 4 and self.shop_rating >= 4:
            self.is_public = True
        super().save(*args, **kwargs)


class BlockedDate(models.Model):
    """Fechas en las que la barbería está cerrada o no disponible."""
    date = models.DateField(unique=True)
    start_time = models.TimeField(
        null=True, blank=True,
        help_text='Opcional. Si se define (junto con end_time), el día no estará completamente bloqueado, sino que se limitará a trabajar solo en este horario (ej: 10:00 a 14:00).'
    )
    end_time = models.TimeField(null=True, blank=True)
    description = models.CharField(max_length=255, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'Fecha Bloqueada'
        verbose_name_plural = 'Fechas Bloqueadas'
        ordering = ['date']

    def __str__(self):
        return f'{self.date} — {self.description or "Bloqueado"}'


class Suggestion(models.Model):
    """Buzón de Sugerencias anónimo / público."""
    name = models.CharField(max_length=100, blank=True, help_text='Opcional')
    email = models.EmailField(blank=True, help_text='Opcional')
    message = models.TextField()
    is_read = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'Sugerencia'
        verbose_name_plural = 'Buzón de Sugerencias'
        ordering = ['-created_at']

    def __str__(self):
        return f'Sugerencia de {self.name or "Anónimo"} - {self.created_at.strftime("%Y-%m-%d")}'
