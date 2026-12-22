"""Tests de la liquidación a barberos: registro, detalle y anulación.

Cubren el flujo que permite a un superadmin corregir un pago metido de más:
al liquidar queda un `BarberPayment` con las comisiones y vales que cubrió
apuntando a él, y borrarlo revierte exactamente eso y nada más.
"""
import io
from datetime import date, timedelta
from decimal import Decimal

from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from django.utils import timezone
from django.urls import reverse

from apps.barbers.models import Barber
from apps.cashflow.models import (
    BarberAdvance, BarberPayment, Commission, DailyClose, Expense, Sale,
)
from apps.cashflow.models import CashCut, CashMovement, PaymentMethod
from apps.cashflow.services import (
    MATERIALS_EXPENSE_PREFIX,
    close_cash_cut,
    compute_cash_box,
    compute_cash_box_detail,
    compute_outflows,
    is_frank_daily_expense,
    is_materials_expense,
    looks_like_advance,
    summarize_outflows,
)
from apps.users.models import Barbershop, UserProfile


class BarberPaymentTests(TestCase):
    def setUp(self):
        self.shop = Barbershop.objects.create(name='Área 30 Test')

        self.frank_user = User.objects.create_user('frank_test', password='x')
        UserProfile.objects.create(user=self.frank_user, role='operational_admin',
                                   barbershop=self.shop)
        self.camilo = User.objects.create_user('camilo_test', password='x')
        UserProfile.objects.create(user=self.camilo, role='superadmin',
                                   barbershop=self.shop)

        barber_user = User.objects.create_user('barbero_test', password='x')
        self.barber = Barber.objects.create(
            user=barber_user, barbershop=self.shop, display_name='Carlos Test',
            commission_percentage=Decimal('50.00'),
        )

    def _venta(self, base_price=50000, tip=0):
        """Una venta aprobada con su comisión, como la dejaría el checkout."""
        sale = Sale.objects.create(
            barber=self.barber, base_price=Decimal(base_price),
            tip_amount=Decimal(tip), approval_status=Sale.STATUS_APPROVED,
        )
        return Commission.objects.create(
            sale=sale, barber=self.barber, percentage=Decimal('50.00'),
        )

    def _pagar(self, payment_source='cash'):
        """Liquida al barbero. La fuente es obligatoria desde la fase 2: antes
        se asumía efectivo siempre y un pago por transferencia descuadraba la
        caja en ese monto."""
        self.client.force_login(self.frank_user)
        return self.client.post(
            reverse('cashflow_pay_barber_api', args=[self.barber.id]),
            data={'payment_source': payment_source},
            content_type='application/json',
        )

    # ── Registro ──────────────────────────────────────────────────────────

    def test_liquidar_deja_constancia_del_pago(self):
        c1 = self._venta(50000, tip=5000)
        c2 = self._venta(30000)
        vale = BarberAdvance.objects.create(barber=self.barber, amount=Decimal('10000'))

        resp = self._pagar()
        self.assertEqual(resp.status_code, 200, resp.content)

        payment = BarberPayment.objects.get(barber=self.barber)
        # 25000 + 5000 (propina) + 15000 − 10000 (vale) = 35000
        self.assertEqual(payment.amount, Decimal('35000'))
        self.assertIsNone(payment.daily_close, 'Un pago manual no nace de un cierre')
        self.assertEqual(payment.created_by, self.frank_user)

        # Las comisiones y el vale quedan enlazados al pago que los cubrió.
        for c in (c1, c2):
            c.refresh_from_db()
            self.assertTrue(c.is_paid)
            self.assertEqual(c.paid_in_payment, payment)
        vale.refresh_from_db()
        self.assertTrue(vale.is_settled)
        self.assertEqual(vale.settled_in_payment, payment)

    # ── Detalle ───────────────────────────────────────────────────────────

    def test_detalle_desglosa_los_servicios(self):
        self._venta(50000, tip=5000)
        self._venta(30000)
        BarberAdvance.objects.create(barber=self.barber, amount=Decimal('10000'))

        self.client.force_login(self.frank_user)
        resp = self.client.get(
            reverse('cashflow_barber_payment_detail_api', args=[self.barber.id])
        )
        self.assertEqual(resp.status_code, 200, resp.content)
        d = resp.json()

        self.assertEqual(len(d['services']), 2)
        self.assertEqual(d['totals']['commissions'], 40000)   # 25000 + 15000
        self.assertEqual(d['totals']['tips'], 5000)
        self.assertEqual(d['totals']['advances'], 10000)
        self.assertEqual(d['totals']['net_payable'], 35000)
        self.assertFalse(d['is_frank'])
        # Frank es operational_admin: no puede borrar pagos.
        self.assertFalse(d['is_superadmin'])

    def test_detalle_marca_borrable_solo_para_superadmin(self):
        self._venta(50000)
        self._pagar()

        self.client.force_login(self.frank_user)
        d = self.client.get(
            reverse('cashflow_barber_payment_detail_api', args=[self.barber.id])
        ).json()
        self.assertFalse(d['payments'][0]['can_delete'])

        self.client.force_login(self.camilo)
        d = self.client.get(
            reverse('cashflow_barber_payment_detail_api', args=[self.barber.id])
        ).json()
        self.assertTrue(d['payments'][0]['can_delete'])

    # ── Anulación ─────────────────────────────────────────────────────────

    def test_frank_no_puede_borrar_un_pago(self):
        self._venta(50000)
        self._pagar()
        payment = BarberPayment.objects.get(barber=self.barber)

        self.client.force_login(self.frank_user)
        resp = self.client.delete(
            reverse('cashflow_delete_barber_payment_api', args=[payment.id])
        )
        self.assertEqual(resp.status_code, 403)
        self.assertTrue(BarberPayment.objects.filter(pk=payment.id).exists())

    def test_superadmin_borra_el_pago_y_revierte_lo_que_cubrio(self):
        comm = self._venta(50000)
        vale = BarberAdvance.objects.create(barber=self.barber, amount=Decimal('10000'))
        self._pagar()
        payment = BarberPayment.objects.get(barber=self.barber)

        self.client.force_login(self.camilo)
        resp = self.client.delete(
            reverse('cashflow_delete_barber_payment_api', args=[payment.id])
        )
        self.assertEqual(resp.status_code, 200, resp.content)
        self.assertFalse(BarberPayment.objects.filter(pk=payment.id).exists())

        comm.refresh_from_db()
        self.assertFalse(comm.is_paid, 'La comisión vuelve a quedar pendiente')
        self.assertIsNone(comm.paid_at)
        self.assertIsNone(comm.paid_in_payment)

        vale.refresh_from_db()
        self.assertFalse(vale.is_settled)
        self.assertIsNone(vale.settled_in_payment)

    def test_borrar_un_pago_no_toca_liquidaciones_anteriores(self):
        vieja = self._venta(50000)
        self._pagar()
        pago_viejo = BarberPayment.objects.get(barber=self.barber)

        nueva = self._venta(30000)
        self._pagar()
        pago_nuevo = BarberPayment.objects.exclude(pk=pago_viejo.pk).get()

        self.client.force_login(self.camilo)
        resp = self.client.delete(
            reverse('cashflow_delete_barber_payment_api', args=[pago_nuevo.id])
        )
        self.assertEqual(resp.status_code, 200, resp.content)

        nueva.refresh_from_db()
        self.assertFalse(nueva.is_paid, 'La comisión del pago borrado vuelve a pendiente')
        vieja.refresh_from_db()
        self.assertTrue(vieja.is_paid, 'La liquidación anterior queda intacta')
        self.assertEqual(vieja.paid_in_payment, pago_viejo)

    # El storage por defecto exige un manifiesto de collectstatic, que en tests
    # no existe. Lo cambiamos para poder validar el template en sí.
    @override_settings(STORAGES={
        'default': {'BACKEND': 'django.core.files.storage.FileSystemStorage'},
        'staticfiles': {'BACKEND': 'django.contrib.staticfiles.storage.StaticFilesStorage'},
    })
    def test_la_pantalla_de_caja_renderiza_el_boton_de_detalle(self):
        self.client.force_login(self.frank_user)
        resp = self.client.get(reverse('admin_cashflow'))
        self.assertEqual(resp.status_code, 200, resp.content[:3000])
        html = resp.content.decode()
        self.assertIn('openPaymentDetail', html)
        self.assertIn('cf-modal-pay-detail', html)

    def test_el_pago_de_un_cierre_no_se_borra_por_aqui(self):
        cierre = DailyClose.objects.create(date=date.today() - timedelta(days=1),
                                           closed_by=self.frank_user)
        payment = BarberPayment.objects.create(
            barber=self.barber, daily_close=cierre, amount=Decimal('20000'),
            created_by=self.frank_user,
        )

        self.client.force_login(self.camilo)
        resp = self.client.delete(
            reverse('cashflow_delete_barber_payment_api', args=[payment.id])
        )
        self.assertEqual(resp.status_code, 400)
        self.assertIn('cierre', resp.json()['error'].lower())
        self.assertTrue(BarberPayment.objects.filter(pk=payment.id).exists())


