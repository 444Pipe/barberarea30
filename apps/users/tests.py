"""Tests de merge_user_accounts: unir dos cuentas sin perder historial."""
from decimal import Decimal
from io import StringIO

from django.contrib.auth.models import User
from django.core.management import call_command
from django.test import TestCase

from apps.analytics.models import AuditLog
from apps.barbers.models import Barber, BarberUnavailability
from apps.users.models import Barbershop, UserProfile


class MergeUserAccountsTests(TestCase):
    def setUp(self):
        shop = Barbershop.objects.create(name='Área 30 Test')
        self.admin = User.objects.create_user('cristian.admin', password='x')
        UserProfile.objects.create(user=self.admin, role='superadmin', barbershop=shop)
        self.old = User.objects.create_user('cristiang', password='x', email='c@x.co')
        UserProfile.objects.create(user=self.old, role='barber', barbershop=shop)
        self.barber = Barber.objects.create(
            user=self.old, barbershop=shop, display_name='Cristian',
            commission_percentage=Decimal('50'),
        )
        BarberUnavailability.objects.create(
            barber=self.barber, date='2026-12-01', start_time='10:00', end_time='11:00',
        )
        AuditLog.objects.create(user=self.old, action='login')

    def test_simulacion_no_cambia_nada(self):
        call_command('merge_user_accounts', keep='cristian.admin', remove='cristiang', stdout=StringIO())
        self.assertTrue(User.objects.filter(username='cristiang').exists())
        self.barber.refresh_from_db()
        self.assertEqual(self.barber.user, self.old)

    def test_une_y_borra_sin_perder_el_barbero(self):
        call_command('merge_user_accounts', keep='cristian.admin', remove='cristiang',
                     email='c@x.co', role='superadmin', apply=True, stdout=StringIO())
        self.assertFalse(User.objects.filter(username='cristiang').exists())
        self.barber.refresh_from_db()
        self.assertEqual(self.barber.user, self.admin)
        self.assertEqual(BarberUnavailability.objects.filter(barber=self.barber).count(), 1)
        self.assertEqual(AuditLog.objects.filter(user=self.admin, action='login').count(), 1)
        self.assertTrue(AuditLog.objects.filter(object_repr__startswith='Unión de cuentas').exists())
        self.admin.refresh_from_db()
        self.assertTrue(self.admin.is_superuser)
        self.assertEqual(self.admin.profile.role, 'superadmin')
        self.assertEqual(self.admin.email, 'c@x.co')


class InsigniaDePerfilTests(TestCase):
    """Insignia del perfil bajo el nombre en el panel (context processor)."""

    def setUp(self):
        self.shop = Barbershop.objects.create(name='Área 30 Test')

    def _user(self, username, role, barber=False):
        u = User.objects.create_user(username, password='x', is_staff=True)
        UserProfile.objects.create(user=u, role=role, barbershop=self.shop)
        if barber:
            Barber.objects.create(user=u, barbershop=self.shop, display_name=username,
                                  commission_percentage=Decimal('50'))
        return u

    def _badge(self, user):
        from django.test import RequestFactory
        from apps.users.context_processors import admin_role_badge
        req = RequestFactory().get('/admin-panel/')
        req.user = User.objects.get(pk=user.pk)
        return admin_role_badge(req).get('panel_role')

    def test_cada_rol_con_su_etiqueta(self):
        casos = {
            ('camilorf', 'superadmin'): ('socio', 'Socio'),
            ('frank', 'operational_admin'): ('operativo', 'Admin operativo'),
            ('admin1', 'admin'): ('admin', 'Administrador'),
            ('santiago', 'barber'): ('barbero', 'Barbero'),
        }
        for (username, role), (key, label) in casos.items():
            badge = self._badge(self._user(username, role))
            self.assertEqual((badge['key'], badge['label']), (key, label), username)

    def test_cuentas_de_soporte_no_se_ven_como_socio(self):
        for username in ('soporte', 'soporte_tecnico'):
            badge = self._badge(self._user(username, 'superadmin'))
            self.assertEqual((badge['key'], badge['label']), ('soporte', 'Soporte'), username)

    def test_socio_que_tambien_es_barbero(self):
        badge = self._badge(self._user('cristian.admin', 'superadmin', barber=True))
        self.assertEqual(badge['key'], 'socio')
        self.assertTrue(badge['also_barber'])
        # Un barbero normal no repite la insignia de barbero.
        self.assertFalse(self._badge(self._user('pedro', 'barber', barber=True))['also_barber'])

    def test_sin_sesion_no_hay_insignia(self):
        from django.contrib.auth.models import AnonymousUser
        from django.test import RequestFactory
        from apps.users.context_processors import admin_role_badge
        req = RequestFactory().get('/')
        req.user = AnonymousUser()
        self.assertEqual(admin_role_badge(req), {})

    def test_el_panel_muestra_logo_e_insignia(self):
        u = self._user('soporte', 'superadmin')
        self.client.force_login(u)
        html = self.client.get('/admin-panel/').content.decode()
        self.assertIn('images/logo_area30_panel', html)
        self.assertIn('role-chip role-soporte', html)
        self.assertNotIn('Admin Panel</span>', html)


