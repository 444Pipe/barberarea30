# Pendientes: deuda técnica, riesgos e inconsistencias

Revisado contra `HEAD` de `main` (`8154537`) el 11-dic-2026. Este documento **solo registra**: nada de lo que aparece aquí se arregló al escribir la línea base. Cada punto tiene un código estable (`P-A…` alta, `P-M…` media, `P-B…` baja) para citarlo desde una spec de cambio (`.specs/<NNN>-<slug>/requirements.md`). Si un cambio resuelve un punto, la spec lo nombra y, al cerrarse, se marca aquí como resuelto con el número de la spec; no se borra.

Criterio de prioridad:

- **Alta**: puede borrar o alterar dinero o datos reales, o descuadrar la caja, sin que nadie lo note; o deja una puerta abierta a cuentas con permisos de socio.
- **Media**: comportamiento incorrecto o frágil que hoy se sortea a mano o depende de que nadie haga algo concreto.
- **Baja**: documentación desactualizada, código muerto, limpieza.

## Resumen

| Código | Prioridad | Tema | Dominio |
| --- | --- | --- | --- |
| P-A1 | Alta | Eliminar un barbero borra en cascada sus comisiones, vales y liquidaciones | barberos, caja |
| P-A2 | Alta | **Resuelto** (fase 0 de 006, rama `fix/fix-frank-history`): `GET fix-frank-history/` reescribía todo el historial de Frank (y se disparaba con un simple enlace) | caja |
| P-A3 | Alta | `seed_services` / `/init-soporte/` revierten precios y crean `admin`/`admin123` superadmin | servicios, usuarios |
| P-A4 | Alta | `seed.py` impone el horario dominical a todos los barberos en cada arranque | barberos, reservas |
| P-A5 | Alta | Una venta pendiente que se aprueba después de un corte nunca entra al "Debe haber" | caja |
| P-M1 | Media | Permisos: propiedades `can_*` casi sin uso y reglas reales desalineadas con ellas | usuarios |
| P-M2 | Media | Frank se reconoce por el nombre en 12+ sitios | barberos, caja |
| P-M3 | Media | `seed.py` apaga servicios no canónicos y pisa campos de los canónicos en cada arranque | servicios |
| P-M4 | Media | El inicio publica un horario de domingo distinto al que agenda el sistema | sitio público |
| P-M5 | Media | `Booking.clean()` no corre; el `PATCH` de reserva y el servicio manual saltan validaciones | reservas |
| P-M6 | Media | Borrar una reserva borra su venta y su comisión | reservas, caja |
| P-M7 | Media | El ajuste de materiales de Frank se guarda saltándose `Commission.save()` y cualquier `save()` posterior lo deshace | caja |
| P-M8 | Media | Contraseñas por defecto, login sin límite de intentos y usuario en minúsculas | usuarios |
| P-M9 | Media | Checkout sin validar descuento ni propina; el 500 devuelve el texto de la excepción | caja |
| P-M10 | Media | `seed.py` frágil: partes sin `try`, borrados por nombre, lee `data.json` sin usarlo | arquitectura |
| P-M11 | Media | Liquidar barbero sin fecha de corte; el tope del vale mira todo el histórico | salidas de dinero |
| P-M12 | Media | Un socio puede marcar una cita "completada" sin venta | reservas, caja |
| P-M13 | Media | Inventario truncado a 0 en el checkout; al rechazar la venta el stock queda inflado | inventario |
| P-B1 … P-B22 | Baja | Documentación, código heredado, detalles | varios |

---

## Alta

### P-A1. Eliminar un barbero borra en cascada su historial de dinero

**Qué pasa.** `BarberAdminDetailView.perform_destroy` hace `instance.delete()` y luego da de baja la cuenta (`apps/barbers/views.py:266-274`). Tres modelos de dinero cuelgan del barbero con `CASCADE`:

- `Commission.barber` (`apps/cashflow/models.py:141-142`)
- `BarberAdvance.barber` (vales, `apps/cashflow/models.py:203-204`)
- `BarberPayment.barber` (liquidaciones, `apps/cashflow/models.py:270-271`)

