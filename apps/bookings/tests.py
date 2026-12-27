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

    def test_agenda_estima_con_la_comision_por_servicio(self, _thread):
        """Spec 006: el "Ganas" estimado de un Color de Frank usa su 60 %."""
        from apps.barbers.models import BarberServiceCommission
        color = Service.objects.create(name='Color', slug='color-ag', price=Decimal('0'))
        BarberServiceCommission.objects.create(
            barber=self.frank, service=color, percentage=Decimal('60'))
        Barber.objects.filter(pk=self.frank.pk).update(commission_percentage=Decimal('50'))
        Booking.objects.create(
            client_name='Ana', client_phone='3009998877', barber=self.frank,
            service=color, date=self.day, time=time(10, 0),
            duration_minutes=120, price=Decimal('200000'), status='confirmed',
        )
        Booking.objects.create(
            client_name='Luis', client_phone='3001112233', barber=self.frank,
            service=self.service, date=self.day, time=time(13, 0),
            duration_minutes=120, price=Decimal('30000'), status='confirmed',
        )
        self.client.force_login(self.frank_user)
        ds = self.day.strftime('%Y-%m-%d')
        day = self.client.get(f'/api/admin/my-agenda/?start={ds}&end={ds}').json()['days'][0]
        estimados = {b['client_name']: b['earn_estimate'] for b in day['bookings']}
        self.assertEqual(estimados, {'Ana': 120000, 'Luis': 15000})
        self.assertEqual(day['totals']['to_earn'], 135000)
        # El modal de cobro recibe la excepción para el texto de la mano de obra.
        reglas = {b['client_name']: b['commission_rule']
                  for b in self.client.get('/api/admin/bookings/').json()}
        self.assertEqual(reglas, {'Ana': {'percentage': 60.0, 'service_name': 'Color'},
                                  'Luis': None})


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

    def test_la_respuesta_trae_la_duracion_real_para_el_calendario(self, _thread):
        # "Agregar a mi calendario" usa esta duración: con Frank son 2 h aunque
        # el servicio diga 60 min (antes el calendario anotaba 1 h).
        r = self._any(t='10:00', barber_id=self.franko.id)
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(r.json()['duration_minutes'], 120)
        r = self._any(t='15:00', barber_id=self.jesus.id)
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(r.json()['duration_minutes'], 60)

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
class UnaSolaSedeTests(TestCase):
    """Cumaral no se abrió (dic-2026) y se quitó todo lo de sedes. Lo que no era
    de sedes y se probaba junto con ellas sigue aquí: sin tope de barberos, Frank,
    servicios sin cerrar y clientes. Y nada viejo que mande `sede` rompe."""

    def setUp(self):
        shop = Barbershop.objects.create(name='Área 30 Test')

        def barber(username, name, order):
            user = User.objects.create_user(username, password='x')
            UserProfile.objects.create(user=user, role='barber', barbershop=shop)
            return Barber.objects.create(user=user, barbershop=shop, display_name=name, display_order=order)

        self.frank = barber('frank_u', 'Franko', 0)
        self.santi = barber('santi_u', 'Santiago', 1)
        self.admin = User.objects.create_user('socio_u', password='x')
        UserProfile.objects.create(user=self.admin, role='superadmin', barbershop=shop)
        self.service = Service.objects.create(
            name='Silver', slug='silver-us', price=Decimal('30000'), duration_minutes=60,
        )
        self.day = _next_working_wednesday()

    def _cita(self, barber, day, t=time(10, 0), phone='3000000000'):
        return Booking.objects.create(
            client_name='Ana', client_phone=phone, barber=barber, service=self.service,
            date=day, time=t, price=self.service.price, status='confirmed', duration_minutes=60,
        )

    def test_sin_tope_de_barberos(self, _thread):
        self.client.force_login(self.admin)
        for n in range(10):
            r = self.client.post('/api/admin/barbers/', {'display_name': f'Extra {n}'})
            self.assertEqual(r.status_code, 201, r.content)

    def test_frank_se_reconoce_por_el_nombre(self, _thread):
        from apps.cashflow.services import get_frank_barber
        self.assertTrue(self.frank.is_frank)
        self.assertFalse(self.santi.is_frank)
        self.assertEqual(get_frank_barber(), self.frank)
        self.assertEqual(self.frank.effective_duration_minutes(self.service), 120)

    def test_servicios_sin_cerrar_incluye_las_citas_de_ayer(self, _thread):
        from apps.cashflow.alerts import get_unclosed_bookings
        ayer = timezone.localdate() - timedelta(days=1)
        cita = self._cita(self.santi, ayer)
        self.assertIn(cita.id, [b.id for b in get_unclosed_bookings()])

    def test_clientes_cuenta_visitas_y_gastado(self, _thread):
        self._cita(self.santi, self.day, time(10, 0), phone='3001112233')
        self._cita(self.frank, self.day, time(15, 0), phone='3001112233')
        self.client.force_login(self.admin)
        fila = self.client.get('/api/admin/clients/').json()[0]
        self.assertEqual(fila['total_visits'], 2)
        self.assertEqual(Decimal(str(fila['total_spent'])), Decimal('60000'))

    def test_una_pagina_vieja_que_manda_sede_no_rompe(self, _thread):
        # Navegador con la página en caché: sigue mandando ?sede= y `sede`.
        self.assertEqual(set(self.client.get('/api/barberos-nativos/?sede=cumaral').json()), {'barberos'})
        servicios = self.client.get('/api/servicios-nativos/?sede=cumaral').json()['servicios']
        self.assertIn(self.service.id, [s['id'] for s in servicios])
        r = self.client.post('/api/bookings/', {
            'client_name': 'Carlos', 'client_phone': '300 123 4567', 'service_id': self.service.id,
            'barber_id': 'any', 'sede': 'cumaral', 'date': self.day.strftime('%Y-%m-%d'),
            'time': '11:00', 'privacy_accepted': True,
        }, content_type='application/json')
        self.assertEqual(r.status_code, 201, r.content)
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get('/api/admin/bookings/?sede=cumaral').status_code, 200)
        r = self.client.post('/api/admin/barbers/', {'display_name': 'Pipe', 'sede': 'cumaral'})
        self.assertEqual(r.status_code, 201, r.content)
        # Lo de Cumaral ya no existe.
        bk = Booking.objects.get(client_name='Carlos')
        self.assertEqual(self.client.post(f'/api/admin/bookings/{bk.id}/attend/').status_code, 404)
        self.assertEqual(self.client.get(f'/api/admin/barbers/{self.santi.id}/transfers/').status_code, 404)


