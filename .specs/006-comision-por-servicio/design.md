# 006 · Comisión por servicio — Diseño

- **Estado:** Implementada en la rama `feat/comision-por-servicio` (11-dic-2026, falta merge). Lo que cambió al implementar está marcado como **Implementado** en §2.C.
- **Fecha:** 2026-12-11
- **Origen:** WhatsApp de Cristian del 11-dic-2026 (8:15 p. m.) y respuestas de Juan del mismo día. Requisitos en `requirements.md`.

Convención: **[VERIFICADO]** = leído en `HEAD` (`8154537`). **[SUPUESTO]** = no se puede confirmar desde el repo. No se revisaron datos de producción.

---

## 1. Estado actual (verificado)

### 1.1 De dónde sale el porcentaje

- `Barber.commission_percentage` (`DecimalField`, por defecto 40) es el **único** porcentaje que existe ([apps/barbers/models.py:57-60](../../apps/barbers/models.py)). No hay ninguna relación barbero-servicio con plata.
- El cobro lo lee en `checkout_booking_view` ([apps/cashflow/views.py:101-106](../../apps/cashflow/views.py)). Si falta, usa 50 para un nombre con "frank" y 40 para los demás. Se lo pasa a `process_checkout` (línea 119).
- `process_checkout` crea la `Commission` con ese porcentaje ([apps/cashflow/services.py:1306-1310](../../apps/cashflow/services.py)), y ahí queda **congelado**: cambiar el perfil después no toca lo ya cobrado (lo dice el docstring de `recalculate_unpaid_commissions`, [services.py:227-250](../../apps/cashflow/services.py)).
- `process_checkout` es el **único** lugar que crea comisiones (búsqueda de `Commission.objects.create` y `Commission(` en `apps/`). Su único llamador es el cobro ([apps/cashflow/views.py:109](../../apps/cashflow/views.py)).
- `seed.py` vuelve a poner el perfil de Frank en 50 % en **cada arranque** ([seed.py:455-465](../../seed.py)).

### 1.2 La base de la comisión

- `Commission.save()` ([apps/cashflow/models.py:176-191](../../apps/cashflow/models.py)) calcula la base desde la venta:
  - descuento a cargo del barbero → `final_price`;
  - mitad y mitad → `base_price + added_value − descuento/2`;
  - a cargo de la empresa, o sin descuento → `base_price + added_value`.
- **Frank con materiales** ([services.py:1281-1285](../../apps/cashflow/services.py) y [1312-1330](../../apps/cashflow/services.py)): `Sale.base_price = materiales + mano de obra`. Después de crear la comisión, la base se reemplaza por `mano de obra + valor agregado` (menos el descuento si lo asume el barbero, o la mitad si es compartido), y se escribe con `.update()` para **saltarse** `save()`. Luego se crea el `Expense` de materiales (`TYPE_MATERIALS`, prefijo `Materiales Servicio:`, con fuente `cash`, `transfer` o `none`).
- Solo los admins o el propio Frank pueden mandar materiales y mano de obra ([apps/cashflow/views.py:80-99](../../apps/cashflow/views.py)).
- El modal de cobro dice "Se divide 50/50" bajo la mano de obra ([templates/admin/bookings.html@HEAD:340](../../templates/admin/bookings.html)) y "Servicio manual" dice "baja la base de comisión 50/50" ([templates/admin/manual_service.html@HEAD:96](../../templates/admin/manual_service.html)).

### 1.3 Quién reescribe porcentajes después del cobro

