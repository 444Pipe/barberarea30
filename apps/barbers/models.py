from django.db import models
from django.contrib.auth.models import User
from django.core.validators import MaxValueValidator, MinValueValidator

from apps.users.models import Barbershop
from apps.services.models import Service

# Use RawMediaCloudinaryStorage for video uploads to bypass Pillow image validation.
# Wrapped in try/except so local dev (no cloudinary) falls back gracefully.
try:
    from cloudinary_storage.storage import RawMediaCloudinaryStorage as _RawStorage
    _video_storage = _RawStorage()
except Exception:
    from django.core.files.storage import default_storage
    _video_storage = default_storage


# Horario dominical — también se aplica a los festivos colombianos.
# `end` es la hora de cierre y `last_start` la hora de la ÚLTIMA cita agendable.
# Se atiende de 2 a 7, pero la última cita queda a las 6:30 p.m.: un servicio de
# una hora que empezara a las 7 terminaría a las 8, muy pasado el cierre
# (petición del dueño, 26-jul-2026).
SUNDAY_SCHEDULE = {'start': '14:00', 'end': '19:00', 'last_start': '18:30'}

# `booking_window(shop=...)`: "no me pasaron el horario especial del local,
# búscalo". None es un valor válido (ese día no hay horario especial).
_SHOP_NOT_GIVEN = object()


def _parse_hhmm(value):
    """'HH:MM' → datetime.time. Devuelve None si viene vacío."""
    if not value:
        return None
    from datetime import datetime as _dt
    return _dt.strptime(value, '%H:%M').time()


class BarberQuerySet(models.QuerySet):
    def locales(self):
        """Barberos del local: sin los perfiles independientes (spec 005).

        Es lo que ve el personal en el panel. La disponibilidad y las
        validaciones de cruces NO usan esto: la agenda es una sola.
        """
        return self.filter(es_independiente=False)


