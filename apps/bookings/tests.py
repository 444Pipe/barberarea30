"""Tests de reservas vs. bloqueos de inactividad, walk-in, teléfono y agenda.

Nacen del caso de oct-2026: Frank bloqueado hasta el 31-dic y seguían
apareciendo citas con él. Cubren cada camino por el que una cita podía caer
encima de un bloqueo y lo que ve el barbero en su agenda.
"""
from datetime import time, timedelta
from decimal import Decimal
from unittest import mock

from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from django.utils import timezone

from apps.barbers.models import Barber, BarberUnavailability
from apps.bookings.holidays import is_holiday
from apps.bookings.models import Booking
from apps.bookings.validators import bookings_in_unavailability
from apps.services.models import Service
from apps.users.models import Barbershop, UserProfile


def _next_working_wednesday():
    d = timezone.localdate() + timedelta(days=7)
    while d.weekday() != 2 or is_holiday(d):
        d += timedelta(days=1)
    return d


# Los correos se mandan en un hilo aparte; en tests no hace falta.
@mock.patch('threading.Thread')
class BookingBlockTests(TestCase):
    def setUp(self):
        self.shop = Barbershop.objects.create(name='Área 30 Test')
        frank_user = User.objects.create_user('frank_t', password='x')
        UserProfile.objects.create(user=frank_user, role='operational_admin', barbershop=self.shop)
        self.frank_user = frank_user
        self.frank = Barber.objects.create(
            user=frank_user, barbershop=self.shop, display_name='Frank', display_order=0,
        )
        carlos_user = User.objects.create_user('carlos_t', password='x')
        UserProfile.objects.create(user=carlos_user, role='barber', barbershop=self.shop)
        self.carlos_user = carlos_user
        self.carlos = Barber.objects.create(
            user=carlos_user, barbershop=self.shop, display_name='Carlos', display_order=1,
        )
        self.service = Service.objects.create(
            name='Corte', slug='corte-t', price=Decimal('30000'), duration_minutes=60,
        )
        self.day = _next_working_wednesday()

    def _block(self, barber, start=time(0, 0), end=time(23, 59, 59), day=None):
        return BarberUnavailability.objects.create(
            barber=barber, date=day or self.day, start_time=start, end_time=end,
        )

    def _public(self, **extra):
        payload = {
            'client_name': 'Cliente', 'client_phone': '3001234567',
            'service_id': self.service.id, 'barber_id': self.frank.id,
            'date': self.day.strftime('%Y-%m-%d'), 'time': '11:00',
            'privacy_accepted': True,
        }
        payload.update(extra)
        return self.client.post('/api/bookings/', payload, content_type='application/json')

    # ── Sitio público ──────────────────────────────────────────────
    def test_publico_no_reserva_sobre_bloqueo(self, _thread):
        self._block(self.frank)
        r = self._public()
        self.assertEqual(r.status_code, 409)
        self.assertFalse(Booking.objects.exists())

    def test_publico_no_puede_mandar_walkin_ni_force(self, _thread):
        self._block(self.frank)
        r = self._public(is_walk_in=True, force=True)
        self.assertEqual(r.status_code, 409)
        self.assertFalse(Booking.objects.exists())

    def test_hora_con_segundos_igual_revisa_bloqueo(self, _thread):
        self._block(self.frank)
        r = self._public(time='11:00:00')
        self.assertEqual(r.status_code, 409)
        self.assertFalse(Booking.objects.exists())

    def test_formato_raro_es_400_y_no_se_salta_chequeos(self, _thread):
        # Antes un formato que DRF sí aceptaba pero strptime no, saltaba TODO.
        self._block(self.frank)
        r = self._public(time='1100')
        self.assertEqual(r.status_code, 400)
        self.assertFalse(Booking.objects.exists())

    def test_bloqueo_parcial_cuenta_las_2h_de_frank(self, _thread):
        # Frank ocupa 2h: a las 11:00 se cruza con un bloqueo de 12:30 a 13:00.
        self._block(self.frank, time(12, 30), time(13, 0))
        self.assertEqual(self._public().status_code, 409)

    def test_cualquier_barbero_no_asigna_al_bloqueado(self, _thread):
        self._block(self.frank)
        r = self._public(barber_id='any')
        self.assertEqual(r.status_code, 201)
        self.assertEqual(Booking.objects.get().barber, self.carlos)

    def test_publico_sin_bloqueo_si_reserva(self, _thread):
        r = self._public()
        self.assertEqual(r.status_code, 201)
        self.assertEqual(Booking.objects.get().duration_minutes, 120)

    # ── Walk-in del panel ──────────────────────────────────────────
    def test_walkin_exige_sesion(self, _thread):
        r = self.client.post('/api/admin/bookings/walk-in/', {
            'service_id': self.service.id, 'barber_id': self.frank.id,
            'date': self.day.strftime('%Y-%m-%d'), 'time': '11:00',
        }, content_type='application/json')
        self.assertIn(r.status_code, (401, 403))
        self.assertFalse(Booking.objects.exists())

    def test_walkin_del_personal_puede_forzar_con_confirmacion(self, _thread):
        # El barbero puede forzar sobre SU propio bloqueo (con confirmación).
        self._block(self.carlos)
        self.client.force_login(self.carlos_user)
        body = {
            'client_name': 'Walk', 'service_id': self.service.id,
            'barber_id': self.carlos.id, 'date': self.day.strftime('%Y-%m-%d'), 'time': '11:00',
        }
        r = self.client.post('/api/admin/bookings/walk-in/', body, content_type='application/json')
        self.assertEqual(r.status_code, 409)
        self.assertTrue(r.json()['requires_override'])
        r = self.client.post('/api/admin/bookings/walk-in/', {**body, 'force': True},
                             content_type='application/json')
        self.assertEqual(r.status_code, 201)
        bk = Booking.objects.get()
        self.assertTrue(bk.is_walk_in)
        self.assertIn('bloqueo de inactividad', bk.notes)

    # ── Walk-in: el barbero solo para sí mismo (dic-2026) ─────────
    def _walkin(self, user, barber_id):
        self.client.force_login(user)
        return self.client.post('/api/admin/bookings/walk-in/', {
            'client_name': 'Walk', 'service_id': self.service.id, 'barber_id': barber_id,
            'date': self.day.strftime('%Y-%m-%d'), 'time': '11:00',
        }, content_type='application/json')

    def test_barbero_no_le_asigna_walkin_a_otro_barbero(self, _thread):
        # Juan no le puede asignar un corte a Felipe.
        r = self._walkin(self.carlos_user, self.frank.id)
        self.assertEqual(r.status_code, 403, r.content)
        self.assertIn('a tu nombre', r.json()['error'])
        self.assertFalse(Booking.objects.exists())

    def test_barbero_walkin_para_si_mismo(self, _thread):
        r = self._walkin(self.carlos_user, self.carlos.id)
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(Booking.objects.get().barber, self.carlos)

    def test_barbero_con_cualquiera_queda_a_su_nombre(self, _thread):
        # "Cualquier barbero" no reparte: el walk-in de un barbero es suyo.
        for valor in ('any', ''):
            Booking.objects.all().delete()
            r = self._walkin(self.carlos_user, valor)
            self.assertEqual(r.status_code, 201, r.content)
            self.assertEqual(Booking.objects.get().barber, self.carlos)

    def test_barbero_sin_perfil_de_barbero_no_registra_walkin(self, _thread):
        sin_perfil = User.objects.create_user('sin_perfil_t', password='x')
        UserProfile.objects.create(user=sin_perfil, role='barber', barbershop=self.shop)
        r = self._walkin(sin_perfil, self.carlos.id)
        self.assertEqual(r.status_code, 403, r.content)
        self.assertFalse(Booking.objects.exists())

    def test_administradores_asignan_walkin_a_cualquier_barbero(self, _thread):
        socio = User.objects.create_user('socio_t', password='x')
        UserProfile.objects.create(user=socio, role='superadmin', barbershop=self.shop)
        admin = User.objects.create_user('admin_t', password='x')
        UserProfile.objects.create(user=admin, role='admin', barbershop=self.shop)
        for user in (socio, admin, self.frank_user):   # socio, admin y operativo
            Booking.objects.all().delete()
            r = self._walkin(user, self.carlos.id)
            self.assertEqual(r.status_code, 201, (user.username, r.content))
            self.assertEqual(Booking.objects.get().barber, self.carlos)

    @override_settings(STORAGES={
        'default': {'BACKEND': 'django.core.files.storage.FileSystemStorage'},
        'staticfiles': {'BACKEND': 'django.contrib.staticfiles.storage.StaticFilesStorage'},
    })
    def test_modal_walkin_del_barbero_solo_muestra_su_nombre(self, _thread):
        self.client.force_login(self.carlos_user)
        r = self.client.get('/admin-panel/bookings/')
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.context['walkin_solo_propio'])
        self.assertEqual(r.context['walkin_barbero'], self.carlos)
        opcion_cualquiera = '<option value="any">Cualquier Barbero Disponible</option>'
        self.assertContains(r, 'data-solo="1"')
        self.assertNotContains(r, opcion_cualquiera, html=False)

        self.client.force_login(self.frank_user)   # operativo: elige cualquiera
        r = self.client.get('/admin-panel/bookings/')
        self.assertFalse(r.context['walkin_solo_propio'])
        self.assertNotContains(r, 'data-solo="1"')
        self.assertContains(r, opcion_cualquiera)

    # ── Reactivar una cita cancelada ───────────────────────────────
    def test_reactivar_cancelada_sobre_bloqueo_se_rechaza(self, _thread):
        bk = Booking.objects.create(
            client_name='X', barber=self.frank, service=self.service,
            date=self.day, time=time(11, 0), duration_minutes=120,
            price=Decimal('30000'), status='cancelled',
        )
        self._block(self.frank)
        self.client.force_login(self.frank_user)
        r = self.client.patch(f'/api/admin/bookings/{bk.id}/', {'status': 'confirmed'},
                              content_type='application/json')
        self.assertEqual(r.status_code, 409)
        bk.refresh_from_db()
        self.assertEqual(bk.status, 'cancelled')

    # ── Citas que ya existían antes del bloqueo ────────────────────
    def test_lista_citas_activas_dentro_de_bloqueos(self, _thread):
        bk = Booking.objects.create(
            client_name='Previa', client_phone='3001112233', barber=self.frank,
            service=self.service, date=self.day, time=time(15, 0),
            duration_minutes=120, price=Decimal('30000'), status='confirmed',
        )
        self._block(self.frank)
        hits = bookings_in_unavailability(barber=self.frank)
        self.assertEqual([h['booking'].id for h in hits], [bk.id])

        self.client.force_login(self.frank_user)
        r = self.client.get(f'/api/admin/barbers/{self.frank.id}/unavailability/conflicts/')
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()[0]['id'], bk.id)
        self.assertTrue(r.json()[0]['created_before_block'])

    # ── Teléfono y agenda del barbero ──────────────────────────────
    def test_barbero_ve_el_telefono_de_sus_clientes(self, _thread):
        Booking.objects.create(
            client_name='Ana', client_phone='3009998877', barber=self.carlos,
            service=self.service, date=self.day, time=time(11, 0),
            duration_minutes=60, price=Decimal('30000'), status='confirmed',
        )
        self.client.force_login(self.carlos_user)
        r = self.client.get('/api/admin/bookings/')
        self.assertEqual(r.json()[0]['client_phone'], '3009998877')

    def test_agenda_del_barbero(self, _thread):
        Booking.objects.create(
            client_name='Ana', client_phone='3009998877', barber=self.carlos,
            service=self.service, date=self.day, time=time(11, 0),
            duration_minutes=60, price=Decimal('30000'), status='confirmed',
        )
        self._block(self.carlos, time(11, 30), time(12, 0))
        self.client.force_login(self.carlos_user)
        ds = self.day.strftime('%Y-%m-%d')
        r = self.client.get(f'/api/admin/my-agenda/?start={ds}&end={ds}')
        self.assertEqual(r.status_code, 200)
        day = r.json()['days'][0]
        bk = day['bookings'][0]
        self.assertEqual(bk['client_phone'], '3009998877')
        self.assertEqual(bk['end_time'], '12:00')
        self.assertTrue(bk['in_block'])
        self.assertEqual(day['window']['start'], '10:00')
        self.assertEqual(len(day['blocks']), 1)
        self.assertEqual(day['totals']['active'], 1)
        # El barbero ve lo que ganaría (comisión por defecto 40%), no el precio.
        self.assertNotIn('price', bk)
        self.assertNotIn('value', day['totals'])
        self.assertEqual(bk['earn_estimate'], 12000)

        # Un barbero no puede ver la agenda de otro.
        r = self.client.get(f'/api/admin/my-agenda/?barber={self.frank.id}')
        self.assertEqual(r.status_code, 403)


