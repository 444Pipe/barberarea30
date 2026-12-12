"""Tests de disponibilidad del barbero: modo "horario a elección" y bloqueo por rango."""
from datetime import time, timedelta
from decimal import Decimal
from importlib import import_module
from io import StringIO
from unittest import mock

from django.apps import apps as global_apps
from django.contrib.auth.models import User
from django.core.management import call_command
from django.test import TestCase
from django.utils import timezone

from apps.barbers.models import Barber, BarberUnavailability, BarberWorkHours
from apps.bookings.holidays import is_holiday
from apps.bookings.models import Booking
from apps.services.models import Service
from apps.users.models import Barbershop, UserProfile


def _next_working_wednesday():
    d = timezone.localdate() + timedelta(days=7)
    while d.weekday() != 2 or is_holiday(d):
        d += timedelta(days=1)
    return d


@mock.patch('threading.Thread')
class CustomHoursModeTests(TestCase):
    """Cristian: no recibe reservas salvo en las franjas que él abre."""

    def setUp(self):
        shop = Barbershop.objects.create(name='Área 30 Test')
        self.user = User.objects.create_user('cristian.admin', password='x')
        UserProfile.objects.create(user=self.user, role='superadmin', barbershop=shop)
        self.barber = Barber.objects.create(
            user=self.user, barbershop=shop, display_name='Cristian', only_custom_hours=True,
        )
        self.svc = Service.objects.create(name='Corte', slug='corte-c', price=Decimal('30000'))
        self.day = _next_working_wednesday()

    def _public(self, t):
        return self.client.post('/api/bookings/', {
            'client_name': 'Cliente', 'client_phone': '3001234567', 'service_id': self.svc.id,
            'barber_id': self.barber.id, 'date': self.day.isoformat(), 'time': t,
            'privacy_accepted': True,
        }, content_type='application/json')

    def test_sin_franja_abierta_no_atiende(self, _thread):
        self.assertIsNone(self.barber.day_window(self.day))
        r = self.client.get(f'/api/barbers/{self.barber.id}/availability/?date={self.day}')
        self.assertTrue(r.json()['day_off'])
        r = self._public('15:00')
        self.assertEqual(r.status_code, 409)
        self.assertIn('no tiene horario abierto', r.json()['error'])

    def test_con_franja_abierta_atiende_solo_ahi(self, _thread):
        BarberWorkHours.objects.create(
            barber=self.barber, date_from=self.day, date_to=self.day,
            start_time=time(15, 0), end_time=time(18, 0),
        )
        w = self.barber.day_window(self.day)
        self.assertEqual((w['start'], w['end']), (time(15, 0), time(18, 0)))
        self.assertEqual(self._public('15:00').status_code, 201)
        self.assertEqual(self._public('11:00').status_code, 409)

    def test_el_interruptor_cambia_el_modo(self, _thread):
        self.client.force_login(self.user)
        url = f'/api/admin/barbers/{self.barber.id}/work-hours/mode/'
        r = self.client.post(url, {'only_custom_hours': False}, content_type='application/json')
        self.assertFalse(r.json()['only_custom_hours'])
        self.barber.refresh_from_db()
        self.assertEqual(self.barber.day_window(self.day)['end'], time(20, 0))

    def test_migracion_pasa_a_cristian_al_modo_y_limpia_sus_bloqueos(self, _thread):
        Barber.objects.filter(pk=self.barber.pk).update(only_custom_hours=False)
        today = timezone.localdate()
        past = BarberUnavailability.objects.create(
            barber=self.barber, date=today - timedelta(days=3),
            start_time=time(0, 0), end_time=time(23, 59, 59))
        with_reason = BarberUnavailability.objects.create(
            barber=self.barber, date=today + timedelta(days=2),
            start_time=time(0, 0), end_time=time(23, 59, 59), reason='Viaje')
        for i in range(5):
            BarberUnavailability.objects.create(
                barber=self.barber, date=today + timedelta(days=i),
                start_time=time(0, 0), end_time=time(23, 59, 59))
        mig = import_module('apps.barbers.migrations.0016_cristian_custom_hours_mode')
        mig.forwards(global_apps, None)
        self.barber.refresh_from_db()
        self.assertTrue(self.barber.only_custom_hours)
        left = set(BarberUnavailability.objects.filter(barber=self.barber).values_list('pk', flat=True))
        self.assertEqual(left, {past.pk, with_reason.pk})


