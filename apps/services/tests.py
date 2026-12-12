"""Pruebas de los servicios."""
import os
from io import StringIO
from unittest import mock

from django.contrib.auth.models import User
from django.core.management import call_command
from django.test import TestCase


class SeedServicesSinClaveFijaTests(TestCase):
    """Spec 005 (T9.5, R-9): `seed_services` ya no crea `admin`/`admin123`."""

    def _correr(self):
        call_command('seed_services', stdout=StringIO())

    def test_sin_variable_no_crea_admin(self):
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop('SEED_ADMIN_PASSWORD', None)
            self._correr()
        self.assertFalse(User.objects.filter(username='admin').exists())

    def test_con_variable_lo_crea_con_esa_clave(self):
        with mock.patch.dict(os.environ, {'SEED_ADMIN_PASSWORD': 'Clave.Segura-2026'}):
            self._correr()
        admin = User.objects.get(username='admin')
        self.assertTrue(admin.check_password('Clave.Segura-2026'))
        self.assertFalse(admin.check_password('admin123'))

    def test_no_cambia_la_clave_de_un_admin_que_ya_existe(self):
        User.objects.create_user('admin', password='la-de-siempre')
        with mock.patch.dict(os.environ, {'SEED_ADMIN_PASSWORD': 'otra'}):
            self._correr()
        self.assertTrue(User.objects.get(username='admin').check_password('la-de-siempre'))