Las reservas y ventas, en cambio, quedan con `barber = NULL` (`apps/bookings/models.py:32-34`, `apps/cashflow/models.py:52-53`).

**Impacto.**

- Desaparecen comisiones pagadas y por pagar, vales y liquidaciones. `compute_cash_box` resta `BarberPayment` y `BarberAdvance` como salidas (`apps/cashflow/services.py:519-520`): al borrarlos, el "Debe haber" del período abierto **sube** en esa plata, que ya salió del cajón. La caja aparece con faltante.
- El modal de confirmación dice lo contrario de lo que pasa: "Se eliminará a … y todas sus reservas asociadas" (`templates/admin/barbers.html:381`, igual en `HEAD` y en el árbol de trabajo). Las reservas no se borran; el dinero sí.
- Puede borrar el rol `admin`, no solo los socios: `IsAdminOrAboveWithWriteBatman` deja escribir a `superadmin` y `admin` (`apps/users/permissions.py:39-52`).
- Lo mismo ocurre si se borra el `User` del barbero: `Barber.user` es `CASCADE` (`apps/barbers/models.py:36`). `CLAUDE.md` lo advierte, pero solo para usuarios.
- Caso conocido: Saban se eliminó y se volvió a crear en producción en dic-2026 (`seed.py:788-799`, commit `16fdfbb`). Si tenía comisiones, vales o pagos en ese momento, se borraron. Conviene revisarlo en producción (por el camino autorizado, no desde esta spec).

**Pruebas.** `CuentasDeBarberoTests` (`apps/barbers/tests.py`) cubre solo la cuenta de acceso. Ninguna prueba verifica qué pasa con el historial al borrar.

**Dirección (no decidida).** Desactivar en vez de borrar (`Barber.is_active`) o cambiar a `PROTECT` los tres FK de dinero.

### P-A2. `GET /api/admin/cashflow/fix-frank-history/` reescribe todo el historial de Frank

**Resuelto** (11-dic-2026, fase 0 de [006](../006-comision-por-servicio/tasks.md), rama `fix/fix-frank-history`; rige cuando entre a `main`). Se retiraron la URL, la vista `fix_frank_history_view` y el comando `fix_frank_history`. Prueba: `FixFrankHistoryRetiradoTests` (`apps/cashflow/tests.py`): la URL responde 404, el comando ya no existe y una comisión de Frank al 60 % queda igual. Lo que sigue describe cómo era.

**Qué pasa.** `fix_frank_history_view` (`apps/cashflow/urls.py:13`, `apps/cashflow/views.py:1343-1486`) es un `@api_view(['GET'])` con `IsOperationalAdminOrAbove`. Al llamarlo:

- pone el `commission_percentage` de Frank en 50 (`:1361-1363`);
- reescribe al 50 % **todas** sus comisiones, pagadas o no, con `.update()` (`:1366-1380`);
- recorre **todos** los cierres diarios: marca sus comisiones como pagadas (`:1415`, `:1445`), crea, ajusta o borra el egreso "Pago Diario: Franko" y el `BarberPayment` de backfill (`:1420-1451`) y reescribe los totales del cierre (`:1470`).

**Impacto.**

- Es un GET que escribe: Django no exige CSRF en GET. Basta que Frank o un socio con sesión abierta cargue la URL (un enlace, una vista previa, una etiqueta `<img>` en otra página) para que corra.
- Contradice la regla de `recalculate_unpaid_commissions` ("Solo toca `is_paid=False`. Lo ya liquidado no se reescribe", `apps/cashflow/services.py:227-247`). En particular volvería a tocar las comisiones de Frank de mayo-2026, que los socios decidieron dejar como están porque se pagaron por fuera del sistema (contexto en el mismo docstring, `:231-236`).
- El comando `fix_frank_history` (`apps/cashflow/management/commands/fix_frank_history.py:24-31`) hace lo mismo con `comm.save(update_fields=…)`, que además recalcula desde la base sin el ajuste de materiales (ver `P-M7`).

Ninguna plantilla ni JS enlaza la URL (búsqueda en `templates/` y `static/`): es un resto de una corrección puntual.

