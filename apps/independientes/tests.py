"""Pruebas del perfil independiente (spec 005): acceso, contabilidad, fugas."""
from django.contrib.auth.models import Group, User
from django.test import TestCase, override_settings

from apps.bookings.models import Booking
from apps.independientes.acceso import (
    barberos_visibles, citas_visibles, es_dueno, es_soporte, puede_manejar_cita,
    puede_ver_privado,
)
from apps.independientes.escenario_pruebas import EscenarioIndependiente


class AccesoIndependienteTests(EscenarioIndependiente, TestCase):
    """Un solo lugar decide quién ve lo privado (I-5)."""

    def setUp(self):
        self.armar_escenario()

    def test_es_soporte_solo_las_cuentas_de_la_lista(self):
        self.assertTrue(es_soporte(self.soporte))
        for user in (self.camilo, self.cristian_admin, self.frank_user, self.admin_user,
                     self.santiago_user, self.indep_user):
            self.assertFalse(es_soporte(user), user.username)

    def test_es_soporte_no_por_superusuario_rol_ni_grupo(self):
        # soporte_tecnico es superusuario y superadmin, pero no está en la lista (P-1b).
        self.assertTrue(self.soporte_tecnico.is_superuser)
        self.assertFalse(es_soporte(self.soporte_tecnico))
        grupo = Group.objects.create(name='soporte')
        self.camilo.groups.add(grupo)
        self.assertFalse(es_soporte(User.objects.get(pk=self.camilo.pk)))

    def test_es_soporte_cuenta_inactiva_no(self):
        self.soporte.is_active = False
        self.soporte.save()
        self.assertFalse(es_soporte(self.soporte))

    @override_settings(SOPORTE_USERNAMES=frozenset({'soporte', 'soporte_tecnico'}))
    def test_es_soporte_sigue_a_la_lista_de_settings(self):
        self.assertTrue(es_soporte(self.soporte_tecnico))

    def test_es_soporte_sin_sesion(self):
        from django.contrib.auth.models import AnonymousUser
        self.assertFalse(es_soporte(AnonymousUser()))
        self.assertFalse(es_soporte(None))

    def test_dueno_y_privado(self):
        self.assertTrue(es_dueno(self.indep_user, self.indep))
        self.assertFalse(es_dueno(self.cristian_admin, self.indep))
        self.assertFalse(es_dueno(self.cristian_admin, self.cristian_local))
        self.assertTrue(puede_ver_privado(self.indep_user, self.indep))
        self.assertTrue(puede_ver_privado(self.soporte, self.indep))
        for user in self.cuentas_del_local.values():
            self.assertFalse(puede_ver_privado(user, self.indep), user.username)
            # Lo del local lo siguen decidiendo los roles de siempre.
            self.assertTrue(puede_ver_privado(user, self.cristian_local), user.username)
            self.assertFalse(puede_manejar_cita(user, self.cita_indep), user.username)
            self.assertTrue(puede_manejar_cita(user, self.cita_local), user.username)
        self.assertTrue(puede_manejar_cita(self.indep_user, self.cita_indep))
        self.assertTrue(puede_manejar_cita(self.soporte, self.cita_indep))

    def test_citas_y_barberos_visibles(self):
        sin_barbero = Booking.objects.create(
            client_name='Sin barbero', service=self.servicio, date=self.dia,
            time='12:00', price=1, status='pending')
        todas = Booking.objects.all()
        local = set(citas_visibles(self.camilo, todas).values_list('id', flat=True))
        self.assertIn(self.cita_local.id, local)
        self.assertIn(sin_barbero.id, local)   # del_local() conserva las citas sin barbero
        self.assertNotIn(self.cita_indep.id, local)
        self.assertEqual(set(Booking.objects.del_local().values_list('id', flat=True)), local)
        self.assertIn(self.cita_indep.id, citas_visibles(self.soporte, todas).values_list('id', flat=True))
        self.assertIn(self.cita_indep.id, citas_visibles(self.indep_user, todas).values_list('id', flat=True))

        self.assertNotIn(self.indep, barberos_visibles(self.camilo))
        self.assertIn(self.cristian_local, barberos_visibles(self.camilo))
        self.assertIn(self.indep, barberos_visibles(self.soporte))
        self.assertIn(self.indep, barberos_visibles(self.indep_user))

    # ── API /api/admin/independiente/ (T4.3) ──────────────────────
    URLS_GET = ('servicios/', 'citas-por-cobrar/', 'cobros/', 'gastos/', 'resumen/',
                'exportar.csv', 'bitacora/')

    def test_api_el_local_recibe_403(self):
        for user in self.cuentas_del_local.values():
            self.login(user)
            for url in self.URLS_GET:
                r = self.client.get('/api/admin/independiente/' + url)
                self.assertEqual(r.status_code, 403, (user.username, url))
            r = self.client.post('/api/admin/independiente/gastos/', {
                'categoria': 'otros', 'descripcion': 'x', 'monto': 1000}, content_type='application/json')
            self.assertEqual(r.status_code, 403, user.username)
            r = self.client.post(f'/api/admin/independiente/cobros/{self.cobro.pk}/anular/', {},
                                 content_type='application/json')
            self.assertEqual(r.status_code, 403, user.username)

    def test_api_dueno_todo(self):
        self.login(self.indep_user)
        for url in self.URLS_GET:
            r = self.client.get('/api/admin/independiente/' + url)
            self.assertEqual(r.status_code, 200, url)

    def test_api_soporte_solo_lee_y_queda_en_la_bitacora(self):
        from apps.independientes.models import EventoIndependiente
        self.login(self.soporte)
        for url in self.URLS_GET:
            r = self.client.get('/api/admin/independiente/' + url)
            self.assertEqual(r.status_code, 200, url)
        # P-3 (propuesta base): soporte no corrige cobros ni gastos.
        r = self.client.post('/api/admin/independiente/gastos/', {
            'categoria': 'otros', 'descripcion': 'x', 'monto': 1000}, content_type='application/json')
        self.assertEqual(r.status_code, 403)
        r = self.client.post(f'/api/admin/independiente/cobros/{self.cobro.pk}/anular/', {},
                             content_type='application/json')
        self.assertEqual(r.status_code, 403)
        self.assertTrue(EventoIndependiente.objects.filter(accion='consulta_soporte', user=self.soporte).exists())
        self.assertTrue(EventoIndependiente.objects.filter(accion='exportacion', user=self.soporte).exists())
        # ?barber= de alguien que no es independiente → 404.
        r = self.client.get(f'/api/admin/independiente/resumen/?barber={self.frank.pk}')
        self.assertEqual(r.status_code, 404)

    def test_api_objeto_ajeno_404(self):
        from apps.independientes.models import CobroIndependiente
        otro_user = User.objects.create_user('otro.indep', password='x')
        from apps.users.models import UserProfile
        UserProfile.objects.create(user=otro_user, role='barber', barbershop=self.shop)
        from apps.barbers.models import Barber
        Barber.objects.create(user=otro_user, barbershop=self.shop, display_name='Otro',
                              es_independiente=True)
        self.login(otro_user)
        r = self.client.post(f'/api/admin/independiente/cobros/{self.cobro.pk}/anular/', {},
                             content_type='application/json')
        self.assertEqual(r.status_code, 404)
        r = self.client.post(f'/api/admin/independiente/gastos/{self.gasto.pk}/anular/', {},
                             content_type='application/json')
        self.assertEqual(r.status_code, 404)
        r = self.client.post('/api/admin/independiente/cobros/', {'booking_id': self.cita_indep.pk},
                             content_type='application/json')
        self.assertEqual(r.status_code, 404)
        self.assertFalse(CobroIndependiente.objects.get(pk=self.cobro.pk).anulado)
        r = self.client.get('/api/admin/independiente/cobros/')
        self.assertEqual(r.json()['cobros'], [])