@mock.patch('threading.Thread')
class WorkHoursTests(TestCase):
    """Horario de trabajo temporal: "del X al Y trabaja de H1 a H2"."""

    def setUp(self):
        self.shop = Barbershop.objects.create(name='Área 30 Test')
        self.frank_user = User.objects.create_user('frank_w', password='x')
        UserProfile.objects.create(user=self.frank_user, role='operational_admin', barbershop=self.shop)
        self.frank = Barber.objects.create(user=self.frank_user, barbershop=self.shop, display_name='Frank')
        self.service = Service.objects.create(
            name='Corte', slug='corte-w', price=Decimal('30000'), duration_minutes=60,
        )
        self.day = _next_working_wednesday()
        self.client.force_login(self.frank_user)
        r = self.client.post(f'/api/admin/barbers/{self.frank.id}/work-hours/', {
            'date_from': self.day.strftime('%Y-%m-%d'),
            'date_to': (self.day + timedelta(days=30)).strftime('%Y-%m-%d'),
            'start_time': '10:00', 'end_time': '13:00', 'reason': 'Solo mañanas',
        }, content_type='application/json')
        self.assertEqual(r.status_code, 201)
        self.client.logout()

    def _public(self, t):
        return self.client.post('/api/bookings/', {
            'client_name': 'Cliente', 'client_phone': '3001234567',
            'service_id': self.service.id, 'barber_id': self.frank.id,
            'date': self.day.strftime('%Y-%m-%d'), 'time': t, 'privacy_accepted': True,
        }, content_type='application/json')

    def test_ventana_recortada(self, _thread):
        w = self.frank.day_window(self.day)
        self.assertEqual((w['start'], w['end'], w['source']), (time(10, 0), time(13, 0), 'custom'))
        # Fuera del rango de fechas sigue el horario normal.
        self.assertEqual(self.frank.day_window(self.day - timedelta(days=7))['end'], time(20, 0))

    def test_web_solo_ofrece_la_franja(self, _thread):
        r = self.client.get(f'/api/barbers/{self.frank.id}/availability/'
                            f'?date={self.day:%Y-%m-%d}&service_id={self.service.id}')
        libres = [s['time'] for s in r.json()['slots'] if s['available']]
        # Frank ocupa 2 h: la última que cabe antes de la 1 p.m. es a las 11:00.
        self.assertEqual(libres, ['10:00', '10:30', '11:00'])

    def test_reserva_fuera_del_horario_se_rechaza(self, _thread):
        self.assertEqual(self._public('11:30').status_code, 409)
        self.assertEqual(self._public('15:00').status_code, 409)
        self.assertEqual(self._public('11:00').status_code, 201)

    def test_cita_previa_fuera_del_horario_aparece_en_conflictos(self, _thread):
        Booking.objects.create(
            client_name='Previa', barber=self.frank, service=self.service,
            date=self.day, time=time(15, 0), duration_minutes=120,
            price=Decimal('30000'), status='confirmed',
        )
        self.client.force_login(self.frank_user)
        r = self.client.get(f'/api/admin/barbers/{self.frank.id}/unavailability/conflicts/')
        self.assertEqual([c['kind'] for c in r.json()], ['hours'])

    def test_agenda_muestra_horario_especial(self, _thread):
        self.client.force_login(self.frank_user)
        ds = self.day.strftime('%Y-%m-%d')
        day = self.client.get(f'/api/admin/my-agenda/?start={ds}&end={ds}').json()['days'][0]
        self.assertEqual(day['window']['source'], 'custom')
        self.assertEqual(day['window']['end'], '13:00')
        self.assertEqual(day['window']['reason'], 'Solo mañanas')