class MaterialesEnElCierreTests(TestCase):
    """El costo de materiales se separa del resto de egresos en el detalle,
    sin dejar de sumar en total_expenses (la fórmula del neto no cambia).
    """

    def setUp(self):
        self.shop = Barbershop.objects.create(name='Área 30 Test')
        self.frank_user = User.objects.create_user('frank_mat', password='x')
        UserProfile.objects.create(user=self.frank_user, role='operational_admin',
                                   barbershop=self.shop)
        self.client.force_login(self.frank_user)

    def test_reconoce_el_egreso_de_materiales_por_su_prefijo(self):
        self.assertTrue(is_materials_expense(f'{MATERIALS_EXPENSE_PREFIX} Juan (venta #3)'))
        self.assertFalse(is_materials_expense('Arriendo local'))
        self.assertFalse(is_materials_expense(''))
        self.assertFalse(is_materials_expense(None))

    def test_el_detalle_del_cierre_separa_materiales_de_los_demas_egresos(self):
        cierre = DailyClose.objects.create(
            date=date.today(), closed_by=self.frank_user,
            total_expenses=Decimal('80000'),
        )
        Expense.objects.create(
            description=f'{MATERIALS_EXPENSE_PREFIX} Juan (venta #1)',
            amount=Decimal('20000'), expense_type='variable',
            included_in_daily_close=cierre,
        )
        Expense.objects.create(
            description=f'{MATERIALS_EXPENSE_PREFIX} Pedro (venta #2)',
            amount=Decimal('10000'), expense_type='variable',
            included_in_daily_close=cierre,
        )
        Expense.objects.create(
            description='Arriendo local', amount=Decimal('50000'),
            expense_type='fixed', included_in_daily_close=cierre,
        )

        resp = self.client.get(
            reverse('admin_daily_close_detail_api', args=[cierre.id])
        )
        self.assertEqual(resp.status_code, 200, resp.content)
        d = resp.json()

        self.assertEqual(d['total_materials'], 30000)
        # Sigue siendo un subconjunto de los egresos, no un rubro aparte.
        self.assertEqual(d['total_expenses'], 80000)

        materiales = [e for e in d['expenses'] if e['is_materials']]
        otros = [e for e in d['expenses'] if not e['is_materials']]
        self.assertEqual(len(materiales), 2)
        self.assertEqual([e['description'] for e in otros], ['Arriendo local'])


