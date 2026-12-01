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

from apps.barbers.models import Barber, BarberTransfer, BarberUnavailability, BarberWorkHours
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


# ─── Sedes y traslados (.specs/traslados-sedes/) ─────────────────────────

def _next_working_saturday():
    d = timezone.localdate() + timedelta(days=7)
    while d.weekday() != 5 or is_holiday(d):
        d += timedelta(days=1)
    return d


@mock.patch('threading.Thread')
class TrasladosSedeTests(TestCase):
    """Un barbero puede atender en otra sede ciertos días (dic-2026, Cristian).

    Cada prueba nombra el criterio de .specs/traslados-sedes/requirements.md.
    """

    def setUp(self):
        self.restrepo = Barbershop.objects.create(name='Área 30 Test', city='Restrepo')
        self.cumaral = Barbershop.objects.create(name='Área 30 Cumaral', city='Cumaral')

        def make(username, name, shop, role='barber', order=0):
            user = User.objects.create_user(username, password='x')
            UserProfile.objects.create(user=user, role=role, barbershop=shop)
            barber = Barber.objects.create(
                user=user, barbershop=shop, display_name=name, display_order=order,
            ) if name else None
            return user, barber

        self.juan_user, self.juan = make('juan_t', 'Juan', self.restrepo, order=0)
        self.pedro_user, self.pedro = make('pedro_t', 'Pedro', self.cumaral, order=1)
        self.ana_user, self.ana = make('ana_t', 'Ana', self.restrepo, order=2)
        self.frank_user, _ = make('frank_t', None, self.restrepo, role='operational_admin')
        self.socio_user, _ = make('socio_t', None, self.restrepo, role='superadmin')
        self.svc = Service.objects.create(
            name='Corte', slug='corte-sede', price=Decimal('30000'), duration_minutes=60,
        )
        self.sat = _next_working_saturday()

    def _transfer(self, barber, sede, start=None, end=None, weekdays=(5, 6), every=1):
        return BarberTransfer.objects.create(
            barber=barber, barbershop=sede, date_from=start or self.sat,
            date_to=end or self.sat + timedelta(days=1),
            weekdays=list(weekdays), every_weeks=every,
        )

    def _avail(self, barber, day, sede=None):
        url = (f'/api/barbers/{barber.id}/availability/'
               f'?date={day:%Y-%m-%d}&service_id={self.svc.id}')
        if sede is not None:
            url += f'&sede={sede.id}'
        return self.client.get(url).json()

    def _book(self, barber_id, day=None, t='11:00', **extra):
        payload = {
            'client_name': 'Cliente', 'client_phone': '3001234567',
            'service_id': self.svc.id, 'barber_id': barber_id,
            'date': (day or self.sat).strftime('%Y-%m-%d'), 'time': t,
            'privacy_accepted': True,
        }
        payload.update(extra)
        return self.client.post('/api/bookings/', payload, content_type='application/json')

    # ── Regla ──────────────────────────────────────────────────────
    def test_3_1_y_3_2_dias_de_la_semana_y_un_finde_si_otro_no(self, _t):
        t = self._transfer(self.juan, self.cumaral, end=self.sat + timedelta(days=27), every=2)
        sat, sun = self.sat, self.sat + timedelta(days=1)
        self.assertTrue(t.applies_to(sat))
        self.assertTrue(t.applies_to(sun))
        self.assertFalse(t.applies_to(sat - timedelta(days=1)))        # viernes
        self.assertFalse(t.applies_to(sat + timedelta(days=7)))        # finde siguiente
        self.assertFalse(t.applies_to(sun + timedelta(days=7)))
        self.assertTrue(t.applies_to(sat + timedelta(days=14)))        # el de después
        self.assertFalse(t.applies_to(sat + timedelta(days=21)))
        self.assertFalse(t.applies_to(sat + timedelta(days=28)))       # fuera del rango

    def test_3_3_y_3_5_el_mas_reciente_gana_y_borrar_devuelve_a_la_base(self, _t):
        rotation = self._transfer(self.juan, self.cumaral)
        self.assertEqual(self.juan.sede_on(self.sat), self.cumaral)
        stay = self._transfer(self.juan, self.restrepo, end=self.sat)  # "este sábado se queda"
        self.assertEqual(self.juan.sede_on(self.sat), self.restrepo)
        self.assertEqual(self.juan.sede_on(self.sat + timedelta(days=1)), self.cumaral)
        stay.delete()
        self.assertEqual(self.juan.sede_on(self.sat), self.cumaral)
        rotation.delete()
        self.assertEqual(self.juan.sede_on(self.sat), self.restrepo)

    # ── Web pública ────────────────────────────────────────────────
    def test_4_1_la_web_no_ofrece_al_barbero_trasladado(self, _t):
        self._transfer(self.juan, self.cumaral)
        data = self._avail(self.juan, self.sat)
        self.assertTrue(data['day_off'])
        self.assertTrue(data['away'])
        self.assertEqual(data['away_sede'], 'Cumaral')
        self.assertEqual(data['slots'], [])
        # En la sede de destino sí tiene horas, y el día sin traslado sigue normal.
        self.assertTrue(any(s['available'] for s in self._avail(self.juan, self.sat, self.cumaral)['slots']))
        self.assertFalse(self._avail(self.juan, self.sat + timedelta(days=4)).get('away', False))

    def test_4_2_el_visitante_aparece_solo_el_dia_del_traslado(self, _t):
        self._transfer(self.pedro, self.restrepo)
        data = self._avail(self.pedro, self.sat)
        self.assertFalse(data['day_off'])
        self.assertTrue(any(s['available'] for s in data['slots']))
        other = self._avail(self.pedro, self.sat + timedelta(days=7))
        self.assertEqual((other['day_off'], other['away_sede']), (True, 'Cumaral'))

    def test_4_3_no_se_puede_reservar_con_quien_esta_en_otra_sede(self, _t):
        self._transfer(self.juan, self.cumaral)
        r = self._book(self.juan.id)
        self.assertEqual(r.status_code, 409)
        self.assertIn('Cumaral', r.json()['error'])
        self.assertFalse(Booking.objects.exists())
        # Pidiendo la cita en Cumaral (Fase 2) sí entra.
        self.assertEqual(self._book(self.juan.id, sede_id=self.cumaral.id).status_code, 201)

    def test_4_4_el_primero_libre_solo_reparte_entre_los_de_la_sede(self, _t):
        self._transfer(self.juan, self.cumaral)
        self._transfer(self.pedro, self.restrepo)
        assigned = [self._book('any').json().get('barber_assigned') for _ in range(2)]
        self.assertEqual(sorted(assigned), sorted([self.pedro.id, self.ana.id]))
        self.assertEqual(self._book('any').status_code, 400)
        self.assertFalse(Booking.objects.filter(barber=self.juan).exists())

    def test_4_5_el_walkin_del_panel_no_se_revisa_por_sede(self, _t):
        self._transfer(self.juan, self.cumaral)
        self.client.force_login(self.frank_user)
        r = self.client.post('/api/admin/bookings/walk-in/', {
            'service_id': self.svc.id, 'barber_id': self.juan.id,
            'date': self.sat.strftime('%Y-%m-%d'), 'time': '11:00',
        }, content_type='application/json')
        self.assertEqual(r.status_code, 201, r.content)

    def test_4_6_y_4_7_listados_publicos(self, _t):
        from django.test import RequestFactory
        from apps.bookings.views import HomeView

        def nativos():
            return {b['nombre'] for b in self.client.get('/api/barberos-nativos/').json()['barberos']}

        self.assertEqual(nativos(), {'Juan', 'Ana'})
        old = self._transfer(self.pedro, self.restrepo,
                             start=timezone.localdate() - timedelta(days=10),
                             end=timezone.localdate() - timedelta(days=3), weekdays=())
        self.assertEqual(nativos(), {'Juan', 'Ana'})   # traslado ya pasado
        old.delete()
        self._transfer(self.pedro, self.restrepo)
        self.assertEqual(nativos(), {'Juan', 'Ana', 'Pedro'})

        self.assertEqual({b['display_name'] for b in self.client.get('/api/barbers/').json()},
                         {'Juan', 'Ana'})
        view = HomeView()
        view.setup(RequestFactory().get('/'))
        self.assertEqual({b.display_name for b in view.get_context_data()['barbers']},
                         {'Juan', 'Ana'})

    # ── API del panel ──────────────────────────────────────────────
    def _post_transfer(self, barber, **body):
        payload = {
            'barbershop_id': self.cumaral.id,
            'date_from': self.sat.strftime('%Y-%m-%d'),
            'date_to': (self.sat + timedelta(days=28)).strftime('%Y-%m-%d'),
            'weekdays': [5, 6], 'every_weeks': 2,
        }
        payload.update(body)
        return self.client.post(f'/api/admin/barbers/{barber.id}/transfers/', payload,
                                content_type='application/json')

    def test_3_4_3_6_y_3_7_api_de_traslados(self, _t):
        bk = Booking.objects.create(
            client_name='Previa', client_phone='3000000000', barber=self.juan, service=self.svc,
            date=self.sat, time=time(11, 0), price=self.svc.price, status='confirmed',
            duration_minutes=60,
        )
        self.client.force_login(self.ana_user)   # barbero: no puede
        self.assertEqual(self._post_transfer(self.juan).status_code, 403)

        self.client.force_login(self.frank_user)  # operativo: sí
        r = self._post_transfer(self.juan)
        self.assertEqual(r.status_code, 201, r.content)
        data = r.json()
        self.assertEqual(data['sede_label'], 'Cumaral')
        self.assertEqual([c['id'] for c in data['conflicts']], [bk.id])
        self.assertEqual(data['conflicts'][0]['sede_before'], 'Restrepo')
        bk.refresh_from_db()
        self.assertEqual(bk.status, 'confirmed')  # se avisa, no se cancela

        listing = self.client.get(f'/api/admin/barbers/{self.juan.id}/transfers/').json()
        self.assertEqual(listing['home']['label'], 'Restrepo')
        self.assertEqual(len(listing['items']), 1)
        self.assertEqual({s['label'] for s in listing['sedes']}, {'Restrepo', 'Cumaral'})

        for bad in ({'date_to': (self.sat - timedelta(days=1)).strftime('%Y-%m-%d')},
                    {'every_weeks': 3},
                    {'weekdays': [0], 'date_to': (self.sat + timedelta(days=1)).strftime('%Y-%m-%d')},
                    {'date_to': (self.sat + timedelta(days=400)).strftime('%Y-%m-%d')},
                    {'barbershop_id': 9999},
                    {'date_from': 'mañana'}):
            self.assertEqual(self._post_transfer(self.juan, **bad).status_code, 400, bad)

        tid = data['id']
        self.client.force_login(self.ana_user)
        self.assertEqual(self.client.delete(f'/api/admin/barbers/{self.juan.id}/transfers/{tid}/').status_code, 403)
        self.client.force_login(self.frank_user)
        self.assertEqual(self.client.delete(f'/api/admin/barbers/{self.juan.id}/transfers/{tid}/').status_code, 204)
        self.assertEqual(self.juan.sede_on(self.sat), self.restrepo)

    def test_2_2_cambiar_la_sede_base(self, _t):
        self.client.force_login(self.frank_user)
        r = self.client.post(f'/api/admin/barbers/{self.ana.id}/transfers/home/',
                             {'barbershop_id': self.cumaral.id}, content_type='application/json')
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(r.json()['home']['label'], 'Cumaral')
        self.ana.refresh_from_db()
        self.assertEqual(self.ana.barbershop, self.cumaral)
        self.assertEqual(self._avail(self.ana, self.sat + timedelta(days=4))['away_sede'], 'Cumaral')

    def test_1_2_1_3_y_1_4_sedes(self, _t):
        url = '/api/admin/sedes/'
        self.client.force_login(self.frank_user)
        self.assertEqual(len(self.client.get(url).json()), 2)
        self.assertEqual(self.client.post(url, {'city': 'Villavicencio'},
                                          content_type='application/json').status_code, 403)

        self.client.force_login(self.socio_user)
        r = self.client.post(url, {'city': 'Villavicencio'}, content_type='application/json')
        self.assertEqual(r.status_code, 201, r.content)
        villavo = r.json()
        self.assertEqual(villavo['name'], 'Área 30 Villavicencio')
        self.assertEqual(self.client.post(url, {'city': 'cumaral'},
                                          content_type='application/json').status_code, 400)
        self.assertEqual(self.client.post(url, {'city': ' '},
                                          content_type='application/json').status_code, 400)

        def deactivate(pk):
            return self.client.patch(f'{url}{pk}/', {'is_active': False},
                                     content_type='application/json')

        self.assertEqual(deactivate(self.restrepo.id).status_code, 400)   # principal
        self.assertEqual(deactivate(self.cumaral.id).status_code, 400)    # Pedro tiene base ahí
        sede = Barbershop.objects.get(pk=villavo['id'])
        t = self._transfer(self.juan, sede)
        self.assertEqual(deactivate(sede.id).status_code, 400)            # traslado programado
        t.delete()
        self.assertEqual(deactivate(sede.id).status_code, 200)
        self.assertEqual(len(self.client.get(url).json()), 2)

    def test_5_1_la_agenda_marca_el_dia_en_otra_sede(self, _t):
        self._transfer(self.juan, self.cumaral)
        self.client.force_login(self.juan_user)
        end = self.sat + timedelta(days=2)
        days = self.client.get(
            f'/api/admin/my-agenda/?start={self.sat:%Y-%m-%d}&end={end:%Y-%m-%d}'
        ).json()['days']
        self.assertEqual(days[0]['sede'], {'id': self.cumaral.id, 'label': 'Cumaral', 'transfer': True})
        self.assertEqual(days[2]['sede'], {'id': self.restrepo.id, 'label': 'Restrepo', 'transfer': False})

    def test_5_2_la_ficha_del_barbero_trae_su_sede(self, _t):
        today = timezone.localdate()
        self._transfer(self.juan, self.cumaral, start=today, end=today, weekdays=())
        self.client.force_login(self.socio_user)
        rows = {b['display_name']: b for b in self.client.get('/api/admin/barbers/').json()}
        self.assertEqual(rows['Juan']['sede']['label'], 'Restrepo')
        self.assertEqual(rows['Juan']['sede_today']['label'], 'Cumaral')
        self.assertEqual(rows['Ana']['sede_today']['label'], 'Restrepo')


