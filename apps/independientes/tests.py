"""Pruebas del perfil independiente (spec 005): acceso, contabilidad, fugas."""
from django.contrib.auth.models import Group, User
from django.test import TestCase, override_settings

from apps.barbers.models import Barber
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

    def test_barberos_de_soporte_un_solo_cristian(self):
        # Juan, 15-dic-2026: en Barberos soporte veía dos "Cristian" (la ficha
        # vieja del local, inactiva, y el perfil independiente).
        def ids(user):
            self.client.force_login(user)
            r = self.client.get('/api/admin/barbers/')
            self.assertEqual(r.status_code, 200)
            return {b['id'] for b in r.json()}

        soporte = ids(self.soporte)
        self.assertIn(self.indep.id, soporte)
        self.assertNotIn(self.cristian_local.id, soporte)
        # No se borra ni se esconde del todo: el detalle por id sigue abriendo.
        self.assertEqual(self.client.get(f'/api/admin/barbers/{self.cristian_local.id}/').status_code, 200)
        self.assertTrue(Barber.objects.filter(pk=self.cristian_local.pk).exists())

        # Los socios no ven al independiente: siguen viendo la ficha del local.
        camilo = ids(self.camilo)
        self.assertIn(self.cristian_local.id, camilo)
        self.assertNotIn(self.indep.id, camilo)

        # Si se deshace el perfil (el local vuelve a estar disponible), reaparece.
        Barber.objects.filter(pk=self.cristian_local.pk).update(is_available=True)
        self.assertIn(self.cristian_local.id, ids(self.soporte))

    def test_ficha_del_local_dice_que_atiende_como_independiente(self):
        # Cristian, 22-dic-2026: como socio veía su ficha vieja "Inactivo" y
        # creía que no recibía reservas.
        def fichas():
            return {b['id']: b['atiende_independiente']
                    for b in self.client.get('/api/admin/barbers/').json()}

        self.assertFalse(Barber.objects.get(pk=self.cristian_local.pk).is_available)
        for user in (self.camilo, self.cristian_admin):
            self.client.force_login(user)
            datos = fichas()
            self.assertTrue(datos[self.cristian_local.id], user.username)
            self.assertFalse(datos[self.frank.id])
        # Un barbero inactivo sin perfil independiente sigue "Inactivo".
        Barber.objects.filter(pk=self.frank.pk).update(is_available=False)
        self.assertFalse(fichas()[self.frank.id])
        # Y si el perfil independiente se oculta, la ficha vuelve a "Inactivo".
        Barber.objects.filter(pk=self.indep.pk).update(is_available=False)
        self.assertFalse(fichas()[self.cristian_local.id])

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


def _rutas_get():
    """Todas las rutas del proyecto (menos `/django-admin/`, que va aparte)."""
    from django.urls import get_resolver
    from django.urls.resolvers import URLResolver
    rutas = []

    def walk(pats, prefijo=''):
        for p in pats:
            if isinstance(p, URLResolver):
                walk(p.url_patterns, prefijo + str(p.pattern))
            else:
                rutas.append(prefijo + str(p.pattern))
    walk(get_resolver().url_patterns)
    return [r for r in rutas if not r.startswith('django-admin') and not r.startswith('^')]


# Rutas que no se recorren con GET: cierran la sesión o corren comandos.
_SALTAR = ('logout', 'salir', 'init-soporte', 'eliminar', 'delete', 'limpiar', 'generar-snapshot',
           'bloquear', 'fix-frank', '<str:signed_id>', '<str:token>', '<path:')


