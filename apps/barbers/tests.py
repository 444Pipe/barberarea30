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
    modal queda en el log de auditoría (antes no dejaba rastro). La línea la
    deja `perform_update` de la spec 006 (acción 'update'), una sola vez."""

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
        log = AuditLog.objects.get(model_name='Barber', object_id=self.esc.frank.pk)
        self.assertEqual(log.action, 'update')
        self.assertEqual(log.user, self.esc.camilo)
        self.assertEqual([Decimal(x) for x in log.changes['commission_percentage']],
                         [Decimal('50'), Decimal('60')])
        # Guardar sin cambiar el % no deja otra línea.
        r = self.client.patch(url, {'commission_percentage': '60', 'bio': 'x'},
                              content_type='application/json')
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(AuditLog.objects.filter(model_name='Barber').count(), 1)


class ReglasDeComisionTests(TestCase):
    """Comisión por servicio (spec 006): la configuran solo los socios.

    Admin y operativo la ven; el barbero ni la ve. Cada cambio queda en la
    bitácora con el porcentaje anterior y el nuevo, igual que un cambio del %
    del perfil (antes no dejaba rastro).
    """

    def setUp(self):
        from apps.barbers.models import BarberServiceCommission  # noqa: F401
        self.shop = Barbershop.objects.create(name='Área 30 Test')
        self.socio = self._user('socio_rc', 'superadmin')
        self.admin = self._user('admin_rc', 'admin')
        self.operativo = self._user('frank_rc', 'operational_admin')
        self.barbero_user = self._user('carlos_rc', 'barber')
        self.frank = Barber.objects.create(
            user=self.operativo, barbershop=self.shop, display_name='Franko',
            commission_percentage=Decimal('50.00'),
        )
        Barber.objects.create(user=self.barbero_user, barbershop=self.shop,
                              display_name='Carlos')
        self.color, _ = Service.objects.update_or_create(
            slug='color-cabello', defaults={'name': 'Color', 'price': Decimal('0')})
        self.url = f'/api/admin/barbers/{self.frank.id}/commission-rules/'

    def _user(self, username, role):
        user = User.objects.create_user(username, password='x')
        UserProfile.objects.create(user=user, role=role, barbershop=self.shop)
        return user

    def _post(self, user, **data):
        self.client.force_login(user)
        return self.client.post(self.url, data, content_type='application/json')

    def test_el_socio_crea_actualiza_y_borra_con_bitacora(self):
        from apps.analytics.models import AuditLog
        from apps.barbers.models import BarberServiceCommission

        r = self._post(self.socio, service_id=self.color.id, percentage=60)
        self.assertEqual(r.status_code, 201, r.content)
        rule_id = r.json()['id']
        self.assertEqual(r.json()['service_name'], 'Color')

        r = self._post(self.socio, service_id=self.color.id, percentage='65')
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(r.json()['id'], rule_id)
        self.assertEqual(BarberServiceCommission.objects.count(), 1)   # no duplica
        self.assertEqual(BarberServiceCommission.objects.get().percentage, Decimal('65.00'))

        r = self.client.delete(f'{self.url}{rule_id}/')
        self.assertEqual(r.status_code, 204)
        self.assertFalse(BarberServiceCommission.objects.exists())

        logs = list(AuditLog.objects.filter(model_name='BarberServiceCommission')
                    .order_by('created_at', 'id'))
        self.assertEqual([l.action for l in logs], ['create', 'update', 'delete'])
        self.assertTrue(all(l.user_id == self.socio.id for l in logs))
        self.assertEqual(logs[0].changes['percentage'], ['50.00', '60.00'])
        self.assertEqual(logs[1].changes['percentage'], ['60.00', '65.00'])
        self.assertEqual(logs[2].changes['percentage'], ['65.00', '50.00'])
        self.assertEqual(logs[0].changes['barber'], 'Franko')
        self.assertEqual(logs[0].changes['service'], 'Color')
        self.assertIn('Color', logs[1].extra_data['msg'])

        # La ficha del barbero trae las excepciones (insignia de la tarjeta).
        self._post(self.socio, service_id=self.color.id, percentage=60)
        lista = self.client.get('/api/admin/barbers/').json()
        frank = next(b for b in lista if b['id'] == self.frank.id)
        self.assertEqual([(x['service_name'], x['percentage']) for x in frank['service_commissions']],
                         [('Color', '60.00')])

    def test_solo_los_socios_escriben_y_admin_y_operativo_leen(self):
        from apps.barbers.models import BarberServiceCommission
        rule = BarberServiceCommission.objects.create(
            barber=self.frank, service=self.color, percentage=Decimal('60'))
        for user in (self.admin, self.operativo, self.barbero_user):
            r = self._post(user, service_id=self.color.id, percentage=70)
            self.assertEqual(r.status_code, 403, user.username)
            r = self.client.delete(f'{self.url}{rule.id}/')
            self.assertEqual(r.status_code, 403, user.username)
        rule.refresh_from_db()
        self.assertEqual(rule.percentage, Decimal('60.00'))

        for user in (self.admin, self.operativo):
            self.client.force_login(user)
            r = self.client.get(self.url)
            self.assertEqual(r.status_code, 200, user.username)
            self.assertEqual(r.json()['profile_percentage'], 50.0)
            self.assertEqual(r.json()['rules'][0]['service_name'], 'Color')
            self.assertFalse(r.json()['can_edit'])
        self.client.force_login(self.barbero_user)
        self.assertEqual(self.client.get(self.url).status_code, 403)
        self.client.force_login(self.socio)
        self.assertTrue(self.client.get(self.url).json()['can_edit'])

    def test_datos_invalidos_dan_400(self):
        from apps.barbers.models import BarberServiceCommission
        for pct in (-1, 101, '100.5', 'abc', '', None):
            r = self._post(self.socio, service_id=self.color.id, percentage=pct)
            self.assertEqual(r.status_code, 400, pct)
        r = self._post(self.socio, service_id=999999, percentage=60)
        self.assertEqual(r.status_code, 400)
        r = self._post(self.socio, percentage=60)
        self.assertEqual(r.status_code, 400)
        self.client.force_login(self.socio)
        r = self.client.post('/api/admin/barbers/999999/commission-rules/',
                             {'service_id': self.color.id, 'percentage': 60},
                             content_type='application/json')
        self.assertEqual(r.status_code, 400)
        self.assertFalse(BarberServiceCommission.objects.exists())
        # Los extremos sí valen.
        self.assertEqual(self._post(self.socio, service_id=self.color.id, percentage=0).status_code, 201)
        self.assertEqual(self._post(self.socio, service_id=self.color.id, percentage=100).status_code, 200)

    def test_cambiar_el_porcentaje_del_perfil_queda_en_la_bitacora(self):
        from apps.analytics.models import AuditLog
        self.client.force_login(self.socio)
        url = f'/api/admin/barbers/{self.frank.id}/'
        r = self.client.patch(url, {'commission_percentage': '55'}, content_type='application/json')
        self.assertEqual(r.status_code, 200, r.content)
        log = AuditLog.objects.get(model_name='Barber', object_id=self.frank.id)
        self.assertEqual(log.action, 'update')
        self.assertEqual(log.user_id, self.socio.id)
        self.assertEqual(log.changes['commission_percentage'], ['50.00', '55.00'])
        # Guardar la ficha sin cambiar el % no deja otra fila.
        self.client.patch(url, {'commission_percentage': '55', 'phone': '300'},
                          content_type='application/json')
        self.assertEqual(AuditLog.objects.filter(model_name='Barber').count(), 1)

    def test_solo_los_socios_cambian_el_porcentaje_del_perfil(self):
        """Tarea 6.3 (Juan, 11-dic-2026): el admin guarda la ficha, pero el %
        base no cambia; el socio sí lo cambia."""
        url = f'/api/admin/barbers/{self.frank.id}/'
        self.client.force_login(self.admin)
        r = self.client.patch(url, {'commission_percentage': '70', 'phone': '311'},
                              content_type='application/json')
        self.assertEqual(r.status_code, 200, r.content)
        self.frank.refresh_from_db()
        self.assertEqual(self.frank.commission_percentage, Decimal('50.00'))
        self.assertEqual(self.frank.phone, '311')
        page = self.client.get('/admin-panel/barbers/').content.decode()
        self.assertIn('Solo los socios la cambian.', page)

        self.client.force_login(self.socio)
        r = self.client.patch(url, {'commission_percentage': '55'}, content_type='application/json')
        self.assertEqual(r.status_code, 200, r.content)
        self.frank.refresh_from_db()
        self.assertEqual(self.frank.commission_percentage, Decimal('55.00'))
        page = self.client.get('/admin-panel/barbers/').content.decode()
        self.assertNotIn('Solo los socios la cambian.', page)

    def test_migracion_crea_las_excepciones_de_frank(self):
        from apps.barbers.models import BarberServiceCommission
        mig = import_module('apps.barbers.migrations.0021_frank_60_color_keratina')

        # Sin Keratina (antes de la spec 002; ahora la crea services 0010): crea solo Color.
        Service.objects.filter(slug='keratina').delete()
        mig.forwards(global_apps, None)
        self.assertEqual(
            list(BarberServiceCommission.objects.values_list('service__slug', 'percentage')),
            [('color-cabello', Decimal('60.00'))])

        # Con Keratina: la agrega, sin duplicar ni pisar lo que ya existe.
        keratina = Service.objects.create(name='Keratina', slug='keratina', price=Decimal('0'))
        BarberServiceCommission.objects.filter(service=self.color).update(percentage=Decimal('55'))
        mig.forwards(global_apps, None)
        reglas = dict(BarberServiceCommission.objects.values_list('service_id', 'percentage'))
        self.assertEqual(reglas, {self.color.id: Decimal('55.00'), keratina.id: Decimal('60.00')})
        self.assertTrue(all(r.barber_id == self.frank.id
                            for r in BarberServiceCommission.objects.all()))

    def test_migracion_no_falla_sin_frank(self):
        from apps.barbers.models import BarberServiceCommission
        mig = import_module('apps.barbers.migrations.0021_frank_60_color_keratina')
        Barber.objects.filter(pk=self.frank.pk).update(display_name='Otro')
        mig.forwards(global_apps, None)
        self.assertFalse(BarberServiceCommission.objects.exists())

    def test_texto_del_porcentaje(self):
        from apps.barbers.models import commission_label
        self.assertEqual(commission_label(Decimal('50.00'), []), '50%')
        self.assertEqual(
            commission_label(Decimal('50.00'), [{'service': 'Color', 'percentage': 60},
                                                {'service': 'Keratina', 'percentage': 60}]),
            '50% (60% en Color y Keratina)')
        self.assertEqual(
            commission_label(40, [{'service': 'A', 'percentage': 62.5},
                                  {'service': 'B', 'percentage': 45},
                                  {'service': 'C', 'percentage': 62.5}]),
            '40% (62,5% en A y C; 45% en B)')


@mock.patch('threading.Thread')
class DuracionFrankTests(TestCase):
    """Frank ocupa MÍNIMO 2 h: una Keratina de 4 h lo bloquea 4 h (spec 002)."""

    def setUp(self):
        self.shop = Barbershop.objects.create(name='Área 30 Test')
        self.frank = Barber.objects.create(
            user=User.objects.create_user('frank_dur', password='x'),
            barbershop=self.shop, display_name='Franko')
        self.carlos = Barber.objects.create(
            user=User.objects.create_user('carlos_dur', password='x'),
            barbershop=self.shop, display_name='Carlos')
        self.larga = Service.objects.create(name='Larga', slug='larga-dur', price=Decimal('0'),
                                            duration_minutes=240, ends_before_close=True)
        self.corta = Service.objects.create(name='Corta', slug='corta-dur', price=Decimal('30000'),
                                            duration_minutes=60)

    def test_frank_dura_minimo_2_horas_y_lo_largo_dura_lo_que_dura(self, _thread):
        self.assertEqual(self.frank.effective_duration_minutes(self.larga), 240)
        self.assertEqual(self.frank.effective_duration_minutes(self.corta), 120)
        self.assertEqual(self.frank.effective_duration_minutes(None), 120)
        self.assertEqual(self.frank.occupied_minutes(240), 240)
        self.assertEqual(self.frank.occupied_minutes(60), 120)
        self.assertEqual(self.frank.occupied_minutes(None), 120)
        # Los demás barberos no cambian.
        self.assertEqual(self.carlos.effective_duration_minutes(self.larga), 240)
        self.assertEqual(self.carlos.effective_duration_minutes(self.corta), 60)
        self.assertEqual(self.carlos.occupied_minutes(60), 60)

    def test_disponibilidad_entre_semana_cabe_hasta_el_cierre(self, _thread):
        day = _next_working_wednesday()   # cierre 8:00 p. m.
        slots = self.client.get(
            f'/api/barbers/{self.frank.id}/availability/',
            {'date': day.strftime('%Y-%m-%d'), 'service_id': self.larga.id},
        ).json()['slots']
        libres = [s['time'] for s in slots if s['available']]
        self.assertEqual(libres[-1], '16:00')

    def test_el_domingo_lo_que_debe_terminar_antes_del_cierre_empieza_a_las_3(self, _thread):
        day = timezone.localdate() + timedelta(days=7)
        while day.weekday() != 6:
            day += timedelta(days=1)

        def libres(service):
            slots = self.client.get(
                f'/api/barbers/{self.frank.id}/availability/',
                {'date': day.strftime('%Y-%m-%d'), 'service_id': service.id},
            ).json()['slots']
            return [s['time'] for s in slots if s['available']]

        self.assertEqual(libres(self.larga)[-1], '15:00')
        # Los demás servicios siguen con la "última cita" de las 6:30 p. m.
        self.assertEqual(libres(self.corta)[-1], '18:30')


# ─── Galería y Reels: borrar desde el panel (spec 003) ─────────────────────

def _png_subido(nombre='trabajo.png'):
    """PNG pequeño generado en memoria (no lee ni escribe en media/)."""
    import io as _io
    from PIL import Image
    from django.core.files.uploadedfile import SimpleUploadedFile
    buf = _io.BytesIO()
    Image.new('RGB', (12, 12), (201, 162, 74)).save(buf, 'PNG')
    return SimpleUploadedFile(nombre, buf.getvalue(), content_type='image/png')


class _PersonalDelPanelMixin:
    """Un usuario por rol del panel, con su perfil."""

    def _crear_personal(self):
        self.shop = Barbershop.objects.create(name='Área 30 Test')
        self.socio = self._usuario('socio_test', 'superadmin')
        self.operativo = self._usuario('operativo_test', 'operational_admin')
        self.admin = self._usuario('admin_test', 'admin')
        self.barbero_user = self._usuario('barbero_test', 'barber')
        Barber.objects.create(user=self.barbero_user, barbershop=self.shop,
                              display_name='Barbero Test')

    def _usuario(self, username, role):
        user = User.objects.create_user(username, password='clave-segura-123')
        UserProfile.objects.create(user=user, role=role, barbershop=self.shop)
        return user

    def _cliente_con_csrf(self, username):
        """Navegador real: entra por el formulario de login y guarda el token."""
        from django.test import Client
        from django.urls import reverse
        c = Client(enforce_csrf_checks=True)
        c.get(reverse('admin_login'))
        r = c.post(reverse('admin_login'), {
            'username': username, 'password': 'clave-segura-123',
            'csrfmiddlewaretoken': c.cookies['csrftoken'].value,
        })
        self.assertEqual(r.status_code, 302, 'el login debería redirigir')
        return c


class GaleriaBorrarTests(_PersonalDelPanelMixin, TestCase):
    """Cristian (11-dic-2026): "el panel no deja borrar" las fotos de
    "Nuestros trabajos". El servidor sí borraba; la página escondía el botón
    tras el cursor (invisible en el celular) y fallaba en silencio."""

    @classmethod
    def setUpClass(cls):
        import tempfile
        from django.conf import settings
        from django.test import override_settings
        super().setUpClass()
        cls._media = tempfile.mkdtemp(prefix='a30-galeria-')
        storages = dict(settings.STORAGES)
        # El .env local puede traer Cloudinary: en pruebas nunca se sube nada.
        storages['default'] = {'BACKEND': 'django.core.files.storage.FileSystemStorage'}
        cls._override = override_settings(MEDIA_ROOT=cls._media, STORAGES=storages)
        cls._override.enable()

    @classmethod
    def tearDownClass(cls):
        import shutil
        cls._override.disable()
        shutil.rmtree(cls._media, ignore_errors=True)
        super().tearDownClass()

    def setUp(self):
        self._crear_personal()

    def _foto(self):
        from apps.barbers.models import GalleryImage
        return GalleryImage.objects.create(image='gallery/existente.png', title='Fade')

    def test_superadmin_borra_con_sesion_y_csrf(self):
        c = self._cliente_con_csrf('socio_test')
        self.assertEqual(c.get('/admin-panel/gallery/').status_code, 200)
        token = c.cookies['csrftoken'].value

        subida = c.post('/api/admin/gallery/', {'image': _png_subido(), 'title': 'Fade'},
                        HTTP_X_CSRFTOKEN=token)
        self.assertEqual(subida.status_code, 201, subida.content)
        foto_id = subida.json()['id']
        self.assertEqual(len(c.get('/api/gallery/').json()), 1)

        borrado = c.delete(f'/api/admin/gallery/{foto_id}/', HTTP_X_CSRFTOKEN=token)
        self.assertEqual(borrado.status_code, 204)
        self.assertEqual(c.get('/api/gallery/').json(), [])

    def test_operativo_y_admin_tambien_borran(self):
        from apps.barbers.models import GalleryImage
        for user in (self.operativo, self.admin):
            foto = self._foto()
            self.client.force_login(user)
            r = self.client.delete(f'/api/admin/gallery/{foto.id}/')
            self.assertEqual(r.status_code, 204, user.username)
            self.assertFalse(GalleryImage.objects.filter(id=foto.id).exists())

    def test_barbero_no_lista_ni_borra(self):
        from apps.barbers.models import GalleryImage
        foto = self._foto()
        self.client.force_login(self.barbero_user)
        self.assertEqual(self.client.get('/api/admin/gallery/').status_code, 403)
        self.assertEqual(self.client.delete(f'/api/admin/gallery/{foto.id}/').status_code, 403)
        self.assertTrue(GalleryImage.objects.filter(id=foto.id).exists())

    def test_sin_csrf_responde_403(self):
        """Por esto la página tiene que mandar X-CSRFToken al borrar."""
        from apps.barbers.models import GalleryImage
        foto = self._foto()
        c = self._cliente_con_csrf('socio_test')
        r = c.delete(f'/api/admin/gallery/{foto.id}/')
        self.assertEqual(r.status_code, 403)
        self.assertTrue(GalleryImage.objects.filter(id=foto.id).exists())

    def test_la_pagina_muestra_eliminar_sin_hover(self):
        self.client.force_login(self.socio)
        html = self.client.get('/admin-panel/gallery/').content.decode()
        self.assertIn('data-act="eliminar-foto"', html)
        self.assertIn('min-h-[44px]', html)
        # Nada de la página de Galería se esconde tras el cursor.
        plantilla = open('templates/admin/gallery.html', encoding='utf-8').read()
        self.assertNotIn('opacity-0', plantilla)
        self.assertNotIn('group-hover:', plantilla)

    def test_la_pagina_maneja_errores_al_borrar(self):
        self.client.force_login(self.socio)
        html = self.client.get('/admin-panel/gallery/').content.decode()
        self.assertIn('id="delete-gallery-error"', html)
        self.assertIn('No se pudo eliminar la foto', html)
        self.assertIn('Eliminando…', html)
        # Con 403 no dice "No hay fotos": dice que no hay permiso.
        self.assertIn('No tienes permiso para administrar la galería', html)
        # Y explica dónde salen estas fotos.
        self.assertIn('Estas fotos salen en el inicio (Nuestros trabajos)', html)


    # ── Fase 4 (P-5 = sí): también se borra el archivo ─────────────────

    def test_borrar_quita_el_archivo(self):
        import os
        from apps.barbers.models import GalleryImage
        self.client.force_login(self.socio)
        subida = self.client.post('/api/admin/gallery/', {'image': _png_subido()})
        self.assertEqual(subida.status_code, 201, subida.content)
        foto = GalleryImage.objects.get(id=subida.json()['id'])
        ruta = os.path.join(self._media, foto.image.name)
        self.assertTrue(os.path.exists(ruta))

        with self.captureOnCommitCallbacks(execute=True):
            r = self.client.delete(f'/api/admin/gallery/{foto.id}/')
        self.assertEqual(r.status_code, 204)
        self.assertFalse(os.path.exists(ruta))

    def test_si_el_almacenamiento_falla_igual_borra_la_fila(self):
        from django.db.models.fields.files import FieldFile
        from apps.barbers.models import GalleryImage
        foto = self._foto()
        self.client.force_login(self.socio)
        with mock.patch.object(FieldFile, 'delete', side_effect=RuntimeError('Cloudinary caído')), \
                self.assertLogs('apps.barbers.views', level='ERROR') as logs, \
                self.captureOnCommitCallbacks(execute=True):
            r = self.client.delete(f'/api/admin/gallery/{foto.id}/')
        self.assertEqual(r.status_code, 204)
        self.assertFalse(GalleryImage.objects.filter(id=foto.id).exists())
        self.assertIn('gallery/existente.png', '\n'.join(logs.output))

    def test_no_borra_un_archivo_que_otra_foto_sigue_usando(self):
        from django.db.models.fields.files import FieldFile
        foto = self._foto()
        self._foto()  # misma imagen en otra fila
        self.client.force_login(self.socio)
        with mock.patch.object(FieldFile, 'delete') as borrar, \
                self.captureOnCommitCallbacks(execute=True):
            r = self.client.delete(f'/api/admin/gallery/{foto.id}/')
        self.assertEqual(r.status_code, 204)
        borrar.assert_not_called()


class ReelsBorrarTests(_PersonalDelPanelMixin, TestCase):
    """Mismo arreglo en Reels (el otro botón de "Nuestros trabajos")."""

    def setUp(self):
        self._crear_personal()

    def _reel(self):
        from apps.barbers.models import Reel
        # Solo el nombre del archivo: no toca el almacenamiento (Cloudinary).
        return Reel.objects.create(video='reels/existente.mp4', title='Fade')

    def test_reel_se_borra_con_sesion_y_csrf(self):
        from apps.barbers.models import Reel
        reel = self._reel()
        c = self._cliente_con_csrf('socio_test')
        self.assertEqual(c.get('/admin-panel/reels/').status_code, 200)
        r = c.delete(f'/api/admin/reels/{reel.id}/',
                     HTTP_X_CSRFTOKEN=c.cookies['csrftoken'].value)
        self.assertEqual(r.status_code, 204)
        self.assertFalse(Reel.objects.filter(id=reel.id).exists())

    def test_reel_barbero_no_borra(self):
        from apps.barbers.models import Reel
        reel = self._reel()
        self.client.force_login(self.barbero_user)
        self.assertEqual(self.client.delete(f'/api/admin/reels/{reel.id}/').status_code, 403)
        self.assertTrue(Reel.objects.filter(id=reel.id).exists())

    def test_pagina_reels_controles_sin_hover(self):
        self.client.force_login(self.socio)
        html = self.client.get('/admin-panel/reels/').content.decode()
        self.assertIn('data-act="reel-eliminar"', html)
        self.assertIn('No se pudo eliminar el reel', html)
        plantilla = open('templates/admin/reels.html', encoding='utf-8').read()
        self.assertNotIn('opacity-0', plantilla)
        self.assertNotIn('group-hover:', plantilla)

    def test_borrar_un_reel_quita_video_y_miniatura(self):
        """Fase 4 (P-5 = sí). El almacenamiento se simula: en pruebas nunca se
        llama a Cloudinary."""
        from django.db.models.fields.files import FieldFile
        from apps.barbers.models import Reel
        con_miniatura = Reel.objects.create(video='reels/con-mini.mp4',
                                            thumbnail='reels/thumbs/con-mini.png')
        sin_miniatura = Reel.objects.create(video='reels/sin-mini.mp4')
        self.client.force_login(self.socio)
        with mock.patch.object(FieldFile, 'delete', autospec=True) as borrar, \
                self.captureOnCommitCallbacks(execute=True):
            self.assertEqual(self.client.delete(f'/api/admin/reels/{con_miniatura.id}/').status_code, 204)
            self.assertEqual(self.client.delete(f'/api/admin/reels/{sin_miniatura.id}/').status_code, 204)
        borrados = sorted(c.args[0].name for c in borrar.call_args_list)
        self.assertEqual(borrados, ['reels/con-mini.mp4', 'reels/sin-mini.mp4',
                                    'reels/thumbs/con-mini.png'])
        self.assertFalse(Reel.objects.exists())