@mock.patch('threading.Thread')
class AgendaCortaTests(TestCase):
    """Página /reservar/ de nov-2026: solo nombre y WhatsApp, correo opcional,
    promociones en casilla aparte y enlaces viejos que llegan a la página."""

    def setUp(self):
        shop = Barbershop.objects.create(name='Área 30 Test')
        user = User.objects.create_user('jesus_t', password='x')
        UserProfile.objects.create(user=user, role='barber', barbershop=shop)
        self.barber = Barber.objects.create(user=user, barbershop=shop, display_name='Jesús')
        self.service = Service.objects.create(
            name='Silver', slug='silver-t', price=Decimal('30000'), duration_minutes=60,
        )
        self.day = _next_working_wednesday()

    def _reservar(self, **extra):
        payload = {
            'client_name': 'Carlos', 'client_phone': '300 123 4567',
            'service_id': self.service.id, 'barber_id': 'any',
            'date': self.day.strftime('%Y-%m-%d'), 'time': '11:00',
            'privacy_accepted': True,
        }
        payload.update(extra)
        return self.client.post('/api/bookings/', payload, content_type='application/json')

    def test_reserva_solo_con_nombre_y_whatsapp(self, _thread):
        r = self._reservar()
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(r.json()['barber_name'], 'Jesús')
        b = Booking.objects.get(pk=r.json()['id'])
        self.assertEqual(b.client_email, '')
        self.assertFalse(b.marketing_opt_in)  # nadie queda suscrito sin pedirlo

    def test_casilla_de_promociones_se_guarda(self, _thread):
        r = self._reservar(marketing_opt_in=True, client_email='carlos@example.com')
        self.assertEqual(r.status_code, 201, r.content)
        self.assertTrue(Booking.objects.get(pk=r.json()['id']).marketing_opt_in)

    def test_sin_aceptar_datos_no_reserva(self, _thread):
        self.assertEqual(self._reservar(privacy_accepted=False).status_code, 400)

    # En tests DEBUG=False y el almacenamiento con manifiesto exige collectstatic;
    # para renderizar la página basta el almacenamiento simple.
    @override_settings(STORAGES={
        'default': {'BACKEND': 'django.core.files.storage.FileSystemStorage'},
        'staticfiles': {'BACKEND': 'django.contrib.staticfiles.storage.StaticFilesStorage'},
    })
    def test_pagina_de_reserva(self, _thread):
        r = self.client.get('/reservar/?servicio=7')
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, 'id="rsv-book"')
        self.assertContains(r, 'js/reserva.js')

    def test_enlace_viejo_con_servicio_llega_a_la_pagina(self, _thread):
        r = self.client.get('/booking/?servicio=7')
        self.assertEqual((r.status_code, r['Location']), (302, '/reservar/?servicio=7'))

    def test_enlaces_viejos_de_booking_llegan_a_la_pagina(self, _thread):
        for url in ('/booking/', '/booking', '/booking.html', '/reservar'):
            r = self.client.get(url)
            self.assertEqual((r.status_code, r['Location']), (302, '/reservar/'), url)