@override_settings(SECURE_SSL_REDIRECT=False)
class FugasIndependienteTests(EscenarioIndependiente, TestCase):
    """CA-27: recorre TODAS las URLs (GET) y TODO `admin.site._registry` como
    Camilo, `cristian.admin`, Frank y un admin, y busca los marcadores de los
    datos privados del independiente (cliente, teléfono, nota, montos, gasto).
    Si alguien agrega mañana una vista o un modelo sin filtro, esta prueba falla."""

    def setUp(self):
        from unittest import mock
        self.armar_escenario()
        # Los correos van en hilos: en la prueba corren en línea (sin cerrar la conexión).
        self._hilos = mock.patch('threading.Thread', _HiloEnLinea)
        self._hilos.start()
        self.addCleanup(self._hilos.stop)

    def _cuerpo(self, r):
        if getattr(r, 'streaming', False):
            return b''.join(r.streaming_content).decode('utf-8', 'ignore')
        return r.content.decode('utf-8', 'ignore')

    def _fugas(self, texto, donde):
        from apps.independientes.escenario_pruebas import MARCADORES
        return [f'"{m}" en {donde}' for m in MARCADORES if m in texto]

    def _sin_marcadores(self, texto, donde):
        fugas = self._fugas(texto, donde)
        self.assertFalse(fugas, fugas)

    def _urls(self):
        from apps.independientes.escenario_pruebas import PRIV_TELEFONO
        import re
        ids = {
            'booking_id': self.cita_indep.pk, 'barber_id': self.indep.pk, 'pk': self.indep.pk,
            'cobro_id': self.cobro.pk, 'gasto_id': self.gasto.pk,
        }
        for ruta in _rutas_get():
            if any(s in ruta for s in _SALTAR):
                continue
            url = '/' + re.sub(r'<str:phone>', PRIV_TELEFONO, ruta)
            url = re.sub(r'<int:(\w+)>', lambda m: str(ids.get(m.group(1), self.cita_indep.pk)), url)
            if '<' in url:
                continue
            yield url
            if '<' not in ruta:
                yield url + f'?barber={self.indep.pk}&barber_id={self.indep.pk}'
            if '<int:pk>' in ruta:   # el mismo pk como cita
                yield '/' + ruta.replace('<int:pk>', str(self.cita_indep.pk))

    def test_ninguna_url_del_panel_ni_la_api_muestra_lo_privado(self):
        from apps.independientes.escenario_pruebas import PRIV_TELEFONO
        urls = list(self._urls())
        self.assertGreater(len(urls), 100)
        fugas = []
        for user in (self.camilo, self.cristian_admin, self.frank_user, self.admin_user):
            self.login(user)
            for url in urls:
                r = self.client.get(url)
                if r.status_code == 200:
                    cuerpo = self._cuerpo(r)
                    if PRIV_TELEFONO in url:   # el teléfono de la URL se devuelve tal cual: no es fuga
                        cuerpo = cuerpo.replace(f'"phone":"{PRIV_TELEFONO}"', '')
                    fugas += self._fugas(cuerpo, f'{url} como {user.username}')
        self.assertFalse(fugas, '\n'.join(fugas))

    def test_django_admin_no_muestra_lo_privado(self):
        from django.contrib import admin
        from django.urls import reverse
        fugas = []
        for user in (self.camilo, self.cristian_admin):
            self.login(user)
            for model in admin.site._registry:
                meta = model._meta
                url = reverse(f'admin:{meta.app_label}_{meta.model_name}_changelist')
                # (la búsqueda va con trozos que no son marcadores: el buscador repite lo escrito)
                for q in ('', '?q=ZZ_PRIV', '?q=999000'):
                    r = self.client.get(url + q)
                    if r.status_code == 200:
                        fugas += self._fugas(self._cuerpo(r), f'{url}{q} como {user.username}')
        self.assertFalse(fugas, '\n'.join(fugas))

    def test_bitacora_y_correo_del_local_sin_lo_privado(self):
        from django.core import mail
        from apps.analytics.models import AuditLog
        from apps.independientes.escenario_pruebas import PRIV_CLIENTE, PRIV_TELEFONO
        # Lo que hacen el dueño, soporte y el cliente con citas privadas.
        self.login(self.indep_user)
        r = self.client.post('/api/admin/bookings/walk-in/', {
            'service_id': self.servicio.pk, 'barber_id': 'any', 'date': self.dia.isoformat(),
            'time': '17:00', 'client_name': PRIV_CLIENTE, 'client_phone': PRIV_TELEFONO,
        }, content_type='application/json')
        self.assertEqual(r.status_code, 201, r.content)
        nueva = Booking.objects.get(pk=r.json()['id'])
        r = self.client.post(f'/api/admin/bookings/{nueva.pk}/reschedule/', {
            'date': self.dia.isoformat(), 'time': '18:00'}, content_type='application/json')
        self.assertEqual(r.status_code, 200, r.content)
        r = self.client.patch(f'/api/admin/bookings/{nueva.pk}/', {'status': 'cancelled'},
                              content_type='application/json')
        self.assertEqual(r.status_code, 200, r.content)
        self.login(self.soporte)
        r = self.client.patch(f'/api/admin/bookings/{self.cita_indep.pk}/', {'notes': 'ZZ_PRIV_NOTA 2'},
                              content_type='application/json')
        self.assertEqual(r.status_code, 200, r.content)
        # Reserva web y cancelación del cliente por "Tu reserva".
        self.client.logout()
        r = self.client.post('/api/bookings/', {
            'client_name': PRIV_CLIENTE, 'client_phone': PRIV_TELEFONO, 'client_email': 'zz_priv@example.com',
            'service_id': self.servicio.pk, 'barber_id': self.indep.pk, 'date': self.dia.isoformat(),
            'time': '12:00', 'privacy_accepted': True,
        }, content_type='application/json')
        self.assertEqual(r.status_code, 201, r.content)
        web = Booking.objects.get(pk=r.json()['id'])
        from django.core.signing import Signer
        r = self.client.post(f'/reserva/{Signer().sign(web.pk)}/', {'action': 'cancel'})
        self.assertIn(r.status_code, (200, 302))
        web.refresh_from_db()
        self.assertEqual(web.status, 'cancelled')

        for log in AuditLog.objects.all():
            self._sin_marcadores(f'{log.object_repr} {log.changes} {log.extra_data}', f'AuditLog #{log.pk}')
        for m in mail.outbox:
            if 'zz_priv@example.com' in m.to:
                continue   # el correo al propio cliente sí lleva sus datos
            self._sin_marcadores(f'{m.subject} {m.body} {m.alternatives}', f'correo a {m.to}')
        # Y todo quedó en la bitácora privada.
        from apps.independientes.models import EventoIndependiente
        acciones = set(EventoIndependiente.objects.values_list('accion', flat=True))
        self.assertTrue({'cita_creada', 'cita_reagendada', 'cita_cancelada'} <= acciones, acciones)