class ConciliacionCajaTests(TestCase):
    """El "Debe haber" de la caja y la pantalla de Salidas cuentan lo mismo.

    Es la garantía de la que cuelga todo el arreglo: si algún día estas dos
    cifras dejan de coincidir, el dueño vuelve a ver plata que no puede
    reconstruir. La prueba arma un escenario con una salida de cada clase y
    verifica que los dos caminos den el mismo número.
    """

    def setUp(self):
        self.shop = Barbershop.objects.create(name='Área 30 Test')

        self.camilo = User.objects.create_user('camilo_conc', password='x')
        UserProfile.objects.create(user=self.camilo, role='superadmin',
                                   barbershop=self.shop)
        self.frank_user = User.objects.create_user('frank_conc', password='x')
        UserProfile.objects.create(user=self.frank_user, role='operational_admin',
                                   barbershop=self.shop)

        barber_user = User.objects.create_user('barbero_conc', password='x')
        self.barber = Barber.objects.create(
            user=barber_user, barbershop=self.shop, display_name='Carlos Conc',
            commission_percentage=Decimal('40.00'),
        )
        frank_barber_user = User.objects.create_user('frankb_conc', password='x')
        self.frank = Barber.objects.create(
            user=frank_barber_user, barbershop=self.shop, display_name='Franko Conc',
            commission_percentage=Decimal('50.00'),
        )

        self.efectivo, _ = PaymentMethod.objects.get_or_create(
            slug='efectivo', defaults={'name': 'Efectivo'})
        self.transferencia, _ = PaymentMethod.objects.get_or_create(
            slug='transferencia', defaults={'name': 'Transferencia'})

    def _escenario_completo(self):
        """Una salida de cada clase, en las dos cajas."""
        # Entradas, para que el saldo no sea absurdo.
        Sale.objects.create(barber=self.barber, base_price=Decimal('500000'),
                            payment_method=self.efectivo,
                            approval_status=Sale.STATUS_APPROVED)
        Sale.objects.create(barber=self.barber, base_price=Decimal('300000'),
                            payment_method=self.transferencia,
                            approval_status=Sale.STATUS_APPROVED)

        # Egresos de cada tipo y fuente.
        Expense.objects.create(description='Desinfectante', amount=Decimal('2450'),
                               expense_type='variable', payment_source='cash')
        Expense.objects.create(description='Arriendo', amount=Decimal('900000'),
                               expense_type='fixed', payment_source='transfer')
        Expense.objects.create(
            description=f'{MATERIALS_EXPENSE_PREFIX} Juanita (venta #911)',
            amount=Decimal('143000'), expense_type='materials',
            payment_source='cash')
        Expense.objects.create(
            description=f'{MATERIALS_EXPENSE_PREFIX} Vilma (venta #912)',
            amount=Decimal('30000'), expense_type='materials',
            payment_source='none')          # no pasó por caja: no debe contar
        Expense.objects.create(description='Pago Diario: Franko',
                               amount=Decimal('65000'),
                               expense_type='barber_payment', payment_source='cash')

        # Vales: uno con fuente y uno histórico sin fuente (no toca caja).
        BarberAdvance.objects.create(barber=self.frank, amount=Decimal('10000'),
                                     payment_source='cash')
        BarberAdvance.objects.create(barber=self.barber, amount=Decimal('15000'),
                                     payment_source='')

        # Liquidación a un barbero no-Frank, por transferencia.
        BarberPayment.objects.create(barber=self.barber, amount=Decimal('80000'),
                                     suggested_amount=Decimal('80000'),
                                     payment_source='transfer')

        # Movimientos manuales: un retiro y un traslado.
        CashMovement.objects.create(kind=CashMovement.KIND_WITHDRAWAL,
                                    source='cash', amount=Decimal('50000'),
                                    description='Retiro socio')
        CashMovement.objects.create(kind=CashMovement.KIND_TRANSFER,
                                    source='cash', to_source='transfer',
                                    amount=Decimal('20000'),
                                    description='Consignación')

    # ── El invariante ──────────────────────────────────────────────────

    def test_las_salidas_igualan_las_de_la_caja(self):
        self._escenario_completo()
        box = compute_cash_box()

        for fuente, clave in (('cash', 'cash_out'), ('transfer', 'transfer_out')):
            total = summarize_outflows(
                compute_outflows(source=fuente))['by_source'][fuente]
            self.assertEqual(
                total, box[clave],
                f'Las salidas listadas en {fuente} no cuadran con el control de caja.',
            )

    def test_el_detalle_de_la_caja_suma_lo_mismo_que_el_total(self):
        """La tarjeta muestra un total arriba y una lista abajo: deben coincidir."""
        self._escenario_completo()
        box = compute_cash_box()
        detalle = compute_cash_box_detail()

        self.assertEqual(Decimal(str(detalle['cash']['out_total'])), box['cash_out'])
        self.assertEqual(Decimal(str(detalle['transfer']['out_total'])),
                         box['transfer_out'])
        self.assertEqual(Decimal(str(detalle['cash']['balance'])), box['cash_balance'])

    @override_settings(STORAGES={
        'default': {'BACKEND': 'django.core.files.storage.FileSystemStorage'},
        'staticfiles': {'BACKEND': 'django.contrib.staticfiles.storage.StaticFilesStorage'},
    })
    def test_la_pantalla_de_salidas_muestra_el_mismo_total(self):
        self._escenario_completo()
        box = compute_cash_box()
        self.client.force_login(self.camilo)

        resp = self.client.get(reverse('admin_expenses'), {'period': 'caja'})
        self.assertEqual(resp.status_code, 200)
        summary = resp.context['summary']
        self.assertEqual(summary['by_source']['cash'], box['cash_out'])
        self.assertEqual(summary['by_source']['transfer'], box['transfer_out'])
        self.assertTrue(resp.context['cuadre']['ok'])

    def test_un_corte_arranca_el_periodo_de_cero(self):
        self._escenario_completo()
        saldo_antes = compute_cash_box()['cash_balance']

        # Se usa el servicio real: `close_cash_cut` es quien arrastra los
        # movimientos manuales al corte. Creando el CashCut a mano quedarían
        # sueltos y seguirían contando, que no es lo que pasa en producción.
        cut = close_cash_cut(user=self.camilo)
        self.assertIsNotNone(cut)

        # Todo lo anterior quedó del otro lado del corte.
        self.assertEqual(compute_outflows(), [])
        box = compute_cash_box()
        self.assertEqual(box['cash_out'], Decimal('0'))
        self.assertEqual(box['transfer_out'], Decimal('0'))
        # El saldo no se pierde: pasa a ser la apertura del período nuevo.
        self.assertEqual(box['cash_balance'], saldo_antes)

    # ── Las tres fugas ─────────────────────────────────────────────────

    def test_los_materiales_en_efectivo_restan_de_la_caja(self):
        """La fuga que más dinero costaba: la caja los excluía a propósito."""
        Expense.objects.create(
            description=f'{MATERIALS_EXPENSE_PREFIX} Juanita (venta #911)',
            amount=Decimal('143000'), expense_type='materials',
            payment_source='cash')
        self.assertEqual(compute_cash_box()['cash_out'], Decimal('143000'))

    def test_los_materiales_que_no_pasaron_por_caja_no_restan(self):
        Expense.objects.create(
            description=f'{MATERIALS_EXPENSE_PREFIX} Vilma (venta #912)',
            amount=Decimal('30000'), expense_type='materials',
            payment_source='none')
        box = compute_cash_box()
        self.assertEqual(box['cash_out'], Decimal('0'))
        self.assertEqual(box['transfer_out'], Decimal('0'))
        # Pero el egreso sí existe: es costo del servicio.
        self.assertEqual(Expense.objects.count(), 1)

    def test_un_egreso_que_parece_vale_se_rechaza(self):
        self.client.force_login(self.frank_user)
        for descripcion in ('Vale Franko', 'Adelanto a Carlos', 'Préstamo Vilma'):
            with self.subTest(descripcion=descripcion):
                resp = self.client.post(
                    reverse('admin_add_expense_api'),
                    data={'description': descripcion, 'amount': 20000},
                )
                self.assertEqual(resp.status_code, 400, resp.content)
                self.assertEqual(resp.json().get('code'), 'advance_like')
        self.assertEqual(Expense.objects.count(), 0)

    def test_un_egreso_normal_no_se_confunde_con_un_vale(self):
        """"Valentina" contiene "vale" pero no es un adelanto."""
        self.assertFalse(looks_like_advance('Compra a Valentina Distribuciones'))
        self.assertFalse(looks_like_advance('Desinfectante'))
        self.assertTrue(looks_like_advance('Vale Franko'))
        self.assertTrue(looks_like_advance('ADELANTO carlos'))

        self.client.force_login(self.frank_user)
        resp = self.client.post(
            reverse('admin_add_expense_api'),
            data={'description': 'Compra a Valentina Distribuciones', 'amount': 50000},
        )
        self.assertEqual(resp.status_code, 200, resp.content)

    def test_liquidar_por_transferencia_sale_de_la_caja_correcta(self):
        Commission.objects.create(
            sale=Sale.objects.create(barber=self.barber, base_price=Decimal('200000'),
                                     approval_status=Sale.STATUS_APPROVED),
            barber=self.barber, percentage=Decimal('40.00'),
        )
        self.client.force_login(self.frank_user)
        resp = self.client.post(
            reverse('cashflow_pay_barber_api', args=[self.barber.id]),
            data={'payment_source': 'transfer'}, content_type='application/json',
        )
        self.assertEqual(resp.status_code, 200, resp.content)

        box = compute_cash_box()
        self.assertEqual(box['cash_out'], Decimal('0'))
        self.assertEqual(box['transfer_out'], Decimal('80000'))

    def test_el_pago_de_frank_no_se_cuenta_dos_veces_sin_su_enlace(self):
        """El no-doble-conteo no puede colgar de un solo campo.

        `BarberPayment.expense` es SET_NULL: si el egreso desapareciera, el pago
        quedaría suelto y la caja lo empezaría a restar además del egreso. El
        segundo criterio (`daily_close`) lo sujeta.
        """
        cierre = DailyClose.objects.create(date=date.today(), closed_by=self.camilo)
        Expense.objects.create(description='Pago Diario: Franko',
                               amount=Decimal('65000'),
                               expense_type='barber_payment',
                               payment_source='cash',
                               included_in_daily_close=cierre)
        # El pago sin enlace al egreso: el caso que rompía la cuenta.
        BarberPayment.objects.create(barber=self.frank, daily_close=cierre,
                                     expense=None, amount=Decimal('65000'),
                                     suggested_amount=Decimal('65000'),
                                     payment_source='cash')

        box = compute_cash_box()
        self.assertEqual(box['cash_out'], Decimal('65000'))
        salidas = compute_outflows(source='cash')
        self.assertEqual(len(salidas), 1)
        self.assertEqual(salidas[0]['kind'], 'expense')

    def test_un_pago_de_cierre_sin_su_egreso_si_cuenta_como_salida(self):
        """Caso real encontrado en producción (cierre del 15/09/2026).

        Alguien borró el egreso "Pago Diario: Franko" desde la pantalla de
        Egresos y el BarberPayment quedó como única constancia de esos
        $392.000. Excluir todo pago de cierre habría hecho desaparecer esa
        salida y el "Debe haber" habría subido sin que nadie entregara plata.
        """
        cierre = DailyClose.objects.create(date=date.today(), closed_by=self.camilo)
        # Sin egreso "Pago Diario": solo queda el pago.
        BarberPayment.objects.create(barber=self.frank, daily_close=cierre,
                                     expense=None, amount=Decimal('392000'),
                                     suggested_amount=Decimal('392000'),
                                     payment_source='transfer')

        box = compute_cash_box()
        self.assertEqual(box['transfer_out'], Decimal('392000'))

        salidas = compute_outflows(source='transfer')
        self.assertEqual(len(salidas), 1)
        self.assertEqual(salidas[0]['kind'], 'payment')

    def test_el_egreso_del_pago_diario_no_se_puede_borrar_suelto(self):
        """Borrarlo dejaría huérfano el pago y descuadraría el cierre."""
        cierre = DailyClose.objects.create(date=date.today(), closed_by=self.camilo)
        egreso = Expense.objects.create(description='Pago Diario: Franko',
                                        amount=Decimal('65000'),
                                        expense_type='barber_payment',
                                        payment_source='cash',
                                        included_in_daily_close=cierre)
        BarberPayment.objects.create(barber=self.frank, daily_close=cierre,
                                     expense=egreso, amount=Decimal('65000'),
                                     suggested_amount=Decimal('65000'),
                                     payment_source='cash')

        self.client.force_login(self.camilo)
        resp = self.client.delete(
            reverse('admin_delete_expense_api', args=[egreso.id]))
        self.assertEqual(resp.status_code, 400)
        self.assertIn('cierre', resp.json()['error'].lower())
        self.assertTrue(Expense.objects.filter(pk=egreso.id).exists())

    def test_liquidar_sin_indicar_la_fuente_falla(self):
        Commission.objects.create(
            sale=Sale.objects.create(barber=self.barber, base_price=Decimal('200000'),
                                     approval_status=Sale.STATUS_APPROVED),
            barber=self.barber, percentage=Decimal('40.00'),
        )
        self.client.force_login(self.frank_user)
        resp = self.client.post(
            reverse('cashflow_pay_barber_api', args=[self.barber.id]))
        self.assertEqual(resp.status_code, 400)
        self.assertFalse(BarberPayment.objects.exists())