class BlockBarberRangeTests(TestCase):
    def setUp(self):
        shop = Barbershop.objects.create(name='Área 30 Test')
        user = User.objects.create_user('frank_b', password='x')
        self.frank = Barber.objects.create(user=user, barbershop=shop, display_name='Franko')
        self.d0 = timezone.localdate()
        self.d1 = self.d0 + timedelta(days=9)
        BarberUnavailability.objects.create(
            barber=self.frank, date=self.d0 + timedelta(days=1),
            start_time=time(13, 0), end_time=time(21, 0))
        svc = Service.objects.create(name='Corte', slug='corte-b', price=Decimal('30000'))
        Booking.objects.create(client_name='Previa', barber=self.frank, service=svc,
                               date=self.d0 + timedelta(days=1), time=time(11, 0),
                               price=Decimal('30000'), status='pending')

    def _run(self, **extra):
        out = StringIO()
        call_command('block_barber_range', barber='frank', date_from=self.d0.isoformat(),
                     date_to=self.d1.isoformat(), reason='Sin reservas', stdout=out, **extra)
        return out.getvalue()

    def test_simulacion_no_cambia_nada(self):
        out = self._run(replace=True)
        self.assertIn('Simulación', out)
        self.assertEqual(BarberUnavailability.objects.filter(barber=self.frank).count(), 1)

    def test_bloquea_el_dia_completo_y_lista_las_citas(self):
        out = self._run(replace=True, apply=True)
        blocks = BarberUnavailability.objects.filter(barber=self.frank)
        self.assertEqual(blocks.count(), 10)
        self.assertTrue(all(u.start_time == time(0, 0) and u.end_time >= time(23, 59) for u in blocks))
        self.assertIn('Previa', out)
        # Ya no hay ninguna franja libre para reservar en el rango.
        self.assertIsNotNone(Booking.objects.get(client_name='Previa'))