**Pruebas.** Ninguna.

**Dirección.** Retirar la URL o, como mínimo, pasarla a POST solo de socios con simulación previa.

**Prerequisito de [006](../006-comision-por-servicio/requirements.md)** (11-dic-2026): la comisión por servicio de Frank (60 % en Color y Keratina) no se despliega sin antes retirar o corregir este camino, porque devolvería esas comisiones al 50 %.

### P-A3. `seed_services` y `/init-soporte/` revierten precios y crean un superadmin con contraseña conocida

**Qué pasa.**

- `seed_services` apaga todos los servicios y hace `update_or_create(slug, defaults={**svc, …})` con el **precio** dentro de `defaults` (`apps/services/management/commands/seed_services.py:102-109`). Cada ejecución devuelve los precios al valor del código y pisa nombre, descripción y duración. `seed.py` ya corrigió esto para el arranque (no toca el precio, `seed.py:177-183`); `seed_services` no.
- El mismo comando crea el usuario `admin` con contraseña `admin123` si no existe, y **fuerza** `role='superadmin'` en su perfil exista o no (`seed_services.py:126-147`). Un usuario llamado `admin` creado con otro rol queda como socio.
- `/init-soporte/` (`config/urls.py:10-27`) ejecuta `createsoporte` + `seed_services` y devuelve la salida en texto plano: incluye `Password: …` de `createsoporte` cuando la crea o la toma de `SOPORTE_PASSWORD` (`apps/users/management/commands/createsoporte.py:43-46`) y "creado (pass: admin123)". El token va en la query string (`?token=`), que queda en los registros de acceso. Si `INIT_SOPORTE_TOKEN` no está definido responde 403 (bien).
- `ADMIN_GUIDE.md:10-14` publica `admin` / `admin123` como credenciales del panel.

**Impacto.** Usar la "vía de recuperación" que recomienda `CLAUDE.md` en producción revierte los precios que fijaron los socios y deja una cuenta socio con contraseña pública.

**Pruebas.** Ninguna.

### P-A4. `seed.py` impone el horario dominical a todos los barberos en cada arranque

**Qué pasa.** El bloque "Horario dominical" (`seed.py:606-627`) recorre todos los barberos y, si `schedule['sunday']` no es exactamente `SUNDAY_SCHEDULE` (14:00–19:00, última 18:30, `apps/barbers/models.py:22`), lo sobrescribe. No distingue un domingo `null` (no trabaja) puesto a propósito desde el panel.

**Impacto.** Un barbero al que se le quita el domingo vuelve a tenerlo después del siguiente deploy, y la web le asigna citas ese día. Los festivos reutilizan la ventana dominical (`Barber.day_window`), así que también se reabren. No afecta a quien tiene `only_custom_hours` (su ventana sale solo de sus franjas).

**Pruebas.** Ninguna prueba ejecuta `seed.py`.

### P-A5. Una venta pendiente que cruza un corte de caja nunca entra al "Debe haber"

**Qué pasa.** `compute_cash_box` filtra las ventas aprobadas por `created_at__gt=period_start` (`apps/cashflow/services.py:516`, `:529-530`). Aprobar una venta pone `approved_at` (`apps/cashflow/views.py:1232-1233`) pero no cambia `created_at`. `close_cash_cut` (`apps/cashflow/services.py:1014-1046`) no revisa ventas pendientes; el cierre diario sí las bloquea (`pending_approvals`, `apps/cashflow/services.py:189-196`).

**Ejemplo.** Un barbero cobra a las 6 p. m. (venta pendiente), se hace el corte a las 7 p. m. (la venta no cuenta porque está pendiente), se aprueba a las 8 p. m. (no cuenta en el período nuevo porque su `created_at` es anterior al corte). La plata está en el cajón y el sistema nunca la espera: aparece como sobrante y descuadra la conciliación.

**Pruebas.** `ConciliacionCajaTests` (`apps/cashflow/tests.py`) no cubre este caso.

---

## Media

### P-M1. Permisos: las propiedades `can_*` casi no se usan y las reglas reales no coinciden con ellas