@mock.patch('threading.Thread')
class PrimeroLibreTests(TestCase):
    """"El primero libre" (nov-2026): reparte al barbero libre con MENOS citas
    ese día y respeta bloqueos, descansos y "horario a elección" también los
    días en que el local tiene horario especial (BlockedDate con horas)."""

    def setUp(self):
        shop = Barbershop.objects.create(name='Área 30 Test')
        self.barbers = []
        for order, name in enumerate(('Franko', 'Jesús', 'Santiago')):
            user = User.objects.create_user(f'b{order}_t', password='x')
            UserProfile.objects.create(user=user, role='barber', barbershop=shop)
            self.barbers.append(Barber.objects.create(
                user=user, barbershop=shop, display_name=name, display_order=order,
            ))
        self.franko, self.jesus, self.santiago = self.barbers
        self.service = Service.objects.create(
            name='Silver', slug='silver-pl', price=Decimal('30000'), duration_minutes=60,
        )
        self.day = _next_working_wednesday()

    def _book(self, barber, t, status='confirmed'):
        return Booking.objects.create(
            client_name='Otro', client_phone='3000000000', barber=barber, service=self.service,
            date=self.day, time=t, price=self.service.price, status=status,
            duration_minutes=barber.effective_duration_minutes(self.service),
        )

    def _any(self, t='11:00', barber_id='any'):
        return self.client.post('/api/bookings/', {
            'client_name': 'Carlos', 'client_phone': '300 123 4567',
            'service_id': self.service.id, 'barber_id': barber_id,
            'date': self.day.strftime('%Y-%m-%d'), 'time': t, 'privacy_accepted': True,
        }, content_type='application/json')

    def _availability(self, barber):
        return self.client.get(
            f'/api/barbers/{barber.id}/availability/?date={self.day:%Y-%m-%d}&service_id={self.service.id}'
        ).json()

    def test_asigna_al_que_tiene_menos_citas_ese_dia(self, _thread):
        self._book(self.franko, time(15, 0))
        self._book(self.franko, time(18, 0))
        self._book(self.jesus, time(16, 0))
        r = self._any()
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(r.json()['barber_name'], 'Santiago')

    def test_empate_va_por_el_orden_de_siempre(self, _thread):
        self.assertEqual(self._any().json()['barber_name'], 'Franko')

    def test_citas_canceladas_no_cuentan(self, _thread):
        self._book(self.franko, time(15, 0), status='cancelled')
        self._book(self.jesus, time(16, 0), status='completed')
        self._book(self.santiago, time(17, 0))
        self.assertEqual(self._any().json()['barber_name'], 'Franko')

    def test_nunca_asigna_al_bloqueado_aunque_tenga_menos_citas(self, _thread):
        self._book(self.jesus, time(15, 0))
        self._book(self.santiago, time(16, 0))
        BarberUnavailability.objects.create(
            barber=self.franko, date=self.day, start_time=time(0, 0), end_time=time(23, 59, 59),
        )
        self.assertEqual(self._any().json()['barber_name'], 'Jesús')

    def test_horario_especial_del_local_no_abre_a_quien_descansa(self, _thread):
        from apps.bookings.models import BlockedDate
        BlockedDate.objects.create(date=self.day, start_time=time(9, 0), end_time=time(14, 0))
        # Franko descansa los miércoles; Jesús está en "horario a elección" sin franja.
        self.franko.schedule = {k: v for k, v in self.franko.schedule.items() if k != 'wednesday'}
        self.franko.save()
        self.jesus.only_custom_hours = True
        self.jesus.save()

        self.assertTrue(self._availability(self.franko)['day_off'])
        self.assertTrue(self._availability(self.jesus)['day_off'])
        self.assertEqual(self._any().json()['barber_name'], 'Santiago')
        self.assertEqual(self._any(t='12:00', barber_id=self.franko.id).status_code, 409)
        self.assertEqual(self._any(t='12:00', barber_id=self.jesus.id).status_code, 409)

    def test_horario_especial_recorta_pero_no_amplia(self, _thread):
        from apps.bookings.models import BlockedDate
        BlockedDate.objects.create(date=self.day, start_time=time(9, 0), end_time=time(14, 0))
        slots = [s['time'] for s in self._availability(self.santiago)['slots'] if s['available']]
        # Su horario empieza a las 10:00 (el local abre a las 9 ese día) y el
        # servicio de 1h tiene que terminar antes de las 2:00 PM.
        self.assertEqual(slots[0], '10:00')
        self.assertEqual(slots[-1], '13:00')
        self.assertEqual(self._any(t='09:00').status_code, 400)