@mock.patch('threading.Thread')
@override_settings(SECURE_SSL_REDIRECT=False)
class MismaSillaTests(TestCase):
    """Spec 005 (CA-07, CA-08, CA-09): Cristian del local y su perfil
    independiente son la misma persona en la misma silla. Una cita de uno ocupa
    la hora del otro, y Cristian del local ya no recibe citas nuevas; sus citas
    viejas se siguen cobrando en la caja del local con su comisión."""

    def setUp(self):
        from apps.independientes.escenario_pruebas import EscenarioIndependiente, MARCADORES
        self.esc = EscenarioIndependiente()
        self.esc.client = self.client
        self.esc.armar_escenario(con_contabilidad=False)
        self.marcadores = MARCADORES
        self.dia = self.esc.dia.strftime('%Y-%m-%d')

    def _publica(self, barber_id, t):
        return self.client.post('/api/bookings/', {
            'client_name': 'Nuevo', 'client_phone': '3005550000',
            'service_id': self.esc.servicio.id, 'barber_id': barber_id,
            'date': self.dia, 'time': t, 'privacy_accepted': True,
        }, content_type='application/json')

    def _walkin(self, user, barber_id, t, **extra):
        self.client.force_login(user)
        return self.client.post('/api/admin/bookings/walk-in/', {
            'client_name': 'Walk', 'service_id': self.esc.servicio.id,
            'barber_id': barber_id, 'date': self.dia, 'time': t, **extra,
        }, content_type='application/json')

    def _sin_datos_de_la_otra(self, r):
        texto = r.content.decode()
        self.assertNotIn('Cliente Local', texto)
        for m in self.marcadores:
            self.assertNotIn(m, texto)

    # ── CA-07: una persona, una silla ─────────────────────────────
    def test_cruce_disponibilidad_de_indep_no_ofrece_la_hora_de_cristian_local(self, _t):
        r = self.client.get(f'/api/barbers/{self.esc.indep.id}/availability/'
                            f'?date={self.dia}&service_id={self.esc.servicio.id}')
        self.assertEqual(r.status_code, 200)
        libres = [s['time'] for s in r.json()['slots'] if s.get('available')]
        self.assertNotIn('10:00', libres)   # cita de CristianLocal a las 10
        self.assertNotIn('15:00', libres)   # la suya de las 15
        self.assertIn('12:00', libres)

    def test_cruce_disponibilidad_de_cristian_local_tampoco(self, _t):
        r = self.client.get(f'/api/barbers/{self.esc.cristian_local.id}/availability/'
                            f'?date={self.dia}&service_id={self.esc.servicio.id}')
        if r.status_code == 200 and r.json().get('slots'):
            libres = [s['time'] for s in r.json()['slots'] if s.get('available')]
            self.assertNotIn('15:00', libres)

    def test_cruce_reserva_web_para_indep_encima_de_cristian_local(self, _t):
        r = self._publica(self.esc.indep.id, '10:30')
        self.assertEqual(r.status_code, 409, r.content)
        self._sin_datos_de_la_otra(r)
        self.assertFalse(Booking.objects.filter(client_name='Nuevo').exists())

    def test_cruce_walkin_del_dueno(self, _t):
        r = self._walkin(self.esc.indep_user, 'any', '10:00', force=True)
        self.assertEqual(r.status_code, 409, r.content)
        self._sin_datos_de_la_otra(r)

    def test_cruce_walkin_de_soporte(self, _t):
        r = self._walkin(self.esc.soporte, self.esc.indep.id, '10:00', force=True)
        self.assertEqual(r.status_code, 409, r.content)
        self._sin_datos_de_la_otra(r)

    def test_walkin_del_dueno_en_hora_libre_si_entra(self, _t):
        r = self._walkin(self.esc.indep_user, 'any', '12:00')
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(Booking.objects.get(client_name='Walk').barber_id, self.esc.indep.id)

    def test_cruce_reagendar_cita_de_cristian_local_sobre_la_de_indep(self, _t):
        self.client.force_login(self.esc.frank_user)
        r = self.client.post(f'/api/admin/bookings/{self.esc.cita_local.id}/reschedule/',
                             {'date': self.dia, 'time': '15:00'}, content_type='application/json')
        self.assertEqual(r.status_code, 409, r.content)
        self._sin_datos_de_la_otra(r)
        self.esc.cita_local.refresh_from_db()
        self.assertEqual(self.esc.cita_local.time, time(10, 0))

    def test_cruce_editar_hora_desde_el_detalle(self, _t):
        self.client.force_login(self.esc.frank_user)
        r = self.client.patch(f'/api/admin/bookings/{self.esc.cita_local.id}/',
                              {'time': '15:30'}, content_type='application/json')
        self.assertIn(r.status_code, (400, 409), r.content)
        self._sin_datos_de_la_otra(r)

    def test_cruce_clean_del_modelo(self, _t):
        from django.core.exceptions import ValidationError
        cita = Booking(
            client_name='Otro', client_phone='3000000001', barber=self.esc.indep,
            service=self.esc.servicio, date=self.esc.dia, time=time(10, 30),
            duration_minutes=60, price=Decimal('40000'), status='confirmed')
        with self.assertRaises(ValidationError):
            cita.clean()

    def test_otro_barbero_no_se_cruza(self, _t):
        r = self._publica(self.esc.santiago.id, '10:00')
        self.assertEqual(r.status_code, 201, r.content)

    # ── CA-08: Cristian del local no recibe citas nuevas ──────────
    def test_cristian_local_no_recibe_web_por_nombre(self, _t):
        r = self._publica(self.esc.cristian_local.id, '12:00')
        self.assertEqual(r.status_code, 400, r.content)

    def test_cristian_local_no_recibe_por_cualquiera(self, _t):
        for t in ('09:00', '12:00', '16:00', '17:00'):
            r = self._publica('any', t)
            if r.status_code == 201:
                self.assertNotEqual(r.json()['barber_name'], 'Cristian')
        self.assertFalse(Booking.objects.filter(
            barber=self.esc.cristian_local, client_name='Nuevo').exists())

    def test_cristian_local_no_recibe_walkin_de_cristian_admin(self, _t):
        r = self._walkin(self.esc.cristian_admin, self.esc.cristian_local.id, '12:00', force=True)
        self.assertEqual(r.status_code, 400, r.content)
        self.assertFalse(Booking.objects.filter(client_name='Walk').exists())

    def test_cristian_local_no_recibe_servicio_manual(self, _t):
        self.client.force_login(self.esc.frank_user)
        r = self.client.post('/admin-panel/manual-service/', {
            'client_name': 'Manual', 'date': self.dia, 'time': '12:00',
            'barber_id': self.esc.cristian_local.id, 'service_name': 'Trabajo',
        }, content_type='application/json')
        self.assertEqual(r.status_code, 400, r.content)
        r = self.client.post('/admin-panel/manual-service/', {
            'client_name': 'Manual', 'date': self.dia, 'time': '12:00',
            'barber_id': self.esc.indep.id, 'service_name': 'Trabajo',
        }, content_type='application/json')
        self.assertEqual(r.status_code, 400, r.content)
        self.assertFalse(Booking.objects.filter(client_name='Manual').exists())

    def test_cristian_local_no_recibe_desde_el_detalle(self, _t):
        cita = Booking.objects.create(
            client_name='De Santi', client_phone='3001231234', barber=self.esc.santiago,
            service=self.esc.servicio, date=self.esc.dia, time=time(12, 0),
            duration_minutes=60, price=Decimal('40000'), status='confirmed')
        self.client.force_login(self.esc.frank_user)
        for destino in (self.esc.cristian_local.id, self.esc.indep.id):
            r = self.client.patch(f'/api/admin/bookings/{cita.id}/', {'barber': destino},
                                  content_type='application/json')
            self.assertEqual(r.status_code, 400, r.content)
        cita.refresh_from_db()
        self.assertEqual(cita.barber_id, self.esc.santiago.id)

    # ── CA-09: sus citas viejas siguen en la caja del local ───────
    def test_cobro_cita_vieja_con_comision(self, _t):
        from apps.cashflow.models import Commission, PaymentMethod, Sale
        efectivo, _ = PaymentMethod.objects.get_or_create(slug='efectivo', defaults={'name': 'Efectivo'})
        self.client.force_login(self.esc.frank_user)
        r = self.client.post(f'/api/admin/checkout/{self.esc.cita_local.id}/', {
            'payment_method_id': efectivo.id,
        }, content_type='application/json')
        self.assertEqual(r.status_code, 200, r.content)
        venta = Sale.objects.get(booking=self.esc.cita_local)
        self.assertEqual(venta.barber_id, self.esc.cristian_local.id)
        self.assertEqual(venta.final_price, Decimal('40000'))
        comision = Commission.objects.get(sale=venta)
        self.assertEqual(comision.percentage, Decimal('50'))

    def test_cita_vieja_se_reagenda_y_se_cancela(self, _t):
        self.client.force_login(self.esc.frank_user)
        r = self.client.post(f'/api/admin/bookings/{self.esc.cita_local.id}/reschedule/',
                             {'date': self.dia, 'time': '12:00'}, content_type='application/json')
        self.assertEqual(r.status_code, 200, r.content)
        r = self.client.patch(f'/api/admin/bookings/{self.esc.cita_local.id}/',
                              {'status': 'cancelled'}, content_type='application/json')
        self.assertEqual(r.status_code, 200, r.content)
        self.esc.cita_local.refresh_from_db()
        self.assertEqual((self.esc.cita_local.status, self.esc.cita_local.time),
                         ('cancelled', time(12, 0)))