- De las diez propiedades de `UserProfile` (`apps/users/models.py:86-135`) solo `can_manage_promotions` y `can_confirm_sales` se usan fuera de su definición (`apps/clients/views_loyalty.py:122`, `apps/users/views.py:272-273`). `can_modify_prices`, `can_manage_fixed_expenses`, `can_view_audit_log`, `can_do_daily_close`, `can_manage_inventory`, `can_add_tips`, `can_modify_client_data` y `can_manage_staff` no las lee nadie. Tampoco `is_admin_only` (`:76`), `HasProfilePermission` (`apps/users/permissions.py:82`) ni el decorador `permission_required` (`apps/users/decorators.py:51`).
- Las reglas reales viven en clases DRF y en `profile.role in (...)` dentro de cada vista, y en varios casos contradicen la propiedad:
  - Auditoría: `can_view_audit_log` = solo socios, pero página y API dejan entrar a `admin` (`apps/users/views.py:606`, `apps/analytics/views.py:319-320`).
  - Inventario: `can_manage_inventory` incluye a `admin`, pero la API exige `IsOperationalAdminOrAbove` (`apps/inventory/views.py:57`, `:116`, `:167`), que no lo incluye.
  - Egresos: `EXPENSE_TYPES_BY_ROLE['admin']` (`apps/cashflow/services.py:99-103`) es inalcanzable porque el endpoint exige `IsOperationalAdminOrAbove`.
  - Barberos: `admin` puede editar `commission_percentage` y borrar barberos (`apps/users/permissions.py:39-52`); `can_manage_staff` dice solo socios.
- Matriz efectiva completa en [producto.md](producto.md).

### P-M2. Frank se reconoce por el nombre

`Barber.is_frank` = `'frank' in display_name` (`apps/barbers/models.py:272-275`), `get_frank_barber` = `display_name__icontains='frank'` (`apps/cashflow/services.py:369`), y comparaciones sueltas en `apps/cashflow/views.py:106`, `:235`, `:240`, `:709`, `:1354-1356`, `:1595`, `:1609`, `:1881`, `:2049`. De eso dependen el 50 %, la duración fija de 2 h, el pago diario en el cierre y el ledger. Renombrar a Frank lo vuelve un barbero normal; crear otro barbero con "Frank" en el nombre lo trata como Frank.

### P-M3. `seed.py` apaga servicios no canónicos y pisa los canónicos en cada arranque

`Service.objects.update(is_active=False)` y luego reactiva los 10 canónicos sobrescribiendo todo menos el precio (`seed.py:171-187`). Un servicio creado por los socios desde el panel se apaga en cada deploy; uno canónico apagado desde el panel vuelve a encenderse; los cambios de nombre, descripción, duración o características se pierden. Además borra por nombre servicios "ficticios" (`seed.py:194-198`): si alguien crea uno con ese nombre, desaparece en el siguiente arranque y sus reservas quedan con `service = NULL` (`apps/bookings/models.py:37-39`).

### P-M4. Horario de domingo publicado distinto del que agenda el sistema

La tabla `#in-hours` del inicio dice "Domingos 10:00 a. m. – 3:00 p. m." (`templates/public/index.html:295`); el sistema agenda los domingos de 2:00 p. m. a 6:30 p. m. (`apps/barbers/models.py:22`, impuesto por `seed.py:606-627`). `inicio.js` copia esa fila al hero, así que el domingo el hero también muestra la hora equivocada.

### P-M5. `Booking.clean()` no corre y dos caminos de edición saltan validaciones

- `Booking.clean()` revisa cruces por rango (`apps/bookings/models.py`), pero ninguna ruta de la app llama `full_clean()`/`clean()`: la protección real es `check_booking_conflict` dentro de `transaction.atomic()` con `select_for_update` sobre el barbero, más el `UniqueConstraint`.
- El `PATCH` de reserva (`apps/bookings/views.py:701-833`) y el servicio manual (`apps/users/views.py:642-783`) validan cruces y bloqueos con `check_booking_conflict`, pero no el horario del barbero (`window_violation`/`booking_window`) ni bloquean la fila del barbero, así que dos ediciones simultáneas pueden cruzarse.
- El `PATCH` no valida `status` contra las opciones del modelo (`:726`).