class Barber(models.Model):
    """Perfil de barbero con horario y especialidades."""
    user = models.OneToOneField(
        User, on_delete=models.CASCADE, related_name='barber_profile'
    )
    barbershop = models.ForeignKey(
        Barbershop, on_delete=models.CASCADE, related_name='barbers'
    )
    display_name = models.CharField(max_length=100)
    specialties =models.ManyToManyField(Service, blank=True, related_name='specialist_barbers')
    avatar = models.ImageField(upload_to='barbers/', null=True, blank=True)
    phone = models.CharField(max_length=20, blank=True)
    bio = models.TextField(blank=True)
    is_available = models.BooleanField(default=True)
    # Weekly schedule: {"monday": {"start": "09:00", "end": "20:00"}, ...}
    # Use null for days off
    schedule = models.JSONField(default=dict, blank=True)
    color_tag = models.CharField(
        max_length=7, default='#D4AF37',
        help_text='Color hexadecimal para el calendario'
    )
    total_cuts = models.IntegerField(default=0)
    rating = models.DecimalField(max_digits=2, decimal_places=1, default=5.0)
    display_order = models.IntegerField(default=0, help_text='Orden de aparición en la web pública')
    commission_percentage = models.DecimalField(
        max_digits=5, decimal_places=2, default=40.0,
        help_text='Porcentaje de comisión estándar (0-100)'
    )
    # Spec 009 (Juan, 22-dic-2026): "si lo hace Frank, solo Frank, que sea el
    # 60 %". Todo lo que se registra por Servicio manual (trabajos especiales
    # con nombre libre: balayage, alisados, hidratación…) va con este % sobre
    # el TOTAL, como la excepción de Color. Vacío = el % del perfil.
    manual_service_percentage = models.DecimalField(
        max_digits=5, decimal_places=2, null=True, blank=True,
        help_text='Porcentaje en Servicio manual (0-100). Vacío: el de su perfil.'
    )
    # Spec 011 (Cristian, 27-dic-2026): tiempos propios de un barbero, sin tocar
    # los del catálogo. {slug del servicio: minutos}; lo que no esté usa el catálogo.
    service_durations = models.JSONField(
        default=dict, blank=True,
        help_text='Duración propia por servicio: {"silver-premium": 40}'
    )
    # Cada cuántos minutos ofrece turnos la web. Vacío = cada 30, como siempre.
    slot_minutes = models.PositiveSmallIntegerField(
        null=True, blank=True, validators=[MinValueValidator(5)],
        help_text='Cada cuántos minutos ofrece turnos. Vacío: cada 30.'
    )
    # Punto de partida del saldo/ledger: si está fijado, solo se cuentan las
    # comisiones, vales y pagos POSTERIORES a esta fecha. Sirve para "reiniciar"
    # el acumulado de un barbero (ej. Frank) dejando su historial intacto en BD.
    ledger_reset_at = models.DateTimeField(null=True, blank=True)
    # Modo "horario a elección": el barbero NO recibe reservas salvo en las
    # franjas que él mismo abre (BarberWorkHours). Pensado para Cristian
    # (oct-2026), que vivía con un bloqueo de día completo y lo levantaba a mano.
    only_custom_hours = models.BooleanField(
        default=False,
        help_text='Solo recibe reservas en los horarios de trabajo que él elija',
    )
    # Perfil de barbero independiente (spec 005, dic-2026): recibe agenda del
    # local, pero su plata NO entra a la contabilidad del local (lleva la suya
    # en apps.independientes) y sus datos solo los ven él y soporte.
    es_independiente = models.BooleanField(
        default=False, db_index=True,
        help_text='Barbero independiente: su contabilidad y sus citas son privadas',
    )
    # "Misma silla": en el Barber independiente apunta al Barber del local de la
    # misma persona (Cristian). Sus citas activas nunca se pueden cruzar.
    # PROTECT: el del local no se puede borrar mientras exista el enlace.
    misma_persona = models.OneToOneField(
        'self', null=True, blank=True, on_delete=models.PROTECT,
        related_name='misma_persona_de',
        help_text='Barber del local que es la misma persona (comparten silla)',
    )
    created_at = models.DateTimeField(auto_now_add=True)

    objects = BarberQuerySet.as_manager()

    class Meta:
        verbose_name = 'Barbero'
        verbose_name_plural = 'Barberos'

    def __str__(self):
        return self.display_name

    # ── Misma silla (spec 005) ────────────────────────────────────────
    def silla(self):
        """{id: Barber} de todos los perfiles que son esta misma persona,
        incluido él. Sin enlace es solo {self.id: self}. Se cachea por instancia.
        """
        cache = getattr(self, '_silla_cache', None)
        if cache is not None:
            return cache
        silla = {self.pk: self} if self.pk else {}
        if self.pk:
            otros = Barber.objects.filter(
                models.Q(misma_persona_id=self.pk)
                | models.Q(pk=self.misma_persona_id or 0)
            ).exclude(pk=self.pk)
            for b in otros:
                silla[b.pk] = b
        self._silla_cache = silla
        return silla

    def silla_ids(self):
        """Ids de los Barber que son esta misma persona (incluido él)."""
        return set(self.silla())

    def occupied_minutes_in_silla(self, barber_id, stored_duration_minutes):
        """`occupied_minutes` de una cita de la silla, con la regla de SU barbero."""
        owner = self.silla().get(barber_id, self)
        return owner.occupied_minutes(stored_duration_minutes)

    def clean(self):
        from django.core.exceptions import ValidationError
        problemas = problemas_de_independiente(self)
        if problemas:
            raise ValidationError(problemas)

    def tiene_historial(self):
        """True si tiene ventas (por sus citas o a su nombre), comisiones, vales
        o pagos. Un barbero así no se borra, se da de baja (spec 005, P-10): el
        borrado en cascada se llevaba comisiones, vales y pagos y cambiaba los
        números de la caja. Las citas sin venta no cuentan.
        """
        if not self.pk:
            return False
        from apps.cashflow.models import BarberAdvance, BarberPayment, Commission, Sale
        return (Sale.objects.filter(models.Q(booking__barber_id=self.pk) | models.Q(barber_id=self.pk)).exists()
                or Commission.objects.filter(barber_id=self.pk).exists()
                or BarberAdvance.objects.filter(barber_id=self.pk).exists()
                or BarberPayment.objects.filter(barber_id=self.pk).exists())

    def get_default_schedule(self):
        """Devuelve horario por defecto (L-V 10–20, Sáb 09–21, Dom 14–19)."""
        return {
            'monday': {'start': '10:00', 'end': '20:00'},
            'tuesday': {'start': '10:00', 'end': '20:00'},
            'wednesday': {'start': '10:00', 'end': '20:00'},
            'thursday': {'start': '10:00', 'end': '20:00'},
            'friday': {'start': '10:00', 'end': '20:00'},
            'saturday': {'start': '09:00', 'end': '21:00'},
            'sunday': SUNDAY_SCHEDULE.copy(),
        }

    def save(self, *args, **kwargs):
        if not self.schedule:
            self.schedule = self.get_default_schedule()
        super().save(*args, **kwargs)

    def work_hours_for(self, target_date, candidates=None):
        """Horario de trabajo temporal (BarberWorkHours) vigente ese día, o None.

        Si hay varios, gana el más reciente. `candidates` permite pasar una
        lista ya cargada para no consultar la BD día por día.
        """
        if candidates is None:
            candidates = self.work_hours.filter(
                date_from__lte=target_date, date_to__gte=target_date
            )
        matches = [wh for wh in candidates if wh.applies_to(target_date)]
        if not matches:
            return None
        return max(matches, key=lambda wh: (wh.created_at, wh.pk))

    def day_window(self, target_date, work_hours=None):
        """Ventana de atención de ESTE barbero en `target_date`.

        Devuelve un dict con `start`, `end`, `last_start` (`datetime.time`, el
        último puede ser None) y `source`, o None si ese día no se atiende.

        Los festivos colombianos usan la ventana del domingo — decisión de los
        socios: festivo = horario dominical. Un horario de trabajo temporal
        (BarberWorkHours) recorta esa ventana (source='custom'). `BlockedDate`
        NO se resuelve aquí: es un override global que manda sobre todo y vive
        en la capa de disponibilidad.
        """
        window = self._base_day_window(target_date)
        if window is None:
            return None
        custom = self.work_hours_for(target_date, work_hours)
        if custom is None:
            # En modo "horario a elección", sin franja abierta no hay atención.
            return None if self.only_custom_hours else window
        start = max(window['start'], custom.start_time)
        end = min(window['end'], custom.end_time)
        if start >= end:
            return None
        # La "última cita" del domingo/festivo solo sigue valiendo si el horario
        # temporal no corta antes del cierre; si corta, el servicio debe
        # terminar dentro del horario.
        last_start = window['last_start'] if custom.end_time >= window['end'] else None
        if last_start is not None and last_start < start:
            last_start = None
        return {
            'start': start,
            'end': end,
            'last_start': last_start,
            'source': 'custom',
            'base_source': window['source'],
            'reason': custom.reason,
        }

    def booking_window(self, target_date, work_hours=None, shop=_SHOP_NOT_GIVEN):
        """Ventana en la que se le puede RESERVAR a este barbero en `target_date`.

        Es su `day_window` recortada por el horario especial del local
        (`BlockedDate` con horas, ej. "el 24-dic solo de 9 a 2"). El horario del
        local nunca amplía el del barbero: si ese día él descansa o está en
        "horario a elección" sin franja abierta, sigue sin atender. Antes la
        disponibilidad y la validación usaban SOLO el horario del local esos
        días y podían ofrecer (o asignar con "El primero libre") a quien no
        trabaja. Local cerrado todo el día → None.

        `shop`: el `BlockedDate` de ese día (o None) ya cargado, para no
        consultarlo día por día al buscar la próxima hora libre (spec 007).
        """
        window = self.day_window(target_date, work_hours)
        if shop is _SHOP_NOT_GIVEN:
            from apps.bookings.models import BlockedDate
            shop = BlockedDate.objects.filter(date=target_date).first()
        if shop is None:
            return window
        if not (shop.start_time and shop.end_time) or window is None:
            return None
        start = max(window['start'], shop.start_time)
        end = min(window['end'], shop.end_time)
        if start >= end:
            return None
        # La "última cita" del barbero solo vale si el local no cierra antes que él.
        last_start = window['last_start'] if shop.end_time >= window['end'] else None
        if last_start is not None and not (start <= last_start):
            last_start = None
        return {
            'start': start,
            'end': end,
            'last_start': last_start,
            'source': 'shop',
            'base_source': window['source'],
            'reason': shop.description,
        }

    def window_for_service(self, target_date, service, work_hours=None, shop=_SHOP_NOT_GIVEN):
        """`booking_window` para un servicio concreto.

        Un servicio con `ends_before_close` (Keratina, 4 h) tiene que TERMINAR
        antes del cierre, también domingos y festivos: se le quita la "última
        cita" (`last_start`), así que no puede empezar a las 6:30 p. m. y acabar
        a las 10:30 p. m. Los demás servicios siguen igual (spec 002, P-3).
        """
        window = self.booking_window(target_date, work_hours, shop=shop)
        if window and window.get('last_start') and getattr(service, 'ends_before_close', False):
            window = {**window, 'last_start': None}
        return window

    def closing_time(self, target_date):
        """Hora de cierre de `target_date` para las citas de este barbero.

        Es el fin de su ventana de reserva (horario + horario especial del
        local). Si ese día no atiende según su horario (el servicio manual igual
        deja agendarle), se usa el cierre del horario por defecto del local
        (L-V 8 p. m., sábado 9 p. m., domingo y festivo 7 p. m.), recortado por
        el horario especial del local si lo hay.
        """
        window = self.booking_window(target_date)
        if window:
            return window['end']
        from apps.bookings.holidays import is_holiday
        from apps.bookings.models import BlockedDate

        day_names = ['monday', 'tuesday', 'wednesday', 'thursday',
                     'friday', 'saturday', 'sunday']
        day_key = day_names[target_date.weekday()]
        if day_key != 'sunday' and is_holiday(target_date):
            day_key = 'sunday'
        end = _parse_hhmm(self.get_default_schedule()[day_key]['end'])
        shop = BlockedDate.objects.filter(date=target_date).first()
        if shop and shop.start_time and shop.end_time:
            end = min(end, shop.end_time)
        return end

    def _base_day_window(self, target_date):
        """Ventana según el horario semanal (con festivo → horario dominical)."""
        from apps.bookings.holidays import is_holiday

        day_names = ['monday', 'tuesday', 'wednesday', 'thursday',
                     'friday', 'saturday', 'sunday']
        source = 'schedule'
        day_key = day_names[target_date.weekday()]
        if day_key != 'sunday' and is_holiday(target_date):
            day_key = 'sunday'
            source = 'holiday'

        day_schedule = (self.schedule or {}).get(day_key)
        if not day_schedule:
            return None
        try:
            window = {
                'start': _parse_hhmm(day_schedule['start']),
                'end': _parse_hhmm(day_schedule['end']),
                'last_start': _parse_hhmm(day_schedule.get('last_start')),
                'source': source,
            }
        except (KeyError, TypeError, ValueError):
            return None
        if window['start'] is None or window['end'] is None:
            return None
        return window

    def window_violation(self, target_date, start_time, end_time, window=False):
        """Mensaje de error si una cita cae fuera del horario, o None si cabe.

        La disponibilidad del front ya oculta estas horas, pero un POST directo
        (o una página cacheada con el horario viejo) las colaba: esta es la
        validación del lado del servidor.

        `end_time` es la hora a la que terminaría el servicio. `window` permite
        pasar otra ventana (la de reserva, `booking_window`); por defecto se usa
        el horario propio del barbero (`day_window`).
        """
        if window is False:
            window = self.day_window(target_date)
        if not window and self.only_custom_hours:
            return (
                f'{self.display_name} no tiene horario abierto el '
                f'{target_date.strftime("%d/%m/%Y")}. Por favor elige otra fecha u otro barbero.'
            )
        if not window:
            return (
                f'{self.display_name} no atiende el {target_date.strftime("%d/%m/%Y")}. '
                f'Por favor elige otra fecha.'
            )

        if window['source'] in ('custom', 'shop'):
            etiqueta = f'Ese día {self.display_name} trabaja solo de'
            limite = window['last_start'] or window['end']
            franja = f'{window["start"].strftime("%I:%M %p")} a {limite.strftime("%I:%M %p")}'
            if start_time < window['start'] or (
                window['last_start'] and start_time > window['last_start']
            ) or (not window['last_start'] and (end_time > window['end'] or end_time <= start_time)):
                return (
                    f'{etiqueta} {franja}. '
                    f'El servicio tiene que caber dentro de ese horario.'
                )
            return None

        etiqueta = 'En los festivos' if window['source'] == 'holiday' else 'Ese día'
        limite = window['last_start'] or window['end']
        franja = (
            f'{window["start"].strftime("%I:%M %p")} a '
            f'{limite.strftime("%I:%M %p")}'
        )

        if start_time < window['start']:
            return f'{etiqueta} se atiende de {franja}. La hora que elegiste es muy temprano.'

        if window['last_start']:
            if start_time > window['last_start']:
                return f'{etiqueta} la última cita es a las {window["last_start"].strftime("%I:%M %p")}.'
        elif end_time > window['end'] or end_time <= start_time:
            return (
                f'{etiqueta} se atiende de {franja}. '
                f'El servicio no alcanza a terminar dentro de ese horario.'
            )
        return None

    @property
    def is_frank(self):
        """Frank tiene comportamiento especial (mínimo 2h en cualquier servicio)."""
        return 'frank' in (self.display_name or '').lower()

    def effective_duration_minutes(self, service):
        """Duración real de una reserva para ESTE barbero ofreciendo `service`.

        Frank usa mínimo 2h por servicio (decisión de negocio); uno más largo
        (Keratina, 4 h) dura lo que dura (spec 002). El resto de barberos toma
        la duración del servicio (default 60), salvo que tenga una propia para
        ese servicio en `service_durations` (spec 011).
        """
        base = (service.duration_minutes if service is not None else 60) or 60
        if service is not None:
            base = (self.service_durations or {}).get(service.slug) or base
        return max(120, base) if self.is_frank else base

    def occupied_minutes(self, stored_duration_minutes):
        """Minutos que realmente ocupa una cita de ESTE barbero al detectar
        solapamientos.

        Frank ocupa mínimo 2h aunque la reserva se haya guardado con menos
        (datos antiguos o creados por flujos que no aplicaron la regla); una
        Keratina guardada con 240 ocupa sus 4 h. Así la detección de cruces es
        correcta sin depender del valor guardado en `duration_minutes`.
        """
        base = stored_duration_minutes or 60
        return max(120, base) if self.is_frank else base


