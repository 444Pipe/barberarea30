# 004 · Pago de quincena con fecha de corte — Diseño

- **Estado:** En pausa — Juan, 11-dic-2026: "el tema de la quincena ya quedó resuelto". Se conserva por si vuelve a pasar.
- **Fecha:** 2026-12-11
- **Origen:** caso Santiago (10-dic-2026) y WhatsApp 11-dic-2026. Requisitos en `requirements.md`.

Convención: **[VERIFICADO]** = leído en `HEAD`. **[REPORTADO]** = dato que dio Juan sobre producción; no se revisó la base de datos de producción para esta spec.

---

## 1. Estado actual (verificado)

### 1.1 La ventana de 30 días

- `_parse_barber_pay_period` ([apps/cashflow/views.py:32-50](../../apps/cashflow/views.py)) devuelve `[ahora − 30 días, ahora + 1 día)` o, con `?month=AAAA-MM`, ese mes. [VERIFICADO]
- Nació en el commit `2292c29` (24-jul-2026) para que "lo que se ve coincida con lo que se paga". Luego `a1dc415` lo llevó al detalle, porque aparecían comisiones de mayo "ya cubiertas en la práctica" (pagadas por fuera del sistema). **Por eso no se puede quitar la ventana sin más**: hay comisiones viejas con `is_paid=False` que en realidad ya se pagaron. [VERIFICADO en `git log`]

### 1.2 La tarjeta "Pagos pendientes a barberos" (Caja y Finanzas)

- `unpaid_commissions_view` ([apps/cashflow/views.py:1570-1747](../../apps/cashflow/views.py)): suma las comisiones aprobadas y sin pagar con `created_at` (fecha de cobro) **dentro del período**, y los vales sin liquidar **del mismo período**. `net_payable = acumulado − vales`, **sin piso en cero**. Frank queda excluido por nombre y tiene su propia tarjeta con su historial. [VERIFICADO]
- Así se explica el negativo de Santiago [REPORTADO + VERIFICADO el mecanismo]: el vale-pago del 19-nov seguía dentro de los 30 días, pero las comisiones del 1 al 8 de noviembre ya se habían salido.
- `barber_payment_detail_view` (2030-2160) ya calcula `outside_period` (lo pendiente fuera del período), pero **la tarjeta no lo muestra**. [VERIFICADO]

### 1.3 "Marcar pagado"

- `pay_barber_view` ([apps/cashflow/views.py:1854-1960](../../apps/cashflow/views.py)): con el mismo período (línea 1899) marca como pagadas **todas** las comisiones del período y como liquidados **todos** los vales del período. Si el neto es negativo, rechaza (1921). Crea `BarberPayment(daily_close=None, amount=neto, suggested_amount=neto, payment_source, notes='Liquidación manual …')` y enlaza (1941-1942). **No hay forma de cortar en una fecha** dentro del período: solo "30 días" o "el mes completo". **No hay bloqueo de fila**: dos solicitudes simultáneas podrían leer el mismo conjunto antes de que la otra marque. [VERIFICADO]
- La pantalla ([templates/admin/cashflow.html@HEAD:1801-1850](../../templates/admin/cashflow.html)) manda `bpPeriodQuery()` y la fuente. Hay **otra pantalla** que paga: `/barbero/pagos-vales/` ([templates/barberos/pagos_vales.html:180-200](../../templates/barberos/pagos_vales.html), vista [apps/barbers/views.py:946-962](../../apps/barbers/views.py), para operativo y socios). Esa pantalla pide la fuente con un `prompt` y paga **sin período** (por defecto, 30 días). [VERIFICADO]

### 1.4 "Dar vale"

- `register_barber_advance_view` ([apps/cashflow/views.py:1750-1825](../../apps/cashflow/views.py)): el tope es `todo lo pendiente − todos los vales sin liquidar`, **sin ventana** (1790-1801). En cambio, el modal muestra como "Saldo disponible" el `net_payable` **de 30 días** de la tarjeta ([cashflow.html@HEAD:2406](../../templates/admin/cashflow.html)): son números distintos. No revisa si el vale parece un pago y el motivo es texto libre. [VERIFICADO]
- `BarberAdvance` ([apps/cashflow/models.py:194-252](../../apps/cashflow/models.py)): `payment_source` vacío significa vale histórico, que no cuenta en caja. [VERIFICADO]

### 1.5 Deshacer pagos

