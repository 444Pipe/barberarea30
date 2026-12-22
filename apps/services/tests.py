"""Pruebas de los servicios."""
import os
from io import StringIO
from unittest import mock


"""Catálogo oficial de servicios y Keratina (spec 002, dic-2026)."""
from decimal import Decimal
from importlib import import_module
from io import StringIO

from django.apps import apps as global_apps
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


from apps.barbers.models import Barber
from apps.services.catalog import CANONICAL_SERVICES, CANONICAL_SLUGS, sync_canonical_services
from apps.services.models import Service
from apps.users.models import Barbershop


class CatalogoOficialTests(TestCase):
    """Lo que hace `seed.py` en cada arranque (y `seed_services` / init-soporte)."""

    def setUp(self):
        self.shop = Barbershop.objects.create(name='Área 30 Test')

    def _barber(self, username, name):
        user = User.objects.create_user(username, password='x')
        return Barber.objects.create(user=user, barbershop=self.shop, display_name=name)

    def test_la_lista_oficial_trae_keratina_a_consulta_de_4_horas(self):
        # 11 + Hidratación y Peinado para eventos (spec 007).
        self.assertEqual(len(CANONICAL_SERVICES), 13)
        self.assertEqual(len(CANONICAL_SLUGS), 13)
        keratina = next(s for s in CANONICAL_SERVICES if s['slug'] == 'keratina')
        self.assertEqual(keratina['name'], 'Keratina')
        self.assertEqual(keratina['duration_minutes'], 240)
        self.assertTrue(keratina['requires_consultation'])
        self.assertTrue(keratina['ends_before_close'])

    def test_dos_arranques_dejan_keratina_activa_y_conservan_los_precios(self):
        sync_canonical_services()
        Service.objects.filter(slug='silver-premium').update(price=Decimal('33000'))
        Service.objects.filter(slug='keratina').update(price=Decimal('150000'))
        sync_canonical_services()
        sync_canonical_services()
        self.assertEqual(Service.objects.get(slug='silver-premium').price, Decimal('33000'))
        keratina = Service.objects.get(slug='keratina')
        self.assertEqual(keratina.price, Decimal('150000'))
        self.assertTrue(keratina.is_active)
        self.assertTrue(keratina.requires_consultation)
        self.assertTrue(keratina.ends_before_close)
        self.assertEqual(keratina.duration_minutes, 240)
        self.assertEqual(
            set(Service.objects.filter(is_active=True).values_list('slug', flat=True)),
            set(CANONICAL_SLUGS))

    def test_lo_que_no_esta_en_la_lista_se_desactiva_sin_borrarse(self):
        extra = Service.objects.create(name='Corte Imperial', slug='corte-imperial',
                                       price=Decimal('20000'), is_active=True)
        result = sync_canonical_services()
        extra.refresh_from_db()
        self.assertFalse(extra.is_active)
        self.assertGreaterEqual(result['deactivated'], 1)

    def test_nombre_duracion_y_banderas_se_reponen_pero_el_precio_no(self):
        sync_canonical_services()
        Service.objects.filter(slug='keratina').update(
            name='Keratina X', duration_minutes=180, requires_consultation=False,
            ends_before_close=False, price=Decimal('99000'), is_active=False)
        sync_canonical_services()
        keratina = Service.objects.get(slug='keratina')
        self.assertEqual((keratina.name, keratina.duration_minutes), ('Keratina', 240))
        self.assertTrue(keratina.requires_consultation and keratina.ends_before_close)
        self.assertTrue(keratina.is_active)
        self.assertEqual(keratina.price, Decimal('99000'))

    def test_keratina_y_color_quedan_de_frank_solo_si_estan_vacios(self):
        frank = self._barber('frank_cat', 'Franko')
        carlos = self._barber('carlos_cat', 'Carlos')
        Service.objects.filter(slug='color-cabello').update(exclusive_barber=carlos)
        Service.objects.filter(slug='keratina').update(exclusive_barber=None)
        result = sync_canonical_services()
        self.assertEqual(Service.objects.get(slug='keratina').exclusive_barber, frank)
        # Ya tenía otro exclusivo: no se cambia.
        self.assertEqual(Service.objects.get(slug='color-cabello').exclusive_barber, carlos)
        # Spec 007: Hidratación y Peinado también son solo de Frank.
        self.assertEqual(result['frank_assigned'], ['keratina', 'hidratacion', 'peinado-para-eventos'])
        # Los demás servicios no reciben exclusivo.
        self.assertIsNone(Service.objects.get(slug='silver-premium').exclusive_barber)

    def test_sin_frank_no_falla_y_deja_el_campo_como_esta(self):
        self._barber('carlos_cat', 'Carlos')
        Service.objects.filter(slug__in=['keratina', 'color-cabello']).update(exclusive_barber=None)
        result = sync_canonical_services()
        self.assertEqual(result['frank_assigned'], [])
        self.assertIsNone(Service.objects.get(slug='keratina').exclusive_barber)
        self.assertIsNone(Service.objects.get(slug='color-cabello').exclusive_barber)

    def test_seed_services_usa_la_misma_lista_y_ya_no_pisa_precios(self):
        sync_canonical_services()
        Service.objects.filter(slug='diamond-vip').update(price=Decimal('120000'))
        call_command('seed_services', stdout=StringIO())
        self.assertEqual(Service.objects.get(slug='diamond-vip').price, Decimal('120000'))
        self.assertTrue(Service.objects.get(slug='keratina').is_active)

    def test_servicios_nativos_trae_keratina_a_consulta_con_su_exclusivo(self):
        frank = self._barber('frank_cat', 'Franko')
        Service.objects.filter(slug='keratina').update(exclusive_barber=None)
        sync_canonical_services()
        data = self.client.get('/api/servicios-nativos/').json()['servicios']
        keratina = next(s for s in data if s['name'] == 'Keratina')
        self.assertTrue(keratina['requires_consultation'])
        self.assertEqual(keratina['duration_minutes'], 240)
        self.assertEqual(keratina['exclusive_barber_id'], frank.id)

    def test_configuracion_sabe_cuales_son_oficiales(self):
        sync_canonical_services()
        Service.objects.create(name='Corte Imperial', slug='corte-imperial', price=Decimal('20000'))
        data = {s['slug']: s for s in self.client.get('/api/services/').json()}
        self.assertTrue(data['keratina']['is_official'])
        self.assertFalse(data['corte-imperial']['is_official'])