### P-M6. Borrar una reserva borra su venta y su comisión

`DELETE /api/admin/bookings/<id>/` (solo socios, `apps/bookings/views.py:834-839`) hace `booking.delete()`. `Sale.booking` y `Commission.sale` son `CASCADE` (`apps/cashflow/models.py:48-49`, `:139`). Si la venta ya estaba aprobada, la caja deja de esperarla y la comisión del barbero desaparece. El borrado masivo sí está deshabilitado (`:1047-1051`).

### P-M7. El ajuste de materiales de Frank vive fuera de `Commission.save()`

En el checkout con materiales, la comisión se corrige con `Commission.objects.filter(id=…).update(...)` para saltarse el recálculo de `save()` (`apps/cashflow/services.py:1324-1331`). Cualquier `save()` posterior sobre esa comisión (Django admin, código futuro; el comando `fix_frank_history` también lo hacía hasta que se retiró por `P-A2`) la recalcula desde la base completa y la infla. `recalculate_unpaid_commissions` lo sabe y usa `.update()` a propósito (`apps/cashflow/services.py:244-246`). La regla es implícita: no hay campo que marque "comisión con ajuste manual".

### P-M8. Contraseñas por defecto, login sin límite y usuario en minúsculas

- Contraseñas fijas en código: barbero nuevo sin contraseña → `area30barber` (`apps/barbers/serializers.py:81`); `frank` / `area30` al crearlo (`seed.py:755-757`); `admin` / `admin123` (`P-A3`).
- El login del panel pasa el usuario a minúsculas (`apps/users/views.py:18`), pero el usuario personalizado de un barbero se guarda tal cual (`apps/barbers/serializers.py:67-71`): uno creado con mayúsculas no puede entrar.
- Ni el login del panel ni el de JWT tienen límite de intentos.

### P-M9. Checkout sin validar descuento ni propina

`process_checkout` no comprueba que el descuento no supere el precio ni acota la propina que envía un barbero (la venta del barbero queda pendiente, pero el socio que aprueba no ve una alerta). El 500 devuelve el texto de la excepción al cliente (`apps/cashflow/views.py:128-129`).

### P-M10. `seed.py` es frágil

- Corre en cada arranque encadenado con `&&` (`Procfile`, `railpack.toml`): si falla, gunicorn no arranca.
- Lee `data.json` al principio (`seed.py:66-67`) y nunca usa la variable `data`; si el archivo falta, el arranque se cae. Varias partes de nivel superior no están dentro de `try` (por ejemplo `:66-73`, `:171-198`, `:686-687`).
- Borra usuarios, barberos y servicios por nombre (`seed.py:189-198`, `:686-687`).

### P-M11. Liquidar un barbero no admite fecha de corte; el tope del vale mira todo el histórico

- `pay_barber_view` liquida solo el período mostrado (últimos 30 días o el mes elegido, `apps/cashflow/views.py:1897-1899`); no se puede liquidar "hasta el 15".
- El tope de un vale es "comisiones no pagadas − vales pendientes" de **todo** el histórico (`apps/cashflow/views.py:1786-1802`).
- Las dos cosas juntas empujaron a pagar quincenas con "Dar vale", lo que deja un saldo negativo falso al barbero (caso real dic-2026). La forma de resolverlo está pendiente de decisión del dueño. Ver [salidas-de-dinero.md](dominios/salidas-de-dinero.md).

### P-M12. Un socio puede marcar una cita "completada" sin venta

En el `PATCH`, un socio puede pasar el estado a `completed` sin pasar por el checkout (`apps/bookings/views.py:738-746`): suma `total_cuts` al barbero, pero no hay `Sale` ni `Commission`. La cita cuenta como atendida y la plata no aparece en ninguna parte.

### P-M13. Inventario truncado a 0 en el checkout e inflado al rechazar

