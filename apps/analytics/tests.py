"""Tests de "Mis Estadísticas" (apps/analytics/barber_stats.py).

Caso real que los originó: el 7-oct Jesús atendió 3 servicios ($100.000) pero
el tercero se cobró al día siguiente y su tablero mostraba $60.000, además de
mostrar lo vendido como si fuera lo que él gana.
"""
from datetime import date, time, timedelta
from decimal import Decimal

from django.contrib.auth.models import User
from django.test import SimpleTestCase, TestCase, override_settings
from django.utils import timezone

from apps.analytics.barber_stats import compute_barber_stats
from apps.barbers.models import Barber
from apps.bookings.models import Booking
from apps.cashflow.models import Commission, Sale
from apps.services.models import Service
from apps.users.models import Barbershop, UserProfile

DAY = date(2026, 10, 7)


class BarberStatsTests(TestCase):
    def setUp(self):
        shop = Barbershop.objects.create(name='Área 30 Test')
        self.user = User.objects.create_user('jesus_t', password='x')
        UserProfile.objects.create(user=self.user, role='barber', barbershop=shop)
        self.barber = Barber.objects.create(
            user=self.user, barbershop=shop, display_name='Jesús',
            commission_percentage=Decimal('45'),
        )
        other_user = User.objects.create_user('otro_t', password='x')
        UserProfile.objects.create(user=other_user, role='barber', barbershop=shop)
        self.other = Barber.objects.create(user=other_user, barbershop=shop, display_name='Otro')
        self.svc = Service.objects.create(name='Silver', slug='silver-t', price=Decimal('30000'))

    def _sale(self, t, price, paid_on=None, status='approved', tip=0, barber=None):
        barber = barber or self.barber
        bk = Booking.objects.create(
            client_name=f'Cliente {t}', client_phone=f'300{t.hour:02d}{t.minute:02d}000',
            barber=barber, service=self.svc, date=DAY, time=t,
            price=Decimal(price), status='completed',
        )
        sale = Sale.objects.create(
            booking=bk, barber=barber, service=self.svc, base_price=Decimal(price),
            tip_amount=Decimal(tip), approval_status=status,
        )
        # Se cobra el mismo día del servicio, salvo que se diga otra cosa.
        stamp = timezone.make_aware(timezone.datetime.combine(paid_on or DAY, time(20, 0)))
        Sale.objects.filter(pk=sale.pk).update(created_at=stamp)
        Commission.objects.create(sale=sale, barber=barber, percentage=Decimal('45'))
        return sale

    def test_cuenta_el_dia_del_servicio_y_separa_vendido_de_ganado(self):
        self._sale(time(15, 0), 30000)
        self._sale(time(17, 26), 30000)
        self._sale(time(18, 28), 40000, paid_on=DAY + timedelta(days=1))
        t = compute_barber_stats(self.barber, DAY, DAY)['totals']
        self.assertEqual(t['sold'], 100000)
        self.assertEqual(t['earned'], 45000)
        self.assertEqual(t['services'], 3)
        self.assertEqual(t['paid_later'], 1)
        # El día siguiente no se lleva la venta cobrada tarde.
        nxt = compute_barber_stats(self.barber, DAY + timedelta(days=1), DAY + timedelta(days=1))
        self.assertEqual(nxt['totals']['sold'], 0)

    def test_rechazadas_fuera_pendientes_marcadas_propinas_suman(self):
        self._sale(time(10, 0), 30000, tip=5000)
        self._sale(time(11, 0), 30000, status='pending')
        self._sale(time(12, 0), 30000, status='rejected')
        t = compute_barber_stats(self.barber, DAY, DAY)['totals']
        self.assertEqual(t['sold'], 60000)
        self.assertEqual(t['tips'], 5000)
        self.assertEqual(t['earned'], 13500 + 5000 + 13500)
        self.assertEqual((t['pending_count'], t['pending_sold']), (1, 30000))

    def test_solo_cuenta_las_ventas_del_barbero(self):
        self._sale(time(10, 0), 30000)
        self._sale(time(11, 0), 30000, barber=self.other)
        self.assertEqual(compute_barber_stats(self.barber, DAY, DAY)['totals']['services'], 1)

    def test_el_barbero_solo_recibe_lo_que_gana(self):
        self._sale(time(10, 0), 30000, tip=2000)
        self.client.force_login(self.user)
        r = self.client.get(f'/api/admin/stats/barber/?start={DAY}&end={DAY}')
        self.assertEqual(r.status_code, 200)
        data = r.json()
        self.assertFalse(data['show_sold'])
        self.assertEqual(data['totals']['earned'], 13500 + 2000)
        # Nada de lo que pagó el cliente sale del servidor para el barbero.
        self.assertNotIn('sold', data['totals'])
        self.assertNotIn('avg_ticket', data['totals'])
        self.assertNotIn('sold', data['previous'])
        self.assertTrue(all('sold' not in x for x in data['series'] + data['top_services']
                            + data['weekdays'] + data['sales']))
        # Un barbero no puede ver las ventas de otro.
        r = self.client.get(f'/api/admin/stats/barber/?barber={self.other.id}')
        self.assertEqual(r.status_code, 403)
        # Ni el reporte de ingresos de la barbería.
        self.assertEqual(self.client.get('/api/admin/stats/revenue/').status_code, 403)
        dash = self.client.get(f'/api/admin/stats/dashboard/?date={DAY}').json()
        self.assertIsNone(dash['revenue'])

    def test_el_admin_si_ve_lo_vendido(self):
        self._sale(time(10, 0), 30000)
        admin = User.objects.create_user('socio_t', password='x')
        UserProfile.objects.create(user=admin, role='superadmin')
        self.client.force_login(admin)
        r = self.client.get(f'/api/admin/stats/barber/?barber={self.barber.id}&start={DAY}&end={DAY}')
        self.assertTrue(r.json()['show_sold'])
        self.assertEqual(r.json()['totals']['sold'], 30000)

    @override_settings(STORAGES={
        'default': {'BACKEND': 'django.core.files.storage.FileSystemStorage'},
        'staticfiles': {'BACKEND': 'django.contrib.staticfiles.storage.StaticFilesStorage'},
    })
    def test_dashboard_del_barbero_usa_el_dia_del_servicio(self):
        self._sale(time(18, 28), 40000, paid_on=DAY + timedelta(days=1))
        self.client.force_login(self.user)
        r = self.client.get(f'/admin-panel/?date={DAY}')
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.context['barber_day']['earned'], '18.000')
        self.assertNotIn('sold', r.context['barber_day'])
        self.assertEqual(self.client.get('/admin-panel/mis-estadisticas/').status_code, 200)

    @override_settings(STORAGES={
        'default': {'BACKEND': 'django.core.files.storage.FileSystemStorage'},
        'staticfiles': {'BACKEND': 'django.contrib.staticfiles.storage.StaticFilesStorage'},
    })
    def test_comision_por_servicio_en_ganado_y_en_el_texto(self):
        """Spec 006: "Ganado" usa la comisión real (60 % en Color) y el texto
        del porcentaje dice "45% (60% en Color)", no solo "tu 45%"."""
        from apps.barbers.models import BarberServiceCommission
        color = Service.objects.create(name='Color', slug='color-t', price=Decimal('0'))
        BarberServiceCommission.objects.create(
            barber=self.barber, service=color, percentage=Decimal('60'))
        self._sale(time(10, 0), 30000)                      # Silver al 45 %
        bk = Booking.objects.create(
            client_name='Cliente Color', client_phone='3005550000', barber=self.barber,
            service=color, date=DAY, time=time(12, 0), price=Decimal('200000'),
            status='completed',
        )
        sale = Sale.objects.create(booking=bk, barber=self.barber, service=color,
                                   base_price=Decimal('200000'), approval_status='approved')
        Sale.objects.filter(pk=sale.pk).update(
            created_at=timezone.make_aware(timezone.datetime.combine(DAY, time(20, 0))))
        Commission.objects.create(sale=sale, barber=self.barber, percentage=Decimal('60'),
                                  rate_source=Commission.RATE_SERVICE)

        data = compute_barber_stats(self.barber, DAY, DAY)
        self.assertEqual(data['totals']['earned'], 13500 + 120000)
        self.assertEqual(data['barber']['commission_rules'],
                         [{'service': 'Color', 'percentage': 60.0}])
        self.assertEqual(data['barber']['commission_label'], '45% (60% en Color)')
        self.assertEqual(sorted(s['percentage'] for s in data['sales']), [45.0, 60.0])

        # El barbero ve lo mismo, sin ningún monto de venta.
        self.client.force_login(self.user)
        r = self.client.get(f'/api/admin/stats/barber/?start={DAY}&end={DAY}').json()
        self.assertEqual(r['barber']['commission_label'], '45% (60% en Color)')
        self.assertEqual(r['totals']['earned'], 133500)
        self.assertNotIn('sold', r['totals'])
        self.assertTrue(all('sold' not in x for x in r['sales']))
        dash = self.client.get(f'/admin-panel/?date={DAY}')
        self.assertEqual(dash.context['barber_day']['commission_label'], '45% (60% en Color)')
        self.assertContains(dash, '(45% (60% en Color))')