| Camino | Qué hace | Riesgo para el 60 % |
| --- | --- | --- |
| `recalculate_unpaid_commissions` ([services.py:227-300](../../apps/cashflow/services.py)) | Sube al % objetivo las comisiones **no pagadas** con `percentage__lt=objetivo` (línea 258). Usa `.update()`. | Hoy el objetivo es el % del perfil (50): no toca las del 60 % (no son menores) ni los Color viejos al 50 % (no son menores). Se volvería peligroso si alguien lo hace "por servicio" o si el perfil sube de 60. |
| `commission_mismatch` en el detalle de Finanzas ([apps/cashflow/views.py:2160-2175](../../apps/cashflow/views.py)) y "Recalcular pendientes" ([views.py:2178-2230](../../apps/cashflow/views.py), solo socios) | Usan la función anterior con el % del perfil, acotada al período visible. | Igual que la fila anterior. |
| `fix_frank_history_view` ([apps/cashflow/views.py:1343-1486](../../apps/cashflow/views.py), `GET`, `IsOperationalAdminOrAbove`, URL `cashflow/fix-frank-history/`) | Pone el perfil de Frank en 50 y reescribe al 50 % **todas** sus comisiones, pagadas o no, y recalcula todos los cierres. | **Borraría el 60 %** y reescribiría cierres. Ninguna pantalla la enlaza (pendiente P-A2 de la línea base). |
| Comando `fix_frank_history` ([apps/cashflow/management/commands/fix_frank_history.py:23-34](../../apps/cashflow/management/commands/fix_frank_history.py)) | Lo mismo, con `comm.save(update_fields=…)`. | Igual. |
| `Commission.save()` en cualquier llamada futura | Recalcula la base desde la venta (total). | Para las comisiones de una excepción da la base correcta (el total). Para las de Frank con materiales sin excepción, las rompe (pendiente P-M7). |

### 1.4 Quién lee las comisiones (todo usa el monto congelado)

- **Cierre diario:** el pago sugerido de Frank sale de sus comisiones del día ([apps/cashflow/views.py:228-245](../../apps/cashflow/views.py)) y del ledger. Al cerrar, sus comisiones quedan `is_paid=True` (línea 275).
- **Ledger de Frank:** `compute_frank_ledger` suma `total_earnings` de las ventas aprobadas ([services.py:372-410](../../apps/cashflow/services.py)).
- **Neto del día:** `compute_live_net_income` resta `frank_commission` y las comisiones de los demás ([services.py:338-363](../../apps/cashflow/services.py)).
- **Detalle de venta en Caja:** muestra `sale.commission.percentage` ([apps/cashflow/views.py:718-733](../../apps/cashflow/views.py); [templates/admin/cashflow.html@HEAD:1238, 1262](../../templates/admin/cashflow.html)).
- **"Mis estadísticas":** "Ganado" = `Commission.total_earnings` y cada fila trae su `percentage` ([apps/analytics/barber_stats.py:60-75](../../apps/analytics/barber_stats.py)). El encabezado y los textos usan **el % del perfil** ([barber_stats.py:140](../../apps/analytics/barber_stats.py); [templates/admin/barber_stats.html:233, 329, 574](../../templates/admin/barber_stats.html); [templates/admin/dashboard.html:66](../../templates/admin/dashboard.html), alimentado por [apps/users/views.py:103-123](../../apps/users/views.py)).
- **Agenda, "Ganas" estimado:** `precio × % del perfil` ([apps/bookings/views.py:518, 558](../../apps/bookings/views.py)).
- **ROI:** `total_commissions = Σ commission_amount` del mes como costo. Excluye de los gastos operativos solo el egreso "Pago Diario: Franko" para no contar dos veces. Los materiales (`TYPE_MATERIALS`) sí entran como gasto operativo ([apps/roi/services.py:105-139](../../apps/roi/services.py); `OPERATIONAL_TYPES` en [apps/cashflow/models.py:371-372](../../apps/cashflow/models.py)).
- **Caja (efectivo y transferencia):** el egreso de materiales cuenta como salida si su fuente es `cash` o `transfer` ([services.py:549](../../apps/cashflow/services.py)). El pago de Frank cuenta por su egreso "Pago Diario" (o por el `BarberPayment` si ese egreso no existe, líneas 555-560). `compute_outflows` arma la misma lista ([services.py:633-822](../../apps/cashflow/services.py)).

### 1.5 Perfil del barbero, permisos y bitácora

- Modal de Barberos ([templates/admin/barbers.html@HEAD:61-64, 252, 289](../../templates/admin/barbers.html)): campo "Comisión (%)" que se guarda con `PUT /api/admin/barbers/<id>/` (`BarberAdminSerializer`, que incluye `commission_percentage`, [apps/barbers/serializers.py:40-45](../../apps/barbers/serializers.py)).
- Permiso de escritura: `IsAdminOrAboveWithWriteBatman` ([apps/users/permissions.py:39-52](../../apps/users/permissions.py)). Escriben `admin` y `superadmin`; el operativo solo lee. **Hallazgo:** un admin común puede cambiar el % de comisión de cualquier barbero. Lo de Frank lo revierte `seed.py` en el siguiente arranque, lo de los demás no.
- `apps/barbers` **no llama a `log_audit`** en ningún lado (búsqueda en `apps/barbers/`). Un cambio de porcentaje hoy no deja rastro. `log_audit(user, action, obj, changes, request, extra_data)` vive en [apps/analytics/models.py:61-81](../../apps/analytics/models.py) y la bitácora es inmutable.
- Los permisos "de plata" del perfil (`can_modify_prices`, `can_manage_staff`) son solo de socios ([apps/users/models.py:86-133](../../apps/users/models.py)).