class MigracionKeratinaTests(TestCase):
    """services 0010: crea la Keratina y el 60 % de Frank una sola vez."""

    def setUp(self):
        self.shop = Barbershop.objects.create(name='Área 30 Test')
        self.mig = import_module('apps.services.migrations.0010_keratina_y_60_de_frank')

    def _frank(self):
        user = User.objects.create_user('frank_mig', password='x')
        return Barber.objects.create(user=user, barbershop=self.shop, display_name='Franko')

    def test_crea_keratina_y_la_excepcion_sin_pisar_lo_que_ya_existe(self):
        from apps.barbers.models import BarberServiceCommission
        Service.objects.filter(slug='keratina').delete()
        frank = self._frank()
        self.mig.forwards(global_apps, None)
        keratina = Service.objects.get(slug='keratina')
        self.assertTrue(keratina.is_active and keratina.requires_consultation and keratina.ends_before_close)
        self.assertEqual((keratina.duration_minutes, keratina.price), (240, Decimal('0')))
        regla = BarberServiceCommission.objects.get(barber=frank, service=keratina)
        self.assertEqual(regla.percentage, Decimal('60.00'))

        # Un socio la cambió (o la Keratina ya tenía precio): correr otra vez no pisa nada.
        BarberServiceCommission.objects.filter(pk=regla.pk).update(percentage=Decimal('55'))
        Service.objects.filter(pk=keratina.pk).update(price=Decimal('150000'))
        self.mig.forwards(global_apps, None)
        self.assertEqual(BarberServiceCommission.objects.filter(service=keratina).count(), 1)
        self.assertEqual(BarberServiceCommission.objects.get().percentage, Decimal('55.00'))
        self.assertEqual(Service.objects.get(slug='keratina').price, Decimal('150000'))

    def test_sin_frank_crea_keratina_y_no_falla(self):
        from apps.barbers.models import BarberServiceCommission
        Service.objects.filter(slug='keratina').delete()
        self.mig.forwards(global_apps, None)
        self.assertTrue(Service.objects.filter(slug='keratina', is_active=True).exists())
        self.assertFalse(BarberServiceCommission.objects.exists())


