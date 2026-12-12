import os
import django
import json

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings.production')
django.setup()

from django.contrib.auth.models import User
from apps.users.models import Barbershop, UserProfile
from apps.services.models import Service
from apps.barbers.models import Barber

# --- Sin sede Cumaral (dic-2026: la sede no se abrió) ---
# bookings 0013 borra los datos de Cumaral; bookings 0014 / services 0008 /
# barbers 0019 quitan las columnas `sede` y la tabla de traslados. Si en Railway
# una de esas quedó MARCADA como aplicada sin haber corrido, aquí se termina el
# trabajo: una columna NOT NULL sin default que el modelo ya no conoce rompería
# cada INSERT. Solo actúa con la migración registrada (así nunca borra una
# columna `sede` que alguien vuelva a agregar) y va ARRIBA DE TODO porque lo de
# abajo crea barberos y servicios. Solo PostgreSQL (producción).
from django.db import connection as _conn_sede

def _sede_pendiente(cur, tabla, app, migracion):
    cur.execute("SELECT 1 FROM django_migrations WHERE app = %s AND name = %s", [app, migracion])
    if cur.fetchone() is None:
        return False
    cur.execute(
        "SELECT 1 FROM information_schema.columns WHERE table_schema = current_schema() "
        "AND table_name = %s AND column_name = 'sede'", [tabla])
    return cur.fetchone() is not None

if _conn_sede.vendor == 'postgresql':
    _pasos = [
        # Antes de perder la columna: los barberos de Cumaral quedan inactivos
        # (salvo el trasladado a Restrepo) y sus servicios también.
        ('barbers_barber', 'barbers', '0019_quitar_sedes',
         "UPDATE barbers_barber SET is_available = false WHERE sede = 'cumaral' AND id NOT IN ("
         "SELECT barber_id FROM barbers_barbertransfer WHERE sede = 'restrepo')"),
        ('services_service', 'services', '0008_remove_service_sede',
         "UPDATE services_service SET is_active = false WHERE sede = 'cumaral'"),
        ('bookings_booking', 'bookings', '0014_remove_booking_sede', None),
    ]
    for _tabla, _app, _mig, _antes in _pasos:
        try:
            with _conn_sede.cursor() as _cur:
                if not _sede_pendiente(_cur, _tabla, _app, _mig):
                    continue
                if _tabla == 'barbers_barber':
                    _cur.execute("SELECT to_regclass('barbers_barbertransfer')")
                    if _cur.fetchone()[0] is None:   # sin tabla de traslados: todos
                        _antes = "UPDATE barbers_barber SET is_available = false WHERE sede = 'cumaral'"
                if _antes:
                    _cur.execute(_antes)
                _cur.execute(f'ALTER TABLE {_tabla} DROP COLUMN sede')
                print(f"✓ Columna 'sede' quitada de {_tabla} (la migración {_app} {_mig} no había corrido).")
        except Exception as _e:
            print(f"⚠ No se pudo terminar la limpieza de sedes en {_tabla}:", _e)
    try:
        with _conn_sede.cursor() as _cur:
            _cur.execute("SELECT 1 FROM django_migrations WHERE app = 'barbers' AND name = '0019_quitar_sedes'")
            if _cur.fetchone():
                _cur.execute('DROP TABLE IF EXISTS barbers_barbertransfer')
    except Exception as _e:
        print("⚠ No se pudo quitar la tabla de traslados:", _e)

# --- Autocuración del perfil independiente (spec 005, barbers 0022) ---
# barbers_barber.es_independiente y .misma_persona. Va ANTES de cualquier
# consulta a Barber: el ORM pide todas las columnas y, si faltara una, se caería
# el resto del seed y la web pública. Se crean como en la migración: nadie
# queda independiente ni enlazado (solo lo hace crear_perfil_independiente).
from django.db import connection as _conn_indep
for _campo, _consulta in (('misma_persona', {'misma_persona__isnull': True}),
                          ('es_independiente', {'es_independiente': False})):
    try:
        Barber.objects.filter(**_consulta).exists()
    except Exception:
        print(f"⚠ Columna '{_campo}' no encontrada en barbers_barber. Intentando crearla...")
        try:
            with _conn_indep.schema_editor() as schema_editor:
                schema_editor.add_field(Barber, Barber._meta.get_field(_campo))
            print(f"✓ Columna '{_campo}' creada exitosamente.")
        except Exception as _e:
            print(f"⚠ No se pudo crear la columna '{_campo}' manualmente:", _e)

# --- Autocuración de la contabilidad independiente (spec 005): 3 tablas nuevas ---
try:
    from apps.independientes.models import (
        CobroIndependiente as _Cobro, EventoIndependiente as _Evento, GastoIndependiente as _Gasto,
    )
    for _model in (_Cobro, _Gasto, _Evento):
        try:
            _model.objects.exists()
        except Exception:
            with _conn_indep.schema_editor() as schema_editor:
                schema_editor.create_model(_model)
            print(f"✓ Tabla {_model._meta.db_table} creada vía Schema Editor")
except Exception as _e:
    print("⚠ No se pudo verificar/crear las tablas de la contabilidad independiente:", _e)

with open('data.json', encoding='utf-8') as f:
    data = json.load(f)

# Create a barbershop
shop, _ = Barbershop.objects.get_or_create(
    id=1,
    defaults={'name': 'Area 30', 'address': 'Restrepo'}
)

from django.utils.text import slugify

