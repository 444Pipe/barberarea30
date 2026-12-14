"""Pruebas del ROI de los socios."""
from datetime import time, timedelta
from decimal import Decimal
from unittest import mock

from django.test import TestCase, override_settings
from django.utils import timezone

from apps.bookings.models import Booking
from apps.cashflow.models import Expense, PaymentMethod
from apps.independientes.escenario_pruebas import MARCADORES, EscenarioIndependiente
from apps.roi import services as roi


@override_settings(SECURE_SSL_REDIRECT=False)
class IndependienteNoTocaROITests(EscenarioIndependiente, TestCase):
    """Spec 005 (CA-13): nada del perfil independiente (citas, cobros, gastos)
    entra al ROI de los socios: snapshot y tablero iguales con y sin él."""

    def setUp(self):
        self.armar_escenario(con_contabilidad=False)
        self.hoy = timezone.localdate()
        efectivo, _ = PaymentMethod.objects.get_or_create(slug='efectivo', defaults={'name': 'Efectivo'})
        cita = Booking.objects.create(
            client_name='Local', client_phone='3001112222', barber=self.santiago,
            service=self.servicio, date=self.hoy, time=time(9, 0), duration_minutes=60,
            price=Decimal('40000'), status='confirmed')
        from apps.cashflow.services import process_checkout
        with mock.patch('threading.Thread'):
            process_checkout(booking=cita, confirmed_by=self.frank_user,
                             payment_method_id=efectivo.id)  # Santiago: 40 % de su perfil
        Expense.objects.create(description='Jabón', amount=Decimal('5000'),
                               expense_type='variable', payment_source='cash')

    def _cifras(self):
        y, m = self.hoy.year, self.hoy.month
        return (
            roi.get_month_financials(y, m),
            roi.get_month_financials(y, m, include_pending=True),
            roi.get_month_diagnostics(y, m),
        )

    def _mas_datos_del_independiente(self):
        self.armar_contabilidad()   # cobro y gasto privados (desde la fase 4)
        # Una por cobrar de antes de hoy y otra que viene: pesan en el diagnóstico.
        primero = self.hoy.replace(day=1)
        for d in {primero, self.hoy}:
            Booking.objects.create(
                client_name='ZZ_PRIV_CLIENTE', client_phone='3009990002', barber=self.indep,
                service=self.servicio, date=d, time=time(20, 0), duration_minutes=60,
                price=Decimal('40000'), status='pending')

    def test_cifras_del_mes_iguales(self):
        # Base sin NINGUNA cita del independiente.
        Booking.objects.filter(barber=self.indep).delete()
        antes = self._cifras()
        self._mas_datos_del_independiente()
        self.assertEqual(antes, self._cifras())

    def test_snapshot_igual(self):
        Booking.objects.filter(barber=self.indep).delete()
        y, m = self.hoy.year, self.hoy.month
        campos = ('gross_income', 'gross_services', 'total_inventory_sales', 'total_commissions',
                  'total_fixed_expenses', 'total_operational_expenses', 'total_expenses', 'net_income')
        snap = roi.generate_monthly_snapshot(y, m, self.camilo)
        antes = {c: getattr(snap, c) for c in campos}
        self._mas_datos_del_independiente()
        snap = roi.generate_monthly_snapshot(y, m, self.camilo)
        self.assertEqual(antes, {c: getattr(snap, c) for c in campos})

    def test_tablero_sin_rastro_del_independiente(self):
        self._mas_datos_del_independiente()
        for user in (self.camilo, self.cristian_admin):
            self.client.force_login(user)
            r = self.client.get('/admin-panel/roi/')
            self.assertEqual(r.status_code, 200)
            html = r.content.decode()
            for m in MARCADORES:
                self.assertNotIn(m, html)