@override_settings(SECURE_SSL_REDIRECT=False)
class DjangoAdminIndependienteTests(EscenarioIndependiente, TestCase):
    """CA-23 (design §3.6): Camilo y `cristian.admin` siguen siendo
    superusuarios de Django, pero no pueden apoderarse de `soporte` ni del
    perfil independiente, ni leer o asignarle citas, desde `/django-admin/`."""

    def setUp(self):
        self.armar_escenario()

    def _ids_changelist(self, url):
        r = self.client.get(url)
        self.assertEqual(r.status_code, 200, url)
        return set(r.context['cl'].queryset.values_list('pk', flat=True))

    def test_usuarios_protegidos_no_se_ven_ni_se_tocan(self):
        for socio in (self.camilo, self.cristian_admin):
            self.login(socio)
            ids = self._ids_changelist('/django-admin/auth/user/')
            self.assertNotIn(self.soporte.pk, ids)
            self.assertNotIn(self.indep_user.pk, ids)
            self.assertIn(self.frank_user.pk, ids)
            self.assertIn(self.soporte_tecnico.pk, ids)   # P-1b: no es soporte
            for cuenta in (self.soporte, self.indep_user):
                r = self.client.get(f'/django-admin/auth/user/{cuenta.pk}/change/')
                self.assertNotEqual(r.status_code, 200)
                r = self.client.post(f'/django-admin/auth/user/{cuenta.pk}/password/', {
                    'password1': 'ClaveNueva.2026x', 'password2': 'ClaveNueva.2026x'})
                self.assertIn(r.status_code, (403, 404))
                r = self.client.post(f'/django-admin/auth/user/{cuenta.pk}/delete/', {'post': 'yes'})
                self.assertNotEqual(r.status_code, 200)
        for cuenta in (self.soporte, self.indep_user):
            cuenta.refresh_from_db()
            self.assertTrue(cuenta.check_password('x'))
            self.assertTrue(User.objects.filter(pk=cuenta.pk).exists())

    def test_nadie_se_renombra_soporte(self):
        from django.forms.models import model_to_dict
        from apps.users.admin import UsuarioChangeForm, UsuarioCreationForm
        datos = model_to_dict(self.camilo)
        datos['username'] = 'Soporte'
        form = UsuarioChangeForm(datos, instance=self.camilo)
        self.assertFalse(form.is_valid())
        self.assertIn('username', form.errors)
        form = UsuarioCreationForm({'username': 'soporte', 'password1': 'ClaveNueva.2026x',
                                    'password2': 'ClaveNueva.2026x'})
        self.assertFalse(form.is_valid())
        self.assertIn('username', form.errors)
        # Un nombre normal sí pasa.
        form = UsuarioCreationForm({'username': 'nuevo.barbero', 'password1': 'ClaveNueva.2026x',
                                    'password2': 'ClaveNueva.2026x'})
        self.assertTrue(form.is_valid(), form.errors)

    def test_barbero_independiente_fuera_y_campos_de_solo_lectura(self):
        from django.contrib import admin
        from django.test import RequestFactory
        self.login(self.camilo)
        ids = self._ids_changelist('/django-admin/barbers/barber/')
        self.assertNotIn(self.indep.pk, ids)
        self.assertIn(self.cristian_local.pk, ids)
        r = self.client.get(f'/django-admin/barbers/barber/{self.indep.pk}/change/')
        self.assertNotEqual(r.status_code, 200)
        req = RequestFactory().get('/django-admin/')
        req.user = self.camilo
        ma = admin.site._registry[Barber]
        campos = set(ma.get_readonly_fields(req, self.cristian_local))
        self.assertTrue({'user', 'es_independiente', 'misma_persona', 'is_available'} <= campos, campos)
        self.assertNotIn('is_available', ma.get_readonly_fields(req, self.frank))
        req.user = self.soporte
        self.assertEqual(list(ma.get_readonly_fields(req, self.cristian_local)), [])
        # Desde la página: el formulario de CristianLocal no trae is_available editable.
        r = self.client.get(f'/django-admin/barbers/barber/{self.cristian_local.pk}/change/')
        self.assertEqual(r.status_code, 200)
        self.assertNotIn('is_available', r.context['adminform'].form.fields)

    def test_citas_y_perfiles_sin_lo_privado(self):
        self.login(self.camilo)
        ids = self._ids_changelist('/django-admin/bookings/booking/')
        self.assertNotIn(self.cita_indep.pk, ids)
        self.assertIn(self.cita_local.pk, ids)
        r = self.client.get(f'/django-admin/bookings/booking/{self.cita_indep.pk}/change/')
        self.assertNotEqual(r.status_code, 200)
        r = self.client.get('/django-admin/bookings/booking/add/')
        opciones = set(r.context['adminform'].form.fields['barber'].queryset.values_list('pk', flat=True))
        self.assertNotIn(self.indep.pk, opciones)
        self.assertIn(self.frank.pk, opciones)
        from apps.users.models import UserProfile
        ids = self._ids_changelist('/django-admin/users/userprofile/')
        protegidos = set(UserProfile.objects.filter(
            user__in=[self.soporte, self.indep_user]).values_list('pk', flat=True))
        self.assertFalse(ids & protegidos)

    def test_contabilidad_privada_solo_para_soporte_y_en_lectura(self):
        for url in ('/django-admin/independientes/cobroindependiente/',
                    '/django-admin/independientes/gastoindependiente/',
                    '/django-admin/independientes/eventoindependiente/'):
            self.login(self.camilo)
            self.assertEqual(self.client.get(url).status_code, 403)
            self.login(self.soporte_tecnico)
            self.assertEqual(self.client.get(url).status_code, 403)
            self.login(self.soporte)
            self.assertEqual(self.client.get(url).status_code, 200)
            self.assertEqual(self.client.get(url + 'add/').status_code, 403)
        self.login(self.camilo)
        self.assertNotIn('independientes', self.client.get('/django-admin/').content.decode().lower())

    def test_soporte_si_ve_todo(self):
        self.login(self.soporte)
        self.assertIn(self.indep_user.pk, self._ids_changelist('/django-admin/auth/user/'))
        self.assertIn(self.indep.pk, self._ids_changelist('/django-admin/barbers/barber/'))
        self.assertIn(self.cita_indep.pk, self._ids_changelist('/django-admin/bookings/booking/'))


