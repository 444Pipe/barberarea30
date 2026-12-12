"""Escenario común de las pruebas del perfil independiente (spec 005, design §6).

No es un módulo de pruebas (no tiene TestCase): lo importan las pruebas de
varias apps. Arma el local de Área 30 con:

- `camilorf`: socio (superadmin, `Partner`) y superusuario de Django;
- `cristian.admin`: ídem, con su barbero del local (CristianLocal), ventas,
  comisiones y una cita futura;
- `frank` (operativo, con barbero), `santiago` (barbero) y `admin1` (admin);
- `soporte` (en `SOPORTE_USERNAMES`) y `soporte_tecnico` (superusuario, fuera
  de la lista: P-1b);
- `cristian.barber`: el perfil independiente, enlazado a CristianLocal;
- servicios: uno normal, uno "a consulta" (Color) y uno exclusivo de Frank;
- datos privados del independiente con marcadores que la prueba de fugas busca.
"""
from datetime import time, timedelta
from decimal import Decimal

from django.contrib.auth.models import User
from django.utils import timezone

from apps.barbers.models import Barber
from apps.bookings.holidays import is_holiday
from apps.bookings.models import Booking
from apps.services.models import Service
from apps.users.models import Barbershop, UserProfile

# Marcadores: nada de esto puede aparecer en lo que ve el local.
PRIV_CLIENTE = 'ZZ_PRIV_CLIENTE'
PRIV_TELEFONO = '3009990001'
PRIV_NOTA = 'ZZ_PRIV_NOTA'
PRIV_MONTO = 987654
PRIV_GASTO = 'ZZ_PRIV_GASTO'
MARCADORES = (PRIV_CLIENTE, PRIV_TELEFONO, PRIV_NOTA, str(PRIV_MONTO), '987.654', '987,654', PRIV_GASTO)


def proximo_miercoles_laboral(desde_dias=7):
    d = timezone.localdate() + timedelta(days=desde_dias)
    while d.weekday() != 2 or is_holiday(d):
        d += timedelta(days=1)
    return d