- `delete_barber_payment_view` (1963-2027): solo socios (`IsSuperAdmin`). Revierte exactamente lo que cubrió el pago. Está dentro de "Ver detalle" → historial de pagos. [VERIFICADO]
- "Ajustar saldo" es un `CashMovement` de tipo `adjustment` ([apps/cashflow/models.py:448-517](../../apps/cashflow/models.py)), creado con `cash_movement_view` (solo socios). Corrige la caja, **pero deja las comisiones como pagadas**: si se usa para "devolver" un pago, la caja se arregla y el barbero queda como si ya hubiera cobrado. GUIA_CAJA.md lo describe como "cuando el conteo físico no cuadra". Uso para deshacer pagos [REPORTADO].

### 1.6 Caja e invariante

- `compute_cash_box` ([apps/cashflow/services.py:482-597](../../apps/cashflow/services.py)) cuenta como salida: los vales con fuente, los pagos que no son de Frank (`expense__isnull=True`, sin el egreso "Pago Diario") y los ajustes negativos. `compute_outflows` (633-822) arma la misma lista (`advance`, `settlement`, `adjustment`). `ConciliacionCajaTests` ([apps/cashflow/tests.py:279-375](../../apps/cashflow/tests.py)) verifica que las dos coincidan. [VERIFICADO]
- Consecuencia para el diseño: **un pago con corte sigue siendo un `BarberPayment` normal**. No aparece una nueva forma de sacar plata, así que no hay que tocar `compute_outflows` ni `compute_cash_box`.

---

## 2. Diseño propuesto

### A. Modelo (`cashflow 0018_barberpayment_period`)

`BarberPayment` gana dos campos opcionales (`null=True, blank=True`):

| Campo | Para qué |
| --- | --- |
| `period_start` (DateField) | Primer día de cobro que cubre el pago (si se incluyó lo anterior, la fecha de la comisión más vieja incluida). |
| `period_end` (DateField) | Día de corte. |

Los pagos viejos quedan en nulo. Sirven para mostrar "Cubre 1–15 nov" en el historial y para proponer el siguiente "desde".

`seed.py`: autocuración de las dos columnas si faltan (mismo patrón que las columnas de `Sale`, cerca de la línea 288). Sin ellas, cualquier consulta a `BarberPayment` falla (Caja, cierre diario, el historial de Frank).

### B. Lógica de liquidación en `apps/cashflow/services.py`

```python
def quincena_bounds(day): ...            # (1–15) o (16–último día del mes) que contiene `day`
def quincena_presets(today): ...         # 1ª/2ª del mes actual y del anterior, hasta `today`

def preview_barber_settlement(barber, *, desde, hasta, include_older=False, advance_ids=None):
    """Solo lectura. Devuelve:
       commissions: {count, commissions, tips, earnings}  (aprobadas, is_paid=False,
                    created_at__date en [desde, hasta]; con include_older, sin límite inferior)
       advances: [{id, amount, date, reason, source, selected}]   # selected: fecha ≤ hasta, o advance_ids
       older_pending: {count, total, oldest}     # aprobadas sin pagar con created_at__date < desde
       after_cutoff_pending: {count, total}      # created_at__date > hasta
       net, period_start, period_end, label ('1–15 nov 2026')"""

def settle_barber(barber, *, desde, hasta, payment_source, user,
                  include_older=False, advance_ids=None):
    """Escribe. Dentro de transaction.atomic():
       1. Barber.objects.select_for_update().get(pk=barber.pk)  ← evita el pago doble
       2. recalcula la vista previa (no confía en lo que mandó el navegador)
       3. valida: hay algo que pagar, neto ≥ 0, los vales son de ese barbero y están sin liquidar
       4. crea BarberPayment(period_start, period_end, amount=neto, suggested_amount=neto,
          notes='Quincena 1–15 nov 2026 (acumulado $X, vales $Y)')
       5. enlaza comisiones y vales; bitácora 'payment'
       Devuelve el pago."""
```

- **Fecha de corte = fecha de cobro** (fecha local de `Commission.created_at`; `__date` usa `America/Bogota` porque `USE_TZ=True`). Así queda igual que la tarjeta, el historial diario y Caja ("Caja/Cierre siguen por fecha de cobro"). Depende de P-1.
- Caso límite: un cobro después de medianoche (antes de las 5 a.m., `business_date`) cae en el día calendario siguiente. Es raro (el local cierra a las 8 o 9 p.m.). Se documenta y no se corrige ahora.
- Frank: las dos funciones lanzan `ValueError` (sigue en el cierre diario).