@override_settings(SECURE_SSL_REDIRECT=False)
class SoporteIndependientesPaginaTests(EscenarioIndependiente, TestCase):
    """CA-25: la página de soporte es solo de soporte y cada visita queda en la
    bitácora privada del perfil."""

    URL = '/admin-panel/soporte/independientes/'

    def setUp(self):
        self.armar_escenario()

    def test_solo_soporte(self):
        for user in (self.camilo, self.cristian_admin, self.frank_user, self.admin_user,
                     self.soporte_tecnico, self.indep_user):
            self.login(user)
            self.assertEqual(self.client.get(self.URL).status_code, 404, user.username)

    def test_soporte_ve_y_queda_en_la_bitacora(self):
        from apps.independientes.escenario_pruebas import PRIV_CLIENTE, PRIV_GASTO
        from apps.independientes.models import EventoIndependiente
        self.login(self.soporte)
        r = self.client.get(self.URL)
        self.assertEqual(r.status_code, 200)
        html = r.content.decode()
        self.assertIn(PRIV_CLIENTE, html)
        self.assertIn(PRIV_GASTO, html)
        self.assertIn('987.654', html)
        ev = EventoIndependiente.objects.filter(accion='consulta_soporte', user=self.soporte).last()
        self.assertIsNotNone(ev)
        self.assertEqual(ev.datos.get('vista'), 'pagina_soporte')
        self.assertEqual(self.client.get(self.URL + '?barber=abc').status_code, 404)
        self.assertEqual(self.client.get(self.URL + f'?barber={self.frank.pk}').status_code, 404)

    def test_el_menu_de_soporte_trae_el_enlace(self):
        self.login(self.soporte)
        self.assertIn(self.URL, self.client.get('/admin-panel/').content.decode())
        self.login(self.camilo)
        self.assertNotIn(self.URL, self.client.get('/admin-panel/').content.decode())

