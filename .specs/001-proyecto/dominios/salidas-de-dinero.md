# Dominio: salidas de dinero

Contexto y decisiones: [PLAN_CONCILIACION_CAJA.md](../../../PLAN_CONCILIACION_CAJA.md) (sep-2026) y [GUIA_CAJA.md](../../../GUIA_CAJA.md). Este documento verifica lo que quedó en el código.

## Las cuatro puertas (`apps/cashflow/models.py`)

| Modelo | Qué es | Fuente | Toca la caja |
| --- | --- | --- | --- |
| `Expense` (`:339-402`) | Gasto del negocio | `cash` / `transfer` / `none` (`:7-21`) | Solo `cash`/`transfer` |
| `BarberAdvance` (`:194-252`) | Vale / adelanto a un barbero | `cash` / `transfer` / `''` (histórico) | Solo con fuente |
| `BarberPayment` (`:255-302`) | Liquidación manual (`daily_close` nulo) o pago diario de Frank (`daily_close` con valor, `CASCADE`) | `cash` / `transfer` | Sí, salvo el de Frank cuyo cierre aún tiene su egreso "Pago Diario" |
| `CashMovement` (`:448-517`) | Inyección, retiro, traslado entre cajas, ajuste (con signo) | caja de origen (+ destino en traslados) | Sí, según `effect_on()` (`:500-517`) |

`Expense.expense_type`: `fixed`, `variable`, `inventory`, `materials`, `barber_payment` (`:351-362`). `Expense.date` es fecha local editable (`:386`); `created_at` es la de registro. `OPERATIONAL_TYPES` (`:371-372`) define qué entra al gasto operativo del ROI.

## La lista única: `compute_outflows`

`apps/cashflow/services.py:633-823`. Una fila por salida con `kind` (modelo), `category` (tipo de egreso o `advance`, `settlement`, `withdrawal`, `transfer_out`, `adjustment`, `:612-624`) y `source`.

- `use_cash_period=True` (default): misma acotación que la caja, por fecha de **registro** desde el último corte. Es lo que hace cuadrar los totales.
- `use_cash_period=False` con `date_from/date_to`: por fecha visible del egreso (`date`); los demás modelos usan su `created_at`.
- Nunca incluye `payment_source='none'` ni vales sin fuente.

De ella cuelgan `summarize_outflows` (`:825-848`), `compute_cash_box_detail` (`:850-970`) y la página `/admin-panel/expenses/` ("Salidas de dinero", `apps/users/views.py:435-570`).

**Invariante central** (I-13): `Σ compute_outflows(source=X) == compute_cash_box()[f'{X}_out']`, para `X` en `cash`, `transfer`. Si se agrega una forma nueva de sacar plata, va en las dos funciones o deja de cuadrar.

## Reglas de registro

### Egresos (`apps/cashflow/views.py:833-1092`)

- Registrar (operativo y socios): tipos por rol (`EXPENSE_TYPES_BY_ROLE`, `services.py:99-108`): operativo `variable` y `materials`; socios todos. La entrada `'admin'` del diccionario es inalcanzable porque el endpoint exige `IsOperationalAdminOrAbove` (`P-M1`).
- `payment_source='none'` solo para socios (`apps/cashflow/views.py:890`).
- Si la descripción parece un vale (`vale`, `adelanto`, `anticipo`, `préstamo`…) se rechaza y se manda a "Dar vale" (`services.py:42-45, 126-133`).
- Patrones reservados que nadie puede escribir a mano: "Pago Diario: Franko" y "(venta #" (`views.py:859-867, 1017-1021`).
- Editar: operativo y socios, con las mismas reglas; los egresos del sistema no se editan (`views.py:956-1092`).
- Borrar: solo socios; el "Pago Diario: Franko" no se borra suelto (se borra el cierre) (`views.py:919-954`).
- Automáticos: "Materiales Servicio: … (venta #id)" (`materials`, en el checkout) y "Pago Diario: Franko" (`barber_payment`, en el cierre). `seed.py:801-821` los reclasifica si quedaron como `variable`.

### Vales (`apps/cashflow/views.py:1750-1852`)

- Operativo y socios. Fuente obligatoria `cash`/`transfer` (default `cash`), monto > 0.
- Tope para barberos no-Frank: comisiones aprobadas sin pagar (de **todo** el histórico) − vales sin liquidar (`views.py:1786-1802`). Frank no tiene tope (su saldo puede quedar negativo).
- Se liquidan en la siguiente liquidación del período (no-Frank) o en el siguiente cierre (Frank).

### Liquidaciones y pagos

Ver [caja-y-comisiones.md](caja-y-comisiones.md#liquidación-de-los-demás-barberos). La liquidación mira solo el período visible (30 días / mes) y el tope del vale mira todo el histórico: esa asimetría, más la falta de fecha de corte, empujó a pagar quincenas con "Dar vale" (`P-M11`).

### Movimientos manuales (`apps/cashflow/services.py:972-1012`, `views.py:2234-2313`)

Solo socios. Inyectar, retirar, trasladar (resta en origen, suma en destino), ajustar saldo (con signo y nota). Borrar un movimiento: solo socios. Los movimientos quedan atados al corte que los archiva (`CashMovement.cash_cut`).

## Endpoints

| Ruta (`/api/admin/…`) | Permiso |
| --- | --- |
| `POST cashflow/expenses/`, `POST cashflow/expenses/<id>/edit/` | operativo y socios |
| `DELETE cashflow/expenses/<id>/delete/` | socios |
| `POST cashflow/barber-payments/<id>/advance/`, `DELETE …/advance/<id>/` | operativo y socios |
| `POST cashflow/cash/movements/`, `DELETE …/<id>/` | socios |
| `GET cashflow/live-detail/` | operativo y socios |

## Invariantes

I-13, I-16 a I-20 en [../invariantes.md](../invariantes.md).

## Pruebas

- `ConciliacionCajaTests` (`apps/cashflow/tests.py:279`): `test_las_salidas_igualan_las_de_la_caja`, `test_el_detalle_de_la_caja_suma_lo_mismo_que_el_total`, `test_la_pantalla_de_salidas_muestra_el_mismo_total`, materiales `cash`/`none`, egreso-vale, liquidar por transferencia, pago de Frank con y sin enlace, el egreso del pago diario no se borra suelto, liquidar sin fuente falla.
- `CategoriasDeEgresoTests` (`:564`): tipos por rol, patrones reservados, ROI con materiales y bono, reporte mensual por categoría, migración `0017`.
- `RegresionesDeLaRevisionTests` (`:739`): retiro archivado sigue por fecha, "últimas 50", borrar cierre no borra un bono manual, editar materiales manuales y egresos viejos con la palabra "vale".

## Huecos de prueba

- Tope del vale (no-Frank) y vale de Frank sin tope.
- Movimientos manuales: traslado y ajuste negativo en `compute_cash_box`.
- Deshacer corte (`revert_cash_cut`) y punto de partida.