# ─── Spec 005: agenda del perfil independiente ─────────────────────────────────

LOCAL_INBOX = 'localarea30barberclub@gmail.com'


@override_settings(SECURE_SSL_REDIRECT=False)
class AgendaIndependienteTests(TestCase):
    """Spec 005 (CA-03, CA-10, CA-19, CA-20, CA-21, CA-22): quién maneja las
    citas del independiente, que no aparezca en el panel del local y que sus
    reservas y cancelaciones no avisen al buzón del local ni a la bitácora."""

    def setUp(self):
        from apps.independientes.escenario_pruebas import EscenarioIndependiente, HiloEnLinea
        self.esc = EscenarioIndependiente()
        self.esc.client = self.client
        self.esc.armar_escenario(con_contabilidad=False)
        hilos = mock.patch('threading.Thread', HiloEnLinea)
        hilos.start()
        self.addCleanup(hilos.stop)

    # ── correos ──
    def _reserva_web(self, barber_id, hora='12:00', email='cliente@example.com'):
        self.client.logout()
        return self.client.post('/api/bookings/', {
            'client_name': 'Cliente Web', 'client_phone': '3005556677', 'client_email': email,
            'service_id': self.esc.servicio.pk, 'barber_id': barber_id,
            'date': self.esc.dia.isoformat(), 'time': hora, 'privacy_accepted': True,
        }, content_type='application/json')

    def test_correos_reserva_web_con_indep_solo_al_cliente(self):
        from django.core import mail
        r = self._reserva_web(self.esc.indep.pk)
        self.assertEqual(r.status_code, 201, r.content)
        destinos = [d for m in mail.outbox for d in m.to]
        self.assertIn('cliente@example.com', destinos)
        self.assertNotIn(LOCAL_INBOX, destinos)
        self.assertEqual(destinos, ['cliente@example.com'])
        from apps.independientes.models import EventoIndependiente
        self.assertTrue(EventoIndependiente.objects.filter(
            barber=self.esc.indep, accion='cita_creada', objeto_id=r.json()['id']).exists())

    def test_correos_reserva_web_del_local_si_avisa_al_buzon(self):
        from django.core import mail
        r = self._reserva_web(self.esc.santiago.pk)
        self.assertEqual(r.status_code, 201, r.content)
        self.assertIn(LOCAL_INBOX, [d for m in mail.outbox for d in m.to])

    def test_correos_cancelacion_del_cliente_queda_privada(self):
        from django.core import mail
        from django.core.signing import Signer
        from apps.analytics.models import AuditLog
        from apps.independientes.models import EventoIndependiente
        r = self._reserva_web(self.esc.indep.pk)
        cita = Booking.objects.get(pk=r.json()['id'])
        mail.outbox.clear()
        logs_antes = AuditLog.objects.count()
        r = self.client.post(f'/reserva/{Signer().sign(cita.pk)}/', {'action': 'cancel'})
        self.assertIn(r.status_code, (200, 302))
        cita.refresh_from_db()
        self.assertEqual(cita.status, 'cancelled')
        self.assertEqual(AuditLog.objects.count(), logs_antes)
        self.assertNotIn(LOCAL_INBOX, [d for m in mail.outbox for d in m.to])
        ev = EventoIndependiente.objects.get(accion='cita_cancelada', objeto_id=cita.pk)
        self.assertEqual(ev.datos.get('por'), 'cliente')

    # ── quién maneja la cita ──
    def test_quien_maneja_el_local_recibe_404(self):
        cita = self.esc.cita_indep
        for user in (self.esc.camilo, self.esc.cristian_admin, self.esc.frank_user,
                     self.esc.admin_user, self.esc.santiago_user, self.esc.soporte_tecnico):
            self.client.force_login(user)
            self.assertEqual(self.client.get(f'/api/admin/bookings/{cita.pk}/').status_code, 404, user)
            r = self.client.patch(f'/api/admin/bookings/{cita.pk}/', {'status': 'cancelled'},
                                  content_type='application/json')
            self.assertIn(r.status_code, (403, 404), user)
            r = self.client.post(f'/api/admin/bookings/{cita.pk}/reschedule/', {
                'date': self.esc.dia.isoformat(), 'time': '16:00'}, content_type='application/json')
            self.assertIn(r.status_code, (403, 404), user)
        cita.refresh_from_db()
        self.assertEqual((cita.status, cita.time), ('confirmed', time(15, 0)))
        # Walk-in a nombre del independiente: 404 para los administradores del local.
        for user in (self.esc.camilo, self.esc.frank_user, self.esc.admin_user):
            self.client.force_login(user)
            r = self.client.post('/api/admin/bookings/walk-in/', {
                'service_id': self.esc.servicio.pk, 'barber_id': self.esc.indep.pk,
                'date': self.esc.dia.isoformat(), 'time': '17:00', 'client_name': 'X'},
                content_type='application/json')
            self.assertEqual(r.status_code, 404, (user, r.content))

    def test_quien_maneja_el_dueno_y_soporte_si(self):
        from apps.independientes.models import EventoIndependiente
        cita = self.esc.cita_indep
        self.client.force_login(self.esc.indep_user)
        self.assertEqual(self.client.get(f'/api/admin/bookings/{cita.pk}/').status_code, 200)
        r = self.client.post(f'/api/admin/bookings/{cita.pk}/reschedule/', {
            'date': self.esc.dia.isoformat(), 'time': '16:00'}, content_type='application/json')
        self.assertEqual(r.status_code, 200, r.content)
        self.client.force_login(self.esc.soporte)
        self.assertEqual(self.client.get(f'/api/admin/bookings/{cita.pk}/').status_code, 200)
        r = self.client.patch(f'/api/admin/bookings/{cita.pk}/', {'notes': 'nota de soporte'},
                              content_type='application/json')
        self.assertEqual(r.status_code, 200, r.content)
        r = self.client.post('/api/admin/bookings/walk-in/', {
            'service_id': self.esc.servicio.pk, 'barber_id': self.esc.indep.pk,
            'date': self.esc.dia.isoformat(), 'time': '18:00', 'client_name': 'Por soporte'},
            content_type='application/json')
        self.assertEqual(r.status_code, 201, r.content)
        self.assertTrue(EventoIndependiente.objects.filter(
            accion='cita_creada_por_soporte', objeto_id=r.json()['id'], user=self.esc.soporte).exists())
        self.assertTrue(EventoIndependiente.objects.filter(accion='cita_reagendada', objeto_id=cita.pk).exists())
        self.assertTrue(EventoIndependiente.objects.filter(accion='cita_editada', objeto_id=cita.pk).exists())

    def test_dueno_no_cobra_ni_borra_desde_reservas(self):
        cita = self.esc.cita_indep
        self.client.force_login(self.esc.indep_user)
        r = self.client.patch(f'/api/admin/bookings/{cita.pk}/', {'status': 'completed'},
                              content_type='application/json')
        self.assertEqual(r.status_code, 400)
        r = self.client.patch(f'/api/admin/bookings/{cita.pk}/', {'price': 1000},
                              content_type='application/json')
        self.assertEqual(r.status_code, 400)
        r = self.client.patch(f'/api/admin/bookings/{cita.pk}/', {'barber': self.esc.frank.pk},
                              content_type='application/json')
        self.assertEqual(r.status_code, 400)
        self.assertEqual(self.client.delete(f'/api/admin/bookings/{cita.pk}/').status_code, 403)
        cita.refresh_from_db()
        self.assertEqual((cita.status, cita.barber_id), ('confirmed', self.esc.indep.pk))

    def test_dueno_reagenda_encima_de_su_cita_vieja_del_local_409(self):
        """La silla es una sola: no puede mover su cita privada encima de la
        cita vieja de CristianLocal (10:00)."""
        self.client.force_login(self.esc.indep_user)
        r = self.client.patch(f'/api/admin/bookings/{self.esc.cita_indep.pk}/', {'time': '10:30'},
                              content_type='application/json')
        self.assertEqual(r.status_code, 409, r.content)

    # ── no aparece en el panel del local ──
    def test_indep_no_aparece_en_el_panel_del_local(self):
        indep = self.esc.indep
        for user in (self.esc.camilo, self.esc.frank_user, self.esc.admin_user):
            self.client.force_login(user)
            ids = [b['id'] for b in self.client.get('/api/barbers/?panel=1').json()]
            self.assertNotIn(indep.pk, ids, user)
            self.assertIn(self.esc.frank.pk, ids)
            r = self.client.get('/api/admin/barbers/')
            datos = r.json()
            filas = datos.get('results', datos) if isinstance(datos, dict) else datos
            self.assertNotIn(indep.pk, [b['id'] for b in filas], user)
            self.assertEqual(self.client.get(f'/api/admin/barbers/{indep.pk}/').status_code, 404)
            self.assertEqual(self.client.get(f'/api/admin/my-agenda/?barber={indep.pk}').status_code, 404)
            r = self.client.get('/api/admin/bookings/')
            datos = r.json()
            filas = datos.get('results', datos) if isinstance(datos, dict) else datos
            self.assertNotIn(self.esc.cita_indep.pk, [b['id'] for b in filas], user)
            self.assertIn(self.esc.cita_local.pk, [b['id'] for b in filas], user)
        # La web pública sí lo muestra (los clientes reservan con él).
        self.client.logout()
        self.assertIn(indep.pk, [b['id'] for b in self.client.get('/api/barbers/').json()])

    def test_soporte_y_el_dueno_si_ven_la_agenda(self):
        self.client.force_login(self.esc.soporte)
        self.assertEqual(self.client.get(f'/api/admin/my-agenda/?barber={self.esc.indep.pk}').status_code, 200)
        self.client.force_login(self.esc.indep_user)
        r = self.client.get('/api/admin/my-agenda/')
        self.assertEqual(r.status_code, 200)

    # ── "El primero libre" (T7.1-T7.3) ──
    def test_cualquiera_nunca_indep(self):
        # Con Frank y Santiago ocupados a las 11:00, "cualquiera" no cae en el independiente.
        for b in (self.esc.frank, self.esc.santiago):
            Booking.objects.create(client_name='Ocupa', client_phone='3000000001', barber=b,
                                   service=self.esc.servicio, date=self.esc.dia, time=time(11, 0),
                                   duration_minutes=60, price=Decimal('40000'), status='confirmed')
        r = self._reserva_web('any', hora='11:00')
        self.assertNotEqual(r.status_code, 201, r.content)
        self.assertFalse(Booking.objects.filter(barber=self.esc.indep, time=time(11, 0)).exists())
        # Y con todos libres, reparte solo entre los del local.
        asignados = set()
        for hora in ('13:00', '13:00', '16:00'):
            r = self._reserva_web('any', hora=hora)
            self.assertEqual(r.status_code, 201, r.content)
            asignados.add(Booking.objects.get(pk=r.json()['id']).barber_id)
        self.assertNotIn(self.esc.indep.pk, asignados)
        # Pedido directo a él sí entra (la web lo muestra).
        r = self._reserva_web(self.esc.indep.pk, hora='13:00')
        self.assertEqual(r.status_code, 201, r.content)

    def test_la_web_sabe_quien_es_independiente(self):
        self.client.logout()
        por_id = {b['id']: b for b in self.client.get('/api/barbers/').json()}
        self.assertIs(por_id[self.esc.indep.pk]['independiente'], True)
        self.assertIs(por_id[self.esc.frank.pk]['independiente'], False)
        nativos = {b['id']: b for b in self.client.get('/api/barberos-nativos/').json()['barberos']}
        self.assertIs(nativos[self.esc.indep.pk]['independiente'], True)
        self.assertIs(nativos[self.esc.frank.pk]['independiente'], False)

    def test_servicio_no_puede_ser_exclusivo_del_independiente(self):
        """T7.4 (lado 005): en /django-admin/ el independiente no sale como exclusivo."""
        self.client.force_login(self.esc.soporte)
        r = self.client.get('/django-admin/services/service/add/')
        opciones = set(r.context['adminform'].form.fields['exclusive_barber'].queryset
                       .values_list('pk', flat=True))
        self.assertNotIn(self.esc.indep.pk, opciones)
        self.assertIn(self.esc.frank.pk, opciones)

    # ── encuesta ──
    def test_la_encuesta_excluye_al_independiente(self):
        from django.core import mail
        from django.core.management import call_command
        hace = timezone.now() - timedelta(hours=3)
        Booking.objects.filter(pk=self.esc.cita_indep.pk).update(
            status='completed', completed_at=hace, client_email='zz_priv@example.com')
        Booking.objects.filter(pk=self.esc.cita_local.pk).update(
            status='completed', completed_at=hace, client_email='local@example.com')
        mail.outbox.clear()
        call_command('send_post_sale_surveys', stdout=__import__('io').StringIO())
        destinos = [d for m in mail.outbox for d in m.to]
        self.assertIn('local@example.com', destinos)
        self.assertNotIn('zz_priv@example.com', destinos)