class CrearPerfilIndependienteTests(TestCase):
    """CA-28: el comando crea el perfil, lo enlaza, oculta al del local, copia
    solo la ficha pública, no copia franjas, bloqueos ni citas, es idempotente
    y `--mover-portafolio` pasa galería y reels."""

    def setUp(self):
        from datetime import time, timedelta
        from decimal import Decimal
        from django.utils import timezone
        from apps.barbers.models import BarberUnavailability, BarberWorkHours, GalleryImage, Reel
        from apps.roi.models import Partner
        from apps.services.models import Service
        from apps.users.models import Barbershop, UserProfile
        self.shop = Barbershop.objects.create(name='Área 30 Test')
        self.cristian_admin = User.objects.create_user(
            'cristian.admin', password='x', is_staff=True, is_superuser=True, email='c@x.co')
        UserProfile.objects.create(user=self.cristian_admin, role='superadmin', barbershop=self.shop)
        Partner.objects.create(user=self.cristian_admin, display_name='Cristian', share_percentage=50)
        self.servicio = Service.objects.create(name='Corte', slug='corte-t', price=Decimal('30000'),
                                               duration_minutes=60)
        self.local = Barber.objects.create(
            user=self.cristian_admin, barbershop=self.shop, display_name='Cristian', bio='Bio pública',
            color_tag='#123456', display_order=3, commission_percentage=Decimal('50'),
            schedule={'monday': {'start': '11:00', 'end': '19:00'}}, avatar='barbers/cristian.jpg')
        self.local.specialties.add(self.servicio)
        hoy = timezone.localdate()
        BarberWorkHours.objects.create(barber=self.local, date_from=hoy, date_to=hoy + timedelta(days=7),
                                       start_time=time(10, 0), end_time=time(12, 0))
        BarberUnavailability.objects.create(barber=self.local, date=hoy + timedelta(days=2),
                                            start_time=time(10, 0), end_time=time(11, 0))
        self.cita = Booking.objects.create(
            client_name='Cliente viejo', client_phone='3001112222', barber=self.local,
            service=self.servicio, date=hoy + timedelta(days=3), time=time(10, 0),
            duration_minutes=60, price=Decimal('30000'), status='confirmed')
        self.foto = GalleryImage.objects.create(image='gallery/x.jpg', barber=self.local)
        self.reel = Reel.objects.create(video='reels/x.mp4', barber=self.local)

    def _correr(self, *extra):
        import io
        from django.core.management import call_command
        out = io.StringIO()
        call_command('crear_perfil_independiente', '--username', 'cristian.barber',
                     '--nombre-publico', 'cristian.barber', '--misma-persona-que', 'cristian.admin',
                     *extra, stdout=out)
        return out.getvalue()

    def test_crea_enlaza_oculta_y_copia_solo_la_ficha(self):
        from apps.analytics.models import AuditLog
        from apps.independientes.models import EventoIndependiente
        salida = self._correr()
        self.assertIn('Contraseña temporal', salida)
        user = User.objects.get(username='cristian.barber')
        self.assertFalse(user.is_staff or user.is_superuser)
        self.assertEqual(user.email, '')            # P-5: sin correo
        self.assertEqual(user.profile.role, 'barber')
        indep = user.barber_profile
        self.local.refresh_from_db()
        self.assertTrue(indep.es_independiente)
        self.assertEqual(indep.misma_persona_id, self.local.pk)
        self.assertTrue(indep.is_available)
        self.assertFalse(self.local.is_available)
        self.assertTrue(indep.only_custom_hours)
        self.assertEqual((indep.bio, indep.color_tag, indep.display_order, indep.schedule, indep.avatar.name),
                         ('Bio pública', '#123456', 3, self.local.schedule, 'barbers/cristian.jpg'))
        self.assertEqual(list(indep.specialties.all()), [self.servicio])
        # De cero: sin franjas, bloqueos ni citas; las del local siguen con él.
        self.assertFalse(indep.work_hours.exists())
        self.assertFalse(indep.unavailabilities.exists())
        self.assertFalse(Booking.objects.filter(barber=indep).exists())
        self.cita.refresh_from_db()
        self.assertEqual(self.cita.barber_id, self.local.pk)
        # Sin --mover-portafolio el portafolio se queda.
        self.foto.refresh_from_db()
        self.assertEqual(self.foto.barber_id, self.local.pk)
        self.assertEqual(EventoIndependiente.objects.filter(barber=indep, accion='creacion').count(), 1)
        aviso = AuditLog.objects.filter(model_name='Barber', object_id=self.local.pk).last()
        self.assertIsNotNone(aviso)
        self.assertNotIn('cristian.barber', f'{aviso.object_repr} {aviso.extra_data}')
        user.refresh_from_db()
        self.assertTrue(user.check_password(salida.split('Contraseña temporal: ')[1].split()[0]))

    def test_idempotente(self):
        from apps.independientes.models import EventoIndependiente
        self._correr()
        indep = Barber.objects.get(user__username='cristian.barber')
        indep.bio = 'La cambió él'
        indep.save()
        Barber.objects.filter(pk=self.local.pk).update(is_available=True)   # alguien lo reactivó
        salida = self._correr()
        self.assertNotIn('Contraseña temporal', salida)
        self.assertEqual(Barber.objects.filter(es_independiente=True).count(), 1)
        self.assertEqual(User.objects.filter(username='cristian.barber').count(), 1)
        indep.refresh_from_db()
        self.local.refresh_from_db()
        self.assertEqual(indep.bio, 'La cambió él')
        self.assertFalse(self.local.is_available)
        self.assertEqual(EventoIndependiente.objects.filter(accion='creacion').count(), 1)

    def test_mover_portafolio(self):
        salida = self._correr('--mover-portafolio')
        indep = Barber.objects.get(user__username='cristian.barber')
        self.foto.refresh_from_db()
        self.reel.refresh_from_db()
        self.assertEqual((self.foto.barber_id, self.reel.barber_id), (indep.pk, indep.pk))
        self.assertIn('1 foto(s) y 1 reel(s)', salida)

    def test_con_correo_opcional(self):
        self._correr('--email', 'cristian.barber@example.com')
        self.assertEqual(User.objects.get(username='cristian.barber').email, 'cristian.barber@example.com')

    def test_rechazos(self):
        import io
        from django.core.management import call_command
        from django.core.management.base import CommandError
        from apps.users.models import UserProfile
        frank = User.objects.create_user('frank', password='x', is_staff=True)
        UserProfile.objects.create(user=frank, role='operational_admin', barbershop=self.shop)
        sin_barbero = User.objects.create_user('sinbarbero', password='x')
        casos = (
            ('soporte', 'cristian.admin'),        # nombre reservado
            ('frank', 'cristian.admin'),          # cuenta de staff
            ('nuevo', 'sinbarbero'),              # sin barbero del local
            ('cristian.admin', 'cristian.admin'),  # la misma cuenta
        )
        for username, local in casos:
            with self.assertRaises(CommandError, msg=username):
                call_command('crear_perfil_independiente', '--username', username,
                             '--nombre-publico', 'X', '--misma-persona-que', local, stdout=io.StringIO())
        self.assertFalse(Barber.objects.filter(es_independiente=True).exists())
        self.local.refresh_from_db()
        self.assertTrue(self.local.is_available)
        self.assertFalse(User.objects.filter(username='nuevo').exists())
        self.assertIsNotNone(sin_barbero)