class VideoPorPartesNoCierraLaConexionTests(SimpleTestCase):
    """Error "the connection is closed" en producción (nov–dic 2026).

    El video del inicio se sirve por partes (Range → 206). WhiteNoise lo envuelve
    en un `SlicedFile` y Django le cambia el `close` por `response.close` para
    que gunicorn cierre la respuesta. Con WhiteNoise 6.7 ese `SlicedFile` nunca
    quedaba marcado como cerrado: el recolector de basura de Python lo limpiaba
    MÁS TARDE, en medio de otra petición, volvía a llamar `response.close()` y
    eso disparaba `request_finished` → `close_old_connections()` → con
    CONN_MAX_AGE=0 Django cerraba la conexión de la petición en curso.
    """

    def test_el_206_del_video_no_dispara_request_finished_tarde(self):
        import gc
        from wsgiref.util import FileWrapper, setup_testing_defaults

        from django.core.handlers.wsgi import WSGIHandler
        from django.core.signals import request_finished, request_started
        from django.db import close_old_connections

        avisos = []

        def contar(**kwargs):
            avisos.append(1)

        # Aislar la prueba: no tocar la conexión real de la base de pruebas.
        request_started.disconnect(close_old_connections)
        request_finished.disconnect(close_old_connections)
        request_finished.connect(contar)
        gc.disable()
        try:
            environ = {}
            setup_testing_defaults(environ)
            environ.update({
                'REQUEST_METHOD': 'GET',
                'PATH_INFO': '/static/images/videoarea30.mp4',
                'HTTP_HOST': 'testserver',
                'HTTP_RANGE': 'bytes=0-99',
                'wsgi.file_wrapper': FileWrapper,   # como gunicorn
            })
            estado = []
            cuerpo = WSGIHandler()(environ, lambda s, h, *a: estado.append(s))
            datos = b''.join(cuerpo)
            cuerpo.close()                           # gunicorn lo cierra una vez
            del cuerpo
            self.assertTrue(estado[0].startswith('206'), estado)
            self.assertEqual(len(datos), 100)
            self.assertEqual(len(avisos), 1)         # el cierre normal

            gc.collect()                             # "más tarde", en otra petición
            self.assertEqual(
                len(avisos), 1,
                'request_finished se disparó otra vez desde el recolector de '
                'basura: cerraría la conexión de otra petición a la mitad.',
            )
        finally:
            gc.enable()
            request_finished.disconnect(contar)
            request_started.connect(close_old_connections)
            request_finished.connect(close_old_connections)