def _next_sunday():
    d = timezone.localdate() + timedelta(days=7)
    while d.weekday() != 6:
        d += timedelta(days=1)
    return d


class _KeratinaBase(TestCase):
    """Catálogo real (seed): Keratina a consulta, 240 min, solo de Frank."""

    def setUp(self):
        from apps.services.catalog import sync_canonical_services
        self.shop = Barbershop.objects.create(name='Área 30 Test')
        self.frank_user = User.objects.create_user('frank_k', password='x')
        UserProfile.objects.create(user=self.frank_user, role='operational_admin', barbershop=self.shop)
        self.frank = Barber.objects.create(user=self.frank_user, barbershop=self.shop,
                                           display_name='Franko', display_order=0)
        self.carlos_user = User.objects.create_user('carlos_k', password='x')
        UserProfile.objects.create(user=self.carlos_user, role='barber', barbershop=self.shop)
        self.carlos = Barber.objects.create(user=self.carlos_user, barbershop=self.shop,
                                            display_name='Carlos', display_order=1)
        self.socio = User.objects.create_user('socio_k', password='x')
        UserProfile.objects.create(user=self.socio, role='superadmin', barbershop=self.shop)
        sync_canonical_services()   # lo que hace seed.py en cada arranque
        self.keratina = Service.objects.get(slug='keratina')
        self.color = Service.objects.get(slug='color-cabello')
        self.silver = Service.objects.get(slug='silver-premium')
        self.day = _next_working_wednesday()
        self.sunday = _next_sunday()

    def _manual(self, name='Keratina', barber=None, day=None, t='11:00', user=None, **extra):
        self.client.force_login(user or self.frank_user)
        body = {
            'client_name': 'Cliente Keratina', 'service_name': name,
            'barber_id': (barber or self.frank).id,
            'date': (day or self.day).strftime('%Y-%m-%d'), 'time': t,
            'duration_minutes': 60, 'manual_labor_cost': 150000, 'manual_materials_cost': 30000,
        }
        body.update(extra)
        return self.client.post('/admin-panel/manual-service/', body, content_type='application/json')

    def _public(self, service, barber, day=None, t='11:00'):
        self.client.logout()
        return self.client.post('/api/bookings/', {
            'client_name': 'Cliente', 'client_phone': '3001234567',
            'service_id': service.id, 'barber_id': barber if barber == 'any' else barber.id,
            'date': (day or self.day).strftime('%Y-%m-%d'), 'time': t, 'privacy_accepted': True,
        }, content_type='application/json')


