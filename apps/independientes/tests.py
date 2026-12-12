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