class CategoriasDeEgresoTests(TestCase):
    """Los tipos nuevos: 'materials' y 'barber_payment'.

    Lo que se cuida aquí es que un tipo nuevo no haga DESAPARECER plata de un
    total: varios cálculos filtran por lista blanca de tipos.
    """

    def setUp(self):
        self.shop = Barbershop.objects.create(name='Área 30 Test')
        self.camilo = User.objects.create_user('camilo_cat', password='x')
        UserProfile.objects.create(user=self.camilo, role='superadmin',
                                   barbershop=self.shop)
        self.frank_user = User.objects.create_user('frank_cat', password='x')
        UserProfile.objects.create(user=self.frank_user, role='operational_admin',
                                   barbershop=self.shop)

    def test_reconoce_materiales_por_tipo_y_por_prefijo(self):
        por_tipo = Expense(description='Tinte suelto', expense_type='materials')
        por_prefijo = Expense(description=f'{MATERIALS_EXPENSE_PREFIX} Juan (venta #3)',
                              expense_type='variable')
        otro = Expense(description='Arriendo', expense_type='fixed')

        self.assertTrue(is_materials_expense(por_tipo))
        self.assertTrue(is_materials_expense(por_prefijo))
        self.assertFalse(is_materials_expense(otro))
        # La firma vieja (solo texto) sigue funcionando.
        self.assertTrue(is_materials_expense(f'{MATERIALS_EXPENSE_PREFIX} Juan'))
        self.assertFalse(is_materials_expense('Arriendo'))
        self.assertFalse(is_materials_expense(None))

    def test_solo_el_pago_automatico_de_frank_cuenta_como_del_sistema(self):
        """Un bono suelto también es 'barber_payment', pero es gasto real.

        Si se tratara como egreso del sistema, no se podría editar ni borrar, y
        antes de la corrección tampoco pesaba en el ROI.
        """
        self.assertTrue(is_frank_daily_expense(
            Expense(description='Pago Diario: Franko', expense_type='variable')))
        self.assertTrue(is_frank_daily_expense(
            Expense(description='Pago Diario: Franko', expense_type='barber_payment')))
        self.assertFalse(is_frank_daily_expense(
            Expense(description='Bono de fin de mes', expense_type='barber_payment')))
        self.assertFalse(is_frank_daily_expense(
            Expense(description='Arriendo', expense_type='fixed')))

    def test_el_roi_cuenta_materiales_y_no_duplica_el_pago_a_frank(self):
        from apps.roi.services import get_month_financials

        hoy = date.today()
        Expense.objects.create(description='Desinfectante', amount=Decimal('10000'),
                               expense_type='variable', date=hoy)
        Expense.objects.create(description='Tinte', amount=Decimal('50000'),
                               expense_type='materials', date=hoy)
        Expense.objects.create(description='Arriendo', amount=Decimal('900000'),
                               expense_type='fixed', date=hoy)
        Expense.objects.create(description='Pago Diario: Franko',
                               amount=Decimal('65000'),
                               expense_type='barber_payment', date=hoy)

        datos = get_month_financials(hoy.year, hoy.month)
        # Materiales SÍ es gasto operativo; el pago diario a Frank NO (su costo
        # ya viaja en la Commission al 50%).
        self.assertEqual(datos['total_operational_expenses'], Decimal('60000'))
        self.assertEqual(datos['total_fixed_expenses'], Decimal('900000'))

    def test_un_bono_a_un_barbero_si_pesa_en_el_roi(self):
        """Solo el pago AUTOMÁTICO de Frank sale del gasto operativo.

        Excluir la categoría entera dejaba los bonos fuera del neto sin que
        nadie lo notara, y los socios se repartían una utilidad inexistente.
        """
        from apps.roi.services import get_month_financials

        hoy = date.today()
        Expense.objects.create(description='Pago Diario: Franko',
                               amount=Decimal('65000'),
                               expense_type='barber_payment', date=hoy)
        Expense.objects.create(description='Bono de fin de mes a Carlos',
                               amount=Decimal('100000'),
                               expense_type='barber_payment', date=hoy)

        datos = get_month_financials(hoy.year, hoy.month)
        self.assertEqual(datos['total_operational_expenses'], Decimal('100000'))

    def test_nadie_puede_escribir_a_mano_la_descripcion_del_sistema(self):
        """Si se pudiera, ese monto saldría del neto sin dejar rastro."""
        self.client.force_login(self.camilo)
        for descripcion in ('Pago Diario: Franko', 'Tinte (venta #99)'):
            with self.subTest(descripcion=descripcion):
                resp = self.client.post(reverse('admin_add_expense_api'), data={
                    'description': descripcion, 'amount': 50000,
                })
                self.assertEqual(resp.status_code, 400, resp.content)
                self.assertIn('reservado', resp.json()['error'])
        self.assertEqual(Expense.objects.count(), 0)

    def test_frank_puede_registrar_materiales_pero_no_pagos_a_barberos(self):
        self.client.force_login(self.frank_user)

        ok = self.client.post(reverse('admin_add_expense_api'), data={
            'description': 'Tinte para color', 'amount': 30000,
            'expense_type': 'materials',
        })
        self.assertEqual(ok.status_code, 200, ok.content)

        prohibido = self.client.post(reverse('admin_add_expense_api'), data={
            'description': 'Bono de fin de mes', 'amount': 100000,
            'expense_type': 'barber_payment',
        })
        self.assertEqual(prohibido.status_code, 403)

        fuente_prohibida = self.client.post(reverse('admin_add_expense_api'), data={
            'description': 'Insumo prestado', 'amount': 5000,
            'expense_type': 'materials', 'payment_source': 'none',
        })
        self.assertEqual(fuente_prohibida.status_code, 403)

    def test_un_superadmin_si_puede_usar_los_tipos_reservados(self):
        self.client.force_login(self.camilo)
        resp = self.client.post(reverse('admin_add_expense_api'), data={
            'description': 'Bono de fin de mes', 'amount': 100000,
            'expense_type': 'barber_payment', 'payment_source': 'none',
        })
        self.assertEqual(resp.status_code, 200, resp.content)
        egreso = Expense.objects.get()
        self.assertEqual(egreso.expense_type, 'barber_payment')
        self.assertEqual(egreso.payment_source, 'none')

    def test_el_reporte_mensual_desglosa_los_egresos_por_categoria(self):
        """Es la pregunta que el dueño hace cada mes: cuánto en materiales,
        cuánto en el día a día, cuánto en pagarle a los barberos.
        """
        hoy = date.today()
        Expense.objects.create(description='Desinfectante', amount=Decimal('50000'),
                               expense_type='variable', date=hoy)
        Expense.objects.create(description='Tinte', amount=Decimal('171000'),
                               expense_type='materials', date=hoy)
        Expense.objects.create(description='Pago Diario: Franko',
                               amount=Decimal('65000'),
                               expense_type='barber_payment', date=hoy)

        self.client.force_login(self.camilo)
        resp = self.client.get(reverse('admin_monthly_report'),
                               {'year': hoy.year, 'month': hoy.month})
        self.assertEqual(resp.status_code, 200, resp.content)

        por_key = {d['key']: d['amount'] for d in resp.json()['expenses_by_type']}
        self.assertEqual(por_key['materials'], 171000.0)
        self.assertEqual(por_key['barber_payment'], 65000.0)
        self.assertEqual(por_key['variable'], 50000.0)
        # El desglose tiene que sumar exactamente el total de egresos: si una
        # categoría nueva no entrara, el dueño vería menos de lo que gastó.
        self.assertEqual(sum(por_key.values()), 286000.0)

    def test_la_migracion_reclasifica_los_egresos_viejos(self):
        """El backfill de cashflow.0017, que seed.py repite en cada arranque."""
        Expense.objects.create(
            description=f'{MATERIALS_EXPENSE_PREFIX} Juan (venta #1)',
            amount=Decimal('20000'), expense_type='variable')
        Expense.objects.create(description='Pago Diario: Franko',
                               amount=Decimal('65000'), expense_type='variable')

        Expense.objects.filter(
            description__startswith=MATERIALS_EXPENSE_PREFIX
        ).exclude(expense_type='materials').update(expense_type='materials')
        Expense.objects.filter(
            description__startswith='Pago Diario: Franko'
        ).exclude(expense_type='barber_payment').update(expense_type='barber_payment')

        self.assertEqual(
            Expense.objects.filter(expense_type='materials').count(), 1)
        self.assertEqual(
            Expense.objects.filter(expense_type='barber_payment').count(), 1)