# Crear/Actualizar servicios oficiales.
# IMPORTANTE: este listado tiene que estar sincronizado con
# apps/services/management/commands/seed_services.py — son la fuente de la
# verdad para los servicios activos. Si agregás uno acá, agregalo también allá.
services_data = [
    {'name': 'Diseño de cejas', 'slug': 'diseno-de-cejas', 'price': 5000,
     'duration_minutes': 15,
     'description': 'Asesoría de forma según rostro, A navaja, Perfilado milimétrico',
     'features': [
         'Asesoría de forma según rostro',
         'A navaja',
         'Perfilado milimétrico',
     ]},
    {'name': 'Diseño de barba', 'slug': 'diseno-de-barba', 'price': 15000,
     'duration_minutes': 20,
     'description': 'Asesoría de forma, Toalla caliente preparatoria, Perfilado con navaja, Diseño milimétrico, Aceite o bálsamo hidratante',
     'features': [
         'Asesoría de forma',
         'Toalla caliente preparatoria',
         'Perfilado con navaja',
         'Diseño milimétrico',
         'Aceite o bálsamo hidratante',
     ]},
    {'name': 'Silver Premium', 'slug': 'silver-premium', 'price': 30000,
     'duration_minutes': 60, 'features': ['Corte', 'Lavado con shampoo específico', 'Masaje capilar', 'Estilismo', 'Bebidas ilimitadas']},
    {'name': 'Servicio Silver Dama', 'slug': 'servicio-silver-dama', 'price': 35000,
     'duration_minutes': 60,
     # description es lo que el wizard splittea para los bullets (por coma o " y ").
     # features se queda como referencia interna; el endpoint público usa description.
     'description': 'Corte sencillo, Despunte recto en U o V, Lavado con shampoo específico, Masaje capilar, Estilismo, Bebidas ilimitadas',
     'features': [
         'Corte sencillo (despunte recto, en forma de U o V)',
         'Lavado con shampoo específico',
         'Masaje capilar',
         'Estilismo y peinado final',
         'Bebidas ilimitadas',
     ]},
    # ─── Color a consulta — hombres y mujeres ──────────────────────
    # No es reservable online; el wizard abre WhatsApp. Es CRÍTICO que
    # aparezca aquí también o seed.py lo desactiva en cada boot.
    {'name': 'Color', 'slug': 'color-cabello',
     'category': 'vip', 'price': 0, 'duration_minutes': 120,
     'description': 'Coloración profesional para hombres y mujeres: tinte completo, retoque de raíz, mechas, reflejos o balayage. El precio y la duración dependen del largo del cabello y de la técnica elegida. Coordinamos cada detalle por WhatsApp para garantizarte un resultado a tu medida.',
     'features': ['Diagnóstico capilar', 'Color profesional', 'Producto premium'],
     'requires_consultation': True},
    {'name': 'Silver premium + Barba', 'slug': 'silver-premium-barba', 'price': 40000,
     'duration_minutes': 80,
     # Silver Premium (5 ítems) + ritual de barba (4 ítems) = 9 bullets.
     # Las frases se escriben sin " y " para que la regex del wizard no las parta.
     'description': 'Corte, Lavado con shampoo específico, Masaje capilar, Estilismo, Bebidas ilimitadas, Toalla caliente para preparar la piel, Diseño de barba ritual, Aceite o bálsamo hidratante, Cera fortalecedora',
     'features': [
         'Corte',
         'Lavado con shampoo específico',
         'Masaje capilar',
         'Estilismo',
         'Bebidas ilimitadas',
         'Toalla caliente para preparar la piel',
         'Diseño de barba ritual',
         'Aceite o bálsamo hidratante',
         'Cera fortalecedora',
     ]},
    {'name': 'Servicio Gold Dama', 'slug': 'servicio-gold-dama', 'price': 50000,
     'duration_minutes': 90,
     'description': 'Corte sencillo, Despunte recto en U o V, Lavado con shampoo específico, Tratamiento capilar nutritivo, Masaje capilar, Masaje cervical, Estilismo',
     'features': [
         'Corte sencillo (despunte recto, en forma de U o V)',
         'Lavado con shampoo específico',
         'Tratamiento capilar nutritivo',
         'Masaje capilar',
         'Masaje cervical',
         'Estilismo y peinado final',
     ]},
    {'name': 'Gold Exclusive', 'slug': 'gold-exclusive', 'price': 65000,
     'duration_minutes': 90, 'features': ['Corte', 'Lavado con shampoo específico', 'Masaje capilar', 'Masaje cervical', 'Estilismo', 'Arreglo de barba o diseño de cejas', 'Una (1) bebida nacional']},
    {'name': 'Servicio Diamond VIP Dama', 'slug': 'servicio-diamond-vip-dama', 'price': 70000,
     'duration_minutes': 120,
     # Espejado del Diamond VIP de hombres: "arreglo de barba" se reemplaza
     # por "hidratación profunda" (equivalente premium para cabello dama).
     'description': 'Corte sencillo, Despunte recto en U o V, Lavado con shampoo específico, Tratamiento capilar, Masaje ocular, Masaje capilar, Masaje cervical, Hidratación profunda, Estilismo, Servicio de definición opcional (valor agregado a consultar con el estilista)',
     'features': [
         'Corte sencillo (despunte recto, en U o V)',
         'Lavado con shampoo específico',
         'Tratamiento capilar',
         'Masaje ocular',
         'Masaje capilar',
         'Masaje cervical',
         'Hidratación profunda (en vez de arreglo de barba)',
         'Estilismo',
         'Servicio de definición opcional (valor agregado a consultar con el estilista)',
     ]},
    {'name': 'Diamond VIP', 'slug': 'diamond-vip', 'price': 115000,
     'duration_minutes': 120, 'features': ['Gold Exclusive', 'Beneficios Diamond']},
]