---

## 2. Diseño propuesto

### A. Modelo

**`apps/barbers/models.py` → `BarberServiceCommission`** (migración `barbers 0020_barberservicecommission`):

| Campo | Tipo | Nota |
| --- | --- | --- |
| `barber` | FK `Barber`, `CASCADE`, `related_name='service_commissions'` | |
| `service` | FK `services.Service`, `CASCADE` | |
| `percentage` | `DecimalField(5, 2)`, validadores 0–100 | |
| `created_by` / `updated_by` | FK `User`, `SET_NULL`, nulos | Quién la creó o la cambió por última vez |
| `created_at` / `updated_at` | `auto_now_add` / `auto_now` | "Desde cuándo" |

- `UniqueConstraint(fields=['barber', 'service'])`.
- **Significado fijo:** el porcentaje va **sobre el total cobrado** (la base de `Commission.save()`), y los materiales no bajan esa base (respuesta P-1). No se agrega una opción "sobre mano de obra" mientras nadie la pida.

**`apps/cashflow/models.py` → `Commission.rate_source`** (migración `cashflow`, siguiente número libre; hoy sería `0018`. La spec 004 también lo planeaba, pero está en pausa):

- `CharField(max_length=10, choices=[('profile', 'Perfil'), ('service', 'Excepción por servicio')], default='profile')`.
- Las filas viejas quedan en `'profile'`: así se cumple "lo anterior no se toca" sin migración de datos.
- Sirve para tres cosas: que el detector y el recálculo dejen fuera las comisiones de una excepción (§F), que las pantallas digan "60 % (Color)" y que una auditoría futura sepa de dónde salió el número.

**Autocuración en `seed.py`** (patrón de la línea base): crear la tabla `barbers_barberservicecommission` si falta y la columna `cashflow_commission.rate_source` si falta. Va **antes** de cualquier consulta a `Commission` (el backfill del ledger de Frank, cerca de [seed.py:467](../../seed.py), ya consulta comisiones). Sin la columna, todo cobro y toda pantalla de Caja fallarían.

### B. Resolver el porcentaje en un solo lugar

En `apps/cashflow/services.py`:

```python
def resolve_commission_rate(barber, service):
    """Devuelve (porcentaje, origen). origen ∈ {'service', 'profile'}.
    1. Excepción BarberServiceCommission(barber, service) → ('service').
    2. Perfil del barbero → ('profile').
    3. Sin barbero o sin perfil válido → el default de hoy (50 Frank / 40), ('profile')."""
```

- `process_checkout` deja de recibir el porcentaje desde la vista y lo resuelve **adentro**, con `booking.barber` y `booking.service`. Se quita la lógica de [apps/cashflow/views.py:101-106](../../apps/cashflow/views.py). Así ningún camino futuro de cobro puede saltarse la excepción. El parámetro `commission_percentage` se puede dejar como override solo para pruebas, o quitar.
- Al crear la comisión: `Commission.objects.create(sale=…, barber=…, percentage=pct, rate_source=origen)`.
- **Rama de materiales:** el reemplazo por la mano de obra (líneas 1312-1330) solo corre `if frank_materials_cost > 0 and origen != 'service'`. Con excepción, la comisión se queda con la base que calculó `save()`, que es el total. **El `Expense` de materiales se crea siempre**, igual que hoy (mismo monto, fuente y descripción).
- La bitácora del cobro (ya existe en `process_checkout`) agrega "Comisión 60 % sobre el total (excepción por servicio)" cuando aplica.

**"Desde ahorita":** como el porcentaje se congela en el cobro, la regla aplica sola a los cobros posteriores a que exista la excepción. Cuenta la fecha del **cobro**, no la de la reserva (criterio 12). No hay recálculo de nada anterior (criterio 13).

### C. Cómo nacen las excepciones de Frank

