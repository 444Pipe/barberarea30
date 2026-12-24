"""Contabilidad privada del barbero independiente (spec 005, design §3.4).

Nada de esto toca la plata del local: no hay `Sale`, `Commission` ni
`Expense`, así que la caja, el cierre y el ROI no lo ven (CA-13). Lo ven solo
el dueño del perfil y soporte (`apps/independientes/acceso.py`).

- Un cobro siempre va con su cita (la silla queda ocupada en la agenda).
- Nada se edita ni se borra: se anula y se registra de nuevo (CA-14).
"""
from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q

METODOS = (
    ('efectivo', 'Efectivo'),
    ('transferencia', 'Transferencia'),
    ('otro', 'Otro'),
)


class CobroIndependiente(models.Model):
    barber = models.ForeignKey(
        'barbers.Barber', on_delete=models.PROTECT, related_name='cobros_independientes',
        limit_choices_to={'es_independiente': True}, verbose_name='Barbero')
    booking = models.ForeignKey(
        'bookings.Booking', on_delete=models.PROTECT, related_name='cobros_independientes',
        verbose_name='Cita')
    fecha = models.DateField(help_text='Día del servicio (= fecha de la cita).')
    cliente_nombre = models.CharField(max_length=200, blank=True)
    servicio_nombre = models.CharField(max_length=200, blank=True)
    precio = models.DecimalField(
        max_digits=10, decimal_places=0,
        help_text='Precio VIGENTE del servicio en el catálogo al cobrar (no lo edita el barbero).')
    precio_reserva = models.DecimalField(
        max_digits=10, decimal_places=0, default=0,
        help_text='Precio con el que reservó el cliente (solo informativo).')
    descuento = models.DecimalField(max_digits=10, decimal_places=0, default=0)
    propina = models.DecimalField(max_digits=10, decimal_places=0, default=0)
    total = models.DecimalField(max_digits=10, decimal_places=0, default=0,
                                help_text='Calculado: precio - descuento + propina.')
    metodo = models.CharField(max_length=20, choices=METODOS, default='efectivo')
    referencia = models.CharField(max_length=120, blank=True)
    notas = models.TextField(blank=True)
    anulado = models.BooleanField(default=False)
    anulado_en = models.DateTimeField(null=True, blank=True)
    motivo_anulacion = models.CharField(max_length=255, blank=True)
    creado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='+')
    creado_en = models.DateTimeField(auto_now_add=True)
    actualizado_en = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Cobro independiente'
        verbose_name_plural = 'Cobros independientes'
        ordering = ['-fecha', '-creado_en']
        constraints = [
            models.UniqueConstraint(
                fields=['booking'], condition=Q(anulado=False),
                name='cobro_indep_uno_vigente_por_cita'),
        ]

    def clean(self):
        if self.descuento is not None and self.precio is not None:
            if self.descuento < 0 or self.descuento > self.precio:
                raise ValidationError({'descuento': 'El descuento va de 0 al precio del servicio.'})
        if self.propina is not None and self.propina < 0:
            raise ValidationError({'propina': 'La propina no puede ser negativa.'})

    def save(self, *args, **kwargs):
        # Igual que Sale.save(): el total siempre se recalcula.
        self.total = (Decimal(self.precio or 0) - Decimal(self.descuento or 0)
                      + Decimal(self.propina or 0))
        super().save(*args, **kwargs)

    def __str__(self):
        return f'Cobro #{self.pk} · {self.fecha} · ${self.total}'


class GastoIndependiente(models.Model):
    CATEGORIAS = (
        ('productos', 'Productos'),
        ('herramientas', 'Herramientas'),
        ('otros', 'Otros'),
    )

    barber = models.ForeignKey(
        'barbers.Barber', on_delete=models.PROTECT, related_name='gastos_independientes',
        limit_choices_to={'es_independiente': True}, verbose_name='Barbero')
    fecha = models.DateField()
    categoria = models.CharField(max_length=20, choices=CATEGORIAS, default='productos')
    descripcion = models.CharField(max_length=255)
    monto = models.DecimalField(max_digits=10, decimal_places=0)
    metodo = models.CharField(max_length=20, choices=METODOS, default='efectivo')
    anulado = models.BooleanField(default=False)
    anulado_en = models.DateTimeField(null=True, blank=True)
    motivo_anulacion = models.CharField(max_length=255, blank=True)
    creado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='+')
    creado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'Gasto independiente'
        verbose_name_plural = 'Gastos independientes'
        ordering = ['-fecha', '-creado_en']

    def clean(self):
        if self.monto is not None and self.monto <= 0:
            raise ValidationError({'monto': 'El monto debe ser mayor que cero.'})

    def __str__(self):
        return f'Gasto #{self.pk} · {self.fecha} · ${self.monto}'


class EventoIndependiente(models.Model):
    """Bitácora privada del perfil independiente (CA-22). Reemplaza al
    `AuditLog` del local para todo lo que toca sus citas y su plata."""

    ACCIONES = (
        ('creacion', 'Perfil creado'),
        ('cobro_creado', 'Cobro registrado'),
        ('cobro_anulado', 'Cobro anulado'),
        ('gasto_creado', 'Gasto registrado'),
        ('gasto_anulado', 'Gasto anulado'),
        ('cita_creada', 'Cita creada'),
        ('cita_creada_por_soporte', 'Cita creada por soporte'),
        ('cita_cancelada', 'Cita cancelada'),
        ('cita_reagendada', 'Cita reagendada'),
        ('cita_editada', 'Cita editada'),
        ('exportacion', 'Exportación'),
        ('servicios_editados', 'Servicios que presta editados'),
        ('consulta_soporte', 'Consulta de soporte'),
        ('cambio_de_panel', 'Cambio de panel (Administrador / Barbero)'),   # spec 008
        ('reservas_pausadas', 'Reservas en pausa'),   # spec 010
        ('reservas_reactivadas', 'Reservas reactivadas'),
    )

    barber = models.ForeignKey(
        'barbers.Barber', on_delete=models.PROTECT, related_name='eventos_independientes')
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='+')
    accion = models.CharField(max_length=40, choices=ACCIONES)
    objeto_id = models.PositiveIntegerField(null=True, blank=True)
    datos = models.JSONField(default=dict, blank=True)
    creado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'Evento independiente'
        verbose_name_plural = 'Bitácora independiente'
        ordering = ['-creado_en', '-id']

    def __str__(self):
        return f'{self.get_accion_display()} · {self.creado_en:%Y-%m-%d %H:%M}'