class HidratacionYPeinadoTests(TestCase):
    """Spec 007 (CA-21, CA-22): Hidratación y Peinado para eventos son servicios
    de Frank a consulta, que el catálogo oficial deja activos en cada arranque."""

    def _frank(self):
        shop = Barbershop.objects.create(name='Área 30 Test')
        user = User.objects.create_user('frank_hp', password='x')
        return Barber.objects.create(user=user, barbershop=shop, display_name='Franko')

    def test_estan_en_la_lista_oficial_a_consulta_y_solo_de_frank(self):
        for slug, minutos in (('hidratacion', 90), ('peinado-para-eventos', 120)):
            entry = next(s for s in CANONICAL_SERVICES if s['slug'] == slug)
            self.assertTrue(entry['requires_consultation'])
            self.assertTrue(entry['exclusive_to_frank'])
            self.assertEqual(entry['duration_minutes'], minutos)
            self.assertEqual(entry['price'], 0)

    def test_dos_arranques_los_dejan_activos_a_consulta_y_de_frank(self):
        frank = self._frank()
        sync_canonical_services()
        sync_canonical_services()
        for slug in ('hidratacion', 'peinado-para-eventos'):
            s = Service.objects.get(slug=slug)
            self.assertTrue(s.is_active)
            self.assertTrue(s.requires_consultation)
            self.assertEqual(s.exclusive_barber, frank)

    def test_salen_en_servicios_nativos_con_requires_consultation(self):
        self._frank()
        sync_canonical_services()
        r = self.client.get('/api/servicios-nativos/')
        self.assertEqual(r.status_code, 200)
        data = r.json()
        items = data if isinstance(data, list) else data.get('servicios', data.get('results', []))
        por_slug = {s.get('slug'): s for s in items if isinstance(s, dict)}
        self.assertIn('hidratacion', por_slug)
        self.assertTrue(por_slug['hidratacion']['requires_consultation'])
        self.assertTrue(por_slug['peinado-para-eventos']['requires_consultation'])


class MigracionHidratacionYPeinadoTests(TestCase):
    """`services 0011` los crea si faltan (migrate corre antes que seed.py) y
    no toca los que ya existen."""

    def _run(self):
        from importlib import import_module
        from django.apps import apps as global_apps
        mig = import_module('apps.services.migrations.0011_hidratacion_y_peinado')
        mig.forwards(global_apps, None)

    def test_crea_los_que_faltan_con_frank_y_no_pisa_los_existentes(self):
        Service.objects.filter(slug__in=['hidratacion', 'peinado-para-eventos']).delete()
        shop = Barbershop.objects.create(name='Área 30 Test')
        frank = Barber.objects.create(user=User.objects.create_user('frank_m', password='x'),
                                      barbershop=shop, display_name='Franko')
        self._run()
        h = Service.objects.get(slug='hidratacion')
        self.assertTrue(h.is_active and h.requires_consultation)
        self.assertEqual(h.exclusive_barber, frank)
        self.assertEqual(h.duration_minutes, 90)
        Service.objects.filter(pk=h.pk).update(description='Editada por un socio')
        self._run()
        self.assertEqual(Service.objects.get(slug='hidratacion').description, 'Editada por un socio')
        self.assertEqual(Service.objects.filter(slug='hidratacion').count(), 1)