class ConfiguracionSinCursorTests(TestCase):
    """Spec 003, T5.3: en Configuración, editar o eliminar un servicio y quitar
    una fecha bloqueada solo aparecían al pasar el cursor (invisibles en el
    celular) y cuando fallaban solo decían "Error al…"."""

    def setUp(self):
        self.shop = Barbershop.objects.create(name='Área 30 Test')
        self.socio = self._usuario('socio_cfg', 'superadmin')

    def _usuario(self, username, role):
        user = User.objects.create_user(username, password='clave-segura-123')
        UserProfile.objects.create(user=user, role=role, barbershop=self.shop)
        return user

    def _plantilla(self, nombre='settings.html'):
        from django.conf import settings
        return (settings.BASE_DIR / 'templates' / 'admin' / nombre).read_text(encoding='utf-8')

    def _pagina(self):
        self.client.force_login(self.socio)
        r = self.client.get('/admin-panel/settings/')
        self.assertEqual(r.status_code, 200)
        return r.content.decode()

    def test_controles_visibles_sin_cursor(self):
        html = self._pagina()
        for accion in ('servicio-editar', 'servicio-eliminar', 'fecha-eliminar'):
            self.assertIn(f'data-act="{accion}"', html)
        self.assertIn('aria-label="Editar el servicio', html)
        self.assertIn('aria-label="Eliminar el servicio', html)
        self.assertIn('aria-label="Eliminar el bloqueo del', html)
        self.assertIn('min-h-[44px]', html)
        plantilla = self._plantilla()
        self.assertNotIn('opacity-0', plantilla)
        self.assertNotIn('group-hover:', plantilla)
        # Editar ya no mete el servicio en un onclick (un apóstrofo lo rompía).
        self.assertNotIn('openEditService(${', plantilla)

    def test_errores_claros_al_fallar(self):
        html = self._pagina()
        self.assertIn('No tienes permiso o tu sesión venció. Vuelve a iniciar sesión.', html)
        self.assertIn('No se pudo eliminar el servicio', html)
        self.assertIn('No se pudo quitar el bloqueo', html)
        self.assertIn('No se pudo guardar el servicio', html)
        self.assertIn('sin conexión. Revisa tu internet', html)
        self.assertIn('Guardando…', html)

    def test_respuestas_que_la_pagina_espera(self):
        """La página distingue 204, 403 y 404: el servidor responde así."""
        from django.test import Client
        from django.urls import reverse
        from apps.bookings.models import BlockedDate
        from apps.services.models import Service
        servicio = Service.objects.create(name='Corte Prueba', slug='corte-prueba',
                                          price=Decimal('30000'), duration_minutes=30)
        fecha = BlockedDate.objects.create(date='2026-12-25', description='Navidad')

        c = Client(enforce_csrf_checks=True)
        c.get(reverse('admin_login'))
        c.post(reverse('admin_login'), {'username': 'socio_cfg', 'password': 'clave-segura-123',
                                        'csrfmiddlewaretoken': c.cookies['csrftoken'].value})
        token = c.cookies['csrftoken'].value
        self.assertEqual(c.delete(f'/api/admin/blocked-dates/{fecha.id}/', HTTP_X_CSRFTOKEN=token).status_code, 204)
        self.assertEqual(c.delete(f'/api/admin/blocked-dates/{fecha.id}/', HTTP_X_CSRFTOKEN=token).status_code, 404)
        self.assertEqual(c.delete(f'/api/services/{servicio.id}/').status_code, 403)  # sin token CSRF

        # Un admin entra a Configuración, pero los servicios solo los cambian socios.
        self.client.force_login(self._usuario('admin_cfg', 'admin'))
        self.assertEqual(self.client.get('/admin-panel/settings/').status_code, 200)
        self.assertEqual(self.client.delete(f'/api/services/{servicio.id}/').status_code, 403)

        self.client.force_login(self.socio)
        self.assertEqual(self.client.delete(f'/api/services/{servicio.id}/').status_code, 204)
        self.assertFalse(Service.objects.filter(id=servicio.id).exists())

    def test_el_admin_no_ve_botones_de_servicios(self):
        """Juan, 11-dic-2026: los servicios solo los cambian los socios, así
        que el admin ve la lista sin "+ Crear", Editar ni Eliminar (antes los
        veía y al usarlos le salía "No tienes permiso…"). Las fechas
        bloqueadas sí las maneja el admin."""
        html = self._pagina()
        self.assertIn('const PUEDE_EDITAR_SERVICIOS = true;', html)
        self.assertIn('id="btn-crear-servicio"', html)
        self.assertNotIn('id="nota-solo-socios"', html)

        self.client.force_login(self._usuario('admin_cfg', 'admin'))
        html = self.client.get('/admin-panel/settings/').content.decode()
        self.assertIn('const PUEDE_EDITAR_SERVICIOS = false;', html)
        self.assertNotIn('id="btn-crear-servicio"', html)
        self.assertIn('Solo los socios los cambian', html)
        self.assertIn('id="btn-bloquear-fecha"', html)

    def test_ninguna_pagina_del_panel_esconde_controles_tras_el_cursor(self):
        import re
        from django.conf import settings
        patron = re.compile(r'group-hover:(?:opacity-100|visible|block|flex|inline|grid)')
        # Única excepción: el ícono de cámara sobre la foto del barbero. No es
        # un control: la foto entera se toca y debajo dice "Toca para subir foto".
        permitidas = {'barbers.html': 1}
        for ruta in sorted((settings.BASE_DIR / 'templates' / 'admin').glob('*.html')):
            encontradas = len(patron.findall(ruta.read_text(encoding='utf-8')))
            self.assertEqual(encontradas, permitidas.get(ruta.name, 0), ruta.name)