@mock.patch('threading.Thread')
class KeratinaTests(_KeratinaBase):
    def test_la_web_no_reserva_keratina_y_manda_a_whatsapp(self, _thread):
        for barber in (self.frank, 'any'):
            r = self._public(self.keratina, barber)
            self.assertEqual(r.status_code, 400)
            self.assertTrue(r.json()['requires_consultation'])
        self.assertFalse(Booking.objects.exists())

    def test_servicio_manual_crea_keratina_de_4_horas_que_bloquea_a_frank(self, _thread):
        r = self._manual()   # el formulario manda 60 min: manda el servicio
        self.assertEqual(r.status_code, 200, r.content)
        bk = Booking.objects.get()
        self.assertEqual(bk.service, self.keratina)
        self.assertEqual(bk.duration_minutes, 240)
        self.assertEqual(bk.price, Decimal('180000'))
        self.assertEqual(bk.status, 'confirmed')
        # 11:00–15:00 ocupado para cualquier otra cita de Frank.
        self.assertEqual(self._public(self.silver, self.frank, t='13:00').status_code, 409)
        self.assertEqual(self._public(self.silver, self.frank, t='15:00').status_code, 201)
        slots = {s['time']: s['available'] for s in self.client.get(
            f'/api/barbers/{self.frank.id}/availability/',
            {'date': self.day.strftime('%Y-%m-%d'), 'service_id': self.silver.id}).json()['slots']}
        self.assertFalse(slots['14:30'])
        # Y la agenda pinta el bloque de 4 horas.
        self.client.force_login(self.frank_user)
        agenda = self.client.get('/api/admin/my-agenda/', {
            'start': self.day.strftime('%Y-%m-%d'), 'barber': self.frank.id}).json()
        item = next(b for b in agenda['days'][0]['bookings'] if b['id'] == bk.id)
        self.assertEqual((item['duration'], item['end_time']), (240, '15:00'))

    def test_el_domingo_la_keratina_empieza_a_mas_tardar_a_las_3(self, _thread):
        r = self._manual(day=self.sunday, t='15:30')
        self.assertEqual(r.status_code, 409)
        self.assertIn('3:00 p. m.', r.json()['error'])
        self.assertIn('7:00 p. m.', r.json()['error'])
        self.assertEqual(self._manual(day=self.sunday, t='15:00').status_code, 200)
        # Los demás servicios siguen con la última cita de las 6:30 p. m.
        self.assertEqual(self._public(self.silver, self.carlos, day=self.sunday, t='18:30').status_code, 201)

    def test_entre_semana_tiene_que_terminar_antes_del_cierre(self, _thread):
        r = self._manual(t='16:30')
        self.assertEqual(r.status_code, 409)
        self.assertIn('4:00 p. m.', r.json()['error'])
        self.assertFalse(Booking.objects.exists())
        self.assertEqual(self._manual(t='16:00').status_code, 200)

    def test_un_dia_que_frank_no_atiende_usa_el_cierre_del_local(self, _thread):
        sched = dict(self.frank.schedule)
        sched['wednesday'] = None
        Barber.objects.filter(pk=self.frank.pk).update(schedule=sched)
        self.assertEqual(self._manual(t='17:00').status_code, 409)   # terminaría 9 p. m.
        self.assertEqual(self._manual(t='16:00').status_code, 200)

    def test_reagendar_y_editar_la_keratina_tambien_respetan_el_cierre(self, _thread):
        self._manual()
        bk = Booking.objects.get()
        self.client.force_login(self.frank_user)
        url = f'/api/admin/bookings/{bk.id}/reschedule/'
        r = self.client.post(url, {'date': self.sunday.strftime('%Y-%m-%d'), 'time': '16:00'},
                             content_type='application/json')
        self.assertEqual(r.status_code, 409)
        self.assertIn('3:00 p. m.', r.json()['error'])
        r = self.client.post(url, {'date': self.sunday.strftime('%Y-%m-%d'), 'time': '15:00'},
                             content_type='application/json')
        self.assertEqual(r.status_code, 200, r.content)
        # PATCH (operativo / socios) que la mueve a las 5 p. m. de un miércoles.
        self.client.force_login(self.socio)
        r = self.client.patch(f'/api/admin/bookings/{bk.id}/',
                              {'date': self.day.strftime('%Y-%m-%d'), 'time': '17:00'},
                              content_type='application/json')
        self.assertEqual(r.status_code, 409)
        bk.refresh_from_db()
        self.assertEqual((bk.date, bk.time), (self.sunday, time(15, 0)))
        self.assertEqual(bk.duration_minutes, 240)

    def test_color_sigue_igual(self, _thread):
        r = self._public(self.color, self.frank)
        self.assertEqual(r.status_code, 400)
        self.assertTrue(r.json()['requires_consultation'])
        self.assertEqual(self._manual(name='Color', day=self.sunday, t='17:30').status_code, 200)
        bk = Booking.objects.get()
        self.assertEqual((bk.service, bk.duration_minutes), (self.color, 120))

    def test_servicio_manual_prefiere_la_keratina_activa(self, _thread):
        # Una "Keratina" manual vieja e inactiva: con el orden por defecto
        # (display_order 0) el .first() de antes la tomaba en vez de la oficial.
        Service.objects.create(name='Keratina', slug='keratina-a1b2c3', price=Decimal('0'),
                               duration_minutes=60, is_active=False, display_order=0)
        self.assertEqual(self._manual(name='keratina').status_code, 200)
        self.assertEqual(Booking.objects.get().service, self.keratina)
        self.assertEqual(Service.objects.filter(name__iexact='keratina').count(), 2)

    # Walk-in con Keratina y Color (Cristian, 21-dic-2026): se puede, solo con
    # Franko y con el precio acordado (no tienen precio fijo).
    def _walkin(self, service, barber, user=None, t='11:00', **extra):
        self.client.force_login(user or self.frank_user)
        body = {'client_name': 'Walk', 'service_id': service.id,
                'barber_id': barber if barber == 'any' else barber.id,
                'date': self.day.strftime('%Y-%m-%d'), 'time': t}
        body.update(extra)
        return self.client.post('/api/admin/bookings/walk-in/', body,
                                content_type='application/json')

    def test_walkin_de_keratina_sin_precio_acordado_da_400(self, _thread):
        for precio in (None, 0, '', 'abc', -5000):
            extra = {} if precio is None else {'agreed_price': precio}
            r = self._walkin(self.keratina, self.frank, **extra)
            self.assertEqual(r.status_code, 400, precio)
            self.assertTrue(r.json()['requires_agreed_price'])
            self.assertIn('precio acordado', r.json()['error'])
        self.assertFalse(Booking.objects.exists())

    def test_walkin_de_keratina_con_precio_acordado(self, _thread):
        r = self._walkin(self.keratina, self.frank, agreed_price=250000)
        self.assertEqual(r.status_code, 201, r.content)
        bk = Booking.objects.get()
        self.assertEqual((bk.service, bk.barber, bk.price), (self.keratina, self.frank, Decimal('250000')))
        self.assertEqual(bk.duration_minutes, 240)
        self.assertTrue(bk.is_walk_in)

    def test_walkin_de_color_acepta_el_precio_con_puntos(self, _thread):
        r = self._walkin(self.color, self.frank, agreed_price='$180.000')
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(Booking.objects.get().price, Decimal('180000'))

    def test_walkin_de_keratina_con_cualquier_barbero_va_a_franko(self, _thread):
        r = self._walkin(self.keratina, 'any', user=self.socio, agreed_price=250000)
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(Booking.objects.get().barber, self.frank)

    def test_walkin_de_keratina_con_otro_barbero_da_400(self, _thread):
        r = self._walkin(self.keratina, self.carlos, user=self.socio, agreed_price=250000)
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.json()['error'], 'El servicio Keratina solo lo hace Franko.')
        self.assertFalse(Booking.objects.exists())

    def test_la_web_ignora_el_precio_acordado(self, _thread):
        self.client.logout()
        r = self.client.post('/api/bookings/', {
            'client_name': 'Cliente', 'client_phone': '3001234567',
            'service_id': self.keratina.id, 'barber_id': self.frank.id,
            'date': self.day.strftime('%Y-%m-%d'), 'time': '11:00',
            'privacy_accepted': True, 'agreed_price': 1000,
        }, content_type='application/json')
        self.assertEqual(r.status_code, 400)
        self.assertTrue(r.json()['requires_consultation'])
        self.assertFalse(Booking.objects.exists())


