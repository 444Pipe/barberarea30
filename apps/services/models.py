from django.db import models

# sedes.py no importa modelos: se puede usar desde aquí sin ciclo con barbers.
from apps.barbers.sedes import SEDE_CHOICES, SEDE_PRINCIPAL, sede_nombre


class Service(models.Model):
    """Servicio ofrecido en la barbería.

    Categorías:
      individual  → Solo barba, cejas, etc.
      silver      → Corte + Shampoo + Bebida de cortesía
      gold        → Silver + acceso Club + servicios premium (masajes)
      diamond     → Gold + sorteos individuales y beneficios extra
      vip         → Servicios exclusivos de Frank: tratamientos 2h, keratinas, servicios para damas
    """
    CATEGORY_CHOICES = [
        ('individual', 'Servicio Individual'),
        ('silver', 'Membresía Silver'),
        ('gold', 'Membresía Gold'),
        ('diamond', 'Membresía Diamond'),
        ('vip', 'VIP / Exclusivo Frank'),
    ]

    name = models.CharField(max_length=200)
    # Cada sede tiene SU carta y sus precios (nov-2026): los de Restrepo
    # (Silver, Gold, Diamond, dama…) no se ofrecen en Cumaral y al revés.
    # Un servicio solo se puede reservar con un barbero de su misma sede.
    sede = models.CharField(
        max_length=20, choices=SEDE_CHOICES, default=SEDE_PRINCIPAL, db_index=True,
        help_text='Sede donde se ofrece este servicio',
    )
    slug =models.SlugField(max_length=100, unique=True)
    description = models.TextField(blank=True)
    category = models.CharField(max_length=20, choices=CATEGORY_CHOICES, default='individual')
    price = models.DecimalField(max_digits=10, decimal_places=0)
    duration_minutes = models.IntegerField(default=60)
    features = models.JSONField(default=list, blank=True)
    includes_beverage = models.BooleanField(default=False,
        help_text='Si activa, descuenta automáticamente bebida del inventario al confirmar venta.')
    is_active = models.BooleanField(default=True)
    is_popular = models.BooleanField(default=False)
    display_order = models.IntegerField(default=0)
    # Restricción de barbero: si se asigna, solo ese barbero puede ofrecer este servicio
    exclusive_barber = models.ForeignKey(
        'barbers.Barber',
        null=True, blank=True,
        on_delete=models.SET_NULL,
        related_name='exclusive_services',
        help_text='Dejar vacío para servicio disponible para todos los barberos.'
    )
    # Servicios "a consulta" — el cliente NO puede reservar online; debe escribir por
    # WhatsApp para acordar precio/fecha/condiciones (ej.: color de cabello).
    requires_consultation = models.BooleanField(
        default=False,
        help_text='Si está activo, el botón "reservar" abre WhatsApp en lugar de iniciar el flujo de reserva.'
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'Servicio'
        verbose_name_plural = 'Servicios'
        ordering = ['display_order', 'name']

    def __str__(self):
        return f'{self.name} — ${self.price:,.0f}'

    @property
    def sede_label(self):
        return sede_nombre(self.sede)

    @property
    def is_membership(self):
        return self.category in ('silver', 'gold', 'diamond')

    @property
    def tier_level(self):
        """Nivel numérico del tier para comparaciones (mayor = mejor)."""
        levels = {'individual': 0, 'silver': 1, 'gold': 2, 'diamond': 3, 'vip': 4}
        return levels.get(self.category, 0)