# Desactivar servicios que no están en la lista oficial
Service.objects.update(is_active=False)

for i, svc in enumerate(services_data):
    fields = {**svc, 'display_order': i, 'is_active': True}
    slug = fields.pop('slug')
    existing = Service.objects.filter(slug=slug).first()
    if existing:
        # No sobreescribir el precio de un servicio existente: lo gestiona el
        # superadmin desde el panel (can_modify_prices). Antes cada deploy lo
        # revertía al valor hardcodeado. El resto de campos sí se sincroniza.
        fields.pop('price', None)
        for key, value in fields.items():
            setattr(existing, key, value)
        existing.save()
    else:
        Service.objects.create(slug=slug, **fields)

# Limpiar barberos de prueba si existen
Barber.objects.filter(display_name__in=['Barbero Prueba', 'Juan Pérez', 'Carlos Estilista']).delete()
User.objects.filter(username__in=['barberoprueba', 'juan', 'carlos']).delete()

# Limpiar servicios ficticios
Service.objects.filter(name__in=[
    'Corte Básico', 'Corte + Freestyle', 'Corte con Barba', 'Corte para Dama',
    'Corte Imperial', 'Ritual de Barba', 'The Club Experience', 
    'Freestyle Creativo', 'Rayitos o Mechas', 'Trenzados'
]).delete()
print("Datos cargados correctamente")
# Asegurarnos de que la tabla bookings_blockeddate exista en producción si la migración falló misteriosamente
from django.db import connection
from apps.bookings.models import BlockedDate

try:
    # Verificamos si la tabla de verdad falta
    BlockedDate.objects.exists()
except Exception as check_err:
    try:
        with connection.schema_editor() as schema_editor:
            schema_editor.create_model(BlockedDate)
        print("✓ Tabla de BlockedDate creada limpiamente vía Schema Editor")
    except Exception as e:
        print("⚠ Fallo forzando la tabla (probablemente ya existe o hay otro error):", e)

# --- Autocuración para barbers_barberworkhours (horario de trabajo temporal) ---
try:
    from apps.barbers.models import BarberWorkHours
    try:
        BarberWorkHours.objects.exists()
    except Exception:
        with connection.schema_editor() as schema_editor:
            schema_editor.create_model(BarberWorkHours)
        print("✓ Tabla barbers_barberworkhours creada vía Schema Editor")
except Exception as e:
    print("⚠ No se pudo verificar/crear barbers_barberworkhours:", e)

# --- Autocuración para services_service.requires_consultation ---
from apps.services.models import Service as _SvcModel
try:
    _SvcModel.objects.filter(requires_consultation=False).exists()
except Exception:
    print("⚠ Columna 'requires_consultation' no encontrada en services_service. Intentando crearla...")
    try:
        from django.db import models as _dj_models
        with connection.schema_editor() as schema_editor:
            _f = _dj_models.BooleanField(default=False)
            _f.set_attributes_from_name('requires_consultation')
            schema_editor.add_field(_SvcModel, _f)
        print("✓ Columna 'requires_consultation' creada exitosamente.")
    except Exception as _e:
        print("⚠ No se pudo crear la columna manualmente:", _e)

# --- Autocuración para barbers_barber.only_custom_hours (horario a elección) ---
# Si falta la columna, se crea apagada: el barbero sigue con su horario y sus
# bloqueos (nunca queda abierto de más). El paso de datos de Cristian vive en
# la migración 0016.
from apps.barbers.models import Barber as _BarberModel
try:
    _BarberModel.objects.filter(only_custom_hours=False).exists()
except Exception:
    print("⚠ Columna 'only_custom_hours' no encontrada en barbers_barber. Intentando crearla...")
    try:
        from django.db import models as _dj_models
        with connection.schema_editor() as schema_editor:
            _f = _dj_models.BooleanField(default=False)
            _f.set_attributes_from_name('only_custom_hours')
            schema_editor.add_field(_BarberModel, _f)
        print("✓ Columna 'only_custom_hours' creada exitosamente.")
    except Exception as _e:
        print("⚠ No se pudo crear la columna manualmente:", _e)

# --- Autocuración para bookings_booking.marketing_opt_in (casilla de promociones) ---
# Si falta, la reserva pública falla al guardar. Se crea apagada: nadie queda
# suscrito a promociones sin haberlo pedido.
from apps.bookings.models import Booking as _BookingModel
try:
    _BookingModel.objects.filter(marketing_opt_in=False).exists()
except Exception:
    print("⚠ Columna 'marketing_opt_in' no encontrada en bookings_booking. Intentando crearla...")
    try:
        from django.db import models as _dj_models
        with connection.schema_editor() as schema_editor:
            _f = _dj_models.BooleanField(default=False)
            _f.set_attributes_from_name('marketing_opt_in')
            schema_editor.add_field(_BookingModel, _f)
        print("✓ Columna 'marketing_opt_in' creada exitosamente.")
    except Exception as _e:
        print("⚠ No se pudo crear la columna manualmente:", _e)

# --- NUEVO: Autocuración para cashflow_sale.approval_status ---
from apps.cashflow.models import Sale
try:
    # Intentamos una consulta que use la columna
    Sale.objects.filter(approval_status='approved').exists()