@mock.patch('threading.Thread')
@override_settings(SECURE_SSL_REDIRECT=False)
class SedesTests(TestCase):
    """Segunda sede (Cumaral, nov-2026): la sede vive en el barbero, "El primero
    libre" reparte solo dentro de la sede pedida y las citas de una sede sin
    caja son solo agenda: nunca generan venta ni comisión."""

    def setUp(self):
        shop = Barbershop.objects.create(name='Área 30 Test')

        def barber(username, name, sede, order, role='barber'):
            user = User.objects.create_user(username, password='x')
            UserProfile.objects.create(user=user, role=role, barbershop=shop)
            return Barber.objects.create(
                user=user, barbershop=shop, display_name=name, display_order=order, sede=sede,
            )

        self.jesus = barber('jesus_s', 'Jesús', 'restrepo', 0)
        self.santi = barber('santi_s', 'Santiago', 'restrepo', 1)
        self.cuma = barber('cuma_s', 'Andrés', 'cumaral', 2)
        self.admin = User.objects.create_user('socio_s', password='x')
        UserProfile.objects.create(user=self.admin, role='superadmin', barbershop=shop)
        self.service = Service.objects.create(
            name='Silver', slug='silver-sd', price=Decimal('30000'), duration_minutes=60,
        )
        self.day = _next_working_wednesday()

    def _post(self, **extra):
        body = {
            'client_name': 'Carlos', 'client_phone': '300 123 4567',
            'service_id': self.service.id, 'barber_id': 'any',
            'date': self.day.strftime('%Y-%m-%d'), 'time': '11:00', 'privacy_accepted': True,
        }
        body.update(extra)
        return self.client.post('/api/bookings/', body, content_type='application/json')

    def _svc_cumaral(self):
        """Un servicio de la carta de Cumaral (la sede de una cita es la de su servicio)."""
        return Service.objects.get_or_create(
            slug='cumaral-citas-t',
            defaults={'name': 'Corte Cumaral', 'price': Decimal('25000'), 'duration_minutes': 60, 'sede': 'cumaral'},
        )[0]

    def _cita(self, barber, t=time(15, 0), service=None, day=None):
        service = service or (self._svc_cumaral() if barber.sede == 'cumaral' else self.service)
        return Booking.objects.create(
            client_name='Otro', client_phone='3000000000', barber=barber, service=service,
            date=day or self.day, time=t, price=service.price, status='confirmed',
            duration_minutes=60,
        )

    def test_barbero_nuevo_queda_en_restrepo(self, _thread):
        user = User.objects.create_user('nuevo_s', password='x')
        b = Barber.objects.create(user=user, barbershop=Barbershop.objects.first(), display_name='Nuevo')
        self.assertEqual(b.sede, 'restrepo')
        self.assertTrue(b.uses_cashflow)
        self.assertFalse(self.cuma.uses_cashflow)

    def test_primero_libre_sin_sede_nunca_asigna_a_cumaral(self, _thread):
        # Los dos de Restrepo cargados; el de Cumaral, libre. Aun así no le toca.
        self._cita(self.jesus)
        self._cita(self.santi)
        r = self._post()
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(r.json()['sede'], 'restrepo')
        self.assertIn(r.json()['barber_name'], ('Jesús', 'Santiago'))

    def test_primero_libre_en_cumaral_asigna_solo_de_cumaral(self, _thread):
        corte = Service.objects.create(
            name='Corte base', slug='cumaral-corte-pl', price=Decimal('25000'),
            duration_minutes=60, sede='cumaral',
        )
        r = self._post(sede='cumaral', service_id=corte.id)
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(r.json()['barber_name'], 'Andrés')
        self.assertEqual(r.json()['sede_nombre'], 'Cumaral')
        # Ocupado el único de Cumaral, no "se pasa" a uno de Restrepo.
        self.assertEqual(
            self._post(sede='cumaral', service_id=corte.id, client_phone='3009998877').status_code, 400)

    def test_barberos_nativos_por_sede(self, _thread):
        solo = self.client.get('/api/barberos-nativos/').json()
        self.assertEqual({b['nombre'] for b in solo['barberos']}, {'Jesús', 'Santiago'})
        todas = self.client.get('/api/barberos-nativos/?sede=todas').json()
        self.assertEqual(len(todas['barberos']), 3)
        self.assertEqual([s['slug'] for s in todas['sedes']], ['restrepo', 'cumaral'])
        # Sin barberos activos en Cumaral, el sitio público no ofrece esa sede.
        self.cuma.is_available = False
        self.cuma.save()
        self.assertEqual(
            [s['slug'] for s in self.client.get('/api/barberos-nativos/?sede=todas').json()['sedes']],
            ['restrepo'],
        )

    def test_servicio_de_dama_no_se_ofrece_ni_se_reserva_en_cumaral(self, _thread):
        # Los servicios de dama son exclusivos de un barbero de Restrepo.
        dama = Service.objects.create(
            name='Servicio Silver Dama', slug='dama-sd', price=Decimal('35000'),
            duration_minutes=60, exclusive_barber=self.jesus,
        )
        rows = {s['id']: s for s in self.client.get('/api/servicios-nativos/').json()['servicios']}
        self.assertEqual(rows[dama.id]['exclusive_sede'], 'restrepo')
        self.assertIsNone(rows[self.service.id]['exclusive_sede'])
        # Ni con "El primero libre" de Cumaral ni eligiendo a su barbero.
        self.assertEqual(self._post(sede='cumaral', service_id=dama.id).status_code, 400)
        self.assertEqual(self._post(barber_id=self.cuma.id, service_id=dama.id).status_code, 409)
        self.assertEqual(Booking.objects.count(), 0)
        # En Restrepo sí.
        self.assertEqual(self._post(sede='restrepo', service_id=dama.id).status_code, 201)

    def test_cada_sede_tiene_su_carta(self, _thread):
        corte = Service.objects.create(
            name='Corte base', slug='cumaral-corte-base-t', price=Decimal('25000'),
            duration_minutes=60, sede='cumaral',
        )
        # Sin `sede`, solo la carta de Restrepo (inicio, páginas en caché).
        # (Las migraciones dejan además el servicio "Color", que es de Restrepo.)
        solo = self.client.get('/api/servicios-nativos/').json()['servicios']
        self.assertIn(self.service.id, [s['id'] for s in solo])
        self.assertEqual({s['sede'] for s in solo}, {'restrepo'})
        cuma = self.client.get('/api/servicios-nativos/?sede=cumaral').json()['servicios']
        self.assertEqual([(s['name'], s['sede']) for s in cuma], [('Corte base', 'cumaral')])
        todas = self.client.get('/api/servicios-nativos/?sede=todas').json()['servicios']
        self.assertEqual(len(todas), len(solo) + 1)

        # El servicio decide la sede: "El primero libre" va a un barbero de Cumaral
        # aunque el pedido no diga la sede, y nunca a uno de Restrepo.
        r = self._post(service_id=corte.id)
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(r.json()['barber_name'], 'Andrés')
        self.assertEqual(Booking.objects.get(pk=r.json()['id']).price, Decimal('25000'))
        # Servicio de una sede con barbero de la otra: se rechaza, en los dos sentidos.
        self.assertEqual(self._post(service_id=corte.id, barber_id=self.jesus.id, time='12:00').status_code, 409)
        self.assertEqual(self._post(service_id=self.service.id, barber_id=self.cuma.id, time='12:00').status_code, 409)
        self.assertEqual(self._post(service_id=self.service.id, sede='cumaral', time='12:00').status_code, 400)

        # En el panel la cita se puede pasar a otro barbero, pero su sede no cambia:
        # sigue siendo la de su servicio (y por eso se sigue cobrando en caja).
        bk = self._cita(self.jesus, time(16, 0))
        self.client.force_login(self.admin)
        r = self.client.patch(f'/api/admin/bookings/{bk.id}/', {'barber': self.cuma.id}, content_type='application/json')
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual((r.json()['sede'], r.json()['uses_cashflow'], r.json()['barber_fuera_de_sede']),
                         ('restrepo', True, True))
        # Al cambiarle el servicio por uno de Cumaral, la cita pasa a Cumaral.
        r = self.client.patch(f'/api/admin/bookings/{bk.id}/', {'service': corte.id}, content_type='application/json')
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual((r.json()['sede'], r.json()['uses_cashflow'], r.json()['barber_fuera_de_sede']),
                         ('cumaral', False, False))

    def test_la_carta_de_cumaral_esta_en_el_seed(self, _thread):
        # seed.py y seed_services desactivan lo que no esté en su lista oficial.
        from django.core.management import call_command
        call_command('seed_services', verbosity=0, stdout=open(__import__('os').devnull, 'w'))
        cuma = {s.name: int(s.price) for s in Service.objects.filter(sede='cumaral', is_active=True)}
        self.assertEqual(cuma, {'Cejas': 4000, 'Corte base': 25000, 'Corte solo tijera': 30000, 'Corte + barba': 32000})
        self.assertFalse(Service.objects.filter(sede='restrepo', name__in=cuma).exists())

    def test_cita_de_cumaral_no_se_puede_cobrar(self, _thread):
        from apps.cashflow.models import Commission, Sale
        bk = self._cita(self.cuma)
        self.client.force_login(self.admin)
        r = self.client.post(f'/api/admin/checkout/{bk.id}/', {}, content_type='application/json')
        self.assertEqual(r.status_code, 400, r.content)
        self.assertIn('Cumaral', r.json()['error'])
        self.assertEqual(Sale.objects.count(), 0)
        self.assertEqual(Commission.objects.count(), 0)
        bk.refresh_from_db()
        self.assertEqual(bk.status, 'confirmed')

    def test_cita_de_cumaral_se_cierra_como_atendida_sin_venta(self, _thread):
        from apps.cashflow.models import Commission, Sale
        bk = self._cita(self.cuma)
        self.client.force_login(self.cuma.user)   # el propio barbero de Cumaral
        r = self.client.post(f'/api/admin/bookings/{bk.id}/attend/', {}, content_type='application/json')
        self.assertEqual(r.status_code, 200, r.content)
        bk.refresh_from_db()
        self.assertEqual(bk.status, 'completed')
        self.assertIsNotNone(bk.completed_at)
        self.assertEqual(Sale.objects.count(), 0)
        self.assertEqual(Commission.objects.count(), 0)
        self.cuma.refresh_from_db()
        self.assertEqual(self.cuma.total_cuts, 1)

    def test_atendida_no_sirve_para_citas_de_restrepo_ni_ajenas(self, _thread):
        bk = self._cita(self.jesus)
        self.client.force_login(self.admin)
        r = self.client.post(f'/api/admin/bookings/{bk.id}/attend/', {}, content_type='application/json')
        self.assertEqual(r.status_code, 400, r.content)
        # Un barbero no puede cerrar la cita de otro.
        otra = self._cita(self.cuma)
        self.client.force_login(self.jesus.user)
        r = self.client.post(f'/api/admin/bookings/{otra.id}/attend/', {}, content_type='application/json')
        self.assertEqual(r.status_code, 403, r.content)

    def test_servicios_sin_cerrar_ignora_cumaral(self, _thread):
        from apps.cashflow.alerts import get_unclosed_bookings
        ayer = timezone.localdate() - timedelta(days=1)
        for barber in (self.jesus, self.cuma):
            self._cita(barber, time(10, 0), day=ayer)
        self.assertEqual([b.barber_id for b in get_unclosed_bookings()], [self.jesus.id])

    def test_panel_filtra_reservas_por_sede_y_sin_tope_de_barberos(self, _thread):
        self._cita(self.jesus)
        self._cita(self.cuma)
        self.client.force_login(self.admin)
        rows = self.client.get('/api/admin/bookings/?sede=cumaral').json()
        self.assertEqual([(r['barber_name'], r['uses_cashflow']) for r in rows], [('Andrés', False)])
        # Crear un barbero en Cumaral desde el panel.
        r = self.client.post('/api/admin/barbers/', {'display_name': 'Pipe', 'sede': 'cumaral'})
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(Barber.objects.get(display_name='Pipe').sede, 'cumaral')
        # Sin tope de barberos (dueño, 1-dic-2026; antes eran 8 por sede).
        for n in range(9):
            r = self.client.post('/api/admin/barbers/', {'display_name': f'Extra {n}', 'sede': 'cumaral'})
            self.assertEqual(r.status_code, 201, r.content)

    def test_registro_de_barberos_por_sede_desde_el_panel(self, _thread):
        """Cada barbero queda en la sede con que se registra; sin sede = Restrepo;
        editar otros datos no lo mueve de sede."""
        self.client.force_login(self.admin)
        r = self.client.post('/api/admin/barbers/', {'display_name': 'Cuma Nuevo', 'sede': 'cumaral', 'is_available': 'true'})
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual((r.json()['sede'], r.json()['uses_cashflow']), ('cumaral', False))
        r = self.client.post('/api/admin/barbers/', {'display_name': 'Res Nuevo', 'sede': 'restrepo', 'is_available': 'true'})
        self.assertEqual((r.json()['sede'], r.json()['uses_cashflow']), ('restrepo', True))
        r = self.client.post('/api/admin/barbers/', {'display_name': 'Sin Sede'})
        self.assertEqual(r.json()['sede'], 'restrepo')
        r = self.client.post('/api/admin/barbers/', {'display_name': 'Mala', 'sede': 'villavicencio'})
        self.assertEqual(r.status_code, 400, r.content)
        nuevo = Barber.objects.get(display_name='Cuma Nuevo')
        r = self.client.patch(f'/api/admin/barbers/{nuevo.id}/', {'phone': '3001112233'},
                              content_type='application/json')
        self.assertEqual(r.status_code, 200, r.content)
        nuevo.refresh_from_db()
        self.assertEqual(nuevo.sede, 'cumaral')
        # La reserva pública ve a cada uno solo en su sede.
        por_sede = lambda s: {b['nombre'] for b in self.client.get(f'/api/barberos-nativos/?sede={s}').json()['barberos']}
        self.assertIn('Cuma Nuevo', por_sede('cumaral'))
        self.assertNotIn('Cuma Nuevo', por_sede('restrepo'))
        self.assertIn('Res Nuevo', por_sede('restrepo'))
        self.assertNotIn('Res Nuevo', por_sede('cumaral'))

    def test_la_sede_base_se_cambia_y_las_citas_conservan_su_sede(self, _thread):
        """Cada cita guarda su sede: mover al barbero no reescribe su historia."""
        vieja = self._cita(self.jesus)
        self.client.force_login(self.admin)
        r = self.client.patch(f'/api/admin/barbers/{self.jesus.id}/', {'sede': 'cumaral'},
                              content_type='application/json')
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(r.json()['sede'], 'cumaral')
        # La cita que ya tenía en Restrepo queda marcada para llamar al cliente.
        self.assertEqual(r.json()['citas_fuera_de_sede'], 1)
        vieja.refresh_from_db()
        self.assertEqual((vieja.sede, vieja.uses_cashflow), ('restrepo', True))

    def test_un_frank_de_cumaral_no_es_el_frank_de_la_caja(self, _thread):
        from apps.cashflow.services import get_frank_barber
        shop = Barbershop.objects.first()
        otro = Barber.objects.create(
            user=User.objects.create_user('franklin_c', password='x'), barbershop=shop,
            display_name='Franklin', sede='cumaral')
        self.assertFalse(otro.is_frank)
        self.assertIsNone(get_frank_barber())
        frank = Barber.objects.create(
            user=User.objects.create_user('frank_r', password='x'), barbershop=shop,
            display_name='Frank', sede='restrepo')
        self.assertTrue(frank.is_frank)
        self.assertEqual(get_frank_barber(), frank)

    def test_pagos_vales_e_insumos_no_aplican_a_cumaral(self, _thread):
        from apps.cashflow.models import BarberAdvance, BarberPayment
        bk = self._cita(self.cuma)
        self.client.force_login(self.admin)
        for url, body in (
            (f'/api/admin/cashflow/barber-payments/{self.cuma.id}/pay/', {'payment_source': 'cash'}),
            (f'/api/admin/cashflow/barber-payments/{self.cuma.id}/advance/', {'amount': 10000, 'payment_source': 'cash'}),
            (f'/api/admin/inventory/consumables/{bk.id}/', {'items': [{'id': 1, 'qty': 1}]}),
        ):
            r = self.client.post(url, body, content_type='application/json')
            self.assertEqual(r.status_code, 400, (url, r.content))
            self.assertIn('Cumaral', r.json()['error'])
        self.assertFalse(BarberAdvance.objects.exists())
        self.assertFalse(BarberPayment.objects.exists())

    def test_clientes_gastado_no_suma_citas_de_cumaral(self, _thread):
        self._cita(self.jesus)
        self._cita(self.cuma)
        self.client.force_login(self.admin)
        fila = self.client.get('/api/admin/clients/').json()[0]
        self.assertEqual(fila['total_visits'], 2)
        self.assertEqual(Decimal(str(fila['total_spent'])), Decimal('30000'))