@mock.patch('threading.Thread')
class SoloFrankTests(_KeratinaBase):
    """Keratina y Color solo los hace Frank, por cualquier camino (spec 002, P-1)."""

    def setUp(self):
        super().setUp()
        # Un servicio exclusivo que sí se reserva en línea (los de Dama son de Frank).
        self.dama = Service.objects.get(slug='servicio-gold-dama')
        Service.objects.filter(pk=self.dama.pk).update(exclusive_barber=self.frank)

    def test_el_catalogo_deja_keratina_y_color_a_frank(self, _thread):
        self.assertEqual(self.keratina.exclusive_barber, self.frank)
        self.assertEqual(self.color.exclusive_barber, self.frank)

    def test_reserva_web_con_otro_barbero_da_400(self, _thread):
        r = self._public(self.dama, self.carlos)
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.json()['error'], 'El servicio Servicio Gold Dama solo lo hace Franko.')
        r = self._public(self.dama, 'any')
        self.assertEqual(r.status_code, 201)
        self.assertEqual(Booking.objects.get().barber, self.frank)

    def test_servicio_manual_de_keratina_o_color_para_otro_barbero_da_400(self, _thread):
        for name in ('Keratina', 'Color'):
            r = self._manual(name=name, barber=self.carlos)
            self.assertEqual(r.status_code, 400)
            self.assertEqual(r.json()['error'], f'El servicio {name} solo lo hace Franko.')
        self.assertFalse(Booking.objects.exists())
        self.assertEqual(self._manual(name='Keratina').status_code, 200)

    def test_editar_la_cita_no_se_la_pasa_a_otro_barbero(self, _thread):
        self._manual()
        keratina = Booking.objects.get()
        corte = Booking.objects.create(
            client_name='Corte', barber=self.carlos, service=self.silver, date=self.day,
            time=time(17, 0), duration_minutes=60, price=self.silver.price, status='confirmed')
        self.client.force_login(self.socio)
        r = self.client.patch(f'/api/admin/bookings/{keratina.id}/', {'barber': self.carlos.id},
                              content_type='application/json')
        self.assertEqual(r.status_code, 400)
        self.assertIn('solo lo hace Franko', r.json()['error'])
        r = self.client.patch(f'/api/admin/bookings/{corte.id}/', {'service': self.color.id},
                              content_type='application/json')
        self.assertEqual(r.status_code, 400)
        keratina.refresh_from_db(); corte.refresh_from_db()
        self.assertEqual(keratina.barber, self.frank)
        self.assertEqual(corte.service, self.silver)

    def test_walkin_de_otro_barbero_con_servicio_exclusivo_da_400(self, _thread):
        self.client.force_login(self.carlos_user)
        r = self.client.post('/api/admin/bookings/walk-in/', {
            'client_name': 'Walk', 'service_id': self.dama.id, 'barber_id': self.carlos.id,
            'date': self.day.strftime('%Y-%m-%d'), 'time': '11:00',
        }, content_type='application/json')
        self.assertEqual(r.status_code, 400)
        self.assertFalse(Booking.objects.exists())