except Exception:
    print("⚠ Columna 'approval_status' no encontrada en cashflow_sale. Intentando crearla...")
    try:
        with connection.schema_editor() as schema_editor:
            from django.db import models
            # Añadir el campo manualmente vía SchemaEditor
            field = models.CharField(max_length=10, choices=[('pending', 'Pendiente'), ('approved', 'Aprobada'), ('rejected', 'Rechazada')], default='pending')
            field.set_attributes_from_name('approval_status')
            schema_editor.add_field(Sale, field)
        print("✓ Columna 'approval_status' creada exitosamente.")
    except Exception as e:
        print("⚠ No se pudo crear la columna manualmente:", e)

# --- Autocuración para los campos nuevos del MonthlyROISnapshot (migración 0002) ---
from apps.roi.models import MonthlyROISnapshot as _ROISnapshot

_roi_repair_fields = [
    ('gross_services', 'Ingresos por Servicios'),
    ('total_inventory_sales', 'Ingresos por Venta de Inventario'),
    ('total_fixed_expenses', 'Egresos Fijos'),
    ('total_operational_expenses', 'Egresos Operativos'),
]
try:
    # Una query que toque todas las columnas nuevas → si una falta, lanza error.
    _ROISnapshot.objects.values_list(
        'gross_services', 'total_inventory_sales',
        'total_fixed_expenses', 'total_operational_expenses',
    ).first()
except Exception:
    print("⚠ Columnas de desglose en roi_monthlyroisnapshot no encontradas. Intentando crearlas...")
    try:
        from django.db import models as _dj_models
        with connection.schema_editor() as schema_editor:
            for fname, verbose in _roi_repair_fields:
                try:
                    field = _dj_models.DecimalField(max_digits=15, decimal_places=0, default=0, verbose_name=verbose)
                    field.set_attributes_from_name(fname)
                    schema_editor.add_field(_ROISnapshot, field)
                    print(f"  ✓ Columna '{fname}' creada.")
                except Exception as inner:
                    # Probablemente ya existía — no es fatal
                    print(f"  · '{fname}': {inner}")
    except Exception as e:
        print("⚠ No se pudieron crear las columnas de ROI manualmente:", e)

# --- Autocuración para la tabla cashflow_barberadvance (vales/adelantos) ---
from apps.cashflow.models import BarberAdvance as _BarberAdvance
try:
    _BarberAdvance.objects.exists()
except Exception:
    print("⚠ Tabla 'cashflow_barberadvance' no encontrada. Intentando crearla...")
    try:
        with connection.schema_editor() as schema_editor:
            schema_editor.create_model(_BarberAdvance)
        print("✓ Tabla de BarberAdvance creada limpiamente vía Schema Editor")
    except Exception as e:
        print("⚠ No se pudo crear la tabla de BarberAdvance manualmente:", e)

# --- Autocuración para la tabla cashflow_barberpayment (ledger de pagos) ---
from apps.cashflow.models import BarberPayment as _BarberPayment
try:
    _BarberPayment.objects.exists()
except Exception:
    print("⚠ Tabla 'cashflow_barberpayment' no encontrada. Intentando crearla...")
    try:
        with connection.schema_editor() as schema_editor:
            schema_editor.create_model(_BarberPayment)
        print("✓ Tabla de BarberPayment creada limpiamente vía Schema Editor")
    except Exception as e:
        print("⚠ No se pudo crear la tabla de BarberPayment manualmente:", e)

# --- Autocuración para cashflow_barberadvance.settled_in_daily_close ---
try:
    _BarberAdvance.objects.filter(settled_in_daily_close__isnull=True).exists()
except Exception:
    print("⚠ Columna 'settled_in_daily_close' no encontrada en cashflow_barberadvance. Intentando crearla...")
    try:
        from django.db import models as _dj_models
        with connection.schema_editor() as schema_editor:
            _f = _dj_models.ForeignKey(
                'cashflow.DailyClose', null=True, blank=True,
                on_delete=_dj_models.SET_NULL, related_name='settled_advances',
            )
            _f.set_attributes_from_name('settled_in_daily_close')
            schema_editor.add_field(_BarberAdvance, _f)
        print("✓ Columna 'settled_in_daily_close' creada exitosamente.")
    except Exception as e:
        print("⚠ No se pudo crear la columna manualmente:", e)

# --- Autocuración para cashflow_barberadvance.settled_in_payment ---
# Enlaza el vale con el pago que lo descontó, para poder revertirlo si un
# superadmin elimina ese pago. Sin la columna, la pantalla de pagos no carga.
try:
    _BarberAdvance.objects.filter(settled_in_payment__isnull=True).exists()
except Exception:
    print("⚠ Columna 'settled_in_payment' no encontrada en cashflow_barberadvance. Intentando crearla...")
    try:
        from django.db import models as _dj_models
        with connection.schema_editor() as schema_editor:
            _f = _dj_models.ForeignKey(
                'cashflow.BarberPayment', null=True, blank=True,
                on_delete=_dj_models.SET_NULL, related_name='settled_advances',
            )
            _f.set_attributes_from_name('settled_in_payment')
            schema_editor.add_field(_BarberAdvance, _f)
        print("✓ Columna 'settled_in_payment' creada exitosamente.")
    except Exception as e:
        print("⚠ No se pudo crear la columna manualmente:", e)

# --- Autocuración para cashflow_commission.paid_in_payment ---
from apps.cashflow.models import Commission as _Commission
try:
    _Commission.objects.filter(paid_in_payment__isnull=True).exists()