class RegresionesDeLaRevisionTests(TestCase):
    """Cada prueba de aquí corresponde a un defecto que se encontró revisando
    el cambio, no a un requisito del plan. Están juntas a propósito: son los
    puntos donde el arreglo estuvo a punto de romper otra cosa.
    """

    def setUp(self):
        self.shop = Barbershop.objects.create(name='Área 30 Test')
        self.camilo = User.objects.create_user('camilo_reg', password='x')
        UserProfile.objects.create(user=self.camilo, role='superadmin',
                                   barbershop=self.shop)
        self.frank_user = User.objects.create_user('frank_reg', password='x')
        UserProfile.objects.create(user=self.frank_user, role='operational_admin',
                                   barbershop=self.shop)
        bu = User.objects.create_user('barbero_reg', password='x')
        self.barber = Barber.objects.create(
            user=bu, barbershop=self.shop, display_name='Carlos Reg',
            commission_percentage=Decimal('40.00'))
        fb = User.objects.create_user('frankb_reg', password='x')
        self.frank = Barber.objects.create(
            user=fb, barbershop=self.shop, display_name='Franko Reg',
            commission_percentage=Decimal('50.00'))

    # ── A. Los retiros no pueden desaparecer al cerrar un corte ────────

    def test_un_retiro_archivado_sigue_apareciendo_por_fecha(self):
        """Antes se filtraba por corte SIEMPRE, no solo dentro del período.

        El resultado era que un retiro dejaba de existir apenas se cerraba un
        corte: buscar "esta semana" mostraba los egresos pero ningún retiro, y
        el total le volvía a faltar plata al dueño.
        """
        CashMovement.objects.create(kind=CashMovement.KIND_WITHDRAWAL,
                                    source='cash', amount=Decimal('1000000'),
                                    description='Retiro socios')
        Expense.objects.create(description='Arriendo', amount=Decimal('800000'),
                               expense_type='fixed', payment_source='cash')
        hoy = timezone.localdate()

        # Antes del corte los dos aparecen.
        previo = compute_outflows(use_cash_period=False, date_from=hoy, date_to=hoy)
        self.assertEqual(len(previo), 2)

        close_cash_cut(user=self.camilo)

        # Después del corte, el período de caja arranca vacío...
        self.assertEqual(compute_outflows(), [])
        # ...pero buscar por fecha debe seguir mostrando los dos.
        posterior = compute_outflows(use_cash_period=False, date_from=hoy, date_to=hoy)
        self.assertEqual(len(posterior), 2, [r['label'] for r in posterior])
        total = summarize_outflows(posterior)['total']
        self.assertEqual(total, Decimal('1800000'))

    # ── B. El total mostrado es el de las filas mostradas ──────────────

    @override_settings(STORAGES={
        'default': {'BACKEND': 'django.core.files.storage.FileSystemStorage'},
        'staticfiles': {'BACKEND': 'django.contrib.staticfiles.storage.StaticFilesStorage'},
    })
    def test_en_ultimas_50_el_total_es_el_de_lo_que_se_ve(self):
        for i in range(60):
            Expense.objects.create(description=f'Gasto {i}', amount=Decimal('10000'),
                                   expense_type='variable', payment_source='cash')
        self.client.force_login(self.camilo)
        resp = self.client.get(reverse('admin_expenses'), {'period': 'recientes'})
        self.assertEqual(resp.status_code, 200)

        filas = resp.context['rows']
        self.assertEqual(len(filas), 50)
        suma_filas = sum(f['amount'] for f in filas)
        self.assertEqual(resp.context['summary']['total'], suma_filas)

    # ── C. Borrar un cierre no puede llevarse un bono manual ───────────

    def test_borrar_un_cierre_no_elimina_un_bono_registrado_a_mano(self):
        """Un bono también es 'barber_payment', pero nadie lo recrea al recerrar.

        Filtrar por el tipo lo borraba sin dejar rastro: plata desaparecida.
        """
        cierre = DailyClose.objects.create(date=date.today(), closed_by=self.camilo)
        automatico = Expense.objects.create(
            description='Pago Diario: Franko', amount=Decimal('65000'),
            expense_type='barber_payment', payment_source='cash',
            included_in_daily_close=cierre)
        bono = Expense.objects.create(
            description='Bono de fin de mes a Carlos', amount=Decimal('100000'),
            expense_type='barber_payment', payment_source='cash',
            included_in_daily_close=cierre)

        self.client.force_login(self.camilo)
        resp = self.client.delete(
            reverse('admin_delete_daily_close_api', args=[cierre.id]))
        self.assertEqual(resp.status_code, 200, resp.content)

        self.assertFalse(Expense.objects.filter(pk=automatico.id).exists())
        self.assertTrue(Expense.objects.filter(pk=bono.id).exists())

    # ── D. El candado es para los egresos del sistema, no para el tipo ──

    def test_un_egreso_de_materiales_hecho_a_mano_se_puede_editar(self):
        automatico = Expense.objects.create(
            description=f'{MATERIALS_EXPENSE_PREFIX} Juanita (venta #911)',
            amount=Decimal('143000'), expense_type='materials',
            payment_source='cash')
        manual = Expense.objects.create(
            description='Tinte comprado en la droguería', amount=Decimal('30000'),
            expense_type='materials', payment_source='cash')

        por_id = {r['id']: r for r in compute_outflows() if r['kind'] == 'expense'}
        self.assertTrue(por_id[automatico.id]['is_system'])
        self.assertFalse(por_id[manual.id]['is_system'])

    # ── E. Un egreso viejo con la palabra "vale" se puede corregir ─────

    def test_se_puede_editar_un_egreso_que_ya_traia_la_palabra_vale(self):
        """Si no, los que hay que arreglar quedan congelados justamente."""
        viejo = Expense.objects.create(description='Vale Franko',
                                       amount=Decimal('20000'),
                                       expense_type='variable',
                                       payment_source='cash')
        self.client.force_login(self.camilo)

        # Cambiar solo las notas, sin tocar la descripción: debe dejar.
        ok = self.client.post(reverse('admin_edit_expense_api', args=[viejo.id]),
                              data={'notes': 'Pendiente de convertir en vale real'})
        self.assertEqual(ok.status_code, 200, ok.content)

        # Pero renombrar OTRO egreso para que parezca vale sigue prohibido.
        otro = Expense.objects.create(description='Desinfectante',
                                      amount=Decimal('2450'),
                                      expense_type='variable',
                                      payment_source='cash')
        no = self.client.post(reverse('admin_edit_expense_api', args=[otro.id]),
                              data={'description': 'Adelanto a Carlos'})
        self.assertEqual(no.status_code, 400)
        self.assertEqual(no.json().get('code'), 'advance_like')

    # ── F. La pantalla del barbero manda la fuente ─────────────────────

    def test_la_pantalla_del_barbero_manda_la_fuente_al_liquidar(self):
        """El endpoint la exige; si esa plantilla no la manda, queda rota."""
        html = io.open(
            'templates/barberos/pagos_vales.html', encoding='utf-8').read()
        self.assertIn('payment_source', html)
        self.assertIn("'Content-Type': 'application/json'", html)