class SinLimiteDeBarberosTests(TestCase):
    """6.1: ya no hay tope de 8 barberos (decisión del dueño, dic-2026)."""

    def test_se_puede_crear_el_noveno(self):
        shop = Barbershop.objects.create(name='Área 30 Test', city='Restrepo')
        for i in range(8):
            user = User.objects.create_user(f'lim{i}', password='x')
            Barber.objects.create(user=user, barbershop=shop, display_name=f'B{i}')
        socio = User.objects.create_user('socio_lim', password='x')
        UserProfile.objects.create(user=socio, role='superadmin', barbershop=shop)
        self.client.force_login(socio)
        r = self.client.post('/api/admin/barbers/', {'display_name': 'Noveno'},
                             content_type='application/json')
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(Barber.objects.count(), 9)


class ConsolidarSedesTests(TestCase):
    """1.1: la fila repetida de Restrepo (seed.py + seed_services) se apaga sin borrar."""

    def test_consolida_y_es_idempotente(self):
        from apps.users.sedes import consolidate_legacy_sedes

        main = Barbershop.objects.create(name='Area 30', address='Restrepo')
        dup = Barbershop.objects.create(name='Área 30 Barber Club')
        cumaral = Barbershop.objects.create(name='Área 30 Cumaral', city='Cumaral')
        user = User.objects.create_user('b_dup', password='x')
        profile = UserProfile.objects.create(user=user, role='barber', barbershop=dup)
        barber = Barber.objects.create(user=user, barbershop=dup, display_name='Felipe')

        got, merged = consolidate_legacy_sedes()
        self.assertEqual((got.pk, merged), (main.pk, 1))
        main.refresh_from_db(); dup.refresh_from_db(); cumaral.refresh_from_db()
        barber.refresh_from_db(); profile.refresh_from_db()
        self.assertEqual(main.label, 'Restrepo')
        self.assertFalse(dup.is_active)
        self.assertTrue(Barbershop.objects.filter(pk=dup.pk).exists())
        self.assertEqual((barber.barbershop_id, profile.barbershop_id), (main.pk, main.pk))
        self.assertTrue(cumaral.is_active)
        self.assertEqual(Barbershop.main(), main)

        self.assertEqual(consolidate_legacy_sedes()[1], 0)