except Exception:
    print("⚠ Columna 'paid_in_payment' no encontrada en cashflow_commission. Intentando crearla...")
    try:
        from django.db import models as _dj_models
        with connection.schema_editor() as schema_editor:
            _f = _dj_models.ForeignKey(
                'cashflow.BarberPayment', null=True, blank=True,
                on_delete=_dj_models.SET_NULL, related_name='commissions',
            )
            _f.set_attributes_from_name('paid_in_payment')
            schema_editor.add_field(_Commission, _f)
        print("✓ Columna 'paid_in_payment' creada exitosamente.")
    except Exception as e:
        print("⚠ No se pudo crear la columna manualmente:", e)

# --- Autocuración para la tabla cashflow_cashflowalertlog (dedup de alertas) ---
from apps.cashflow.models import CashflowAlertLog as _CFAlertLog
try:
    _CFAlertLog.objects.exists()
except Exception:
    print("⚠ Tabla 'cashflow_cashflowalertlog' no encontrada. Intentando crearla...")
    try:
        with connection.schema_editor() as schema_editor:
            schema_editor.create_model(_CFAlertLog)
        print("✓ Tabla de CashflowAlertLog creada limpiamente vía Schema Editor")
    except Exception as e:
        print("⚠ No se pudo crear la tabla de CashflowAlertLog manualmente:", e)

# --- Autocuración para bookings_booking.close_alert_sent ---
from apps.bookings.models import Booking as _BkAlert
try:
    _BkAlert.objects.filter(close_alert_sent=False).exists()
except Exception:
    print("⚠ Columna 'close_alert_sent' no encontrada en bookings_booking. Intentando crearla...")
    try:
        from django.db import models as _dj_models
        with connection.schema_editor() as schema_editor:
            _f = _dj_models.BooleanField(default=False)
            _f.set_attributes_from_name('close_alert_sent')
            schema_editor.add_field(_BkAlert, _f)
        print("✓ Columna 'close_alert_sent' creada exitosamente.")
    except Exception as e:
        print("⚠ No se pudo crear la columna manualmente:", e)

# --- Autocuración para la tarjeta de sellos (clients_loyaltysettings / clients_loyaltyredemption) ---
try:
    from apps.clients.models import LoyaltySettings as _LoyaltySettings, LoyaltyRedemption as _LoyaltyRedemption
    for _model in (_LoyaltySettings, _LoyaltyRedemption):
        try:
            _model.objects.exists()
        except Exception:
            with connection.schema_editor() as schema_editor:
                schema_editor.create_model(_model)
            print(f"✓ Tabla {_model._meta.db_table} creada vía Schema Editor")
except Exception as e:
    print("⚠ No se pudo verificar/crear las tablas de la tarjeta de sellos:", e)

# --- Comisión canónica de Frank: 50% (idempotente) ---
try:
    from apps.barbers.models import Barber as _FrankBarber
    from decimal import Decimal as _Dec
    _fixed_pct = _FrankBarber.objects.filter(
        display_name__icontains='frank'
    ).exclude(commission_percentage=_Dec('50.00')).update(commission_percentage=_Dec('50.00'))
    if _fixed_pct:
        print(f"✓ Comisión de Frank fijada al 50% ({_fixed_pct} fila/s)")
except Exception as _e:
    print("⚠ No se pudo fijar la comisión de Frank al 50%:", _e)

# --- Backfill del ledger de Frank (BarberPayment) desde egresos históricos ---
# Cada cierre viejo pagó a Frank su devengado exacto vía el egreso
# "Pago Diario: Franko". Sin estas filas, el saldo derivado (ganado − vales −
# pagos) daría un falso saldo gigante a favor de Frank. Idempotente por
# (barber, daily_close). DEBE correr después de los schema-repairs de arriba.
try:
    from apps.cashflow.models import Expense as _FrankExpense
    from apps.cashflow.services import get_frank_barber as _get_frank
    _frank_b = _get_frank()
    if _frank_b:
        _bf_created = 0
        _frank_pay_expenses = _FrankExpense.objects.filter(
            description__startswith='Pago Diario: Franko',
            included_in_daily_close__isnull=False,
        ).select_related('included_in_daily_close')
        _bf_linked = 0
        for _exp in _frank_pay_expenses:
            _pago, _was_created = _BarberPayment.objects.get_or_create(
                barber=_frank_b,
                daily_close=_exp.included_in_daily_close,
                defaults={
                    'amount': _exp.amount,
                    'suggested_amount': _exp.amount,
                    'expense': _exp,
                    'notes': 'Backfill histórico (pago automático legacy)',
                },
            )
            if _was_created:
                _bf_created += 1
            elif _pago.expense_id is None:
                # `expense` viaja en defaults, así que get_or_create NO lo pone
                # sobre un pago que ya existía. Un pago de Frank sin ese enlace
                # se contaba como salida además de su egreso: el pago diario
                # descontado dos veces de la caja.
                _BarberPayment.objects.filter(pk=_pago.pk).update(expense=_exp)
                _bf_linked += 1
        if _bf_created:
            print(f"✓ Backfill BarberPayment: {_bf_created} pago/s histórico/s de Frank registrados")
        if _bf_linked:
            print(f"✓ Enlazados {_bf_linked} pago/s de Frank a su egreso (evita doble conteo en caja)")
except Exception as _e:
    print("⚠ No se pudo hacer el backfill de BarberPayment:", _e)