### C. API (`apps/cashflow/urls.py` y `views.py`)

| Método | Ruta | Permiso | Qué hace |
| --- | --- | --- | --- |
| GET | `cashflow/barber-payments/<id>/preview/?desde=&hasta=&include_older=1&advance_ids=1,2` *(nuevo, nombre `cashflow_barber_payment_preview_api`)* | `IsOperationalAdminOrAbove` | `preview_barber_settlement` |
| POST | `cashflow/barber-payments/<id>/pay/` *(ya existe)* | igual | **Si el cuerpo trae `hasta`** → `settle_barber(...)` con `desde`, `hasta`, `include_older`, `advance_ids` y `payment_source`. **Si no** → comportamiento actual intacto (compatibilidad con `/barbero/pagos-vales/` y con las pruebas existentes). |
| GET | `cashflow/barber-payments/` *(ya existe)* | igual | Agrega por barbero `older_pending {count,total}`, `available_for_advance` y `last_period_end`. |
| POST | `cashflow/barber-payments/<id>/advance/` *(ya existe)* | igual | Agrega el aviso de "parece un pago" (§E). |

Validaciones del pago con corte (400): falta `hasta`; formato de fecha inválido; `hasta > business_date()`; `desde > hasta`; neto < 0; nada que pagar; algún `advance_ids` no es del barbero o ya está liquidado.

### D. Pantallas

**Caja y Finanzas** ([templates/admin/cashflow.html](../../templates/admin/cashflow.html), tarjeta en 1702-1797, modal de pago en 736 y 1801-1850):
- Botones: "Marcar pagado" pasa a "Pagar quincena" y "Dar vale" pasa a "Vale (préstamo)" (P-4). Debajo, la ayuda: "El vale es un préstamo que se descuenta en el próximo pago. Para pagar la quincena usa *Pagar quincena*."
- Tarjeta: línea "Anterior sin pagar: $X (N)" cuando `older_pending.count > 0`, y el aviso de negativo (requisito 14).
- **Modal "Pagar quincena"** (reemplaza al actual):
  1. Atajos (desde `quincena_presets`, calculados en el navegador con la fecha de Bogotá): "2ª quincena nov (16–30)", "1ª quincena dic (1–15)", "Todo hasta hoy" y "Otro período" (dos fechas). Por defecto: la quincena **cerrada** más reciente que tenga algo pendiente.
  2. Al elegir → GET `preview/` → resumen: N servicios · comisiones · propinas · acumulado; vales con casillas; "Anterior al {desde} sin pagar: $X (N) [ ] Incluir"; "Queda para la próxima: $Y"; **Neto a pagar**.
  3. Fuente (efectivo o transferencia, obligatoria, como hoy) → botón "Pagar $Z" → POST con los mismos parámetros. Al terminar, recarga la página (la caja se dibuja en el servidor, igual que hoy).
- **Modal del vale**: "Disponible para vale" = `available_for_advance`. Con un 409 `looks_like_payment`: un recuadro ámbar con el aviso y los botones "Registrar como pago de quincena" (abre el modal de pago con `suggested_period`) y "Sí, es un préstamo" (reenvía con `confirm_vale: true`).
- **Ver detalle → Pagos**: mostrar "Cubre 1–15 nov" cuando el pago tiene período.
- **Ajustar saldo** (configuración del modal en 1883-1916): agregar la advertencia del requisito 20 cuando `kind === 'adjustment'`.

**`/barbero/pagos-vales/`** ([templates/barberos/pagos_vales.html](../../templates/barberos/pagos_vales.html)): opción mínima, que el botón "Marcar pagado" lleve a Caja (`/admin-panel/cashflow/#pagos`) con el mensaje "El pago de quincena se hace en Caja". Opción completa: reutilizar el mismo modal (habría que pasar el JS a un archivo compartido, `static/js/pago_quincena.js`). Se recomienda la mínima. Hay que mantener `payment_source` en esa plantilla, porque lo exige `test_la_pantalla_del_barbero_manda_la_fuente_al_liquidar`.

### E. Aviso "este vale parece un pago" (servidor)

En `register_barber_advance_view`, solo para barberos que no son Frank, después de calcular `available` (líneas 1790-1801):