class CuentasDeBarberoTests(TestCase):
    """La cuenta de acceso de un barbero no puede quedar suelta de su perfil.

    Dic-2026 (producción): se eliminó y se volvió a crear a un barbero; él siguió
    entrando con la cuenta del perfil borrado y no veía su agenda."""

    def setUp(self):
        self.shop = Barbershop.objects.create(name='Área 30 Test')
        self.admin = User.objects.create_user('socio_c', password='x')
        UserProfile.objects.create(user=self.admin, role='superadmin', barbershop=self.shop)
        self.client.force_login(self.admin)

    def _crear(self, **datos):
        datos.setdefault('is_available', 'true')
        return self.client.post('/api/admin/barbers/', datos)

    def test_eliminar_el_barbero_da_de_baja_su_cuenta(self):
        r = self._crear(display_name='Saban', new_username='saban30', new_password='clave-1')
        self.assertEqual(r.status_code, 201, r.content)
        barber = Barber.objects.get(display_name='Saban')
        user_id = barber.user_id
        self.assertEqual(self.client.delete(f'/api/admin/barbers/{barber.id}/').status_code, 204)
        user = User.objects.get(pk=user_id)
        self.assertFalse(user.is_active)
        self.assertFalse(user.has_usable_password())
        self.assertNotEqual(user.username, 'saban30')
        self.assertFalse(self.client_class().login(username='saban30', password='clave-1'))
        # El mismo usuario se puede volver a usar y queda enlazado al perfil nuevo.
        r = self._crear(display_name='Saban', new_username='saban30', new_password='clave-2')
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(Barber.objects.get(display_name='Saban').user.username, 'saban30')

    def test_eliminar_el_perfil_de_un_socio_no_toca_su_cuenta(self):
        barber = Barber.objects.create(user=self.admin, barbershop=self.shop, display_name='Socio')
        self.assertEqual(self.client.delete(f'/api/admin/barbers/{barber.id}/').status_code, 204)
        self.admin.refresh_from_db()
        self.assertTrue(self.admin.is_active)
        self.assertEqual(self.admin.username, 'socio_c')

    def _huerfana(self, username='saban30', password='vieja'):
        user = User.objects.create_user(username, password=password)
        UserProfile.objects.create(user=user, role='barber', barbershop=self.shop)
        return user

    def test_crear_con_el_usuario_de_una_cuenta_huerfana_la_reutiliza(self):
        huerfana = self._huerfana()
        r = self._crear(display_name='Saban', new_username='saban30', new_password='nueva')
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(Barber.objects.get(display_name='Saban').user_id, huerfana.id)
        self.assertTrue(self.client_class().login(username='saban30', password='nueva'))
        # Un usuario que SÍ está en uso se sigue rechazando.
        r = self._crear(display_name='Otro', new_username='saban30')
        self.assertEqual(r.status_code, 400, r.content)
        r = self._crear(display_name='Otro', new_username='socio_c')
        self.assertEqual(r.status_code, 400, r.content)

    def test_editar_con_el_usuario_huerfano_enlaza_la_cuenta(self):
        huerfana = self._huerfana()
        self._crear(display_name='Saban', new_username='saban_nuevo', new_password='x1')
        barber = Barber.objects.get(display_name='Saban')
        nueva_id = barber.user_id
        r = self.client.patch(f'/api/admin/barbers/{barber.id}/', {'new_username': 'saban30'},
                              content_type='application/json')
        self.assertEqual(r.status_code, 200, r.content)
        barber.refresh_from_db()
        self.assertEqual(barber.user_id, huerfana.id)
        self.assertFalse(User.objects.get(pk=nueva_id).is_active)
        # Entra con su cuenta de siempre (misma contraseña) y ya ve su agenda.
        c = self.client_class()
        self.assertTrue(c.login(username='saban30', password='vieja'))
        self.assertEqual(c.get('/api/admin/my-agenda/').status_code, 200)

    def test_reparacion_de_la_cuenta_de_saban(self):
        from apps.barbers.accounts import reconectar_login
        huerfana = self._huerfana()
        self._crear(display_name='Saban', new_username='saban', new_password='x1')
        barber = Barber.objects.get(display_name='Saban')
        cita = Booking.objects.create(
            client_name='Cliente', client_phone='3001234567', barber=barber,
            service=Service.objects.create(name='Corte', slug='corte-cu', price=Decimal('30000')),
            date=_next_working_wednesday(), time=time(11, 0), price=Decimal('30000'),
            status='confirmed', duration_minutes=60,
        )
        c = self.client_class()
        c.login(username='saban30', password='vieja')
        self.assertEqual(c.get('/api/admin/bookings/').json(), [])          # el problema
        self.assertIn('enlazada', reconectar_login('saban30', 'saban'))
        barber.refresh_from_db()
        self.assertEqual(barber.user_id, huerfana.id)
        self.assertEqual([b['id'] for b in c.get('/api/admin/bookings/').json()], [cita.id])
        self.assertIsNone(reconectar_login('saban30', 'saban'))               # idempotente

    def test_la_reparacion_no_actua_si_el_caso_no_es_claro(self):
        from apps.barbers.accounts import reconectar_login
        self._huerfana()
        self.assertIsNone(reconectar_login('saban30', 'saban'))               # no hay barbero
        self._crear(display_name='Saban A', new_username='sa', new_password='x1')
        self._crear(display_name='Saban B', new_username='sb', new_password='x1')
        self.assertIsNone(reconectar_login('saban30', 'saban'))               # hay dos
        self.assertEqual(Barber.objects.get(display_name='Saban A').user.username, 'sa')