@override_settings(SECURE_SSL_REDIRECT=False)
class IndependienteFueraDeEstadisticasTests(TestCase):
    """Spec 005: las citas, cobros y gastos del perfil independiente no mueven
    ningún número del local (reporte, gráficas, kanban, `compute_barber_stats`),
    y pedir sus estadísticas del local da 404."""

    def setUp(self):
        from apps.independientes.escenario_pruebas import EscenarioIndependiente
        self.esc = EscenarioIndependiente()
        self.esc.client = self.client
        self.esc.armar_escenario(con_contabilidad=False)
        hoy = timezone.localdate()
        bk = Booking.objects.create(
            client_name='Cliente Frank', client_phone='3001234000', barber=self.esc.frank,
            service=self.esc.servicio, date=hoy, time=time(9, 0), price=Decimal('40000'),
            status='completed')
        sale = Sale.objects.create(booking=bk, barber=self.esc.frank, service=self.esc.servicio,
                                   base_price=Decimal('40000'), approval_status=Sale.STATUS_APPROVED)
        Commission.objects.create(sale=sale, barber=self.esc.frank, percentage=Decimal('50'))

    def _numeros_del_local(self):
        hoy = timezone.localdate()
        self.client.force_login(self.esc.camilo)
        urls = [
            '/api/admin/stats/dashboard/',
            '/api/admin/stats/revenue/',
            '/api/admin/stats/services/',
            '/api/admin/stats/barbers/performance/',
            '/api/admin/stats/heatmap/',
            f'/api/admin/reports/monthly/?year={hoy.year}&month={hoy.month}',
            f'/api/admin/stats/barber/?barber={self.esc.frank.pk}',
            f'/api/admin/stats/barber/?barber={self.esc.cristian_local.pk}',
        ]
        out = {}
        for url in urls:
            r = self.client.get(url)
            self.assertEqual(r.status_code, 200, (url, r.content[:300]))
            out[url] = r.json()
        inicio = hoy.replace(day=1)
        for barber in (self.esc.frank, self.esc.cristian_local):
            out[f'compute:{barber.pk}'] = compute_barber_stats(barber, inicio, hoy)
        return out

    def test_lo_del_independiente_no_mueve_los_numeros_del_local(self):
        antes = self._numeros_del_local()
        # Actividad privada: cobro, gasto y más citas (hoy, pasadas y completadas).
        self.esc.armar_contabilidad()
        hoy = timezone.localdate()
        for h in (13, 14):
            Booking.objects.create(
                client_name='Privado', client_phone='3009990002', barber=self.esc.indep,
                service=self.esc.servicio, date=hoy, time=time(h, 0), price=Decimal('40000'),
                status='completed', completed_at=timezone.now())
        despues = self._numeros_del_local()
        for clave in antes:
            self.assertEqual(antes[clave], despues[clave], clave)

    def test_rendimiento_no_lista_al_independiente(self):
        self.client.force_login(self.esc.camilo)
        datos = self.client.get('/api/admin/stats/barbers/performance/').json()
        filas = datos if isinstance(datos, list) else next(
            (v for v in datos.values() if isinstance(v, list)), [])
        ids = {f.get('id') or f.get('barber_id') for f in filas}
        self.assertNotIn(self.esc.indep.pk, ids)

    def test_pedir_las_estadisticas_del_independiente_da_404(self):
        for user in (self.esc.camilo, self.esc.cristian_admin, self.esc.frank_user, self.esc.admin_user):
            self.client.force_login(user)
            for url in (f'/api/admin/stats/barber/?barber={self.esc.indep.pk}',
                        f'/api/admin/stats/revenue/?barber={self.esc.indep.pk}',
                        f'/api/admin/barbers/{self.esc.indep.pk}/stats/'):
                r = self.client.get(url)
                self.assertIn(r.status_code, (403, 404), (user.username, url))