from apps.independientes.escenario_pruebas import HiloEnLinea as _HiloEnLinea  # noqa: E402


class CambioDePanelTests(EscenarioIndependiente, TestCase):
    """Spec 008: interruptor "Administrador / Barbero" de Cristian."""

    URL = '/admin-panel/cambiar-panel/'

    def setUp(self):
        self.armar_escenario(con_contabilidad=False)

    def _sesion(self):
        from django.contrib.auth import get_user
        return get_user(self.client)

    def _eventos(self):
        from apps.independientes.models import EventoIndependiente
        return list(EventoIndependiente.objects.filter(accion='cambio_de_panel')
                    .values_list('datos__a', flat=True).order_by('id'))

    def test_de_administrador_a_barbero_y_de_vuelta(self):
        self.login(self.cristian_admin)
        r = self.client.post(self.URL)
        self.assertRedirects(r, '/admin-panel/barbers/my-agenda/', fetch_redirect_response=False)
        self.assertEqual(self._sesion(), self.indep_user)
        r = self.client.get('/admin-panel/barbers/my-agenda/')
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.context['panel_switch'], {'actual': 'barbero'})

        r = self.client.post(self.URL)
        self.assertRedirects(r, '/admin-panel/', fetch_redirect_response=False)
        self.assertEqual(self._sesion(), self.cristian_admin)
        self.assertEqual(self._eventos(), ['barbero', 'administrador'])

    def test_entrando_directo_como_barbero_no_pasa_al_administrador(self):
        self.login(self.indep_user)
        r = self.client.get('/admin-panel/barbers/my-agenda/')
        self.assertIsNone(r.context['panel_switch'])
        self.assertNotContains(r, 'panel-switch')
        r = self.client.post(self.URL)
        self.assertEqual(r.status_code, 403)
        self.assertEqual(self._sesion(), self.indep_user)

    def test_otras_cuentas_no_tienen_interruptor(self):
        for user in (self.camilo, self.frank_user, self.admin_user, self.santiago_user, self.soporte):
            with self.subTest(user=user.username):
                self.login(user)
                r = self.client.post(self.URL)
                self.assertEqual(r.status_code, 403)
                self.assertEqual(self._sesion(), user)
        self.assertEqual(self._eventos(), [])

    def test_solo_con_post(self):
        self.login(self.cristian_admin)
        self.assertEqual(self.client.get(self.URL).status_code, 405)
        self.assertEqual(self._sesion(), self.cristian_admin)

    def test_con_el_independiente_inactivo_no_hay_cambio(self):
        self.indep_user.is_active = False
        self.indep_user.save()
        self.login(self.cristian_admin)
        r = self.client.get('/admin-panel/')
        self.assertIsNone(r.context['panel_switch'])
        self.assertEqual(self.client.post(self.URL).status_code, 403)

    def test_panel_de_administrador_sin_cosas_de_barbero(self):
        self.login(self.cristian_admin)
        r = self.client.get('/admin-panel/')
        self.assertEqual(r.context['panel_switch'], {'actual': 'administrador'})
        self.assertContains(r, 'class="panel-switch"')
        self.assertNotContains(r, 'data-section="my_agenda"')
        self.assertNotContains(r, 'data-section="my_stats"')
        # Franko (admin operativo y barbero) sigue como hoy
        self.login(self.frank_user)
        r = self.client.get('/admin-panel/')
        self.assertNotContains(r, 'panel-switch')
        self.assertContains(r, 'data-section="my_agenda"')

    def test_en_modo_administrador_sigue_sin_ver_lo_privado(self):
        self.login(self.cristian_admin)
        # La página la protege @independiente_required (redirige fuera); la API, con 403.
        self.assertNotEqual(self.client.get('/admin-panel/independiente/caja/').status_code, 200)
        self.assertEqual(self.client.get('/api/admin/independiente/cobros/').status_code, 403)