@mock.patch('threading.Thread')
class ServiciosPorBarberoReservaTests(_KeratinaBase):
    """Spec 007 (CA-14, CA-17, I-31): un barbero solo recibe los servicios que
    presta, por cualquier camino. Carlos presta solo lo de hombre; Frank, todo."""

    HOMBRE = ['diseno-de-cejas', 'diseno-de-barba', 'silver-premium',
              'silver-premium-barba', 'gold-exclusive', 'diamond-vip']

    def setUp(self):
        super().setUp()
        self.dama = Service.objects.get(slug='servicio-silver-dama')
        self.carlos.specialties.set(Service.objects.filter(slug__in=self.HOMBRE))

    def test_reserva_web_con_servicio_que_no_presta_da_400(self, _thread):
        r = self._public(self.dama, self.carlos)
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.json()['error'], 'El servicio Servicio Silver Dama no lo presta Carlos.')
        self.assertFalse(Booking.objects.exists())
        self.assertEqual(self._public(self.silver, self.carlos).status_code, 201)
        # Frank no tiene lista: presta todo.
        self.assertEqual(self._public(self.dama, self.frank, t='15:00').status_code, 201)

    def test_el_primero_libre_nunca_asigna_a_quien_no_lo_presta(self, _thread):
        # Frank tiene más citas ese día; igual gana porque Carlos no presta Dama.
        for h in (8, 9):
            Booking.objects.create(client_name='Otro', barber=self.frank, service=self.silver,
                                   date=self.day, time=time(h + 10, 0), duration_minutes=60,
                                   price=self.silver.price, status='confirmed')
        r = self._public(self.dama, 'any', t='11:00')
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(Booking.objects.get(pk=r.json()['id']).barber, self.frank)

    def test_sin_nadie_que_lo_preste_da_400(self, _thread):
        self.frank.specialties.set(Service.objects.filter(slug__in=self.HOMBRE))
        r = self._public(self.dama, 'any')
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.json()['error'], 'Ningún barbero disponible presta ese servicio.')

    def test_walkin_con_barbero_que_no_lo_presta_da_400(self, _thread):
        self.client.force_login(self.socio)
        r = self.client.post('/api/admin/bookings/walk-in/', {
            'client_name': 'Walk', 'service_id': self.dama.id, 'barber_id': self.carlos.id,
            'date': self.day.strftime('%Y-%m-%d'), 'time': '11:00',
        }, content_type='application/json')
        self.assertEqual(r.status_code, 400)
        self.assertIn('no lo presta Carlos', r.json()['error'])
        self.assertFalse(Booking.objects.exists())

    def test_editar_la_cita_a_un_servicio_que_no_presta_da_400(self, _thread):
        corte = Booking.objects.create(
            client_name='Corte', barber=self.carlos, service=self.silver, date=self.day,
            time=time(17, 0), duration_minutes=60, price=self.silver.price, status='confirmed')
        self.client.force_login(self.socio)
        url = f'/api/admin/bookings/{corte.id}/'
        r = self.client.patch(url, {'service': self.dama.id}, content_type='application/json')
        self.assertEqual(r.status_code, 400)
        self.assertIn('no lo presta Carlos', r.json()['error'])
        corte.refresh_from_db()
        self.assertEqual(corte.service, self.silver)

    def test_una_cita_vieja_se_sigue_editando_si_no_cambia_barbero_ni_servicio(self, _thread):
        # Agendada antes de la lista: Carlos con Dama. El panel manda barbero y
        # servicio en cada edición; si no cambian, no se revisa la lista.
        vieja = Booking.objects.create(
            client_name='Vieja', barber=self.carlos, service=self.dama, date=self.day,
            time=time(17, 0), duration_minutes=60, price=self.dama.price, status='confirmed')
        self.client.force_login(self.socio)
        r = self.client.patch(f'/api/admin/bookings/{vieja.id}/', {
            'barber': self.carlos.id, 'service': self.dama.id, 'notes': 'Llega tarde',
        }, content_type='application/json')
        self.assertEqual(r.status_code, 200, r.content)

    def test_servicio_manual_con_servicio_del_catalogo_que_no_presta_da_400(self, _thread):
        r = self._manual(name='Servicio Silver Dama', barber=self.carlos, user=self.socio)
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.json()['error'], 'El servicio Servicio Silver Dama no lo presta Carlos.')
        # Un servicio escrito a mano (nace inactivo) no lo limita la lista.
        r = self._manual(name='Corte especial de prueba', barber=self.carlos, user=self.socio)
        self.assertEqual(r.status_code, 200, r.content)

    def test_un_servicio_a_consulta_sigue_dando_400_con_requires_consultation(self, _thread):
        hidratacion = Service.objects.get(slug='hidratacion')
        self.assertTrue(hidratacion.is_active and hidratacion.requires_consultation)
        for barber in (self.frank, 'any'):
            r = self._public(hidratacion, barber)
            self.assertEqual(r.status_code, 400)
            self.assertTrue(r.json()['requires_consultation'])
        self.assertFalse(Booking.objects.exists())