```python
VALE_PARECE_PAGO_PROPORCION = Decimal('0.80')   # P-3
VALE_PARECE_PAGO_MINIMO = Decimal('80000')       # P-3
PAYMENT_LIKE_RE = re.compile(r'(?i)\b(quincena|quincenas|pago|pagad[oa]|liquidaci[oó]n|'
                             r'cancelad[oa]|sueldo|n[oó]mina|hasta\s+el)\b')

parece = (amount >= VALE_PARECE_PAGO_MINIMO and amount >= available * VALE_PARECE_PAGO_PROPORCION) \
         or bool(PAYMENT_LIKE_RE.search(reason))
if parece and not confirm_vale:
    return Response({'ok': False, 'looks_like_payment': True,
                     'warning': 'Este vale parece el pago de la quincena. Un vale es un préstamo: '
                                'si le estás pagando lo que se le debe, usa "Pagar quincena".',
                     'suggested_period': {...preview de la quincena cerrada más reciente...}},
                    status=409)
```

Con `confirm_vale=true` el vale se crea y la bitácora agrega "(confirmado como préstamo aunque parecía un pago)". La respuesta 409 **no crea nada**, así que la caja no se mueve. Las constantes viven en `services.py`, junto a `ADVANCE_LIKE_RE`.

### F. Comando `audit_barber_advances` (solo lectura)

`apps/cashflow/management/commands/audit_barber_advances.py`, con el estilo de `audit_cash_box` (texto o `--json`). La lógica va en funciones puras de `services.py` (`find_payment_like_advances`, `card_vs_full_balance`, `adjustments_that_undo_payments`) para poder probarlas.

```
python manage.py audit_barber_advances [--barber NOMBRE] [--since AAAA-MM-DD] [--json] [--include-frank] [--limit N]
```

1. **Vales que parecen pagos de quincena.** Por defecto, los de los últimos 120 días, sin Frank. Reglas con puntaje:

   | Regla | Puntos | Detalle |
   | --- | --- | --- |
   | R1 motivo | +2 | `PAYMENT_LIKE_RE` en `reason` ("PAGO QUINCENA", "cancelado hasta el 30 de noviembre"). |
   | R2 coincide con una quincena | +3 | Para las 3 quincenas que terminan en la fecha del vale o antes: el monto se parece (diferencia ≤ máx($1.000, 1 %)) a lo ganado en esa quincena (comisiones aprobadas, pagadas o no) o a lo ganado menos los otros vales de esa quincena. Se informa cuál. |
   | R3 proporción | +1 | El monto es ≥ 80 % de lo pendiente **en el momento del vale** (reconstruido: comisiones creadas antes del vale y sin pagar entonces, `is_paid=False` o `paid_at > vale.created_at`, menos los vales vivos en ese momento). |
   | R4 antigüedad | +1 | El vale sigue sin liquidar después de 20 días y hay comisiones de antes del vale todavía sin pagar. |

   "Muy probable" con 3 o más puntos; "Posible" con 2.
2. **Tarjeta frente a saldo completo** por barbero: el neto de la tarjeta (30 días) contra todo lo pendiente menos todos los vales sin liquidar, y "anterior sin pagar". Marca los casos de tarjeta negativa con saldo completo positivo (el patrón de Santiago).
3. **Ajustes que parecen deshacer pagos:** `CashMovement` de tipo `adjustment` con monto positivo hasta 14 días después de un `BarberPayment` o `BarberAdvance` de la misma fuente con monto parecido (diferencia ≤ máx($1.000, 1 %)), o con un motivo que menciona pago, vale, barbero o devolución.

Garantías: solo hace `SELECT`; termina con "Este comando no cambia nada. Para corregir, llévale la lista al dueño". **No** propone ni aplica conversiones.

### G. Permisos

| Acción | Roles | Clase |
| --- | --- | --- |
| Ver la tarjeta, la vista previa, pagar con corte y dar vales | operativo y socios | `IsOperationalAdminOrAbove` (sin cambios) |
| Eliminar un pago | socios | `IsSuperAdmin` (sin cambios; P-6) |
| Ajustar saldo | socios | `IsSuperAdmin` (sin cambios) |
| Comando de auditoría | quien tenga acceso a la consola | — |

---

## 3. Riesgos y compatibilidad