class BarberoIndependienteTests(TestCase):
    """Perfil independiente (spec 005): reglas del Barber y misma silla."""

    def setUp(self):
        from apps.independientes.escenario_pruebas import EscenarioIndependiente
        self.esc = EscenarioIndependiente()
        self.esc.client = self.client
        self.esc.armar_escenario(con_contabilidad=False)

    def test_silla_ids_en_los_dos_sentidos(self):
        local, indep = self.esc.cristian_local, self.esc.indep
        self.assertEqual(Barber.objects.get(pk=indep.pk).silla_ids(), {indep.pk, local.pk})
        self.assertEqual(Barber.objects.get(pk=local.pk).silla_ids(), {indep.pk, local.pk})

    def test_silla_ids_sin_enlace(self):
        frank = Barber.objects.get(pk=self.esc.frank.pk)
        self.assertEqual(frank.silla_ids(), {frank.pk})

    def test_locales_sin_independientes(self):
        self.assertNotIn(self.esc.indep, Barber.objects.locales())
        self.assertIn(self.esc.cristian_local, Barber.objects.locales())
        self.assertEqual(Barber.objects.all().count(), 4)

    def test_clean_independiente_valido(self):
        Barber.objects.get(pk=self.esc.indep.pk).full_clean()

    def test_clean_rechaza_cuenta_de_socio_o_staff(self):
        from django.core.exceptions import ValidationError
        local = Barber.objects.get(pk=self.esc.cristian_local.pk)
        local.es_independiente = True
        with self.assertRaises(ValidationError):
            local.clean()   # cristian.admin: superusuario, superadmin y socio

    def test_clean_rechaza_barbero_con_ventas(self):
        from django.core.exceptions import ValidationError
        from apps.cashflow.models import Sale
        Sale.objects.create(barber=self.esc.santiago, base_price=Decimal('30000'))
        santi = Barber.objects.get(pk=self.esc.santiago.pk)
        santi.es_independiente = True
        with self.assertRaises(ValidationError) as ctx:
            santi.clean()
        self.assertIn('ventas o comisiones', str(ctx.exception))

    def test_clean_misma_persona_solo_en_el_independiente(self):
        from django.core.exceptions import ValidationError
        frank = Barber.objects.get(pk=self.esc.frank.pk)
        frank.misma_persona = self.esc.santiago
        with self.assertRaises(ValidationError):
            frank.clean()

    def test_modal_rechaza_usuarios_de_soporte(self):
        self.client.force_login(self.esc.camilo)
        r = self.client.post('/api/admin/barbers/', {
            'display_name': 'Intruso', 'new_username': 'soporte', 'new_password': 'x12345678',
        })
        self.assertEqual(r.status_code, 400)
        self.assertIn('new_username', r.json())

    def test_modal_no_reactiva_cristian_local(self):
        url = f'/api/admin/barbers/{self.esc.cristian_local.pk}/'
        for user in (self.esc.camilo, self.esc.cristian_admin):
            self.client.force_login(user)
            r = self.client.patch(url, {'is_available': True}, content_type='application/json')
            self.assertEqual(r.status_code, 400, r.content)
            self.assertIn('is_available', r.json())
        self.assertFalse(Barber.objects.get(pk=self.esc.cristian_local.pk).is_available)
        # Editar otras cosas de su ficha sí se puede.
        self.client.force_login(self.esc.camilo)
        r = self.client.patch(url, {'bio': 'Ficha'}, content_type='application/json')
        self.assertEqual(r.status_code, 200, r.content)
        # Soporte sí puede volver a mostrarlo.
        self.client.force_login(self.esc.soporte)
        r = self.client.patch(url, {'is_available': True}, content_type='application/json')
        self.assertEqual(r.status_code, 200, r.content)
        self.assertTrue(Barber.objects.get(pk=self.esc.cristian_local.pk).is_available)

    # ── CA-05: el dueño maneja su horario y bloqueos; el local no lo ve ──
    def _horario(self, user, barber, metodo='get', ruta='work-hours/', data=None):
        self.client.force_login(user)
        url = f'/api/admin/barbers/{barber.pk}/{ruta}'
        if metodo == 'get':
            return self.client.get(url)
        return self.client.post(url, data or {}, content_type='application/json')

    def test_dueno_maneja_franjas_modo_y_bloqueos(self):
        from datetime import timedelta
        indep, user = self.esc.indep, self.esc.indep_user
        dia = self.esc.dia + timedelta(days=7)
        r = self._horario(user, indep, 'post', 'work-hours/mode/', {'only_custom_hours': True})
        self.assertEqual(r.status_code, 200, r.content)
        r = self._horario(user, indep, 'post', 'work-hours/', {
            'date_from': dia.isoformat(), 'date_to': dia.isoformat(),
            'start_time': '09:00', 'end_time': '13:00'})
        self.assertIn(r.status_code, (200, 201), r.content)
        r = self._horario(user, indep, 'post', 'unavailability/', {
            'date': dia.isoformat(), 'start_time': '14:00', 'end_time': '15:00', 'reason': 'x'})
        self.assertIn(r.status_code, (200, 201), r.content)
        for ruta in ('work-hours/', 'work-hours/mode/', 'unavailability/', 'unavailability/conflicts/'):
            self.assertEqual(self._horario(user, indep, 'get', ruta).status_code, 200, ruta)
        # Soporte también.
        self.assertEqual(self._horario(self.esc.soporte, indep, 'get', 'work-hours/').status_code, 200)

    def test_el_local_recibe_404_en_el_horario_del_independiente(self):
        for user in (self.esc.camilo, self.esc.cristian_admin, self.esc.frank_user, self.esc.admin_user):
            for ruta in ('work-hours/', 'work-hours/mode/', 'unavailability/', 'unavailability/conflicts/'):
                r = self._horario(user, self.esc.indep, 'get', ruta)
                self.assertEqual(r.status_code, 404, (user.username, ruta))
            r = self._horario(user, self.esc.indep, 'post', 'work-hours/mode/', {'only_custom_hours': False})
            self.assertEqual(r.status_code, 404)

    def test_el_dueno_no_toca_el_horario_de_otros(self):
        r = self._horario(self.esc.indep_user, self.esc.santiago, 'get', 'work-hours/')
        self.assertEqual(r.status_code, 403)
        r = self._horario(self.esc.indep_user, self.esc.cristian_local, 'post', 'work-hours/mode/',
                          {'only_custom_hours': True})
        self.assertEqual(r.status_code, 403)


