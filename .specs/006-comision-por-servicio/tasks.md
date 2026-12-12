# 006 · Comisión por servicio — Tareas

- **Estado:** Borrador
- **Fecha:** 2026-12-11
- **Origen:** `requirements.md` y `design.md` de esta carpeta (Cristian, 11-dic-2026, 8:15 p. m.; respuestas de Juan del mismo día).

Reglas para quien implemente:
- Pruebas siempre con `python manage.py test apps.<app>`, y al final `python manage.py test apps`.
- No se tocan datos de producción ni se recalcula ninguna comisión ya cobrada.
- `barbers.html`, `bookings.html` y `cashflow.html` tienen cambios sin commitear de otro trabajo: se trabaja encima, sin revertirlos.
- No commitear `bookings.db`.

## Fase 0 · Prerequisito: `fix-frank-history`

- [x] **0.1** Retirar la URL `cashflow/fix-frank-history/` y la vista `fix_frank_history_view`, junto con el comando `fix_frank_history` (pendiente P-A2 de la línea base). Si Juan prefiere conservarlos: `POST` solo de socios, con simulación previa, y los dos dejan fuera `rate_source='service'` y lo ya pagado. Esta segunda opción va después de 1.2, porque necesita la columna.
  - Archivos: `apps/cashflow/urls.py:13`, `apps/cashflow/views.py:1343-1486`, `apps/cashflow/management/commands/fix_frank_history.py`, la lista de comandos de `CLAUDE.md`.
  - Verificación: `test_fix_frank_history_retirado`. `grep -rn fix-frank-history templates static` no encuentra nada (hoy tampoco).
  - **Hecho** (11-dic-2026, rama `fix/fix-frank-history`): se retiraron los tres (la base de P-A2). Pruebas: `FixFrankHistoryRetiradoTests.test_la_url_ya_no_existe_y_no_toca_las_comisiones` y `test_el_comando_ya_no_existe` (`apps/cashflow/tests.py`). La línea del comando ya salió de `CLAUDE.md`.
- [ ] **0.2** Confirmar con Juan la propuesta de P-4 (otro barbero en Color o Keratina → su % de perfil). No bloquea.

## Fase 1 · Modelos y autocuración

- [ ] **1.1** Crear `BarberServiceCommission` (barbero, servicio, %, quién y cuándo; única por barbero y servicio).
  - Archivos: `apps/barbers/models.py`, `apps/barbers/migrations/0020_barberservicecommission.py`, `apps/barbers/admin.py` (registro de solo lectura en `/django-admin/`, opcional).
  - Verificación: `python manage.py makemigrations --check --dry-run` limpio.
- [ ] **1.2** Agregar `Commission.rate_source` (`'profile'` por defecto, o `'service'`).
  - Archivos: `apps/cashflow/models.py`, migración `cashflow` con el siguiente número libre.
  - Verificación: las pruebas actuales de `apps.cashflow` en verde.
- [ ] **1.3** Autocuración en `seed.py`: la tabla `barbers_barberservicecommission` y la columna `cashflow_commission.rate_source`, **antes** de la primera consulta a `Commission` (el backfill del ledger de Frank, cerca de la línea 467).
  - Verificación: en una copia de `bookings.db` (en el scratchpad), borrar la columna y la tabla a mano y correr `DATABASE_URL=sqlite:///<copia> python seed.py`. Vuelven a estar y no aparece ningún "⚠".
- [ ] **1.4** Migración de datos `barbers 0021_frank_60_color_keratina`: excepciones de Frank al 60 % para los servicios con slug `color` y `keratina` que existan. Usa `get_or_create`, no falla sin Frank y **no** va en `seed.py`.
  - Verificación: `ReglasDeComisionTests` (caso 5).

## Fase 2 · Cobro

- [ ] **2.1** `resolve_commission_rate(barber, service)` en `apps/cashflow/services.py`.
- [ ] **2.2** `process_checkout` resuelve el porcentaje adentro y guarda `rate_source`. La rama de materiales solo reemplaza la base por la mano de obra si el origen **no** es `'service'`. El egreso de materiales se crea siempre. Se quita el cálculo del porcentaje de `checkout_booking_view` (líneas 101-106).
  - Archivos: `apps/cashflow/services.py:1243-1345`, `apps/cashflow/views.py:101-119`.
  - Verificación: `ComisionPorServicioTests` casos 1 a 6, y `BarberPaymentTests` y `MaterialesEnElCierreTests` sin cambios y en verde.
- [ ] **2.3** Prueba del invariante de caja después de un Color con materiales (casos 9 y 10).
  - Verificación: verde junto con `ConciliacionCajaTests`.

## Fase 3 · Detector y recálculo

- [ ] **3.1** `recalculate_unpaid_commissions` filtra `rate_source='profile'` y sigue usando el % del perfil.
  - Archivos: `apps/cashflow/services.py:255-262`.
  - Verificación: casos 7 y 8 (`commission_mismatch` en 0 con Color viejo al 50 % y nuevo al 60 %; "Recalcular pendientes" no los cambia).