class PanelReservasSinComentariosTests(_KeratinaBase):
    def test_el_walkin_no_muestra_comentarios_del_codigo(self):
        """Un {# ... #} de varias líneas no es comentario en Django: se imprime."""
        self.client.force_login(self.socio)
        r = self.client.get('/admin-panel/bookings/')
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, 'id="walkin-form"')
        self.assertNotContains(r, '{#')


@mock.patch('threading.Thread')
class CitaRepetidaTests(_KeratinaBase):
    """26-dic-2026: un cliente quedó con dos citas seguidas el mismo día. La
    página pregunta si la segunda es para otra persona; no la bloquea."""

    def _reservar(self, hora, nombre='Samuel Pérez', tel='321 396 8474', dia=None, **extra):
        return self.client.post('/api/bookings/', {
            'client_name': nombre, 'client_phone': tel, 'service_id': self.silver.id,
            'barber_id': self.carlos.id, 'date': (dia or self.day).strftime('%Y-%m-%d'),
            'time': hora, 'privacy_accepted': True, 'avisa_repetida': True, **extra,
        }, content_type='application/json')

    def test_avisa_con_la_hora_y_deja_confirmar(self, _thread):
        self.assertEqual(self._reservar('14:00').status_code, 201)
        r = self._reservar('15:00', nombre='samuel  pérez', tel='+57 3213968474')
        self.assertEqual(r.status_code, 409)
        self.assertTrue(r.json()['cita_repetida'])
        self.assertIn('2:00 PM', r.json()['error'])
        self.assertEqual(Booking.objects.count(), 1)
        r = self._reservar('15:00', nombre='Su hijo', confirma_repetida=True)
        self.assertEqual(r.status_code, 201, r.content)

    def test_con_otro_nombre_no_revela_la_hora(self, _thread):
        self._reservar('14:00')
        r = self._reservar('15:00', nombre='Curioso')
        self.assertEqual(r.status_code, 409)
        self.assertNotIn('2:00', r.json()['error'])
        self.assertNotIn('Samuel', r.json()['error'])

    def test_no_avisa_si_cancelo_u_otro_celular_o_pagina_vieja(self, _thread):
        self._reservar('14:00')
        self.assertEqual(self._reservar('15:00', tel='3000000000').status_code, 201)
        self.assertEqual(self._reservar('16:00', avisa_repetida=False).status_code, 201)
        Booking.objects.update(status='cancelled')
        self.assertEqual(self._reservar('17:00').status_code, 201)