class MetodoDePagoEnElDashboardTests(TestCase):
    """La agenda del Dashboard Diario dice cómo se pagó cada cita."""

    def setUp(self):
        from apps.cashflow.models import PaymentMethod
        shop = Barbershop.objects.create(name='Área 30 Test')
        self.admin = User.objects.create_user('admin_t', password='x')
        UserProfile.objects.create(user=self.admin, role='superadmin', barbershop=shop)
        self.user = User.objects.create_user('jesus_t', password='x')
        UserProfile.objects.create(user=self.user, role='barber', barbershop=shop)
        self.barber = Barber.objects.create(user=self.user, barbershop=shop, display_name='Jesús')
        self.svc = Service.objects.create(name='Silver', slug='silver-t', price=Decimal('30000'))
        self.efectivo = PaymentMethod.objects.get_or_create(
            slug='efectivo', defaults={'name': 'Efectivo'})[0]
        self.transferencia = PaymentMethod.objects.get_or_create(
            slug='transferencia', defaults={'name': 'Transferencia'})[0]

    def _cita(self, hora, metodo=None, venta=True, estado='approved'):
        bk = Booking.objects.create(
            client_name=f'C{hora}', client_phone=f'30000000{hora:02d}', barber=self.barber,
            service=self.svc, date=DAY, time=time(hora, 0), price=Decimal(30000),
            status='completed')
        if venta:
            Sale.objects.create(
                booking=bk, barber=self.barber, service=self.svc, base_price=Decimal(30000),
                payment_method=metodo, approval_status=estado)

    def _agenda(self, user):
        self.client.force_login(user)
        r = self.client.get('/api/admin/stats/dashboard/', {'date': DAY.isoformat()})
        self.assertEqual(r.status_code, 200)
        return r.json()['today_kanban']['Jesús']

    def test_dice_como_se_pago(self):
        self._cita(9, self.efectivo)
        self._cita(10, self.transferencia)
        self._cita(11)                                        # sin método = efectivo, como en Caja
        self._cita(12, venta=False)
        self._cita(13, self.transferencia, estado='rejected')
        tipos = [c['pago'] and c['pago']['tipo'] for c in self._agenda(self.admin)]
        self.assertEqual(tipos, ['efectivo', 'transferencia', 'efectivo', None, None])

    def test_el_barbero_no_recibe_el_dato(self):
        self._cita(9, self.efectivo)
        self.assertNotIn('pago', self._agenda(self.user)[0])