class EstadoAgendaTests(EscenarioIndependiente, TestCase):
    """Spec 010: Activo / Sin agenda disponible / Inactivo según la agenda real."""

    def setUp(self):
        from datetime import time
        from unittest.mock import patch
        self.armar_escenario(con_contabilidad=False)
        Barber.objects.filter(pk=self.indep.pk).update(only_custom_hours=True)
        Booking.objects.all().delete()   # sin citas: la hora libre es la de la franja
        # Mismo horario todos los días: que no dependa de domingos ni festivos.
        parche = patch.object(Barber, '_base_day_window', return_value={
            'start': time(9, 0), 'end': time(20, 0), 'last_start': None, 'source': 'schedule'})
        parche.start()
        self.addCleanup(parche.stop)

    def _abrir(self, dias):
        from datetime import time, timedelta
        from django.utils import timezone
        from apps.barbers.models import BarberWorkHours
        dia = timezone.localdate() + timedelta(days=dias)
        return BarberWorkHours.objects.create(barber=self.indep, date_from=dia, date_to=dia,
                                              start_time=time(10, 0), end_time=time(18, 0))

    def _agenda(self):
        self.client.force_login(self.indep_user)
        return self.client.get('/api/admin/my-agenda/').json()['agenda_independiente']

    def _ficha(self, user, barber):
        self.client.force_login(user)
        return {b['id']: b for b in self.client.get('/api/admin/barbers/').json()}[barber.pk]

    def test_texto_de_la_proxima_hora(self):
        from datetime import date
        from apps.barbers.availability import texto_proxima
        hoy = date(2026, 12, 24)
        self.assertEqual(texto_proxima(hoy, '14:00', hoy), 'hoy 2:00\xa0p.\xa0m.')
        self.assertEqual(texto_proxima(date(2026, 12, 25), '00:30', hoy), 'mañana 12:30\xa0a.\xa0m.')
        self.assertEqual(texto_proxima(date(2026, 12, 26), '12:00', hoy), 'sáb 26 dic 12:00\xa0p.\xa0m.')

    def test_cambia_solo_con_las_franjas(self):
        self.assertEqual(self._agenda(), {'estado': 'sin_agenda', 'proxima': None})
        franja = self._abrir(1)
        self.assertEqual(self._agenda(), {'estado': 'activo', 'proxima': 'mañana 10:00\xa0a.\xa0m.'})
        franja.delete()
        self.assertEqual(self._agenda()['estado'], 'sin_agenda')

    def test_limite_de_siete_dias(self):
        franja = self._abrir(7)
        agenda = self._agenda()
        self.assertEqual(agenda['estado'], 'sin_agenda')
        self.assertTrue(agenda['proxima'])   # la web sí muestra esa hora
        franja.delete()
        self._abrir(6)
        self.assertEqual(self._agenda()['estado'], 'activo')

    def test_dia_bloqueado_no_cuenta(self):
        from datetime import time
        from apps.barbers.models import BarberUnavailability
        franja = self._abrir(1)
        BarberUnavailability.objects.create(barber=self.indep, date=franja.date_from,
                                            start_time=time(0, 0), end_time=time(23, 59))
        self.assertEqual(self._agenda()['estado'], 'sin_agenda')

    def test_perfil_apagado(self):
        self._abrir(1)
        Barber.objects.filter(pk=self.indep.pk).update(is_available=False)
        self.assertEqual(self._agenda(), {'estado': 'inactivo', 'proxima': None})

    def test_tarjeta_de_barberos(self):
        self._abrir(1)
        for user, ficha in ((self.camilo, self.cristian_local),
                            (self.cristian_admin, self.cristian_local), (self.soporte, self.indep)):
            self.assertEqual(self._ficha(user, ficha)['agenda_independiente'],
                             {'estado': 'activo', 'proxima': 'mañana 10:00\xa0a.\xa0m.'}, user.username)
        self.assertIsNone(self._ficha(self.camilo, self.frank)['agenda_independiente'])

    def test_menu_del_panel_en_los_dos_lados(self):
        self.client.force_login(self.cristian_admin)
        self.assertContains(self.client.get('/admin-panel/barbers/'), 'is-sin_agenda" id="panel-agenda"')
        self._abrir(1)
        r = self.client.get('/admin-panel/barbers/')
        self.assertContains(r, 'is-activo" id="panel-agenda"')
        self.assertContains(r, 'mañana 10:00\xa0a.\xa0m.')
        r = self.client.post('/admin-panel/cambiar-panel/', follow=True)
        self.assertContains(r, 'is-activo" id="panel-agenda"')
        for user in (self.camilo, self.soporte, self.frank_user):
            self.client.force_login(user)
            self.assertNotContains(self.client.get('/admin-panel/barbers/', follow=True), 'id="panel-agenda"')

    def test_si_el_calculo_falla_el_panel_abre(self):
        from unittest.mock import patch
        self.client.force_login(self.cristian_admin)
        with patch('apps.barbers.availability.estado_agenda', side_effect=RuntimeError), \
                self.assertLogs('apps.independientes.cambio_panel', 'ERROR'):
            r = self.client.get('/admin-panel/gallery/')
        self.assertEqual(r.status_code, 200)
        self.assertNotContains(r, 'id="panel-agenda"')

    def _reservas(self, user, activas):
        self.client.force_login(user)
        return self.client.post('/api/admin/independiente/reservas/', {'activas': activas},
                                content_type='application/json')

    def _en_la_web(self):
        from django.core.cache import cache
        cache.clear()   # /reservar/ guarda la lista hasta un minuto
        return self.indep.pk in {b['id'] for b in self.client.get('/api/reserva/barberos/').json()['barberos']}

    def test_pausar_y_reactivar(self):
        from apps.independientes.models import EventoIndependiente
        franja = self._abrir(1)
        cita = Booking.objects.create(
            client_name='Ya agendado', barber=self.indep, service=self.servicio, date=franja.date_from,
            time='15:00', duration_minutes=60, price=1, status='confirmed')
        self.assertTrue(self._en_la_web())
        r = self._reservas(self.indep_user, False)
        self.assertEqual(r.json()['agenda']['estado'], 'inactivo')
        self.assertEqual(r.json()['citas_pendientes'], 1)
        self.assertFalse(self._en_la_web())
        r = self.client.post('/api/bookings/', {
            'client_name': 'Nuevo', 'client_phone': '3001234567', 'service_id': self.servicio.pk,
            'barber_id': self.indep.pk, 'date': str(franja.date_from), 'time': '11:00', 'privacy_accepted': True},
            content_type='application/json')
        self.assertEqual(r.status_code, 400, r.content)
        self.assertEqual(r.json()['error'], 'Barbero no disponible')
        # La cita que ya tenía sigue igual y la puede mover en pausa.
        self.client.force_login(self.indep_user)
        r = self.client.post(f'/api/admin/bookings/{cita.pk}/reschedule/',
                             {'date': str(franja.date_from), 'time': '16:00'}, content_type='application/json')
        self.assertEqual(r.status_code, 200, r.content)
        cita.refresh_from_db()
        self.assertEqual(cita.status, 'confirmed')
        # Los socios lo ven en pausa.
        self.assertEqual(self._ficha(self.camilo, self.cristian_local)['agenda_independiente']['estado'], 'inactivo')
        r = self._reservas(self.indep_user, True)
        self.assertEqual(r.json()['agenda']['estado'], 'activo')
        self.assertTrue(self._en_la_web())
        self.assertEqual(list(EventoIndependiente.objects.filter(accion__startswith='reservas_')
                              .order_by('id').values_list('accion', flat=True)),
                         ['reservas_pausadas', 'reservas_reactivadas'])

    def test_solo_el_dueno_pausa(self):
        for user in (self.camilo, self.cristian_admin, self.santiago_user, self.soporte):
            self.assertIn(self._reservas(user, False).status_code, (403, 404), user.username)
        self.indep.refresh_from_db()
        self.assertTrue(self.indep.is_available)
        self.assertEqual(self._reservas(self.indep_user, 'no').status_code, 400)

    def test_no_se_reactiva_si_la_ficha_del_local_volvio(self):
        self._reservas(self.indep_user, False)
        Barber.objects.filter(pk=self.cristian_local.pk).update(is_available=True)
        self.assertEqual(self._reservas(self.indep_user, True).status_code, 400)
        self.indep.refresh_from_db()
        self.assertFalse(self.indep.is_available)
