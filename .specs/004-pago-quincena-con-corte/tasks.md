# 004 · Pago de quincena con fecha de corte — Tareas

- **Estado:** En pausa — Juan, 11-dic-2026: "el tema de la quincena ya quedó resuelto". Se conserva por si vuelve a pasar.
- **Fecha:** 2026-12-11
- **Origen:** `requirements.md` y `design.md` de esta carpeta (caso Santiago, WhatsApp 11-dic-2026).

Reglas para quien implemente: pruebas siempre con `python manage.py test apps.cashflow` (y `python manage.py test apps` al final). **No** se tocan datos de producción. `templates/admin/cashflow.html` tiene cambios sin commitear de otro trabajo: se trabaja encima, sin revertirlos. No commitear `bookings.db`.

## Fase 0 · Decisiones previas

- [ ] **0.1** Llevarle P-1, P-2, P-3 y P-4 a Cristian y Camilo. Las demás (P-5 a P-9) no bloquean el código.
  - Si P-1 cambia a "día del servicio", hay que cambiar el filtro de §B (`sale__booking__date` en vez de `created_at__date`), y la tarjeta queda con un criterio distinto al de Caja. Hay que anotarlo en el diseño.
  - Verificación: las respuestas quedan escritas en `requirements.md` (sección de preguntas abiertas, con la fecha).

## Fase 1 · Modelo y autocuración

- [ ] **1.1** Agregar `period_start` y `period_end` (`DateField(null=True, blank=True)`) a `BarberPayment`.
  - Archivos: `apps/cashflow/models.py`, `apps/cashflow/migrations/0018_barberpayment_period.py` (`makemigrations cashflow`).
  - Verificación: `python manage.py makemigrations --check --dry-run` sin pendientes. `python manage.py test apps.cashflow` en verde.
- [ ] **1.2** Autocuración en `seed.py`: si faltan las columnas `cashflow_barberpayment.period_start` o `period_end`, agregarlas con `schema_editor().add_field`. Mismo patrón que las columnas de `Sale` (cerca de la línea 288). Va **antes** de cualquier consulta a `BarberPayment`.
  - Verificación: en una copia de `bookings.db`, quitar las columnas a mano (`ALTER TABLE … DROP COLUMN`), correr `DATABASE_URL=sqlite:///<copia> python seed.py` y comprobar que vuelven a estar.

## Fase 2 · Lógica de liquidación (servicios)

- [ ] **2.1** En `apps/cashflow/services.py`: `quincena_bounds(day)`, `quincena_presets(today)` y `preview_barber_settlement(...)` (solo lectura, §B).
  - Verificación: pruebas `test_vista_previa_no_escribe` y casos de `quincena_bounds` (día 15, día 16, febrero, 31 de diciembre).
- [ ] **2.2** `settle_barber(...)` con `transaction.atomic()` y `select_for_update()` sobre el barbero, recalculando en el servidor; valida y crea el `BarberPayment` con su período y sus notas.
  - Verificación: `test_paga_solo_hasta_el_corte`, `test_no_depende_de_la_ventana_de_30_dias`, `test_vales_hasta_el_corte_…`, `test_advance_ids_…`, `test_lo_anterior_no_se_paga_sin_include_older`, `test_neto_negativo_da_400_y_no_cambia_nada`, `test_frank_sigue_rechazado`.

## Fase 3 · API

- [ ] **3.1** Endpoint nuevo GET `cashflow/barber-payments/<id>/preview/` (`IsOperationalAdminOrAbove`), nombre `cashflow_barber_payment_preview_api`.
  - Archivos: `apps/cashflow/views.py`, `apps/cashflow/urls.py`.
  - Verificación: un barbero recibe 403; el operativo recibe 200 con las claves de §B.
- [ ] **3.2** `pay_barber_view`: si el cuerpo trae `hasta`, delegar en `settle_barber`. Si no, dejar el código actual intacto.
  - Verificación: `test_sin_hasta_se_comporta_como_antes`; `BarberPaymentTests` sin cambios y en verde; `test_hasta_futuro_o_desde_mayor_da_400`; `test_borrar_un_pago_con_corte_revierte_lo_que_cubrio`.
- [ ] **3.3** Prueba de doble pago: dos llamadas seguidas con el mismo corte crean **un** pago; la segunda recibe 400.
  - Verificación: `BarberPayment.objects.count()` sube en 1.
- [ ] **3.4** `unpaid_commissions_view`: agregar `older_pending`, `available_for_advance` (la misma fórmula que el tope en 1790-1801, sacada a una función compartida) y `last_period_end`.
  - Verificación: `test_la_tarjeta_informa_lo_anterior_sin_pagar`; `available_for_advance` es igual al tope que aplica `register_barber_advance_view`.
- [ ] **3.5** Prueba del invariante después de pagar con corte (efectivo y transferencia).
  - Archivo: `apps/cashflow/tests.py` (`PagoQuincenaConCorteTests.test_invariante_de_caja_tras_pagar_con_corte`).
  - Verificación: verde junto con `ConciliacionCajaTests`.

## Fase 4 · Aviso "este vale parece un pago"