- **Migración de datos única** `barbers 0021_frank_60_color_keratina`: si existe Frank (`display_name` con "frank", el mismo criterio que `get_frank_barber`) y existen servicios con slug `color` o `keratina`, crea sus excepciones al 60 % con `get_or_create`. Corre una sola vez.
  - **Implementado:** el Color canónico tiene slug **`color-cabello`** (`services 0006` y `seed.py`), no `color`. La migración busca `color-cabello`, `color` y `keratina`, crea solo las que existan y no falla si falta Frank o algún servicio (`ReglasDeComisionTests`).
- **No va en `seed.py`.** Si fuera ahí, una excepción que un socio borre desde el panel volvería en el siguiente arranque.
- Keratina la crea `seed.py` (spec 002), que corre **después** de `migrate`. Por eso, si 002 no ha salido o sale en el mismo despliegue, la migración no la encuentra: **un socio agrega "Keratina 60 %" desde el modal** apenas Keratina exista (paso de la lista de despliegue). Si 002 hace su migración opcional `services 0010_create_keratina`, `0021` puede depender de ella y crear las dos.
- `seed.py` sigue poniendo el perfil de Frank en 50: es compatible, porque la excepción vive en otra tabla.

### D. API y modal de Barberos

Endpoints nuevos en [apps/barbers/urls_admin.py](../../apps/barbers/urls_admin.py):

| Método | Ruta | Permiso | Qué hace |
| --- | --- | --- | --- |
| GET | `barbers/<id>/commission-rules/` | `IsAdminOrAbove` (admin, operativo, socios) | `{profile_percentage, rules: [{id, service_id, service_name, percentage, updated_by, updated_at}]}` |
| POST | `barbers/<id>/commission-rules/` | `IsSuperAdmin` | `{service_id, percentage}`: crea o actualiza (una por barbero y servicio). 400 si el % no está entre 0 y 100 o el servicio no existe. |
| DELETE | `barbers/<id>/commission-rules/<rule_id>/` | `IsSuperAdmin` | Borra la excepción (los cobros siguientes vuelven al % del perfil). |

- Cada POST y cada DELETE llama a `log_audit(action='update' o 'delete', obj=regla, changes={'percentage': [anterior, nuevo]}, extra_data={'msg': 'Comisión de Franko en Color: 50 % → 60 %'})`.
- `BarberAdminDetailView.perform_update`: si cambió `commission_percentage`, `log_audit` con el anterior y el nuevo (criterio 5).
- `BarberAdminSerializer` agrega `service_commissions` de solo lectura, para pintar la insignia en la lista.

Modal ([templates/admin/barbers.html](../../templates/admin/barbers.html), solo en edición):
- Debajo de "Comisión (%)" va la sección **"Comisión por servicio"**: filas "Color · 60 % · ✕" y una línea "Agregar: [servicio ▼] [%] [Agregar]". La lista de servicios sale de `/api/services/`.
- Texto fijo: "Va sobre el total cobrado; los materiales no bajan la base. Aplica a los cobros desde que se guarda: lo ya cobrado no cambia."
- Socios: editable. Admin y operativo: solo lectura. Barbero: no ve la sección (no entra a Barberos).
- Lista de barberos: insignia "60 % en Color, Keratina" en la tarjeta del barbero.
- Debe cumplir la regla del panel responsivo (320 a 1920 px y celular acostado).

### E. Ejemplo en pesos: cómo cambia frente a hoy

Color de Frank: materiales $60.000 + mano de obra $140.000 = **$200.000**, propina $10.000, sin descuento, materiales pagados con efectivo de la caja.

| | Hoy (50 % sobre la mano de obra) | Nuevo (60 % sobre el total) |
| --- | --- | --- |
| `Sale.base_price` / `final_price` | $200.000 | $200.000 (igual) |
| Base de la comisión | $140.000 | $200.000 |
| Comisión | $70.000 | **$120.000** |
| `total_earnings` (con propina) | $80.000 | $130.000 |
| Egreso de materiales | $60.000, efectivo | $60.000, efectivo (igual) |
| Le queda al local (200.000 − 60.000 − comisión) | $70.000 | **$20.000** |

Con descuento de $20.000 (nuevo, 60 %):
- si lo asume la empresa, la base es $200.000 y la comisión $120.000;
- si lo asume el barbero, la base es $180.000 y la comisión $108.000;
- si es mitad y mitad, la base es $190.000 y la comisión $114.000.

Hoy, por la mano de obra, esos mismos casos dan $70.000, $60.000 y $65.000.

