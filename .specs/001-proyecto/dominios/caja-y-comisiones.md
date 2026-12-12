# Dominio: caja y comisiones

Uso diario: [GUIA_CAJA.md](../../../GUIA_CAJA.md). Diseño de la conciliación (sep-2026): [PLAN_CONCILIACION_CAJA.md](../../../PLAN_CONCILIACION_CAJA.md). Las salidas de dinero tienen su propio documento: [salidas-de-dinero.md](salidas-de-dinero.md).

## Modelos (`apps/cashflow/models.py`)

### `Sale` (`:41-129`)

| Campo | Notas |
| --- | --- |
| `booking` | 1:1, **`CASCADE`** (borrar la cita borra la venta) |
| `barber`, `service`, `payment_method` | FK `SET_NULL` |
| `base_price`, `added_value_amount`, `discount_amount`, `tip_amount` | Entradas |
| `final_price`, `total_paid` | **Calculados en `save()`**: `final = base + agregado − descuento`, `total = final + propina` (`:126-129`) |
| `discount_assumed_by` | `company`, `barber`, `shared`, `none` |
| `approval_status` | `pending` / `approved` / `rejected`; `rejected` y sus campos nunca se llenan: rechazar borra la venta (`P-B16`) |
| `included_in_daily_close` | Cierre que la contabilizó |
| `confirmed_by`, `approved_by/at`, `notes`, `created_at` | Auditoría; `created_at` es la fecha de **cobro** |

### `Commission` (`:132-191`)

1:1 con la venta (`CASCADE`), `barber` FK **`CASCADE`**. `save()` recalcula (`:176-191`):

- `barber` asume: base = `final_price`;
- `shared`: base = `base + agregado − descuento/2`;
- `company` / `none`: base = `base + agregado`;
- `commission_amount = base × percentage / 100`, `tip_amount = sale.tip_amount` (100 % al barbero), `total_earnings = comisión + propina`.

Excepciones deliberadas: el checkout con materiales y `recalculate_unpaid_commissions` escriben con `.update()` para no perder el ajuste de materiales (`apps/cashflow/services.py:1324-1331, 287-292`). Ver `P-M7`.

Banderas: `is_paid` (para Frank significa "procesada por un cierre", no "pagada completa"), `is_paid_in_daily_close`, `paid_in_payment` (liquidación que la cubrió, barberos no-Frank).

### Otros

- `PaymentMethod` (`:24-38`): `efectivo` y `transferencia` (los asegura `seed.py:646-649`). Una venta sin método cuenta como efectivo.
- `DailyClose` (`:542-576`): uno por `date` (único), totales del día, `closed_by` `PROTECT`.
- `CashCut` (`:405-445`): corte de caja que deciden los socios; congela saldos y con cuánto arranca el período siguiente; `is_starting_point` no se deshace.
- `CashflowAlertLog` (`:520-539`): candado de alertas por (tipo, día).
- `BarberAdvance`, `BarberPayment`, `Expense`, `CashMovement`, `InventorySale`: ver [salidas-de-dinero.md](salidas-de-dinero.md) e [inventario.md](inventario.md).

## Flujos

### Checkout

`POST /api/admin/checkout/<booking_id>/` (`apps/cashflow/views.py:53-145`) → `process_checkout` (`apps/cashflow/services.py:1243-1402`), atómico:

1. Rechaza citas `completed`/`cancelled` (`:1263-1267`).
2. Barbero puro solo cobra **sus** citas (`views.py:66-77`). Mano de obra/materiales solo los manda un admin o el propio Frank (`views.py:79-96`).
3. Porcentaje = `Barber.commission_percentage` (o 50 Frank / 40 resto si falta) (`views.py:98-104`).
4. `Sale` aprobada si quien cobra es `admin`, `operational_admin` o `superadmin`; **pendiente** si es barbero (`services.py:1276-1281`).
5. `Commission`; con materiales: base = mano de obra + agregado − parte del descuento, escrito con `.update()`, y egreso `materials` "Materiales Servicio: <cliente> (venta #id)" con la fuente elegida (`cash`/`transfer`/`none`) (`:1306-1349`).
6. Descuenta inventario según la receta del servicio; si quedaría negativo, lo deja en 0 (`:1351-1371`, `P-M13`).
7. Cita → `completed`, `price = final_price` (`:1373-1376`); bitácora (`:1379`).
8. Fuera de la transacción: correo de encuesta, síncrono (`views.py:131-135`).

No se valida el descuento contra el precio ni la propina que manda un barbero (`P-M9`).

### Aprobar / rechazar

`apps/cashflow/views.py:1194-1340`, operativo y socios. Aprobar marca `approved`. Rechazar (atómico): cita a `pending`, devuelve inventario consumido (marcando el movimiento `[revertido venta #id]` para no devolverlo dos veces), borra el egreso de materiales "(venta #id)" si no está en un cierre, y **borra** la venta (y su comisión).

### Cierre diario

`POST /api/admin/cashflow/daily-close/` (`apps/cashflow/views.py:147-366`), con vista previa (`:368-430`), detalle, lista y borrado (solo socios, `:584-641`).

- Jornada = `business_date()`: hasta las 5 a.m. sigue siendo el día anterior (`services.py:140-151`). Solo un socio elige otra fecha (`views.py:174-184`).
- Bloqueos (`close_blockers`, `services.py:154-224`): cierre ya existente (siempre bloquea), ventas pendientes de aprobación y "sin movimientos" (para socios bajan a advertencia).
- Agrupa ventas aprobadas, ventas de inventario y egresos sin cierre. Neto **devengado**: resta la comisión de Frank del día, no lo que se le pagó (`services.py:338-363`, `views.py:282-294`).
- **Pago diario de Frank**: casilla + monto editable + fuente. En efectivo no puede superar el efectivo del día salvo `force_cash` (`views.py:250-260`). Crea egreso "Pago Diario: Franko" (`barber_payment`), `BarberPayment` con `daily_close` (CASCADE con el cierre), liquida sus vales y marca sus comisiones procesadas (`:261-324`).
- Borrar un cierre revierte todo: desmarca comisiones de Frank, borra su egreso, des-liquida vales, desengancha ventas/egresos (`views.py:586-641`).