@override_settings(SECURE_SSL_REDIRECT=False)
class IndependienteNoTocaCajaTests(TestCase):
    """Spec 005 (CA-11, CA-13): la plata del perfil independiente nunca entra a
    la caja del local, y la caja del local no cobra sus citas por ningún camino."""

    def setUp(self):
        from unittest import mock
        from apps.independientes.escenario_pruebas import EscenarioIndependiente
        self.esc = EscenarioIndependiente()
        self.esc.client = self.client
        self.esc.armar_escenario(con_contabilidad=False)
        self.efectivo, _ = PaymentMethod.objects.get_or_create(
            slug='efectivo', defaults={'name': 'Efectivo'})
        # Movimiento real del local: una venta de Santiago cobrada por Frank.
        from apps.bookings.models import Booking
        from apps.cashflow.services import process_checkout
        hoy = timezone.localdate()
        cita = Booking.objects.create(
            client_name='Local', client_phone='3001112222', barber=self.esc.santiago,
            service=self.esc.servicio, date=hoy, time=timezone.datetime(2000, 1, 1, 9).time(),
            duration_minutes=60, price=Decimal('40000'), status='confirmed')
        with mock.patch('threading.Thread'):
            process_checkout(booking=cita, confirmed_by=self.esc.frank_user,
                             payment_method_id=self.efectivo.id)  # Santiago: 40 % de su perfil
        Expense.objects.create(description='Jabón', amount=Decimal('5000'),
                               expense_type='variable', payment_source='cash')

    def _cifras(self):
        box = compute_cash_box()
        filas = {
            src: sorted((str(r.get('kind')), str(r.get('amount'))) for r in compute_outflows(source=src))
            for src in ('cash', 'transfer')
        }
        return box, filas

    def test_cifras_de_caja_iguales_con_y_sin_independiente(self):
        antes = self._cifras()
        # Todo lo privado del independiente: cobro, gasto y más citas.
        self.esc.armar_contabilidad()
        despues = self._cifras()
        self.assertEqual(antes, despues)
        # Y el invariante de siempre se sigue cumpliendo.
        for src in ('cash', 'transfer'):
            total = sum((Decimal(str(r['amount'])) for r in compute_outflows(source=src)), Decimal('0'))
            self.assertEqual(total, compute_cash_box()[f'{src}_out'])

    def test_checkout_de_cita_indep_por_la_caja_del_local(self):
        url = f'/api/admin/checkout/{self.esc.cita_indep.id}/'
        # El local (Frank, Camilo, cristian.admin): ni siquiera la ve.
        for user in (self.esc.frank_user, self.esc.camilo, self.esc.cristian_admin):
            self.client.force_login(user)
            r = self.client.post(url, {'payment_method_id': self.efectivo.id},
                                 content_type='application/json')
            self.assertEqual(r.status_code, 404, (user.username, r.content))
        # El dueño y soporte: 400 con la explicación.
        for user in (self.esc.indep_user, self.esc.soporte):
            self.client.force_login(user)
            r = self.client.post(url, {'payment_method_id': self.efectivo.id},
                                 content_type='application/json')
            self.assertEqual(r.status_code, 400, (user.username, r.content))
            self.assertIn('agenda independiente', r.json()['error'])
        self.assertFalse(Sale.objects.filter(booking=self.esc.cita_indep).exists())

    def test_process_checkout_directo_se_niega(self):
        from apps.cashflow.services import process_checkout
        with self.assertRaises(ValueError):
            process_checkout(booking=self.esc.cita_indep, confirmed_by=self.esc.soporte,
                             payment_method_id=self.efectivo.id)
        self.assertFalse(Sale.objects.filter(booking=self.esc.cita_indep).exists())
        self.assertFalse(Commission.objects.filter(barber=self.esc.indep).exists())

    def test_consumibles_de_cita_indep(self):
        url = f'/api/admin/inventory/consumables/{self.esc.cita_indep.id}/'
        self.client.force_login(self.esc.frank_user)
        r = self.client.post(url, {'items': [{'id': 1, 'qty': 1}]}, content_type='application/json')
        self.assertEqual(r.status_code, 404, r.content)
        self.client.force_login(self.esc.indep_user)
        r = self.client.post(url, {'items': [{'id': 1, 'qty': 1}]}, content_type='application/json')
        self.assertEqual(r.status_code, 400, r.content)

    def test_servicios_sin_cerrar_sin_el_independiente(self):
        from apps.cashflow.alerts import get_unclosed_bookings
        from apps.bookings.models import Booking
        ayer = timezone.localdate() - timedelta(days=1)
        local = Booking.objects.create(
            client_name='Ayer', client_phone='3001113333', barber=self.esc.santiago,
            service=self.esc.servicio, date=ayer, time=timezone.datetime(2000, 1, 1, 10).time(),
            duration_minutes=60, price=Decimal('40000'), status='confirmed')
        indep = Booking.objects.create(
            client_name='Ayer Indep', client_phone='3001114444', barber=self.esc.indep,
            service=self.esc.servicio, date=ayer, time=timezone.datetime(2000, 1, 1, 10).time(),
            duration_minutes=60, price=Decimal('40000'), status='confirmed')
        ids = [b.id for b in get_unclosed_bookings()]
        self.assertIn(local.id, ids)
        self.assertNotIn(indep.id, ids)
        self.assertNotIn(self.esc.cita_indep_hoy.id, ids)

    def test_endpoints_de_pago_no_ven_al_independiente(self):
        from apps.cashflow.models import BarberAdvance, BarberPayment
        base = f'/api/admin/cashflow/barber-payments/{self.esc.indep.id}'
        for user in (self.esc.camilo, self.esc.frank_user):
            self.client.force_login(user)
            # 404 (no existe para la caja) o 403 si el rol ni siquiera puede usar
            # el endpoint: en ningún caso se revela ni se registra nada.
            self.assertIn(self.client.get(f'{base}/detail/').status_code, (403, 404))
            self.assertIn(self.client.get(f'{base}/recalcular-pendientes/').status_code, (403, 404))
            r = self.client.post(f'{base}/advance/', {'amount': 10000, 'reason': 'x',
                                                      'payment_source': 'cash'},
                                 content_type='application/json')
            self.assertIn(r.status_code, (403, 404), r.content)
            r = self.client.post(f'{base}/pay/', {'payment_source': 'cash'},
                                 content_type='application/json')
            self.assertIn(r.status_code, (403, 404), r.content)
        self.client.force_login(self.esc.camilo)
        self.assertEqual(self.client.get(f'{base}/detail/').status_code, 404)
        self.assertFalse(BarberAdvance.objects.filter(barber=self.esc.indep).exists())
        self.assertFalse(BarberPayment.objects.filter(barber=self.esc.indep).exists())


class FixFrankHistoryRetiradoTests(TestCase):
    """P-A2: `fix-frank-history` se retiró (URL, vista y comando).

    Era un GET que, con solo abrir el enlace, ponía a Frank en 50 % y
    reescribía al 50 % todas sus comisiones, pagadas o no, y todos los cierres.
    Habría devuelto al 50 % las comisiones de Color y Keratina (spec 006) y
    tocado las de mayo-2026, que se dejaron así a propósito.
    """

    def setUp(self):
        self.shop = Barbershop.objects.create(name='Área 30 Test')
        self.camilo = User.objects.create_user('camilo_test', password='x')
        UserProfile.objects.create(user=self.camilo, role='superadmin',
                                   barbershop=self.shop)
        frank_user = User.objects.create_user('frank_test', password='x',
                                              first_name='Frank')
        UserProfile.objects.create(user=frank_user, role='operational_admin',
                                   barbershop=self.shop)
        self.frank = Barber.objects.create(
            user=frank_user, barbershop=self.shop, display_name='Frank',
            commission_percentage=Decimal('60.00'),
        )
        sale = Sale.objects.create(
            barber=self.frank, base_price=Decimal('200000'),
            approval_status=Sale.STATUS_APPROVED,
        )
        self.comision = Commission.objects.create(
            sale=sale, barber=self.frank, percentage=Decimal('60.00'),
        )

    def test_la_url_ya_no_existe_y_no_toca_las_comisiones(self):
        self.client.force_login(self.camilo)
        r = self.client.get('/api/admin/cashflow/fix-frank-history/')
        self.assertEqual(r.status_code, 404)

        self.comision.refresh_from_db()
        self.frank.refresh_from_db()
        self.assertEqual(self.comision.percentage, Decimal('60.00'))
        self.assertEqual(self.comision.commission_amount, Decimal('120000'))
        self.assertEqual(self.frank.commission_percentage, Decimal('60.00'))

    def test_el_comando_ya_no_existe(self):
        from django.core.management import CommandError, call_command
        with self.assertRaises(CommandError):
            call_command('fix_frank_history')
        self.comision.refresh_from_db()
        self.assertEqual(self.comision.percentage, Decimal('60.00'))


# ── Comisión por servicio (spec 006) ───────────────────────────────────────
from datetime import time as _time
from unittest import mock as _mock

from apps.barbers.models import BarberServiceCommission
from apps.bookings.models import Booking
from apps.cashflow.services import (
    compute_frank_ledger, recalculate_unpaid_commissions,
)
from apps.services.models import Service