# --- Autocuración para barbers_barber.ledger_reset_at (punto de partida del saldo) ---
from apps.barbers.models import Barber as _BarberLR
try:
    _BarberLR.objects.filter(ledger_reset_at__isnull=False).exists()
except Exception:
    print("⚠ Columna 'ledger_reset_at' no encontrada en barbers_barber. Intentando crearla...")
    try:
        from django.db import models as _dj_models
        with connection.schema_editor() as schema_editor:
            _f = _dj_models.DateTimeField(null=True, blank=True)
            _f.set_attributes_from_name('ledger_reset_at')
            schema_editor.add_field(_BarberLR, _f)
        print("  ✓ Columna 'ledger_reset_at' creada.")
    except Exception as _e:
        print("  ⚠ No se pudo crear 'ledger_reset_at':", _e)

# --- Autocuración para payment_source en egresos y pagos a barberos ---
from apps.cashflow.models import Expense as _Expense, BarberPayment as _BarberPayment
for _Model, _col in ((_Expense, 'payment_source'), (_BarberPayment, 'payment_source')):
    try:
        _Model.objects.filter(**{_col: 'cash'}).exists()
    except Exception:
        print(f"⚠ Columna '{_col}' no encontrada en {_Model._meta.db_table}. Intentando crearla...")
        try:
            from django.db import models as _dj_models
            with connection.schema_editor() as schema_editor:
                _f = _dj_models.CharField(max_length=10, default='cash')
                _f.set_attributes_from_name(_col)
                schema_editor.add_field(_Model, _f)
            print(f"  ✓ Columna '{_col}' creada en {_Model._meta.db_table}.")
        except Exception as _e:
            print(f"  ⚠ No se pudo crear '{_col}':", _e)

# --- Autocuración para payment_source en vales/adelantos ---
# El vale descuenta del control de caja (services.compute_cash_box). Los vales
# históricos quedan con '' a propósito: no se recalcula la caja hacia atrás.
from apps.cashflow.models import BarberAdvance as _BarberAdvance2
try:
    _BarberAdvance2.objects.filter(payment_source='cash').exists()
except Exception:
    print("⚠ Columna 'payment_source' no encontrada en cashflow_barberadvance. Intentando crearla...")
    try:
        from django.db import models as _dj_models
        with connection.schema_editor() as schema_editor:
            _f = _dj_models.CharField(max_length=10, default='', blank=True)
            _f.set_attributes_from_name('payment_source')
            schema_editor.add_field(_BarberAdvance2, _f)
        print("  ✓ Columna 'payment_source' creada en cashflow_barberadvance.")
    except Exception as _e:
        print("  ⚠ No se pudo crear 'payment_source' en cashflow_barberadvance:", _e)

# --- Autocuración: tablas del control de caja (CashCut / CashMovement) ---
# Sin ellas la pantalla de Caja revienta entera. Mismo patrón que el resto de
# los schema-repairs: si la migración no corrió, se crean con el schema editor.
from apps.cashflow.models import CashCut as _CashCut, CashMovement as _CashMovement
for _Model in (_CashCut, _CashMovement):
    try:
        _Model.objects.exists()
    except Exception:
        print(f"⚠ Tabla {_Model._meta.db_table} no encontrada. Intentando crearla...")
        try:
            with connection.schema_editor() as schema_editor:
                schema_editor.create_model(_Model)
            print(f"  ✓ Tabla {_Model._meta.db_table} creada vía Schema Editor")
        except Exception as _e:
            print(f"  ⚠ No se pudo crear {_Model._meta.db_table}:", _e)

# Columna is_starting_point (migración 0014): marca el corte que no se puede
# deshacer. Sin ella la pantalla de Caja revienta al listar los cortes.
try:
    _CashCut.objects.filter(is_starting_point=False).exists()
except Exception:
    print("⚠ Columna 'is_starting_point' no encontrada en cashflow_cashcut. Intentando crearla...")
    try:
        from django.db import models as _dj_models
        with connection.schema_editor() as schema_editor:
            _f = _dj_models.BooleanField(default=False)
            _f.set_attributes_from_name('is_starting_point')
            schema_editor.add_field(_CashCut, _f)
        print("  ✓ Columna 'is_starting_point' creada.")
    except Exception as _e:
        print("  ⚠ No se pudo crear 'is_starting_point':", _e)

# Backfill idempotente: los cortes de punto de partida creados antes de que el
# campo existiera quedarían revertibles, que es la operación que hay que
# impedir. Se reconocen por su firma (retira ambas cajas, abre en cero, nota).
try:
    _marcados = _CashCut.objects.filter(
        is_starting_point=False, withdrew_cash=True, withdrew_transfer=True,
        opening_cash=0, opening_transfer=0, notes__startswith='Punto de partida',
    ).update(is_starting_point=True)
    if _marcados:
        print(f"✓ {_marcados} corte/s de punto de partida marcados como no reversibles")
except Exception as _e:
    print("⚠ No se pudo marcar los cortes de punto de partida:", _e)

# --- Horario dominical: 2 a 7 p.m., última cita 6:30 p.m. ---
# Autocuración: si las migraciones 0011/0012 no corrieron (el historial de
# migraciones en Railway ha fallado antes), esto reimpone la ventana en cada
# boot. Los festivos la reutilizan en tiempo de ejecución vía
# Barber.day_window().
try:
    from apps.barbers.models import Barber as _SchedBarber, SUNDAY_SCHEDULE as _SUNDAY
    _sched_fixed = 0
    # Spec 005 (P-D5c, propuesta base): solo los barberos del local; el perfil
    # independiente maneja su propio horario.
    for _b in _SchedBarber.objects.locales():
        _sch = _b.schedule or {}
        if _sch.get('sunday') != _SUNDAY:
            _sch['sunday'] = _SUNDAY.copy()
            _b.schedule = _sch
            _b.save(update_fields=['schedule'])
            _sched_fixed += 1
    if _sched_fixed:
        print(
            "✓ Horario dominical (14:00–19:00, última cita 18:30) "
            f"aplicado a {_sched_fixed} barbero/s"
        )