@override_settings(SECURE_SSL_REDIRECT=False)
class ContabilidadIndependienteTests(EscenarioIndependiente, TestCase):
    """CA-12, CA-14 a CA-18: cobros, gastos, anulación, resumen y CSV."""

    def setUp(self):
        from decimal import Decimal
        from django.utils import timezone
        self.D = Decimal
        self.armar_escenario()
        self.hoy = timezone.localdate()
        self.login(self.indep_user)

    def _cita(self, dia=None, hora='09:00', servicio=None, precio=None):
        from datetime import time as _t
        servicio = servicio or self.servicio
        h, m = map(int, hora.split(':'))
        return Booking.objects.create(
            client_name='Cliente', client_phone='3001231231', barber=self.indep, service=servicio,
            date=dia or self.hoy, time=_t(h, m), duration_minutes=60,
            price=precio if precio is not None else servicio.price, status='confirmed')

    def test_cobro_con_precio_vigente_descuento_y_propina(self):
        from apps.cashflow.models import Expense, Sale
        cita = self._cita(precio=self.D('35000'))     # reservó a 35.000; vigente 40.000
        r = self.client.get('/api/admin/independiente/citas-por-cobrar/')
        fila = next(c for c in r.json()['citas'] if c['id'] == cita.id)
        self.assertEqual((fila['precio'], fila['precio_reserva'], fila['precio_difiere']), (40000, 35000, True))
        r = self.client.post('/api/admin/independiente/cobros/', {
            'booking_id': cita.id, 'descuento': 5000, 'propina': 2000, 'metodo': 'transferencia',
            'referencia': 'NEQ-1', 'notas': 'ok', 'precio': 1,   # el precio enviado se ignora
        }, content_type='application/json')
        self.assertEqual(r.status_code, 201, r.content)
        c = r.json()['cobro']
        self.assertEqual((c['precio'], c['descuento'], c['propina'], c['total']), (40000, 5000, 2000, 37000))
        cita.refresh_from_db()
        self.assertEqual(cita.status, 'completed')
        self.assertEqual(cita.price, self.D('35000'))    # booking.price no se toca
        self.assertFalse(Sale.objects.filter(booking=cita).exists())
        self.assertFalse(Expense.objects.exists())

    def test_descuento_mayor_al_precio_y_metodo_invalido(self):
        cita = self._cita()
        r = self.client.post('/api/admin/independiente/cobros/', {'booking_id': cita.id, 'descuento': 50000},
                             content_type='application/json')
        self.assertEqual(r.status_code, 400)
        r = self.client.post('/api/admin/independiente/cobros/', {'booking_id': cita.id, 'metodo': 'bitcoin'},
                             content_type='application/json')
        self.assertEqual(r.status_code, 400)
        r = self.client.post('/api/admin/independiente/cobros/', {'booking_id': cita.id, 'propina': -5},
                             content_type='application/json')
        self.assertEqual(r.status_code, 400)

    def test_no_se_cobra_dos_veces(self):
        r = self.client.post('/api/admin/independiente/cobros/', {'booking_id': self.cita_cobrada.id},
                             content_type='application/json')
        self.assertEqual(r.status_code, 400)

    def test_anular_cobro_devuelve_la_cita_y_deja_rastro(self):
        from apps.independientes.models import CobroIndependiente, EventoIndependiente
        r = self.client.post(f'/api/admin/independiente/cobros/{self.cobro.pk}/anular/',
                             {'motivo': 'Me equivoqué'}, content_type='application/json')
        self.assertEqual(r.status_code, 200, r.content)
        cobro = CobroIndependiente.objects.get(pk=self.cobro.pk)
        self.assertTrue(cobro.anulado)
        self.assertEqual(cobro.motivo_anulacion, 'Me equivoqué')
        self.cita_cobrada.refresh_from_db()
        self.assertEqual(self.cita_cobrada.status, 'confirmed')
        self.assertTrue(EventoIndependiente.objects.filter(accion='cobro_anulado', objeto_id=cobro.pk).exists())
        # Se puede volver a cobrar (el cobro anulado no estorba).
        r = self.client.post('/api/admin/independiente/cobros/', {'booking_id': self.cita_cobrada.id},
                             content_type='application/json')
        self.assertEqual(r.status_code, 201, r.content)
        # Anular dos veces → 400.
        r = self.client.post(f'/api/admin/independiente/cobros/{self.cobro.pk}/anular/', {},
                             content_type='application/json')
        self.assertEqual(r.status_code, 400)

    def test_anular_con_la_hora_ya_ocupada_avisa(self):
        from datetime import time as _t
        Booking.objects.create(
            client_name='Nueva', client_phone='3005550001', barber=self.indep, service=self.servicio,
            date=self.cita_cobrada.date, time=_t(11, 30), duration_minutes=60,
            price=self.servicio.price, status='confirmed')
        r = self.client.post(f'/api/admin/independiente/cobros/{self.cobro.pk}/anular/', {},
                             content_type='application/json')
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.json()['aviso'])
        self.cita_cobrada.refresh_from_db()
        self.assertEqual(self.cita_cobrada.status, 'completed')

    def test_gasto_no_crea_expense_y_se_anula(self):
        from apps.cashflow.models import Expense
        r = self.client.post('/api/admin/independiente/gastos/', {
            'fecha': self.hoy.isoformat(), 'categoria': 'herramientas', 'descripcion': 'Máquina',
            'monto': '120.000', 'metodo': 'efectivo'}, content_type='application/json')
        self.assertEqual(r.status_code, 201, r.content)
        g = r.json()['gasto']
        self.assertEqual(g['monto'], 120000)
        self.assertFalse(Expense.objects.exists())
        r = self.client.post('/api/admin/independiente/gastos/', {
            'categoria': 'pago_local', 'descripcion': 'x', 'monto': 1000}, content_type='application/json')
        self.assertEqual(r.status_code, 400)   # no existe "pago al local" (D5b)
        r = self.client.post(f'/api/admin/independiente/gastos/{g["id"]}/anular/', {'motivo': 'x'},
                             content_type='application/json')
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.json()['gasto']['anulado'])

    def test_resumen_por_dia_y_mes_sin_anulados(self):
        from apps.independientes import services
        cita = self._cita(hora='12:00')
        services.cobrar(barber=self.indep, booking=cita, user=self.indep_user, descuento=10000,
                        metodo='transferencia')
        anulado = services.registrar_gasto(barber=self.indep, user=self.indep_user, fecha=self.hoy,
                                           categoria='otros', descripcion='Anulado', monto=5000)
        services.anular_gasto(gasto=anulado, user=self.indep_user)
        desde = (self.hoy.replace(day=1) if self.cita_cobrada.date.month == self.hoy.month
                 else self.cita_cobrada.date)
        r = self.client.get(f'/api/admin/independiente/resumen/?desde={desde}&hasta={self.hoy}')
        t = r.json()['totales']
        self.assertEqual(t['servicios'], 2)
        self.assertEqual(t['bruto'], 80000)
        self.assertEqual(t['descuentos'], 10000)
        self.assertEqual(t['propinas'], 987654 - 40000)
        self.assertEqual(t['ingresos'], 987654 + 30000)
        self.assertEqual(t['gastos'], 987654)
        self.assertEqual(t['neto'], 30000)
        j = r.json()
        self.assertEqual(j['por_metodo']['transferencia'], 30000)
        self.assertEqual(j['efectivo_en_mano'], 987654 - 987654)
        self.assertEqual(j['gastos_por_categoria']['productos'], 987654)
        r = self.client.get(f'/api/admin/independiente/resumen/?desde={desde}&hasta={self.hoy}&agrupar=mes')
        self.assertTrue(all(len(f['periodo']) == 7 for f in r.json()['filas']))

    def test_csv_solo_lo_suyo_y_deja_rastro(self):
        from apps.independientes.models import EventoIndependiente
        desde = self.hoy.replace(day=1) - __import__('datetime').timedelta(days=31)
        r = self.client.get(f'/api/admin/independiente/exportar.csv?desde={desde}&hasta={self.hoy}')
        self.assertEqual(r.status_code, 200)
        self.assertIn('text/csv', r['Content-Type'])
        texto = r.content.decode('utf-8-sig')
        self.assertIn('ZZ_PRIV_GASTO', texto)
        self.assertIn('987654', texto)
        self.assertNotIn('Cliente Local', texto)
        self.assertTrue(EventoIndependiente.objects.filter(accion='exportacion', user=self.indep_user).exists())

    def test_servicios_sin_consulta_ni_exclusivos_de_otro(self):
        from apps.independientes.services import servicios_para
        ids = set(servicios_para(self.indep).values_list('id', flat=True))
        self.assertIn(self.servicio.id, ids)
        self.assertNotIn(self.servicio_color.id, ids)
        self.assertNotIn(self.servicio_frank.id, ids)
        # Una cita (vieja o colada) con un exclusivo de Frank no se cobra aquí.
        cita = self._cita(servicio=self.servicio_frank, hora='17:00')
        r = self.client.post('/api/admin/independiente/cobros/', {'booking_id': cita.id},
                             content_type='application/json')
        self.assertEqual(r.status_code, 400)

    def test_walkin_del_dueno_con_exclusivo_o_consulta_rechazado(self):
        for servicio in (self.servicio_frank, self.servicio_color):
            r = self.client.post('/api/admin/bookings/walk-in/', {
                'service_id': servicio.id, 'barber_id': 'any', 'date': self.dia.isoformat(),
                'time': '12:00', 'client_name': 'X'}, content_type='application/json')
            self.assertEqual(r.status_code, 400, (servicio.name, r.content))

    def test_cobrar_cita_de_otro_barbero_no(self):
        from apps.independientes import services
        with self.assertRaises(services.ErrorIndependiente):
            services.cobrar(barber=self.indep, booking=self.cita_local, user=self.indep_user)