@_mock.patch('apps.bookings.emails.send_post_sale_survey_email')
class ComisionPorServicioTests(TestCase):
    """Frank gana el 60 % en Color y Keratina, sobre el TOTAL cobrado.

    Cristian, 11-dic-2026: "Solo en Color y en Keratina a Franco el 60 %; lo
    demás, el 50 %". Juan: "sobre todo" (los materiales no bajan la base),
    "desde ahorita" (cuenta la fecha del cobro) y lo ya cobrado no se toca.
    Los cobros van por la API, como en caja.
    """

    def setUp(self):
        self.shop = Barbershop.objects.create(name='Área 30 Test')
        self.camilo = User.objects.create_user('camilo_cps', password='x')
        UserProfile.objects.create(user=self.camilo, role='superadmin',
                                   barbershop=self.shop)
        frank_user = User.objects.create_user('frank_cps', password='x')
        UserProfile.objects.create(user=frank_user, role='operational_admin',
                                   barbershop=self.shop)
        self.frank = Barber.objects.create(
            user=frank_user, barbershop=self.shop, display_name='Franko',
            commission_percentage=Decimal('50.00'),
        )
        carlos_user = User.objects.create_user('carlos_cps', password='x')
        UserProfile.objects.create(user=carlos_user, role='barber',
                                   barbershop=self.shop)
        self.carlos = Barber.objects.create(
            user=carlos_user, barbershop=self.shop, display_name='Carlos',
            commission_percentage=Decimal('40.00'),
        )
        self.color, _ = Service.objects.update_or_create(
            slug='color-cabello', defaults={'name': 'Color', 'price': Decimal('0')})
        # La Keratina ya existe (la crea services 0010, spec 002).
        self.keratina, _ = Service.objects.update_or_create(
            slug='keratina', defaults={'name': 'Keratina', 'price': Decimal('250000')})
        self.corte = Service.objects.create(
            name='Corte', slug='corte-cps', price=Decimal('30000'))
        self.efectivo, _ = PaymentMethod.objects.get_or_create(
            slug='efectivo', defaults={'name': 'Efectivo'})
        self.transferencia, _ = PaymentMethod.objects.get_or_create(
            slug='transferencia', defaults={'name': 'Transferencia'})
        self._hora = 8

    def _regla(self, service, pct='60'):
        return BarberServiceCommission.objects.create(
            barber=self.frank, service=service, percentage=Decimal(pct))

    def _cita(self, service, price=0, barber=None):
        self._hora += 1
        return Booking.objects.create(
            client_name='Cliente', client_phone='3001234567',
            barber=barber or self.frank, service=service,
            date=timezone.localdate(), time=_time(self._hora % 24, 0),
            duration_minutes=120, price=Decimal(price), status='confirmed',
        )

    def _cobrar(self, booking, **data):
        data.setdefault('payment_method_id', self.efectivo.id)
        self.client.force_login(self.camilo)
        r = self.client.post(reverse('admin_checkout_api', args=[booking.id]),
                             data=data, content_type='application/json')
        self.assertEqual(r.status_code, 200, r.content)
        return Commission.objects.get(sale__booking=booking)

    def _con_materiales(self, service=None, **extra):
        data = {'frank_materials_cost': 60000, 'frank_labor_cost': 140000,
                'frank_materials_source': 'cash'}
        data.update(extra)
        return self._cobrar(self._cita(service or self.color), **data)

    # ── Cobro ─────────────────────────────────────────────────────────

    def test_color_de_frank_sin_materiales_va_al_60(self, _mail):
        self._regla(self.color)
        comm = self._cobrar(self._cita(self.color, price=200000))
        self.assertEqual(comm.percentage, Decimal('60.00'))
        self.assertEqual(comm.rate_source, Commission.RATE_SERVICE)
        self.assertEqual(comm.basis_amount, Decimal('200000'))
        self.assertEqual(comm.commission_amount, Decimal('120000'))
        # Caja muestra el % de esa comisión (60), no el del perfil.
        r = self.client.get(reverse('admin_live_cashflow_detail_api'))
        venta = next(s for s in r.json()['sales_detail'] if s['id'] == comm.sale_id)
        self.assertEqual(venta['commission_percentage'], 60.0)

    def test_keratina_de_frank_sin_materiales_va_al_60(self, _mail):
        self._regla(self.keratina)
        comm = self._cobrar(self._cita(self.keratina, price=250000))
        self.assertEqual(comm.commission_amount, Decimal('150000'))   # hoy: 125.000
        self.assertEqual(comm.rate_source, Commission.RATE_SERVICE)

    def test_color_de_frank_con_materiales_va_sobre_el_total(self, _mail):
        self._regla(self.color)
        comm = self._con_materiales(frank_materials_source='transfer', tip_amount=10000)
        self.assertEqual(comm.sale.base_price, Decimal('200000'))
        self.assertEqual(comm.basis_amount, Decimal('200000'))
        self.assertEqual(comm.commission_amount, Decimal('120000'))   # hoy: 70.000
        self.assertEqual(comm.total_earnings, Decimal('130000'))
        # El egreso de materiales se registra igual: mismo monto y fuente.
        egreso = Expense.objects.get(description__contains=f'(venta #{comm.sale_id})')
        self.assertEqual(egreso.amount, Decimal('60000'))
        self.assertEqual(egreso.payment_source, 'transfer')
        self.assertEqual(egreso.expense_type, Expense.TYPE_MATERIALS)

    def test_descuento_segun_quien_lo_asume(self, _mail):
        self._regla(self.color)
        esperado = {'company': '120000', 'barber': '108000', 'shared': '114000'}
        for quien, monto in esperado.items():
            comm = self._con_materiales(discount_amount=20000, discount_assumed_by=quien)
            self.assertEqual(comm.commission_amount, Decimal(monto), quien)

    def test_corte_de_frank_con_materiales_sigue_igual(self, _mail):
        self._regla(self.color)
        comm = self._con_materiales(service=self.corte)
        self.assertEqual(comm.percentage, Decimal('50.00'))
        self.assertEqual(comm.rate_source, Commission.RATE_PROFILE)
        # Base = solo la mano de obra, como siempre.
        self.assertEqual(comm.basis_amount, Decimal('140000'))
        self.assertEqual(comm.commission_amount, Decimal('70000'))
        self.assertTrue(Expense.objects.filter(
            description__contains=f'(venta #{comm.sale_id})', amount=60000).exists())

    def test_otro_barbero_no_cambia(self, _mail):
        """P-4 (propuesta base): otro barbero en Color cobra el % de su perfil."""
        self._regla(self.color)
        comm = self._cobrar(self._cita(self.color, price=200000, barber=self.carlos))
        self.assertEqual(comm.percentage, Decimal('40.00'))
        self.assertEqual(comm.rate_source, Commission.RATE_PROFILE)
        self.assertEqual(comm.commission_amount, Decimal('80000'))

    def test_excepcion_creada_despues_no_cambia_lo_cobrado(self, _mail):
        viejo = self._cobrar(self._cita(self.color, price=200000))
        reservada_antes = self._cita(self.color, price=200000)
        self._regla(self.color)

        viejo.refresh_from_db()
        self.assertEqual(viejo.percentage, Decimal('50.00'))
        self.assertEqual(viejo.commission_amount, Decimal('100000'))
        # Cuenta la fecha del COBRO, no la de la reserva.
        nuevo = self._cobrar(reservada_antes)
        self.assertEqual(nuevo.percentage, Decimal('60.00'))

    # ── Detector y recálculo ──────────────────────────────────────────

    def test_detector_no_marca_ni_el_60_ni_lo_anterior(self, _mail):
        viejo = self._cobrar(self._cita(self.color, price=200000))   # al 50 %
        self._regla(self.color)
        nuevo = self._cobrar(self._cita(self.color, price=200000))   # al 60 %
        self.client.force_login(self.camilo)

        r = self.client.get(reverse('cashflow_barber_payment_detail_api', args=[self.frank.id]))
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()['commission_mismatch']['count'], 0)

        r = self.client.post(reverse('cashflow_recalculate_commissions_api', args=[self.frank.id]))
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()['count'], 0)
        viejo.refresh_from_db()
        nuevo.refresh_from_db()
        self.assertEqual((viejo.percentage, viejo.commission_amount),
                         (Decimal('50.00'), Decimal('100000')))
        self.assertEqual((nuevo.percentage, nuevo.commission_amount),
                         (Decimal('60.00'), Decimal('120000')))

    def test_recalculo_ignora_excepciones_aunque_el_perfil_suba(self, _mail):
        self._regla(self.color)
        color = self._cobrar(self._cita(self.color, price=200000))
        corte = self._cobrar(self._cita(self.corte, price=30000))

        result = recalculate_unpaid_commissions(self.frank, Decimal('70'), apply=True)
        self.assertEqual(result['count'], 1)
        color.refresh_from_db()
        corte.refresh_from_db()
        self.assertEqual(color.percentage, Decimal('60.00'))
        self.assertEqual(corte.percentage, Decimal('70.00'))

    # ── Caja, ledger de Frank y ROI ───────────────────────────────────

    def test_invariante_de_caja_con_materiales_y_excepcion(self, _mail):
        self._regla(self.color)
        self._con_materiales(frank_materials_source='cash')
        self._con_materiales(frank_materials_source='transfer',
                             payment_method_id=self.transferencia.id)
        box = compute_cash_box()
        self.assertEqual(box['cash_out'], Decimal('60000'))
        self.assertEqual(box['transfer_out'], Decimal('60000'))
        for fuente in ('cash', 'transfer'):
            total = summarize_outflows(compute_outflows(source=fuente))['by_source'][fuente]
            self.assertEqual(total, box[f'{fuente}_out'], fuente)

    def test_ledger_de_frank_incluye_el_60(self, _mail):
        self._regla(self.color)
        antes = compute_frank_ledger()['earnings_total']
        self._con_materiales(tip_amount=10000)
        despues = compute_frank_ledger()['earnings_total']
        self.assertEqual(despues - antes, Decimal('130000'))

    def test_roi_cuenta_el_60_sin_duplicar_el_pago_diario(self, _mail):
        """Color de $200.000 con $60.000 de materiales: al local le quedan $20.000."""
        from apps.roi.services import get_month_financials

        self._regla(self.color)
        self._con_materiales(tip_amount=10000)
        Expense.objects.create(description='Pago Diario: Franko', amount=Decimal('130000'),
                               expense_type='barber_payment')
        hoy = timezone.localdate()
        datos = get_month_financials(hoy.year, hoy.month)
        self.assertEqual(datos['total_commissions'], Decimal('120000'))
        self.assertEqual(datos['total_operational_expenses'], Decimal('60000'))
        self.assertEqual(datos['net_income'], Decimal('20000'))