except Exception as _e:
    print("⚠ No se pudo aplicar el horario dominical:", _e)

# --- Normalizar duración de las citas ACTIVAS de Frank a 2h (regla de negocio) ---
# Frank ocupa siempre 2h; citas antiguas pudieron quedar con 30/60 min y eso
# permitía agendar otra cita pegada. Se corrige de forma idempotente.
try:
    from apps.bookings.models import Booking as _Bk
    from apps.barbers.models import Barber as _Barber
    _frank_ids = list(_Barber.objects.filter(display_name__icontains='frank').values_list('id', flat=True))
    if _frank_ids:
        _fixed = _Bk.objects.filter(
            barber_id__in=_frank_ids,
            status__in=['pending', 'confirmed'],
        ).exclude(duration_minutes=120).update(duration_minutes=120)
        if _fixed:
            print(f"✓ Normalizadas {_fixed} citas activas de Frank a 120 min")
except Exception as _e:
    print("⚠ No se pudo normalizar la duración de citas de Frank:", _e)

from apps.cashflow.models import PaymentMethod

pm1, _ = PaymentMethod.objects.get_or_create(slug='efectivo', defaults={'name': 'Efectivo', 'is_active': True, 'requires_reference': False})
pm2, _ = PaymentMethod.objects.get_or_create(slug='transferencia', defaults={'name': 'Transferencia (Nequi/Bancolombia)', 'is_active': True, 'requires_reference': True})

# Crear superusuarios automáticamente para Railway.
# Las contraseñas vienen de variables de entorno y SOLO se asignan al crear el
# usuario (o cuando se provee un override por env para rotarla). Nunca se
# reimponen en cada boot: si un socio cambia su clave desde el panel, el
# siguiente deploy la respeta.
import secrets as _secrets

# Correo de la cuenta principal de Cristian: UNA sola fuente (se usa al crearla
# y al fijarlo más abajo, siempre por usuario). Antes el seed lo ponía buscando
# "cristian" en el nombre del barbero, y con su perfil independiente hay dos.
CRISTIAN_ADMIN_EMAIL = 'cristiangome930@gmail.com'

users_to_create = [
    {'username': 'camilorf', 'env': 'SEED_CAMILO_PASSWORD', 'email': 'camilo@area30.co'},
    # Cuenta única de Cristian: socio (superadmin) y barbero a la vez. Su antigua
    # cuenta de barbero `cristiang` se unió a esta en oct-2026 (merge_user_accounts).
    {'username': 'cristian.admin', 'env': 'SEED_CRISTIAN_PASSWORD', 'email': CRISTIAN_ADMIN_EMAIL},
    {'username': 'soporte_tecnico', 'env': 'SEED_SOPORTE_PASSWORD', 'email': 'soporte@area30.co'},
]

for user_data in users_to_create:
    try:
        uname = user_data['username']
        user, created = User.objects.get_or_create(username=uname, defaults={'email': user_data['email']})
        env_pwd = os.environ.get(user_data['env'])
        if created or env_pwd:
            # En primera creación sin env: contraseña aleatoria impresa al log
            # (el operador la rota); nunca una clave fija versionada en el repo.
            new_pwd = env_pwd or _secrets.token_urlsafe(12)
            user.set_password(new_pwd)
            if created and not env_pwd:
                print(f"⚠ Usuario {uname} creado con contraseña ALEATORIA temporal: {new_pwd} — cámbiala.")
        user.is_staff = True
        user.is_superuser = True
        user.save()
        UserProfile.objects.get_or_create(user=user, defaults={'role': 'superadmin'})
        print(f"OK: Usuario {uname} {'creado' if created else 'actualizado (clave sin cambios)'} correctamente.")
    except Exception as e:
        print(f"No se pudo procesar al usuario {uname}: {e}")

# Eliminar usuarios antiguos si existen para evitar duplicados/confusión
User.objects.filter(username__in=['camilo', 'juan david', 'juandavid', 'juan.david']).delete()

# --- Cambio de socio (sep-2026): Cristian toma el puesto de Juan David ---
# Juan David se retira sin borrarlo: sus cortes de caja y cierres diarios lo
# referencian con PROTECT, y el historial debe quedar a su nombre.
try:
    jd_old = User.objects.filter(username='juandavid.castro').first()
    if jd_old and (jd_old.is_active or jd_old.is_staff or jd_old.is_superuser):
        jd_old.is_active = False
        jd_old.is_staff = False
        jd_old.is_superuser = False
        jd_old.save(update_fields=['is_active', 'is_staff', 'is_superuser'])
        print("✓ Usuario juandavid.castro desactivado (retirado como socio)")
except Exception as e:
    print("Error retirando a Juan David:", e)