class EscenarioIndependiente:
    """Mixin para TestCase: `self.armar_escenario()` en setUp."""

    def _cuenta(self, username, role, *, superuser=False, staff=None, email=''):
        user = User.objects.create_user(
            username, password='x', email=email,
            is_staff=superuser if staff is None else staff, is_superuser=superuser,
        )
        UserProfile.objects.create(user=user, role=role, barbershop=self.shop)
        return user

    def armar_escenario(self, *, con_contabilidad=True):
        from apps.roi.models import Partner

        self.shop = Barbershop.objects.create(name='Área 30 Test')
        self.dia = proximo_miercoles_laboral()

        self.camilo = self._cuenta('camilorf', 'superadmin', superuser=True)
        Partner.objects.create(user=self.camilo, display_name='Camilo', share_percentage=50)
        self.cristian_admin = self._cuenta('cristian.admin', 'superadmin', superuser=True,
                                           email='cristiangome930@gmail.com')
        Partner.objects.create(user=self.cristian_admin, display_name='Cristian', share_percentage=50)
        self.frank_user = self._cuenta('frank', 'operational_admin', staff=True)
        self.santiago_user = self._cuenta('santiago', 'barber')
        self.admin_user = self._cuenta('admin1', 'admin', staff=True)
        self.soporte = self._cuenta('soporte', 'superadmin', superuser=True)
        self.soporte_tecnico = self._cuenta('soporte_tecnico', 'superadmin', superuser=True)
        self.indep_user = self._cuenta('cristian.barber', 'barber')

        self.frank = Barber.objects.create(
            user=self.frank_user, barbershop=self.shop, display_name='Frank',
            display_order=0, commission_percentage=Decimal('50'))
        self.santiago = Barber.objects.create(
            user=self.santiago_user, barbershop=self.shop, display_name='Santiago',
            display_order=1, commission_percentage=Decimal('40'))
        self.cristian_local = Barber.objects.create(
            user=self.cristian_admin, barbershop=self.shop, display_name='Cristian',
            display_order=2, commission_percentage=Decimal('50'), is_available=False)
        self.indep = Barber.objects.create(
            user=self.indep_user, barbershop=self.shop, display_name='cristian.barber',
            display_order=2, commission_percentage=Decimal('0'), is_available=True,
            es_independiente=True, misma_persona=self.cristian_local)

        self.servicio = Service.objects.create(
            name='Corte Gold', slug='corte-gold-t', price=Decimal('40000'), duration_minutes=60)
        self.servicio_color = Service.objects.create(
            name='Color', slug='color-t', price=Decimal('0'), duration_minutes=60,
            requires_consultation=True)
        self.servicio_frank = Service.objects.create(
            name='Exclusivo Frank', slug='excl-frank-t', price=Decimal('80000'),
            duration_minutes=60, exclusive_barber=self.frank)

        # Cita futura de CristianLocal (de antes del perfil independiente).
        self.cita_local = Booking.objects.create(
            client_name='Cliente Local', client_phone='3001110000', barber=self.cristian_local,
            service=self.servicio, date=self.dia, time=time(10, 0), duration_minutes=60,
            price=Decimal('40000'), status='confirmed')
        # Cita privada del independiente, con marcadores.
        self.cita_indep = Booking.objects.create(
            client_name=PRIV_CLIENTE, client_phone=PRIV_TELEFONO, notes=PRIV_NOTA,
            client_email='zz_priv@example.com', barber=self.indep, service=self.servicio,
            date=self.dia, time=time(15, 0), duration_minutes=60,
            price=Decimal('40000'), status='confirmed')
        # Una de hoy del independiente (ya pasó la hora: alerta "sin cerrar" si fuera del local).
        hoy = timezone.localdate()
        self.cita_indep_hoy = Booking.objects.create(
            client_name=PRIV_CLIENTE, client_phone=PRIV_TELEFONO, notes=PRIV_NOTA,
            barber=self.indep, service=self.servicio, date=hoy, time=time(0, 30),
            duration_minutes=60, price=Decimal('40000'), status='confirmed')

        if con_contabilidad:
            self.armar_contabilidad()

    def armar_contabilidad(self):
        """Cobro y gasto del independiente con marcadores (si la app ya los tiene)."""
        try:
            from apps.independientes import services as indep_services
        except ImportError:   # fases tempranas: todavía no hay contabilidad
            return
        hoy = timezone.localdate()
        self.cita_cobrada = Booking.objects.create(
            client_name=PRIV_CLIENTE, client_phone=PRIV_TELEFONO, notes=PRIV_NOTA,
            barber=self.indep, service=self.servicio, date=hoy - timedelta(days=1),
            time=time(11, 0), duration_minutes=60, price=Decimal('40000'), status='confirmed')
        self.cobro = indep_services.cobrar(
            barber=self.indep, booking=self.cita_cobrada, user=self.indep_user,
            descuento=0, propina=PRIV_MONTO - 40000, metodo='efectivo', notas=PRIV_NOTA)
        self.gasto = indep_services.registrar_gasto(
            barber=self.indep, user=self.indep_user, fecha=hoy, categoria='productos',
            descripcion=PRIV_GASTO, monto=PRIV_MONTO, metodo='efectivo')

    def login(self, user):
        self.client.force_login(user)
        return self.client

    @property
    def cuentas_del_local(self):
        return {
            'camilorf': self.camilo,
            'cristian.admin': self.cristian_admin,
            'frank': self.frank_user,
            'admin1': self.admin_user,
            'santiago': self.santiago_user,
            'soporte_tecnico': self.soporte_tecnico,
        }


class HiloEnLinea:
    """Sustituto de threading.Thread: corre el hilo en línea, pero sin el
    `connection.close()` del final (cerraría la conexión de la prueba)."""

    def __init__(self, target=None, args=(), kwargs=None, daemon=None, **_):
        self.target, self.args, self.kwargs = target, args, kwargs or {}

    def start(self):
        from unittest import mock
        with mock.patch('django.db.connection.close'):
            self.target(*self.args, **self.kwargs)