def problemas_de_independiente(barber):
    """Reglas de un Barber independiente (spec 005, design §3.1). Lista de
    mensajes; vacía si está bien. La usan `Barber.clean()`, el modal de
    Barberos y el comando `crear_perfil_independiente`.

    Un independiente es una cuenta SOLO de barbero (sin staff, superusuario ni
    puesto de socio) y su Barber nunca tuvo ventas ni comisiones del local: así
    nadie puede "independizar" un perfil con historial ni a un socio.
    """
    problemas = []
    if not barber.es_independiente:
        if barber.misma_persona_id:
            problemas.append('Solo un barbero independiente se enlaza como "misma persona".')
        return problemas

    user = barber.user if barber.user_id else None
    profile = getattr(user, 'profile', None) if user else None
    if user is None or user.is_staff or user.is_superuser or not profile or profile.role != 'barber':
        problemas.append('Un barbero independiente necesita una cuenta solo de barbero '
                         '(sin staff, superusuario ni rol de administrador).')
    if user is not None:
        from apps.roi.models import Partner
        if Partner.objects.filter(user=user).exists():
            problemas.append('La cuenta de un socio no puede ser un barbero independiente.')
    if barber.pk:
        from apps.cashflow.models import Commission, Sale
        if Sale.objects.filter(barber_id=barber.pk).exists() or \
                Commission.objects.filter(barber_id=barber.pk).exists():
            problemas.append('Este barbero ya tiene ventas o comisiones del local: '
                             'no se puede volver independiente.')
    if barber.misma_persona_id:
        if barber.pk and barber.misma_persona_id == barber.pk:
            problemas.append('Un barbero no puede ser "misma persona" de sí mismo.')
        elif Barber.objects.filter(pk=barber.misma_persona_id, es_independiente=True).exists():
            problemas.append('El enlace "misma persona" va hacia un barbero del local.')
    return problemas