Sin materiales (Keratina cobrada en $250.000): hoy $125.000, nuevo $150.000.

**Consecuencia para los socios:** con la regla nueva, lo que le queda al local es `0,4 × total − materiales`. Si los materiales pasan del 40 % del total, el local pierde plata en ese servicio. Juan ya lo decidió; esta tabla está para que Cristian y Camilo vean el efecto.

### F. Detector de diferencias y recálculo: no tocar ni el 60 % ni lo anterior

- `recalculate_unpaid_commissions` agrega `.filter(rate_source='profile')` a la consulta (línea 258). Sigue comparando contra el % **del perfil** (nunca contra el de la excepción). Con eso:
  - las comisiones del 60 % quedan fuera por origen, aunque algún día el perfil suba de 60;
  - los Color cobrados antes al 50 % no se marcan (50 no es menor que 50) y, por decisión de Juan, no se suben.
- `commission_mismatch` y "Recalcular pendientes" usan esa función, así que heredan el filtro.
- `fix_frank_history` (URL y comando): **prerequisito de esta spec.** Se retiran los dos, que es la dirección de P-A2 en la línea base. Si Juan prefiere conservarlos, como mínimo: la URL pasa a `POST` solo de socios, con simulación previa, y los dos dejan fuera `rate_source='service'` y lo ya pagado.
- Nota en `requirements.md` (P-3): subir al 60 % lo cobrado antes y aún sin pagar sería un comando aparte, de una sola vez. No es parte de esta spec.

### G. Pantallas que muestran porcentajes

- **"Mis estadísticas" y panel del barbero:** `barber_stats` agrega `barber.commission_rules = [{service, percentage}]`. Los textos de [barber_stats.html:233, 329, 574](../../templates/admin/barber_stats.html) y [dashboard.html:66](../../templates/admin/dashboard.html) pasan a "50 % (60 % en Color y Keratina)" cuando hay excepciones. Los montos no cambian de fuente (ya usan `Commission`). Para el barbero se sigue quitando todo monto de venta (`include_sales_amounts=False`).
- **Agenda:** el estimado usa `resolve_commission_rate(barber, bk.service)` por cita, en lugar del `pct` único de la línea 518.
- **Modal de cobro y "Servicio manual":** `BookingAdminSerializer` expone `commission_rule` (`{percentage, service_name}` o `null`, solo lectura). Si la hay, el texto bajo "Mano de obra" cambia de "Se divide 50/50" a "Frank gana el 60 % del total; los materiales no bajan su base". En "Servicio manual", el texto de la línea 96 se cambia al escribir un nombre que coincide con un servicio con excepción para el barbero elegido.
- **Caja:** sin cambios de código (ya muestra el % de cada comisión).

### H. Permisos

| Acción | Roles | Dónde |
| --- | --- | --- |
| Ver excepciones | admin, operativo y socios | `GET commission-rules/` (`IsAdminOrAbove`) |
| Crear, cambiar o borrar excepciones | solo socios | `POST`/`DELETE` (`IsSuperAdmin`), igual que `can_manage_staff` / `can_modify_prices` |
| Cobrar | sin cambios | `checkout_booking_view` (el barbero no elige el %) |
| % base del perfil | sin cambios (admin y socios) | Hallazgo §1.5. Recomendación opcional (T6.3): que `BarberAdminSerializer` ignore `commission_percentage` si quien escribe no es socio. |

---

## 3. Riesgos y compatibilidad