@_mock.patch('apps.bookings.emails.send_post_sale_survey_email')
class DescuentoQuienAsumeTests(TestCase):
    """Con descuento hay que decir quién lo asume (21-dic-2026).

    Caso real, Franko 19-dic: dos cortes de $30.000 y un servicio de $70.000
    con $20.000 de descuento. Quedó en "No aplica" y la comisión salió sobre
    $70.000 ($35.000); Cristian esperaba $25.000. Los cobros van por la API.
    """

    def setUp(self):
        self.shop = Barbershop.objects.create(name='Área 30 Test')
        self.camilo = User.objects.create_user('camilo_dqa', password='x')
        UserProfile.objects.create(user=self.camilo, role='superadmin',
                                   barbershop=self.shop)
        frank_user = User.objects.create_user('frank_dqa', password='x')
        UserProfile.objects.create(user=frank_user, role='operational_admin',
                                   barbershop=self.shop)
        self.frank = Barber.objects.create(
            user=frank_user, barbershop=self.shop, display_name='Franko',
            commission_percentage=Decimal('50.00'),
        )
        self.servicio = Service.objects.create(
            name='Servicio Diamond VIP Dama', slug='diamond-dqa', price=Decimal('70000'))
        self.efectivo, _ = PaymentMethod.objects.get_or_create(
            slug='efectivo', defaults={'name': 'Efectivo'})
        self._hora = 8

    def _cita(self, price=70000):
        self._hora += 1
        return Booking.objects.create(
            client_name='Cliente', client_phone='3001234567',
            barber=self.frank, service=self.servicio,
            date=timezone.localdate(), time=_time(self._hora % 24, 0),
            duration_minutes=60, price=Decimal(price), status='confirmed',
        )

    def _post(self, booking, **data):
        data.setdefault('payment_method_id', self.efectivo.id)
        self.client.force_login(self.camilo)
        return self.client.post(reverse('admin_checkout_api', args=[booking.id]),
                                data=data, content_type='application/json')

    def test_descuento_sin_quien_asume_se_rechaza(self, _mail):
        for quien in ('none', '', None):
            cita = self._cita()
            data = {'discount_amount': 20000}
            if quien is not None:
                data['discount_assumed_by'] = quien
            r = self._post(cita, **data)
            self.assertEqual(r.status_code, 400, quien)
            self.assertIn('quién lo asume', r.json()['error'])
            self.assertIn('$20.000', r.json()['error'])
            cita.refresh_from_db()
            self.assertNotEqual(cita.status, 'completed')
            self.assertFalse(Sale.objects.filter(booking=cita).exists())

    def test_caso_19_dic_barbero_asume_da_25000(self, _mail):
        r = self._post(self._cita(), discount_amount=20000, discount_assumed_by='barber')
        self.assertEqual(r.status_code, 200, r.content)
        comm = Commission.objects.get(sale__booking__service=self.servicio)
        self.assertEqual(comm.basis_amount, Decimal('50000'))
        self.assertEqual(comm.commission_amount, Decimal('25000'))

    def test_empresa_y_mitad_siguen_igual(self, _mail):
        esperado = {'company': '35000', 'shared': '30000'}
        for quien, monto in esperado.items():
            cita = self._cita()
            r = self._post(cita, discount_amount=20000, discount_assumed_by=quien)
            self.assertEqual(r.status_code, 200, r.content)
            comm = Commission.objects.get(sale__booking=cita)
            self.assertEqual(comm.commission_amount, Decimal(monto), quien)

    def test_sin_descuento_se_guarda_no_aplica(self, _mail):
        cita = self._cita()
        r = self._post(cita, discount_amount=0, discount_assumed_by='barber')
        self.assertEqual(r.status_code, 200, r.content)
        sale = Sale.objects.get(booking=cita)
        self.assertEqual(sale.discount_assumed_by, 'none')
        self.assertEqual(sale.commission.commission_amount, Decimal('35000'))


@_mock.patch('apps.bookings.emails.send_post_sale_survey_email')
class ServicioManualFrankoTests(TestCase):
    """Spec 009 (Juan, 22-dic-2026): "si lo hace Frank, solo Frank, que sea el
    60 %". Todo Servicio manual de Franko va al 60 % sobre el total, con
    cualquier nombre. Los demás barberos, su % normal. Usa la preparación
    de ComisionPorServicioTests (Franko 50 %, Carlos 40 %) sin repetir sus pruebas."""

    _preparar = ComisionPorServicioTests.setUp
    _cita = ComisionPorServicioTests._cita
    _cobrar = ComisionPorServicioTests._cobrar

    def setUp(self):
        self._preparar()
        self.frank.manual_service_percentage = Decimal('60')
        self.frank.save(update_fields=['manual_service_percentage'])
        self.balayage = Service.objects.create(
            name='Balayage caramelo', slug='balayage-caramelo-t', price=0, is_active=False)

    def _manual(self, service=None, barber=None, labor=140000, materials=60000):
        bk = self._cita(service or self.balayage, price=labor + materials, barber=barber)
        bk.manual_labor_cost = labor
        bk.manual_materials_cost = materials
        bk.save(update_fields=['manual_labor_cost', 'manual_materials_cost'])
        return bk

    def _cobrar_manual(self, bk, labor=140000, materials=60000, **extra):
        data = {'frank_materials_cost': materials, 'frank_labor_cost': labor,
                'frank_materials_source': 'cash'}
        data.update(extra)
        return self._cobrar(bk, **data)

    def test_servicio_manual_de_franko_va_al_60_sobre_el_total(self, _mail):
        comm = self._cobrar_manual(self._manual())
        self.assertEqual(comm.percentage, Decimal('60.00'))
        self.assertEqual(comm.rate_source, Commission.RATE_SERVICE)
        self.assertEqual(comm.basis_amount, Decimal('200000'))       # los materiales no bajan la base
        self.assertEqual(comm.commission_amount, Decimal('120000'))  # antes: 70.000 (50 % de la mano de obra)
        from apps.analytics.models import AuditLog
        self.assertTrue(any('60 % sobre el total (Servicio manual)' in str(a.extra_data)
                            for a in AuditLog.objects.all()))

    def test_sin_materiales_tambien_va_al_60(self, _mail):
        comm = self._cobrar_manual(self._manual(labor=150000, materials=0), labor=150000, materials=0)
        self.assertEqual(comm.commission_amount, Decimal('90000'))

    def test_con_descuento_que_asume_el_barbero(self, _mail):
        comm = self._cobrar_manual(self._manual(), discount_amount=20000, discount_assumed_by='barber')
        self.assertEqual(comm.basis_amount, Decimal('180000'))
        self.assertEqual(comm.commission_amount, Decimal('108000'))

    def test_otro_barbero_en_servicio_manual_sigue_con_su_porcentaje(self, _mail):
        comm = self._cobrar_manual(self._manual(barber=self.carlos))
        self.assertEqual(comm.percentage, Decimal('40.00'))
        self.assertEqual(comm.rate_source, Commission.RATE_PROFILE)

    def test_corte_de_la_carta_de_franko_sigue_al_50(self, _mail):
        comm = self._cobrar(self._cita(self.corte, price=30000))
        self.assertEqual(comm.percentage, Decimal('50.00'))
        self.assertEqual(comm.rate_source, Commission.RATE_PROFILE)

    def test_regla_unica_del_porcentaje(self, _mail):
        from apps.cashflow.services import resolve_commission_rate
        self.assertEqual(resolve_commission_rate(self.frank, self.balayage, manual=True),
                         (Decimal('60'), Commission.RATE_SERVICE))
        self.assertEqual(resolve_commission_rate(self.frank, self.balayage),
                         (Decimal('50.00'), Commission.RATE_PROFILE))
        self.assertEqual(resolve_commission_rate(self.carlos, self.balayage, manual=True),
                         (Decimal('40.00'), Commission.RATE_PROFILE))

    def test_la_pagina_avisa_el_60_para_franko(self, _mail):
        self.client.force_login(self.camilo)
        r = self.client.get('/admin-panel/manual-service/')
        self.assertContains(r, f'value="{self.frank.id}"')
        self.assertContains(r, 'data-manual-pct="60"')
        self.assertContains(r, 'id="ms-manual-notice"')

    def test_migracion_pone_a_franko_al_60(self, _mail):
        from importlib import import_module
        from django.apps import apps as global_apps
        self.frank.manual_service_percentage = None
        self.frank.save(update_fields=['manual_service_percentage'])
        import_module('apps.barbers.migrations.0024_porcentaje_servicio_manual').franko_al_60(global_apps, None)
        self.frank.refresh_from_db(); self.carlos.refresh_from_db()
        self.assertEqual(self.frank.manual_service_percentage, Decimal('60'))
        self.assertIsNone(self.carlos.manual_service_percentage)