class BarberWorkHours(models.Model):
    """Horario de trabajo temporal: lo contrario de un bloqueo.

    En vez de decir cuándo NO trabaja, dice cuándo SÍ: entre `date_from` y
    `date_to` (inclusive), en los días de la semana elegidos, el barbero solo
    recibe citas de `start_time` a `end_time`. Se cruza con su horario semanal
    (nunca lo amplía) y se aplica en `Barber.day_window`, así que la web, la
    validación de reservas y la agenda lo respetan sin código aparte.
    Nace del caso de Frank (oct-2026): un bloqueo de 1 a 9 p.m. se leía como
    "bloqueado todo el día" y las mañanas quedaban abiertas sin que nadie lo notara.
    """
    barber = models.ForeignKey(
        Barber, on_delete=models.CASCADE, related_name='work_hours'
    )
    date_from = models.DateField()
    date_to = models.DateField()
    # 0=lunes … 6=domingo. Vacío = todos los días.
    weekdays = models.JSONField(default=list, blank=True)
    start_time = models.TimeField()
    end_time = models.TimeField()
    reason = models.CharField(max_length=255, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'Horario de trabajo'
        verbose_name_plural = 'Horarios de trabajo'
        ordering = ['date_from', 'start_time']

    def __str__(self):
        return (f'{self.barber.display_name} – {self.date_from}→{self.date_to} '
                f'{self.start_time}–{self.end_time}')

    def applies_to(self, target_date):
        if not (self.date_from <= target_date <= self.date_to):
            return False
        return not self.weekdays or target_date.weekday() in self.weekdays


class BarberServiceCommission(models.Model):
    """Excepción de comisión por servicio (spec 006, dic-2026).

    Por defecto un barbero gana el `commission_percentage` de su perfil en todo.
    Una fila aquí dice "en ESTE servicio gana X %". Primer caso: Frank, 60 % en
    Color y Keratina y 50 % en lo demás (Cristian, 11-dic-2026).

    El porcentaje va sobre el TOTAL cobrado (la base de `Commission.save()`):
    en esos servicios los materiales no bajan la base. Lo aplica el cobro
    (`cashflow.services.resolve_commission_rate`) y queda congelado en la
    comisión, así que crear, cambiar o borrar una excepción no toca lo ya
    cobrado. Solo los socios las cambian.
    """
    barber = models.ForeignKey(
        Barber, on_delete=models.CASCADE, related_name='service_commissions'
    )
    service = models.ForeignKey(
        Service, on_delete=models.CASCADE, related_name='barber_commissions'
    )
    percentage = models.DecimalField(
        max_digits=5, decimal_places=2,
        validators=[MinValueValidator(0), MaxValueValidator(100)],
        help_text='Porcentaje sobre el total cobrado (0-100)',
    )
    created_by = models.ForeignKey(
        User, on_delete=models.SET_NULL, null=True, blank=True, related_name='+'
    )
    updated_by = models.ForeignKey(
        User, on_delete=models.SET_NULL, null=True, blank=True, related_name='+'
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Comisión por servicio'
        verbose_name_plural = 'Comisiones por servicio'
        ordering = ['service__name', 'id']
        constraints = [
            models.UniqueConstraint(
                fields=['barber', 'service'], name='uniq_comision_barbero_servicio'
            ),
        ]

    def __str__(self):
        return f'{self.barber.display_name}: {self.service.name} {format_pct(self.percentage)}%'


def format_pct(value):
    """Porcentaje para los textos del panel: 60.00 → '60'; 62.50 → '62,5'."""
    from decimal import Decimal
    d = Decimal(str(value or 0))
    if d == d.to_integral_value():
        return str(int(d))
    return f'{d.normalize():f}'.replace('.', ',')


def commission_label(profile_percentage, rules):
    """Texto del porcentaje de un barbero con sus excepciones por servicio.

    `rules` = [{'service': 'Color', 'percentage': 60}, ...]. Sin excepciones →
    '50%'. Con excepciones → '50% (60% en Color y Keratina)'; si hay varios
    porcentajes distintos se separan con punto y coma.
    """
    base = f'{format_pct(profile_percentage)}%'
    if not rules:
        return base
    grouped = {}
    for rule in rules:
        grouped.setdefault(format_pct(rule['percentage']), []).append(rule['service'])
    parts = []
    for pct, names in grouped.items():
        joined = names[0] if len(names) == 1 else ', '.join(names[:-1]) + ' y ' + names[-1]
        parts.append(f'{pct}% en {joined}')
    return f'{base} ({"; ".join(parts)})'


class BarberUnavailability(models.Model):
    """Bloqueo temporal de un barbero en una fecha y rango de hora."""
    barber = models.ForeignKey(
        Barber, on_delete=models.CASCADE, related_name='unavailabilities'
    )
    date = models.DateField(help_text='Fecha del bloqueo')
    start_time = models.TimeField(help_text='Hora de inicio del bloqueo')
    end_time = models.TimeField(help_text='Hora de fin del bloqueo')
    reason = models.CharField(
        max_length=255, blank=True,
        help_text='Motivo opcional (emergencia, cita médica, etc.)'
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'Inactividad Temporal'
        verbose_name_plural = 'Inactividades Temporales'
        ordering = ['date', 'start_time']

    def __str__(self):
        return f'{self.barber.display_name} – {self.date} {self.start_time}–{self.end_time}'


class GalleryImage(models.Model):
    """Imagen de galería — trabajos realizados."""
    image = models.ImageField(upload_to='gallery/')
    title = models.CharField(max_length=150, blank=True)
    barber = models.ForeignKey(
        Barber, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='gallery_images'
    )
    display_order = models.IntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'Imagen de Galería'
        verbose_name_plural = 'Imágenes de Galería'
        ordering = ['-created_at']

    def __str__(self):
        return self.title or f'Imagen #{self.pk}'


class Reel(models.Model):
    """Video estilo reel — trabajos en video para la página pública."""
    video = models.FileField(
        upload_to='reels/',
        storage=_video_storage,  # RawMediaCloudinaryStorage in prod, default locally
        help_text='Video MP4 vertical (9:16 recomendado)'
    )
    thumbnail = models.ImageField(upload_to='reels/thumbs/', null=True, blank=True,
        help_text='Miniatura opcional. Si no se sube se usa el primer frame del video.')
    title = models.CharField(max_length=150, blank=True)
    description = models.TextField(blank=True)
    barber = models.ForeignKey(
        Barber, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='reels'
    )
    display_order = models.IntegerField(default=0)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'Reel'
        verbose_name_plural = 'Reels'
        ordering = ['display_order', '-created_at']

    def __str__(self):
        return self.title or f'Reel #{self.pk}'