1. **Invariante de caja:** no aparece ninguna forma nueva de sacar plata. El egreso de materiales se crea igual y el pago de Frank se registra igual (egreso "Pago Diario" / `BarberPayment`). Cambian los montos sugeridos, no el mecanismo, así que `compute_outflows` y `compute_cash_box` siguen sumando lo mismo. Se agrega una prueba explícita (criterio 22).
2. **`fix-frank-history` borraría el 60 %:** prerequisito (§F). Sin eso, no se despliega.
3. **Migraciones en Railway:** autocuración de la tabla y la columna en `seed.py`, antes de cualquier consulta a `Commission`.
4. **Frank por el nombre** (P-M2): la migración de datos y el cálculo de Frank en el cierre usan el nombre. Si la migración no encuentra a Frank, no crea nada: el paso de despliegue lo verifica en el modal.
5. **Servicio manual con otro nombre** ("Color fantasía", "Mechas"): crea un servicio nuevo e inactivo, sin excepción, que se cobra al 50 %. La spec 002 (T4.6) hace que "Color" y "Keratina" escritos tal cual usen el servicio oficial. Hay que avisarle a Frank que escriba exactamente "Color" o "Keratina".
6. **Materiales con fuente "no salió de caja"** (los puso Frank): el gasto se sigue registrando como costo en el ROI, igual que hoy. Con la regla nueva Frank cobra el 60 % del total igual. No cambia el comportamiento actual de ese gasto.
7. **ROI y reparto de socios:** sube el costo de comisiones de esos servicios y baja el neto (§2.E). Es la decisión de Juan.
8. **Árbol de trabajo:** `barbers.html`, `bookings.html` y `cashflow.html` tienen cambios sin commitear (panel responsivo). Hay que implementar encima.
9. **Reversa:** al borrar las excepciones, los cobros siguientes vuelven al 50 %. Lo cobrado al 60 % queda así (no se recalcula hacia abajo).

---

## 4. Plan de pruebas

Siempre `python manage.py test apps.<app>` y, al final, `python manage.py test apps`.

**`apps/cashflow/tests.py` → `ComisionPorServicioTests`** (cobro por la API, como `BarberPaymentTests`):
1. `test_color_de_frank_sin_materiales_va_al_60`: `percentage=60`, `rate_source='service'`, comisión = 60 % de `base_price`.
2. `test_color_de_frank_con_materiales_va_sobre_el_total`: materiales 60.000 + mano de obra 140.000 → base 200.000, comisión 120.000. El `Expense` de materiales es de 60.000, con la fuente enviada.
3. `test_descuento_segun_quien_lo_asume`: empresa 120.000, barbero 108.000, mitad y mitad 114.000.
4. `test_corte_de_frank_con_materiales_sigue_igual`: base = mano de obra, 50 %, `rate_source='profile'`.
5. `test_otro_barbero_no_cambia`: un barbero al 40 % cobra Color (cita creada directo en la base) → 40 %.
6. `test_excepcion_creada_despues_no_cambia_lo_cobrado`: cobro antes de la excepción, luego se crea; la comisión vieja sigue igual.
7. `test_detector_no_marca_ni_el_60_ni_lo_anterior`: un Color viejo al 50 % y uno nuevo al 60 %, sin pagar → `commission_mismatch.count == 0`. El POST de "Recalcular pendientes" no cambia ninguno.
8. `test_recalculo_ignora_excepciones_aunque_el_perfil_suba`: perfil en 70 → solo suben las de `'profile'`.
9. `test_invariante_de_caja_con_materiales_y_excepcion`: `summarize_outflows(compute_outflows(source=s))['by_source'][s] == compute_cash_box()[f'{s}_out']` para efectivo y transferencia.
10. `test_ledger_de_frank_incluye_el_60`: `compute_frank_ledger()['earnings_total']` sube en 130.000.
11. `test_fix_frank_history_retirado`: la URL responde 404 (o, si se conserva, `GET` → 405 y no toca `rate_source='service'`).

**`apps/barbers/tests.py` → `ReglasDeComisionTests`:**
1. Un socio crea, actualiza (un segundo POST con el mismo servicio no duplica) y borra → 201/200/204, más una fila de `AuditLog` con el anterior y el nuevo.
2. Admin, operativo y barbero → POST y DELETE dan 403. Admin y operativo → GET da 200.
3. % fuera de 0–100 o servicio inexistente → 400.
4. Cambiar `commission_percentage` desde el modal deja una fila de `AuditLog`.
5. La migración de datos (o la función que llama) crea las dos excepciones con Frank presente y no falla sin Frank.

**`apps/analytics/tests.py` → en `BarberStatsTests`:** "Ganado" incluye la comisión al 60 %; `barber.commission_rules` lista Color 60. Para el rol barbero no aparecen montos de venta.

**`apps/bookings/tests.py`:** el estimado "Ganas" de la agenda para un Color de Frank con precio usa el 60 %.

**`apps/roi/`** (sin `tests.py` hoy; se puede poner en `apps/cashflow/tests.py`): `total_commissions` del mes incluye los 120.000 y el egreso "Pago Diario: Franko" no se cuenta dos veces.

Revisión manual: el modal de Barberos con la sección nueva y el modal de cobro, de 320 a 1920 px y con el celular acostado.