## Fase 4 · API, bitácora y modal de Barberos

- [ ] **4.1** Endpoints `GET/POST barbers/<id>/commission-rules/` y `DELETE …/<rule_id>/` (leer: admin y superiores; escribir: solo socios), con `log_audit` en cada cambio.
  - Archivos: `apps/barbers/views.py`, `apps/barbers/urls_admin.py`, `apps/barbers/serializers.py`.
  - Verificación: `ReglasDeComisionTests` casos 1 a 3.
- [ ] **4.2** `log_audit` cuando cambia `Barber.commission_percentage` (`BarberAdminDetailView.perform_update`).
  - Verificación: `ReglasDeComisionTests` caso 4.
- [ ] **4.3** Modal de Barberos: sección "Comisión por servicio" (socios editan; admin y operativo ven) con el texto "Va sobre el total cobrado…". Insignia en la tarjeta del barbero.
  - Archivos: `templates/admin/barbers.html`.
  - Verificación manual: como socio, agregar y quitar "Color 60 %" en un barbero de prueba (copia de `bookings.db`); como operativo, solo se ve. Revisar de 320 a 1920 px y con el celular acostado.

## Fase 5 · Pantallas con porcentajes

- [ ] **5.1** "Mis estadísticas" y panel del barbero: `commission_rules` en la respuesta y textos "50 % (60 % en Color y Keratina)".
  - Archivos: `apps/analytics/barber_stats.py:136-145`, `apps/users/views.py:103-123`, `templates/admin/barber_stats.html:233, 329, 574`, `templates/admin/dashboard.html:66`.
  - Verificación: caso nuevo en `BarberStatsTests`.
- [ ] **5.2** Agenda: el estimado "Ganas" por cita usa `resolve_commission_rate`.
  - Archivos: `apps/bookings/views.py:505-560`.
  - Verificación: prueba en `apps/bookings/tests.py`.
- [ ] **5.3** Cobro y servicio manual: `commission_rule` en `BookingAdminSerializer` y el texto de la mano de obra según la excepción.
  - Archivos: `apps/bookings/serializers.py:28-45`, `templates/admin/bookings.html:337-341` (y `openCheckout`), `templates/admin/manual_service.html:96`.
  - Verificación manual: cobrar un Color de Frank con materiales en la copia local; el texto dice 60 % del total y la comisión de la venta en Caja dice 60 %.
- [ ] **5.4** Comentarios que dicen "40 % / 50 % Frank" como regla fija: `apps/roi/services.py:6-8, 105`, `apps/cashflow/models.py:132-137`.

## Fase 6 · Documentación y cierre

- [ ] **6.1** `CLAUDE.md`: sección corta "Comisión por servicio" (dónde se configura, que va sobre el total, que se congela en el cobro, que el detector la ignora). Además, quitar `fix_frank_history` de la lista de comandos si se retiró.
- [x] **6.2** En `.specs/001-proyecto/pendientes.md`, marcar P-A2 como resuelto por 006 (lo hace quien implemente, al cerrar). Hecho junto con la fase 0.
- [ ] **6.3** *(Opcional, preguntar a Juan.)* Que solo los socios puedan cambiar el % base del perfil (`BarberAdminSerializer` ignora `commission_percentage` si no escribe un socio).
- [ ] **6.4** `python manage.py test apps` completo, en verde.

## Lista de despliegue

- [ ] Fase 0 hecha: `fix-frank-history` retirado o corregido **antes** de este despliegue.
- [ ] `python manage.py test apps` en verde, incluidos `ConciliacionCajaTests`, `BarberPaymentTests`, `MaterialesEnElCierreTests`, `ComisionPorServicioTests` y `ReglasDeComisionTests`.
- [ ] Migraciones (`barbers 0020`, `0021`, `cashflow` de `rate_source`) incluidas. Autocuración de `seed.py` probada en una copia de `bookings.db`.
- [ ] El commit no incluye `bookings.db`.
- [ ] Después del deploy, revisar en los logs de Railway que `migrate` aplicó las migraciones (o que `seed.py` creó la tabla y la columna) y que no hay "⚠".
- [ ] Un socio abre Barberos → Frank → "Comisión por servicio" y confirma **Color 60 %**. Si Keratina ya existe y no aparece, la agrega al 60 %. Si la spec 002 sale después, este paso se repite cuando salga.
- [ ] El primer Color o la primera Keratina cobrados después del despliegue se revisan en Caja: porcentaje 60 y base igual al total. Se comparan con la cuenta a mano.
- [ ] Mostrarles a Cristian y Camilo el ejemplo de `design.md` §2.E (al local le quedan $20.000 en un Color de $200.000 con $60.000 de materiales).
- [ ] Avisarle a Frank que escriba exactamente "Color" o "Keratina" en "Servicio manual", para que aplique el 60 %.
