# Dominio: ROI y socios

## Modelos (`apps/roi/models.py`)

- `Partner` (`:18-45`): `user` 1:1, `display_name`, `share_percentage`, `is_active`. Exactamente dos activos al 50 % (Camilo, Cristian), forzado en cada arranque; los demás quedan inactivos, nunca se borran (`seed.py:719-751`). Cristian heredó el registro de Juan David (mismos aportes e historia, `seed.py:704-717`).
- `PartnerInvestment` (`:48-87`): aporte de capital con fecha.
- `MonthlyROISnapshot` (`:90-179`): un mes (`unique_together` año/mes): bruto de servicios, inventario, comisiones, egresos fijos y operativos, neto, `is_locked`.
- `PartnerMonthlyShare` (`:182-235`): por snapshot y socio: % , parte bruta, saldo de inversión antes/después, amortización, `cash_out`.

## Cálculo del mes: `get_month_financials` (`apps/roi/services.py:72-150`)

- Servicios: Σ `Sale.final_price` (sin propina) de ventas **aprobadas** cuyo `created_at` cae en el mes; el mes en curso puede incluir pendientes (`include_pending`).
- Inventario: Σ `InventorySale.total_price` del mes.
- Comisiones: Σ `Commission.commission_amount` de esas ventas (sin propinas).
- Egresos por `Expense.date`: fijos = `fixed`; operativos = `OPERATIONAL_TYPES` (`variable`, `inventory`, `materials`, `barber_payment`) **menos** los "Pago Diario: Franko" (su costo ya está en la comisión de Frank) (`:117-134`). Un bono manual a un barbero sí cuenta. Incluye egresos `payment_source='none'` (son costo aunque no salieran de caja).
- Neto = bruto − comisiones − egresos.

El docstring del módulo (`:8-11`) todavía dice que se excluye todo `barber_payment`; el código no (`P-B12`).

`OPERATION_START = (2026, 5)` (`:48`): no se navega a meses anteriores.

## Snapshot y reparto

- `generate_monthly_snapshot` (`:352-406`): si el mes está bloqueado → `ValueError`; si no, crea o reemplaza el snapshot y reconstruye los repartos; luego **regenera en cascada** los meses posteriores no bloqueados (`_cascade_regenerate_after`, `:329-350`).
- `_rebuild_partner_shares` (`:294-327`): para cada socio activo, si neto > 0, parte = neto × % (redondeo a peso); se amortiza contra su saldo de inversión pendiente **cronológicamente anterior** (`_get_partner_investment_balance`, `:223-247`); `cash_out` = parte − amortización.
- `delete_snapshots` (`:408-…`): borra períodos; los bloqueados solo con `force_locked`.
- Diagnóstico de ventas pendientes/rechazadas del mes: `get_month_diagnostics` (`:153-213`).
- Consolidación automática: día 1 a las 00:05 genera el mes anterior con el primer superadmin activo como autor (`apps/roi/scheduler.py:19-67`).

## Endpoints (`/admin-panel/roi/`, `apps/roi/urls.py`)

Todos con `@superadmin_required` (`apps/roi/views.py`): dashboard, `generar-snapshot/`, `bloquear/<id>/`, `limpiar/`, `registrar-inversion/`, `aportes/` (lista, editar, eliminar), `api/history/`.

Comandos: `reset_roi` (borra snapshots), `clean_snapshots` (`apps/roi/management/commands/`).

## Invariantes

- Un snapshot bloqueado no cambia: `generate_monthly_snapshot` lanza `ValueError` y la cascada lo salta (`apps/roi/services.py:369`, `:346`); borrarlo exige `force_locked` (`:423`).
- La amortización nunca deja saldo negativo ni supera la parte del mes.
- Solo el "Pago Diario: Franko" se excluye del gasto operativo (I-21).

## Pruebas

- `CategoriasDeEgresoTests` (`apps/cashflow/tests.py:564`): `test_el_roi_cuenta_materiales_y_no_duplica_el_pago_a_frank`, `test_un_bono_a_un_barbero_si_pesa_en_el_roi`.
- No hay pruebas en `apps/roi/`.

## Huecos de prueba

- Reparto y amortización, cascada al regenerar un mes viejo (BIZ-09 de la auditoría), bloqueo, borrado.
- Consolidación programada.
- Que `seed.py` deje exactamente dos socios activos.