1. **Invariante de caja:** no hay salidas nuevas. El pago con corte crea el mismo `BarberPayment` que hoy. Se agrega una prueba explícita del invariante después de pagar con corte.
2. **Comisiones viejas "ya pagadas por fuera":** como el pago con corte no tiene límite inferior implícito, existe el riesgo de pagarlas otra vez. Mitigación: por defecto solo se paga `[desde, hasta]`, lo anterior se muestra aparte y hay que marcarlo a propósito. Frank nunca entra (sus comisiones de mayo, a propósito sin marcar, siguen fuera).
3. **Migraciones en Railway:** la autocuración de `period_start` y `period_end` en `seed.py` es obligatoria (los campos nulos son seguros).
4. **Compatibilidad:** sin `hasta`, el endpoint se comporta como hoy, así que `/barbero/pagos-vales/` y las pruebas `BarberPaymentTests` siguen igual.
5. **Doble pago:** el `select_for_update` sobre el barbero lo evita (en SQLite local el bloqueo es a nivel de base de datos, también sirve).
6. **El aviso del vale puede molestar:** queda en P-3 y se puede ajustar con dos constantes. Nunca bloquea: "Sí, es un préstamo" siempre deja registrar el vale.
7. **Árbol de trabajo:** `templates/admin/cashflow.html` tiene cambios sin commitear de otro trabajo (panel responsivo). Hay que implementar encima.
8. **Datos de producción:** este diseño no los modifica. El comando es de solo lectura.

---

## 4. Plan de pruebas

Siempre con `python manage.py test apps.cashflow` (y `apps` completo al final).

**`apps/cashflow/tests.py` → `PagoQuincenaConCorteTests`** (usa `_venta` y fija `created_at` con `Commission.objects.filter(pk=…).update(created_at=…)`):
1. `test_paga_solo_hasta_el_corte`: comisiones del 10-nov y del 20-nov; con `hasta=15-nov` solo se paga la primera; el pago tiene `period_end=15-nov`.
2. `test_no_depende_de_la_ventana_de_30_dias`: comisiones de hace 45 días; con `desde`/`hasta` de esa quincena se pagan.
3. `test_vales_hasta_el_corte_se_descuentan_y_los_posteriores_no`.
4. `test_advance_ids_manda` y `test_advance_ids_de_otro_barbero_da_400`.
5. `test_lo_anterior_no_se_paga_sin_include_older` y su caso con `include_older`.
6. `test_neto_negativo_da_400_y_no_cambia_nada`.
7. `test_hasta_futuro_o_desde_mayor_da_400`.
8. `test_sin_hasta_se_comporta_como_antes` (y `BarberPaymentTests` sin cambios, en verde).
9. `test_borrar_un_pago_con_corte_revierte_lo_que_cubrio`.
10. `test_frank_sigue_rechazado`.
11. `test_invariante_de_caja_tras_pagar_con_corte`: `summarize_outflows(compute_outflows(source=s))['by_source'][s] == compute_cash_box()[f'{s}_out']` para efectivo y transferencia.
12. `test_vista_previa_no_escribe` (los conteos de `BarberPayment`, comisiones pagadas y vales liquidados no cambian).
13. `test_la_tarjeta_informa_lo_anterior_sin_pagar`.

**`ValeQueParecePagoTests`:**
1. `test_vale_casi_igual_al_disponible_da_409_y_no_crea_nada`.
2. `test_motivo_pago_quincena_da_409`.
3. `test_confirmado_como_prestamo_se_crea`.
4. `test_vale_pequeno_normal_pasa_directo`.
5. `test_frank_no_recibe_el_aviso`.
6. `test_invariante_de_caja_con_el_aviso` (el 409 no mueve la caja).

**`AuditoriaValesTests`** (`call_command('audit_barber_advances', stdout=StringIO())`):
1. `test_detecta_el_patron_santiago`: comisiones del 1 al 15 de noviembre por $277.550, vale del 19-nov por $277.550 con motivo "PAGO QUINCENA" → "Muy probable", coincidencia con "1–15 nov".
2. `test_vale_normal_no_aparece`.
3. `test_tarjeta_negativa_con_saldo_completo_positivo`.
4. `test_ajuste_que_deshace_un_pago`.
5. `test_no_escribe_nada` (los conteos de todos los modelos de cashflow son iguales antes y después, también con `--json`).

Revisión manual: el modal de pago y el aviso del vale de 320 a 1920 px y con el celular acostado (regla del panel).