El checkout descuenta la receta del servicio y, si quedaría negativo, deja la cantidad en 0, pero el `InventoryMovement` registra la cantidad completa (`apps/cashflow/services.py:1351-1371`). Al rechazar la venta se devuelve `qty_before + mov.quantity` (`apps/cashflow/views.py:1291`), así que el stock termina por encima de lo que había.

---

## Baja

| Código | Qué | Dónde |
| --- | --- | --- |
| P-B1 | `ADMIN_GUIDE.md` desactualizado: credenciales `admin`/`admin123`, variables `ADMIN_USERNAME`/`ADMIN_PASSWORD` que ningún código lee, panel descrito como era antes (calendario, tabla única). | `ADMIN_GUIDE.md:10-20` y siguientes |
| P-B2 | `RAILWAY_DEPLOYMENT.md` describe un paso `release` en el `Procfile` que no existe (el `Procfile` tiene un único `web:` encadenado) y termina con una línea rota. | `RAILWAY_DEPLOYMENT.md:47-53`, `Procfile` |
| P-B3 | `CLAUDE.md` dice "9 canonical services"; `seed.py` y `seed_services` definen 10. | `seed.py:81-169` |
| P-B4 | `CLAUDE.md` dice que Cloudinary se configura en `base.py`; está en `production.py`. | `config/settings/production.py:87-95` |
| P-B5 | Tabla de apps de `CLAUDE.md`: `clients` aparece "sin modelos" (tiene `Client`, `MembershipTier`, `LoyaltySettings`, `LoyaltyRedemption`) y faltan `AuditLog`, `BarberWorkHours`, `CashCut`, `CashMovement`, `BarberAdvance`, `BarberPayment`. | [arquitectura.md](arquitectura.md) |
| P-B6 | `CLAUDE.md` solo menciona el job de recordatorios; hay cuatro (recordatorios, servicios sin cerrar, recordatorio de cierre 21:00, consolidación ROI día 1). Y dice que el scheduler se apaga con `settings.TESTING`, que **no está definido** en ningún settings: lo que lo apaga es el chequeo de `argv`. | `apps/bookings/apps.py:15-61`, `apps/roi/scheduler.py:60-62` |
| P-B7 | `CLAUDE.md` dice que `createsoporte` asegura `soporte_tecnico`; crea `soporte`. Y omite que `/init-soporte/` exige `?token=`. | `apps/users/management/commands/createsoporte.py:12`, `config/urls.py:14-16` |
| P-B8 | `CLAUDE.md` describe las propiedades de permisos como "non-overlapping" y pide usarlas; se solapan y casi no se usan (`P-M1`). | `apps/users/models.py:71-135` |
| P-B9 | Código heredado sin uso: modelos `Client` y `MembershipTier`, `UserProfile.is_active`, horario de `Barbershop`, `Service.includes_beverage`; plantillas sueltas en la raíz de `templates/`; `static/js/booking.js`, `booking-modal.js`, `config.js`, `main.js`, `static/css/modal.css`. | `apps/clients/models.py:5-51`, ver [sitio-publico.md](dominios/sitio-publico.md) |
| P-B10 | `CLAUDE.md` dice que `Booking.clean()` hace cumplir el cruce por rango; no lo llama ninguna ruta (`P-M5`). | `apps/bookings/models.py` |
| P-B11 | `CLAUDE.md` dice que "toda creación pasa por `_slot_problem()`"; el servicio manual y el `PATCH` no. | `apps/users/views.py:642-783`, `apps/bookings/views.py:701-833` |
| P-B12 | El docstring de `apps/roi/services.py` dice que el ROI excluye todo `barber_payment`; el código excluye solo "Pago Diario: Franko". | `apps/roi/services.py:8-11` vs `:117-134` |
| P-B13 | `CLAUDE.md` dice que "Mi horario" está en la agenda del barbero; el botón y la API solo los usa quien es admin o más (`can_edit_hours = is_admin`). Cristian puede porque es socio; un barbero puro no. | `apps/bookings/views.py:630`, `templates/admin/barber_agenda.html:216-223` |
| P-B14 | `requirements.txt` trae `psycopg2-binary==2.9.9` y `psycopg[binary]` sin versión; `cloudinary` y `django-cloudinary-storage` tampoco fijan versión. | `requirements.txt` |
| P-B15 | Galería y reels: las páginas del panel las abre cualquier staff (`staff_required`), pero la API exige `IsAdminOrAbove`: un barbero ve la página y no puede cargar nada. | `apps/users/views.py:298`, `:308` |
| P-B16 | `Sale.approval_status='rejected'` y sus campos `rejected_*` nunca se llenan: rechazar borra la venta. | `apps/cashflow/views.py:1249` y siguientes |
| P-B17 | La API pública de reservas no rechaza fechas pasadas (la página solo oculta las horas ya pasadas de hoy). | `apps/bookings/serializers.py:21` |
| P-B18 | Dos caminos de cancelación para el cliente: la API (`apps/bookings/views.py:324-350`) no avisa al barbero; la página de la reserva sí (`:1127-1168`). Los enlaces firmados usan `Signer` sin caducidad. | `apps/bookings/emails.py:47`, `:70` |
| P-B19 | El checkout envía la encuesta en el mismo hilo y no marca `survey_sent`; si alguien corre `send_post_sale_surveys`, ese cliente recibe una segunda encuesta. | `apps/cashflow/views.py:131-135`, `apps/bookings/management/commands/send_post_sale_surveys.py:17-23` |
| P-B20 | `/media/` se sirve con `django.views.static.serve` en todos los entornos (en producción el almacenamiento real es Cloudinary, así que casi no se usa). | `config/urls.py:57-62` |
| P-B21 | Hay dos cuentas de soporte superadmin: `soporte` (de `createsoporte`) y `soporte_tecnico` (de `seed.py`). | `createsoporte.py:12`, `seed.py:663` |
| P-B22 | `CLAUDE.md` (árbol de trabajo) ya documenta la estructura responsiva del panel y la insignia de perfil, que están **sin commitear**: producción no las tiene. | `git diff HEAD -- CLAUDE.md` |