class ComisionAuditadaTests(TestCase):
    """Spec 005 (T9.3, R-4): cambiar el % de comisión de un barbero desde el
    modal queda en el log de auditoría (antes no dejaba rastro)."""

    def setUp(self):
        from apps.independientes.escenario_pruebas import EscenarioIndependiente
        self.esc = EscenarioIndependiente()
        self.esc.client = self.client
        self.esc.armar_escenario(con_contabilidad=False)

    def test_cambio_de_porcentaje_auditado(self):
        from apps.analytics.models import AuditLog
        self.client.force_login(self.esc.camilo)
        url = f'/api/admin/barbers/{self.esc.frank.pk}/'
        r = self.client.patch(url, {'commission_percentage': '60'}, content_type='application/json')
        self.assertEqual(r.status_code, 200, r.content)
        log = AuditLog.objects.get(action='commission', object_id=self.esc.frank.pk)
        self.assertEqual(log.user, self.esc.camilo)
        self.assertEqual([Decimal(x) for x in log.changes['commission_percentage']],
                         [Decimal('50'), Decimal('60')])
        # Guardar sin cambiar el % no deja otra línea.
        r = self.client.patch(url, {'commission_percentage': '60', 'bio': 'x'},
                              content_type='application/json')
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(AuditLog.objects.filter(action='commission').count(), 1)