# El registro Partner de Juan David pasa tal cual a Cristian: mismos aportes y
# mismos repartos históricos, solo cambia la persona que ocupa el puesto.
try:
    from apps.roi.models import Partner
    cristian_admin = User.objects.filter(username='cristian.admin').first()
    if cristian_admin and not Partner.objects.filter(user=cristian_admin).exists():
        seat = (Partner.objects.filter(user__username='juandavid.castro').first()
                or Partner.objects.filter(display_name='Juan David').first())
        if seat:
            seat.user = cristian_admin
            seat.display_name = 'Cristian'
            seat.save(update_fields=['user', 'display_name'])
            print(f"✓ Puesto de socio #{seat.pk} transferido de Juan David a Cristian")
except Exception as e:
    print("Error transfiriendo el puesto de socio a Cristian:", e)

# --- Asegurar que solo existan Camilo y Cristian como socios ---
try:
    from apps.roi.models import Partner

    # 1. Obtener usuarios canónicos
    camilo_user = User.objects.filter(username='camilorf').first()
    cristian_user = User.objects.filter(username='cristian.admin').first()

    # 2. Desactivar socios no canónicos (duplicados, con alias o con user=None).
    #    NO se borran: eliminar en cascada arrastraría PartnerInvestment /
    #    PartnerMonthlyShare y se perderían datos históricos. En su lugar se
    #    marcan is_active=False para que no cuenten como socios activos al 50%.
    valid_users = [u for u in [camilo_user, cristian_user] if u]
    Partner.objects.exclude(user__in=valid_users).update(is_active=False)
    # Los socios con user=None no entran en el exclude anterior (NULL NOT IN → NULL),
    # así que se desactivan aparte para no dejar "socios zombis" activos al 50%.
    Partner.objects.filter(user__isnull=True).update(is_active=False)

    # 3. Crear/Asegurar socio Camilo (reactivándolo si estaba inactivo)
    if camilo_user:
        Partner.objects.update_or_create(
            user=camilo_user,
            defaults={'display_name': 'Camilo', 'share_percentage': 50.00, 'is_active': True}
        )

    # 4. Crear/Asegurar socio Cristian (el puesto heredado de Juan David)
    if cristian_user:
        Partner.objects.update_or_create(
            user=cristian_user,
            defaults={'display_name': 'Cristian', 'share_percentage': 50.00, 'is_active': True}
        )
except Exception as e:
    print(f"Error gestionando los socios únicos: {e}")

# Crear a Frank (Administrador Operativo)
try:
    frank, created_f = User.objects.get_or_create(username='frank', defaults={'email': 'frank@area30.com'})
    if created_f:
        frank.set_password('area30')
    frank.is_staff = True
    frank.save()
    UserProfile.objects.get_or_create(user=frank, defaults={'role': 'operational_admin'})
except Exception as e:
    print("Error creando a Frank:", e)

print("Superusuarios actualizados correctamente.")

# Actualizar email de Samuel para notificaciones exclusivas
try:
    from apps.barbers.models import Barber
    samuel = Barber.objects.filter(display_name__icontains='samuel').first()
    if samuel and samuel.user:
        samuel.user.email = 'samuelmedf@gmail.com'
        samuel.user.save()
        print("Email de Samuel actualizado a samuelmedf@gmail.com")
except Exception as e:
    print("Error actualizando email de Samuel:", e)

# Correo de Cristian para sus avisos de barbero: se fija por USUARIO
# (`cristian.admin`), nunca por el nombre del barbero. Con el perfil
# independiente hay dos "Cristian" y el de nombre podía caer en el otro.
try:
    _cristian_user = User.objects.filter(username='cristian.admin').first()
    if _cristian_user and _cristian_user.email != CRISTIAN_ADMIN_EMAIL:
        _cristian_user.email = CRISTIAN_ADMIN_EMAIL
        _cristian_user.save(update_fields=['email'])
        print(f"Email de cristian.admin actualizado a {CRISTIAN_ADMIN_EMAIL}")
except Exception as e:
    print("Error actualizando email de Cristian:", e)

# --- Cuenta de Saban (dic-2026) ---
# Su perfil se eliminó y se volvió a crear el 1-dic; él siguió entrando con la
# cuenta del perfil borrado ("saban30") y no veía su agenda. Se enlaza esa cuenta
# al perfil actual. Solo actúa si la cuenta sigue huérfana y hay un único barbero
# "Saban": después de la primera vez no hace nada.
try:
    from apps.barbers.accounts import reconectar_login as _reconectar_login
    _hecho = _reconectar_login('saban30', 'saban')
    if _hecho:
        print(_hecho)
except Exception as e:
    print("No se pudo reconectar la cuenta de Saban:", e)

# --- Reclasificación defensiva de expense_type (materials / barber_payment) ---
# La migración cashflow.0017 ya hace este backfill. Se repite aquí porque el
# historial de migraciones en Railway ha fallado antes: una migración marcada
# como aplicada sin haber corrido dejaría los egresos automáticos como
# 'variable', y entonces el ROI contaría dos veces el pago a Frank y el dueño
# perdería el desglose de materiales. Es idempotente: si ya están bien, no toca
# nada.
try:
    from apps.cashflow.models import Expense as _Expense
    _mat = (_Expense.objects
            .filter(description__startswith='Materiales Servicio:')
            .exclude(expense_type='materials')
            .update(expense_type='materials'))
    _pay = (_Expense.objects
            .filter(description__startswith='Pago Diario: Franko')
            .exclude(expense_type='barber_payment')
            .update(expense_type='barber_payment'))
    if _mat or _pay:
        print(f"Egresos reclasificados: {_mat} a materials, {_pay} a barber_payment.")
except Exception as e:
    print("No se pudo reclasificar expense_type (¿migración 0017 pendiente?):", e)