@mock.patch('threading.Thread')
class TrasladosSedeTests(TestCase):
    """Traslados (dic-2026): un barbero va a trabajar unos días a otra sede sin
    otro perfil. La sede de cada cita se guarda en la cita; la plata se decide
    por la sede de la CITA, no por la sede base del barbero."""

    def setUp(self):
        self.shop = Barbershop.objects.create(name='Área 30 Test')

        def barber(username, name, sede, order):
            user = User.objects.create_user(username, password='x')
            UserProfile.objects.create(user=user, role='barber', barbershop=self.shop)
            return Barber.objects.create(user=user, barbershop=self.shop, display_name=name,
                                         display_order=order, sede=sede)

        self.res = barber('res_tr', 'Rafa', 'restrepo', 0)
        self.cum = barber('cum_tr', 'Camilo', 'cumaral', 1)
        self.admin = User.objects.create_user('socio_tr', password='x')
        UserProfile.objects.create(user=self.admin, role='superadmin', barbershop=self.shop)
        self.silver = Service.objects.create(name='Silver', slug='silver-tr', price=Decimal('30000'), duration_minutes=60)
        self.corte = Service.objects.create(name='Corte base', slug='corte-tr', price=Decimal('25000'),
                                            duration_minutes=60, sede='cumaral')
        self.day = _next_working_wednesday()           # miércoles
        self.otro = self.day + timedelta(days=7)        # el miércoles siguiente

    def _traslado(self, barber, sede, desde=None, hasta=None, **extra):
        self.client.force_login(self.admin)
        body = {'sede': sede, 'date_from': (desde or self.day).isoformat(),
                'date_to': (hasta or self.day).isoformat()}
        body.update(extra)
        return self.client.post(f'/api/admin/barbers/{barber.id}/transfers/', body, content_type='application/json')

    def _reservar(self, service, barber='any', day=None, t='11:00', phone='3001234567'):
        self.client.logout()
        return self.client.post('/api/bookings/', {
            'client_name': 'Cliente', 'client_phone': phone, 'service_id': service.id,
            'barber_id': barber if barber == 'any' else barber.id,
            'date': (day or self.day).isoformat(), 'time': t, 'privacy_accepted': True,
        }, content_type='application/json')

    def _horas(self, barber, service, day=None):
        return self.client.get(f'/api/barbers/{barber.id}/availability/',
                               {'date': (day or self.day).isoformat(), 'service_id': service.id}).json()

    def test_el_traslado_cambia_la_sede_solo_esos_dias(self, _thread):
        r = self._traslado(self.cum, 'restrepo')
        self.assertEqual(r.status_code, 201, r.content)
        self.cum.refresh_from_db()
        self.cum._traslados_cache = None
        self.assertEqual(self.cum.sede, 'cumaral')                      # la base no cambia
        self.assertEqual(self.cum.sede_on(self.day), 'restrepo')
        self.assertEqual(self.cum.sede_on(self.otro), 'cumaral')        # y vuelve solo

    def test_dias_de_la_semana_y_rotacion(self, _thread):
        from apps.barbers.models import BarberTransfer
        lunes = self.day - timedelta(days=2)
        t = BarberTransfer(barber=self.cum, sede='restrepo', date_from=lunes,
                           date_to=lunes + timedelta(days=27), weekdays=[5, 6], every_weeks=2)
        fechas = t.dates()
        # Sábado y domingo de la semana 1 y de la semana 3; las semanas 2 y 4 no.
        self.assertEqual(fechas, [lunes + timedelta(days=d) for d in (5, 6, 19, 20)])

    def test_el_traslado_mas_reciente_manda(self, _thread):
        self._traslado(self.cum, 'restrepo', self.day, self.day + timedelta(days=13))
        self.cum._traslados_cache = None
        self.assertEqual(self.cum.sede_on(self.otro), 'restrepo')
        # "Ese día se queda en Cumaral", encima de la rotación.
        self._traslado(self.cum, 'cumaral', self.otro, self.otro)
        self.cum._traslados_cache = None
        self.assertEqual(self.cum.sede_on(self.otro), 'cumaral')
        self.assertEqual(self.cum.sede_on(self.day), 'restrepo')

    def test_la_web_lo_ofrece_en_la_sede_donde_esta_ese_dia(self, _thread):
        self._traslado(self.cum, 'restrepo')
        self.client.logout()
        # Trasladado a Restrepo: ese día tiene horas con servicios de Restrepo…
        self.assertTrue(any(x['available'] for x in self._horas(self.cum, self.silver)['slots']))
        # …y no en Cumaral, donde la respuesta dice dónde está.
        fuera = self._horas(self.cum, self.corte)
        self.assertEqual((fuera['day_off'], fuera['away'], fuera['away_sede_label']), (True, True, 'Restrepo'))
        # Otro día vuelve a Cumaral.
        self.assertTrue(self._horas(self.cum, self.silver, self.otro)['away'])
        self.assertFalse(self._horas(self.cum, self.corte, self.otro)['day_off'])
        # Sale en la lista de las dos sedes mientras el traslado esté vigente.
        nombres = lambda sede: {b['nombre'] for b in self.client.get(f'/api/barberos-nativos/?sede={sede}').json()['barberos']}
        self.assertEqual(nombres('restrepo'), {'Rafa', 'Camilo'})
        self.assertEqual(nombres('cumaral'), {'Camilo'})

    def test_reserva_con_el_barbero_trasladado(self, _thread):
        self._traslado(self.cum, 'restrepo')
        # Servicio de Restrepo con el barbero de Cumaral trasladado ese día: sí.
        r = self._reservar(self.silver, self.cum)
        self.assertEqual(r.status_code, 201, r.content)
        cita = Booking.objects.get(pk=r.json()['id'])
        self.assertEqual((cita.sede, cita.uses_cashflow, cita.barber_id), ('restrepo', True, self.cum.id))
        # Servicio de Cumaral con él ese día: no está allá (409), ni con la página vieja.
        self.assertEqual(self._reservar(self.corte, self.cum, t='15:00').status_code, 409)
        # El día que no hay traslado, al revés.
        self.assertEqual(self._reservar(self.silver, self.cum, self.otro).status_code, 409)
        self.assertEqual(self._reservar(self.corte, self.cum, self.otro).status_code, 201)

    def test_primero_libre_reparte_entre_los_que_estan_en_la_sede_ese_dia(self, _thread):
        self._traslado(self.cum, 'restrepo')
        # Cumaral se queda sin barberos ese día: "El primero libre" no asigna a nadie.
        self.assertEqual(self._reservar(self.corte).status_code, 400)
        # En Restrepo ese día hay dos: Rafa ocupado → le toca a Camilo.
        Booking.objects.create(client_name='X', client_phone='1', barber=self.res, service=self.silver,
                               date=self.day, time=time(11, 0), price=30000, status='confirmed', duration_minutes=60)
        r = self._reservar(self.silver)
        self.assertEqual((r.status_code, r.json().get('barber_name')), (201, 'Camilo'))

    def test_la_cita_del_trasladado_se_cobra_en_restrepo_y_la_de_cumaral_no(self, _thread):
        from apps.cashflow.models import Commission, Sale
        self._traslado(self.cum, 'restrepo')
        en_restrepo = Booking.objects.get(pk=self._reservar(self.silver, self.cum).json()['id'])
        en_cumaral = Booking.objects.get(pk=self._reservar(self.corte, self.cum, self.otro).json()['id'])
        self.client.force_login(self.admin)
        r = self.client.post(f'/api/admin/checkout/{en_restrepo.id}/', {}, content_type='application/json')
        self.assertIn(r.status_code, (200, 201), r.content)
        self.assertEqual(Sale.objects.filter(booking=en_restrepo, barber=self.cum).count(), 1)
        self.assertEqual(Commission.objects.filter(barber=self.cum).count(), 1)
        # La de Cumaral sigue siendo solo agenda aunque el barbero ya tenga ventas.
        r = self.client.post(f'/api/admin/checkout/{en_cumaral.id}/', {}, content_type='application/json')
        self.assertEqual(r.status_code, 400, r.content)
        self.assertEqual(Sale.objects.count(), 1)
        r = self.client.post(f'/api/admin/bookings/{en_cumaral.id}/attend/', {}, content_type='application/json')
        self.assertEqual(r.status_code, 200, r.content)
        # Como ya trabaja en una sede con caja, ahora sí se le puede liquidar.
        self.cum._traslados_cache = None
        self.assertTrue(Barber.objects.get(pk=self.cum.pk).uses_cashflow)

    def test_las_cifras_de_caja_van_por_la_sede_de_la_cita(self, _thread):
        from apps.cashflow.alerts import get_unclosed_bookings
        ayer = timezone.localdate() - timedelta(days=1)
        # El barbero de Cumaral estuvo ayer en Restrepo y dejó una cita sin cobrar.
        self._traslado(self.cum, 'restrepo', ayer, timezone.localdate())
        sin_cobrar = Booking.objects.create(client_name='A', client_phone='3000000001', barber=self.cum,
                                            service=self.silver, date=ayer, time=time(10, 0), price=30000,
                                            status='confirmed', duration_minutes=60)
        # Y el de Restrepo estuvo en Cumaral: esa cita no se cobra.
        Booking.objects.create(client_name='A', client_phone='3000000001', barber=self.res,
                               service=self.corte, date=ayer, time=time(10, 0), price=25000,
                               status='confirmed', duration_minutes=60)
        self.assertEqual([b.id for b in get_unclosed_bookings()], [sin_cobrar.id])
        self.client.force_login(self.admin)
        fila = self.client.get('/api/admin/clients/').json()[0]
        self.assertEqual((fila['total_visits'], Decimal(str(fila['total_spent']))), (2, Decimal('30000')))
        rows = self.client.get('/api/admin/bookings/?sede=cumaral').json()
        self.assertEqual([(r['barber_name'], r['sede']) for r in rows], [('Rafa', 'cumaral')])

    def test_el_traslado_avisa_las_citas_que_quedan_en_la_otra_sede(self, _thread):
        cita = Booking.objects.get(pk=self._reservar(self.corte, self.cum).json()['id'])
        r = self._traslado(self.cum, 'restrepo')
        self.assertEqual(r.status_code, 201, r.content)
        # No se cancela ni se mueve: se lista para llamar al cliente.
        self.assertEqual([c['id'] for c in r.json()['conflicts']], [cita.id])
        cita.refresh_from_db()
        self.assertEqual((cita.status, cita.sede), ('pending', 'cumaral'))
        self.assertTrue(cita.barber_fuera_de_sede)
        # Al quitar el traslado vuelve a su sede base y la cita deja de estar en conflicto.
        tid = r.json()['transfers'][0]['id']
        r = self.client.delete(f'/api/admin/barbers/{self.cum.id}/transfers/{tid}/')
        self.assertEqual((r.status_code, r.json()['conflicts'], r.json()['transfers']), (200, [], []))

    def test_validaciones_y_permisos_del_traslado(self, _thread):
        hoy = timezone.localdate()
        casos = [
            {'sede': 'villavo'},
            {'sede': 'restrepo', 'date_from': 'ayer'},
            {'sede': 'restrepo', 'date_from': (self.day + timedelta(days=3)).isoformat(), 'date_to': self.day.isoformat()},
            {'sede': 'restrepo', 'date_from': (hoy - timedelta(days=9)).isoformat(), 'date_to': (hoy - timedelta(days=2)).isoformat()},
            {'sede': 'restrepo', 'date_to': (self.day + timedelta(days=400)).isoformat()},
            {'sede': 'restrepo', 'weekdays': [0]},          # el rango es un miércoles: no cae en lunes
            {'sede': 'restrepo', 'every_weeks': 3},
        ]
        for caso in casos:
            sede = caso.pop('sede')
            r = self._traslado(self.cum, sede, **{k: v for k, v in caso.items() if k not in ('date_from', 'date_to')}) \
                if not ({'date_from', 'date_to'} & set(caso)) else self.client.post(
                    f'/api/admin/barbers/{self.cum.id}/transfers/',
                    {'sede': sede, 'date_from': caso.get('date_from', self.day.isoformat()),
                     'date_to': caso.get('date_to', self.day.isoformat())}, content_type='application/json')
            self.assertEqual(r.status_code, 400, (caso, r.content))
            self.assertIn('error', r.json())
        # El barbero no programa traslados (ni los suyos).
        self.client.force_login(self.cum.user)
        r = self.client.post(f'/api/admin/barbers/{self.cum.id}/transfers/',
                             {'sede': 'restrepo', 'date_from': self.day.isoformat(), 'date_to': self.day.isoformat()},
                             content_type='application/json')
        self.assertEqual(r.status_code, 403, r.content)
        self.assertEqual(self.client.get(f'/api/admin/barbers/{self.cum.id}/transfers/').status_code, 403)

    def test_la_agenda_dice_donde_atiende_cada_dia(self, _thread):
        self._traslado(self.cum, 'restrepo')
        self.client.force_login(self.cum.user)
        data = self.client.get('/api/admin/my-agenda/', {'start': self.day.isoformat(), 'end': self.otro.isoformat()}).json()
        por_dia = {d['date']: (d['sede'], d['away']) for d in data['days']}
        self.assertEqual(por_dia[self.day.isoformat()], ('restrepo', True))
        self.assertEqual(por_dia[self.otro.isoformat()], ('cumaral', False))
        self.assertTrue(data['barber']['has_transfers'])
        self.assertTrue(data['barber']['uses_cashflow'])

    def test_el_walk_in_del_panel_no_se_bloquea_por_sede(self, _thread):
        # Camilo (Cumaral) está hoy en Restrepo sin que nadie haya programado el traslado.
        self.client.force_login(self.admin)
        r = self.client.post('/api/admin/bookings/walk-in/', {
            'client_name': 'Presencial', 'service_id': self.silver.id, 'barber_id': self.cum.id,
            'date': self.day.isoformat(), 'time': '11:00',
        }, content_type='application/json')
        self.assertEqual(r.status_code, 201, r.content)
        cita = Booking.objects.get(pk=r.json()['id'])
        self.assertEqual((cita.sede, cita.uses_cashflow), ('restrepo', True))   # la del servicio

    def test_citas_viejas_sin_sede_guardada_la_toman_de_su_servicio(self, _thread):
        cita = Booking.objects.create(client_name='V', client_phone='1', barber=self.res, service=self.corte,
                                      date=self.day, time=time(9, 0), price=25000, duration_minutes=60)
        self.assertEqual(cita.sede, 'cumaral')
        sin_servicio = Booking.objects.create(client_name='V', client_phone='1', barber=self.cum, service=None,
                                              date=self.day, time=time(9, 0), price=0, duration_minutes=60)
        self.assertEqual(sin_servicio.sede, 'cumaral')