- [ ] **4.1** Constantes `VALE_PARECE_PAGO_PROPORCION`, `VALE_PARECE_PAGO_MINIMO`, `PAYMENT_LIKE_RE` y la función `advance_looks_like_payment(amount, reason, available)` en `services.py`, junto a `ADVANCE_LIKE_RE` (línea 42).
- [ ] **4.2** `register_barber_advance_view`: devolver 409 con `looks_like_payment`, `warning` y `suggested_period` salvo que llegue `confirm_vale=true`. Frank queda excluido. La bitácora anota cuando se confirmó como préstamo.
  - Verificación: `ValeQueParecePagoTests` (seis casos de `design.md` §4), incluido que el 409 no cambia `compute_cash_box()`.

## Fase 5 · Pantallas

- [ ] **5.1** Tarjeta de pagos en `templates/admin/cashflow.html` (render en 1702-1797): botones "Pagar quincena" y "Vale (préstamo)", línea de ayuda, "Anterior sin pagar" y aviso de negativo (requisitos 14 y 19).
- [ ] **5.2** Modal "Pagar quincena": atajos, fechas, vista previa con casillas de vales, "Incluir lo anterior", fuente y botón "Pagar $Z" (requisitos 1, 2 y 5). Manejar los errores 400 mostrando el `error` del servidor.
- [ ] **5.3** Modal del vale: "Disponible para vale" = `available_for_advance`; recuadro del 409 con "Registrar como pago de quincena" y "Sí, es un préstamo" (requisitos 15 y 17).
- [ ] **5.4** "Ver detalle → Pagos": mostrar "Cubre 1–15 nov" si el pago tiene período.
- [ ] **5.5** Modal "Ajustar saldo": la advertencia del requisito 20 cuando `kind === 'adjustment'`.
- [ ] **5.6** `templates/barberos/pagos_vales.html`: "Marcar pagado" lleva a Caja con el mensaje "El pago de quincena se hace en Caja" (opción mínima de §D). Hay que conservar el texto `payment_source` que revisa `test_la_pantalla_del_barbero_manda_la_fuente_al_liquidar`, o ajustar esa prueba de forma consciente si el botón ya no paga.
  - Verificación de toda la fase: con `runserver`, entrar como socio y como operativo con datos de prueba (copia de `bookings.db`) y recorrer: pagar la 1ª quincena, dar un vale grande (sale el aviso), confirmar un vale, ver el detalle y abrir el ajuste. Revisar de 320 a 1920 px y con el celular acostado: nada se corre de lado y los modales se pueden desplazar.

## Fase 6 · Comando de auditoría (solo lectura)

- [ ] **6.1** Funciones puras en `services.py`: `find_payment_like_advances`, `card_vs_full_balance` y `adjustments_that_undo_payments` (reglas R1 a R4 y las secciones de §F).
- [ ] **6.2** `apps/cashflow/management/commands/audit_barber_advances.py`, con las opciones `--barber`, `--since`, `--json`, `--include-frank` y `--limit`. Termina con "Este comando no cambia nada".
  - Verificación: `AuditoriaValesTests` (cinco casos), incluido `test_no_escribe_nada` (conteos de todos los modelos de cashflow iguales antes y después, en texto y en `--json`). Correrlo contra una **copia** de `bookings.db`: `DATABASE_URL=sqlite:///<copia> python manage.py audit_barber_advances`.

## Fase 7 · Documentación

- [ ] **7.1** `GUIA_CAJA.md`: cómo pagar la quincena con corte, qué es un vale (préstamo) y por qué no se usa "Ajustar saldo" para deshacer pagos.
- [ ] **7.2** `CLAUDE.md`: agregar el comando `audit_barber_advances` a "Custom management commands" y una línea sobre el pago con corte en "Salidas de dinero".
- [ ] **7.3** Correr `python manage.py test apps` completo, en verde.

## Checklist de despliegue

- [ ] Las preguntas P-1 a P-4 están respondidas y reflejadas en el código.
- [ ] `python manage.py test apps` en verde en local, incluidos `ConciliacionCajaTests`, `BarberPaymentTests`, `PagoQuincenaConCorteTests`, `ValeQueParecePagoTests` y `AuditoriaValesTests`.
- [ ] La migración `cashflow 0018` está incluida y la autocuración de `seed.py` está probada con una copia de `bookings.db`.
- [ ] El commit no incluye `bookings.db` ni archivos de prueba de la raíz.
- [ ] Después del deploy en Railway, revisar en los logs que `migrate` aplicó `0018` (o que `seed.py` agregó las columnas) y que gunicorn arrancó sin errores.
- [ ] Prueba de humo en producción sin mover plata: abrir Caja → "Pagar quincena" de un barbero → mirar la vista previa y **cerrar sin pagar**. Abrir "Vale (préstamo)" → mirar el disponible y cerrar.
- [ ] El primer pago real con corte lo hace un socio, acompañado, y se compara el neto con la cuenta a mano.
- [ ] El comando `audit_barber_advances` en producción **solo** se corre si Juan lo decide. Es de solo lectura, y su resultado se lleva al dueño. **No** se corrige ningún dato a partir de él dentro de esta spec.
- [ ] Avisar a Cristian, Camilo y Frank de los botones nuevos y entregarles el resumen de `GUIA_CAJA.md` (P-9).