---

## Diferencias entre CLAUDE.md y el código

Resumen de los puntos donde `CLAUDE.md` está desactualizado o dice algo que el código no hace. El detalle está en cada código.

| `CLAUDE.md` dice | El código hace | Código |
| --- | --- | --- |
| 9 servicios canónicos | 10 | P-B3 |
| Cloudinary en `base.py` | En `production.py` | P-B4 |
| `clients` sin modelos; tabla de modelos completa | `clients` tiene 4 modelos; faltan varios en otras apps | P-B5 |
| Un job de scheduler; se apaga con `settings.TESTING` | Cuatro jobs; `TESTING` no existe, lo apaga el chequeo de `argv` | P-B6 |
| `createsoporte` asegura `soporte_tecnico`; `/init-soporte/` libre | Crea `soporte`; la URL exige token | P-B7 |
| Propiedades de permiso "non-overlapping", úsalas | Se solapan y casi ninguna se usa; las reglas reales están en las vistas | P-B8, P-M1 |
| `Booking.clean()` hace cumplir el cruce por rango | No lo llama ninguna ruta | P-B10, P-M5 |
| Toda creación pasa por `_slot_problem()` | Servicio manual y `PATCH` no | P-B11 |
| "Mi horario" en la agenda del barbero | Solo para admin o más | P-B13 |
| `seed_services` "syncs the 9 canonical services" y `/init-soporte/` como recuperación | Revierte precios y crea `admin`/`admin123` superadmin | P-A3 |
| Panel responsivo e insignia de perfil como hechos | Sin commitear; producción no los tiene | P-B22 |

Lo que `CLAUDE.md` describe bien y se verificó: gotcha de `manage.py` → `production` y `bookings.db`; arranque `collectstatic → migrate → seed.py → gunicorn`; doble capa contra doble reserva (restricción única + chequeo con candado); `Sale.save` y `Commission.save` recalculan; `Σ compute_outflows == compute_cash_box` con `ConciliacionCajaTests`; sellos solo con venta aprobada; walk-in del barbero solo a su nombre; "el primero libre" por menos citas del día; WhiteNoise ≥ 6.8. Ver [invariantes.md](invariantes.md).