### Ledger de Frank

`compute_frank_ledger()` (`apps/cashflow/services.py:372-446`): saldo = Σ ganado (ventas aprobadas) − Σ vales − Σ pagos, desde `ledger_reset_at`. Nunca se guarda. Sugerido = pendiente de los últimos 30 días − vales de 30 días, acotado a `[0, saldo]`. Frank se identifica por nombre (`get_frank_barber`, `:366-369`; `P-M2`).

### Liquidación de los demás barberos

- `GET /api/admin/cashflow/barber-payments/` y detalle por barbero (`views.py:1570-1749, 2030-2177`), período = últimos 30 días o un mes (`_parse_barber_pay_period`, `views.py:32-50`).
- `POST …/<id>/pay/` (`views.py:1854-1961`): exige `payment_source`; rechaza a Frank; neto = comisiones aprobadas sin pagar − vales sin liquidar **del período**; no liquida negativo; crea `BarberPayment` (sin `daily_close`) y enlaza lo que cubrió. No admite fecha de corte (quincenas, `P-M11`).
- Borrar una liquidación (solo socios) revierte exactamente lo que cubrió; un pago de cierre no se borra por aquí (`views.py:1963-2028`).
- `…/recalcular-pendientes/` (solo socios, `views.py:2179-2232` → `services.py:227-303`): sube al nuevo % solo comisiones **no pagadas**, por período; simulación por defecto.

### Control de caja

`compute_cash_box()` (`apps/cashflow/services.py:482-604`): período desde el último `CashCut` (o todo si no hay); por caja (efectivo / transferencia): apertura + ventas aprobadas (final + propina) + ventas de inventario + entradas manuales − salidas (ver [salidas-de-dinero.md](salidas-de-dinero.md)). Filtra por **fecha de registro** (`created_at > corte`).

- Corte (`close_cash_cut`, `:1014-1046`): congela saldos, archiva movimientos manuales, cada caja arranca en 0 si se retiró o con su saldo. No revisa ventas pendientes (`P-A5`).
- Deshacer corte (`preview_cash_cut_revert` / `revert_cash_cut`, `:1048-1206`): solo el último, nunca el punto de partida.
- Punto de partida (`set_cash_starting_point`, `:1208-1241`).
- Detalle (`compute_cash_box_detail`, `:850-970`) cuelga de `compute_outflows`.

### Alertas programadas

`apps/cashflow/alerts.py`: servicios del día sin cerrar (~3 h después de la cita) y recordatorio de cierre a las 21:00, a superadmins activos + operativo (`:31-43`).

### Comandos

`audit_cash_box` (solo lectura), `convert_expense_to_advance`, `fix_frank_history` (`P-A2`), `fix_unpaid_commissions` (en `apps/cashflow/management/commands/`).

## Endpoints

Todos bajo `/api/admin/` (`apps/cashflow/urls.py`). Permisos en [../producto.md](../producto.md#matriz-efectiva-lo-que-cada-rol-puede-hacer-hoy). Destacados:

| Ruta | Permiso |
| --- | --- |
| `POST checkout/<id>/` | `IsBarberOrAbove` + dueño de la cita si es barbero |
| `GET cashflow/pending-approvals/`, `POST cashflow/sales/<id>/approve|reject/` (+ alias `sales/…`) | operativo y socios |
| `POST cashflow/daily-close/`, `GET …/preview/`, `…/daily-closes/`, `…/<id>/detail/` | operativo y socios |
| `DELETE cashflow/daily-close/<id>/delete/` | socios |
| `GET cashflow/fix-frank-history/` | operativo y socios, **GET que escribe** (`P-A2`) |
| `cashflow/barber-payments/…` | operativo y socios; borrar pago y recalcular: socios |
| `cashflow/cash/…` (movimientos, corte, cortes, punto de partida) | socios (listar cortes: operativo también) |
| `POST cashflow/sales/<id>/edit-payment/`, `cashflow/inventory-sales/<id>/edit-payment/` | operativo y socios |

## Invariantes

I-8 a I-20 en [../invariantes.md](../invariantes.md).

## Pruebas (`apps/cashflow/tests.py`)

- `BarberPaymentTests` (`:35`): liquidación deja constancia, detalle, quién borra, reversión exacta, pago de cierre no se borra por aquí.
- `MaterialesEnElCierreTests` (`:225`).
- `ConciliacionCajaTests` (`:279`): **Σ salidas = salidas de la caja**, corte arranca en cero, materiales en efectivo restan y `none` no, egreso-vale rechazado, liquidar por transferencia, pago de Frank sin doble conteo.
- `CategoriasDeEgresoTests` (`:564`), `RegresionesDeLaRevisionTests` (`:739`).

## Huecos de prueba

- `Sale.save()` / `Commission.save()` en sus cuatro modos de descuento: sin prueba unitaria.
- Checkout: IDOR del barbero, venta pendiente vs aprobada por rol, materiales con descuento, inventario.
- Aprobar/rechazar (reverso de inventario y del egreso).
- Cierre diario completo (pago de Frank, `force_cash`, bloqueos, borrar y recerrar).
- `compute_frank_ledger` y el sugerido de 30 días.
- Venta pendiente que cruza un corte (`P-A5`).
