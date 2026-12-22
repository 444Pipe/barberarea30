# Invariantes del sistema

Reglas duras que cualquier cambio debe conservar (o cambiar a propósito, diciéndolo en su `design.md`). Para cada una: dónde se hace cumplir y qué prueba la verifica. "Sin prueba" = hueco a cubrir.

Rutas de prueba: `apps/<app>/tests.py`. Correr con `python manage.py test apps`.

## Reservas y agenda

### I-1 · No doble reserva de un barbero

- **BD**: `UniqueConstraint(barber, date, time)` con `status IN (pending, confirmed)` (`apps/bookings/models.py:65-71`). Solo atrapa la misma hora de inicio.
- **Rango**: `check_booking_conflict` revisa cruces reales con `occupied_minutes` (`apps/bookings/validators.py:176-191`).
- **Serialización**: creación pública y walk-in hacen el chequeo final dentro de `transaction.atomic()` con `select_for_update()` sobre el `Barber` (`apps/bookings/views.py:199-218`); reagendar igual (`:937-964`).
- **Sin candado**: el `PATCH` de reserva (`apps/bookings/views.py:806-815`) y el servicio manual (`apps/users/views.py:728-746`) revisan el rango pero no bloquean la fila del barbero; ahí la única red es la restricción de BD.
- `Booking.clean()` (`apps/bookings/models.py:73-124`) **no participa**: ninguna ruta de la app la llama (`CLAUDE.md` dice lo contrario, `P-B10`).
- Pruebas: sin prueba directa de cruce por rango ni de la restricción. Indirectas: `PrimeroLibreTests` (`apps/bookings/tests.py:404`).

### I-2 · El precio de la reserva lo pone el servidor; el público nunca es walk-in ni fuerza

- `price=service.price` al guardar (`apps/bookings/views.py:226-231`); `price` no está en `BookingCreateSerializer` (`apps/bookings/serializers.py:12-19`).
- `is_walk_in` lo decide el endpoint (`apps/bookings/views.py:130-131`); `/api/bookings/` siempre `is_walk_in=False`, sin `force` (`:275-285`).
- Pruebas: `BookingBlockTests.test_publico_no_puede_mandar_walkin_ni_force` (`apps/bookings/tests.py:74`). Precio: sin prueba.

### I-3 · Un barbero solo registra walk-in a su nombre

- `apps/bookings/views.py:303-320`: otro `barber_id` → 403; vacío/`any` → él mismo; sin perfil de barbero → 403. El modal solo lo muestra a él (`_walkin_context`, `apps/users/views.py:169-184`).
- Pruebas: `BookingBlockTests` `test_barbero_no_le_asigna_walkin_a_otro_barbero`, `test_barbero_walkin_para_si_mismo`, `test_barbero_con_cualquiera_queda_a_su_nombre`, `test_barbero_sin_perfil_de_barbero_no_registra_walkin`, `test_administradores_asignan_walkin_a_cualquier_barbero`, `test_modal_walkin_del_barbero_solo_muestra_su_nombre` (`apps/bookings/tests.py:144-201`).

### I-4 · Una reserva web cabe en la ventana del barbero, que nunca se amplía

- `booking_window = day_window ∩ franja del local` (`apps/barbers/models.py:151-185`); `day_window` = horario semanal (festivo → domingo) ∩ `BarberWorkHours`; con `only_custom_hours` y sin franja → no atiende (`:113-149`).
- Se aplica en `_slot_problem` (`apps/bookings/views.py:100-107`), reagendar (`:912-916`) y disponibilidad pública (`apps/barbers/views.py:116`). Exentos: walk-in. No la revisan: `PATCH` de reserva ni servicio manual (`P-M5`).
- Pruebas: `WorkHoursTests` (`apps/bookings/tests.py:275`), `PrimeroLibreTests.test_horario_especial_del_local_no_abre_a_quien_descansa` y `test_horario_especial_recorta_pero_no_amplia` (`:478, 493`), `CustomHoursModeTests` (`apps/barbers/tests.py:29`).

### I-5 · Un bloqueo de inactividad no lo pisa el público ni "el primero libre"

- Público: 409 (`apps/bookings/views.py:214-216`); "cualquiera": el bloqueado no es candidato (`:177-178`). Walk-in con barbero elegido y servicio manual: solo con confirmación (`force`) y dejando nota (`:204-213, 233-241`; `apps/users/views.py:735-760`). Reactivar una cancelada sobre un bloqueo se rechaza (`apps/bookings/views.py:796-815`).
- Pruebas: `BookingBlockTests` `test_publico_no_reserva_sobre_bloqueo`, `test_cualquier_barbero_no_asigna_al_bloqueado`, `test_walkin_del_personal_puede_forzar_con_confirmacion`, `test_reactivar_cancelada_sobre_bloqueo_se_rechaza`; `PrimeroLibreTests.test_nunca_asigna_al_bloqueado_aunque_tenga_menos_citas`.

### I-6 · Frank ocupa 120 minutos por cita

- `effective_duration_minutes` / `occupied_minutes` (`apps/barbers/models.py:277-300`); `seed.py:629-645` normaliza sus citas activas. Frank se reconoce por el nombre (`P-M2`).
- Pruebas: `BookingBlockTests.test_bloqueo_parcial_cuenta_las_2h_de_frank` (`apps/bookings/tests.py:93`), `PrimeroLibreTests.test_la_respuesta_trae_la_duracion_real_para_el_calendario` (`:443`), `UnaSolaSedeTests.test_frank_se_reconoce_por_el_nombre` (`:541`).

### I-7 · El cliente cancela solo con ≥ 2 horas de anticipación

- `Booking.can_cancel` (`apps/bookings/models.py:139-151`), usado en `apps/bookings/views.py:344-345` y en "Tu reserva".
- Pruebas: sin prueba.

## Ventas y comisiones

### I-8 · `Sale.save()` recalcula `final_price` y `total_paid`

- `final = base + agregado − descuento`; `total = final + propina` (`apps/cashflow/models.py:126-129`). No se escriben a mano.
- Pruebas: indirectas (todas las de caja crean ventas). Sin prueba unitaria.

### I-9 · `Commission.save()` recalcula base, comisión y total

- Según `discount_assumed_by` (`apps/cashflow/models.py:176-191`).
- **Excepción deliberada**: servicio con materiales separados y recálculo de pendientes escriben con `.update()` para conservar la base ajustada (`apps/cashflow/services.py:1324-1331, 287-292`). Llamar `save()` sobre esas comisiones las infla (lo hacía el comando `fix_frank_history`, retirado por `P-A2`; ver `P-M7`).
- Pruebas: sin prueba unitaria; ninguna cubre el caso con materiales.

### I-10 · La venta de un barbero nace pendiente; solo operativo y socios la aprueban o rechazan

- `apps/cashflow/services.py:1276-1281`; aprobar/rechazar con `IsOperationalAdminOrAbove` (`apps/cashflow/views.py:1219-1249`). Rechazar es atómico: cita a `pending`, inventario devuelto una sola vez, egreso de materiales borrado, venta borrada (`:1262-1338`).
- Pruebas: sin prueba directa (los estados aparecen en `BarberStatsTests` y `TarjetaDeSellosTests`).

### I-11 · Una venta por cita, y nunca sobre una cita completada o cancelada

- `Sale.booking` 1:1 (`apps/cashflow/models.py:48-51`); `process_checkout` rechaza `completed`/`cancelled` (`apps/cashflow/services.py:1263-1267`).
- Pruebas: sin prueba.

### I-12 · Un barbero solo cobra sus propias citas

- `apps/cashflow/views.py:66-77` (403). Consumibles igual (`apps/inventory/views.py:310-317`).
- Pruebas: sin prueba.

## Caja

### I-13 · Σ salidas listadas = salidas de la caja

`Σ compute_outflows(source=X).amount == compute_cash_box()[f'{X}_out']` para efectivo y transferencia (`apps/cashflow/services.py:545-592` y `:633-823`). Toda forma nueva de sacar plata va en las dos.

- Pruebas: `ConciliacionCajaTests.test_las_salidas_igualan_las_de_la_caja`, `test_el_detalle_de_la_caja_suma_lo_mismo_que_el_total`, `test_la_pantalla_de_salidas_muestra_el_mismo_total` (`apps/cashflow/tests.py:363-401`).

### I-14 · El saldo de Frank se deriva, nunca se guarda

- `saldo = Σ ganado aprobado − Σ vales − Σ pagos` desde `ledger_reset_at`; sugerido en `[0, saldo]` con ventana de 30 días (`apps/cashflow/services.py:372-446`). `Commission.is_paid` para Frank = "procesada por un cierre".
- Pruebas: sin prueba directa del ledger.

### I-15 · Un cierre por jornada; la jornada termina a las 5 a. m.

- `DailyClose.date` único (`apps/cashflow/models.py:548`); `business_date` (`apps/cashflow/services.py:140-151`); `already_closed` siempre bloquea (`:174-186`) y se re-chequea dentro de la transacción (`apps/cashflow/views.py:217-222`).
- Pruebas: sin prueba directa.

### I-16 · Frank no se liquida por "Liquidar"; su pago de cierre y su egreso no se borran sueltos

- `apps/cashflow/views.py:1881-1885` (liquidar), `:1985-1990` (borrar pago), `:919-954` (borrar egreso); el camino es borrar el cierre (`:586-641`).
- Pruebas: `BarberPaymentTests.test_el_pago_de_un_cierre_no_se_borra_por_aqui` (`apps/cashflow/tests.py:208`), `ConciliacionCajaTests.test_el_egreso_del_pago_diario_no_se_puede_borrar_suelto` (`:531`), `RegresionesDeLaRevisionTests.test_borrar_un_cierre_no_elimina_un_bono_registrado_a_mano` (`:813`).

### I-17 · Un vale no se registra como egreso; las descripciones del sistema no se escriben a mano

- `looks_like_advance` (`apps/cashflow/services.py:42-45, 126-133`); patrones "Pago Diario: Franko" y "(venta #" reservados (`apps/cashflow/views.py:859-867, 1017-1021`).
- Pruebas: `ConciliacionCajaTests.test_un_egreso_que_parece_vale_se_rechaza`, `test_un_egreso_normal_no_se_confunde_con_un_vale` (`:441, 453`); `CategoriasDeEgresoTests.test_nadie_puede_escribir_a_mano_la_descripcion_del_sistema` (`:648`); `RegresionesDeLaRevisionTests.test_se_puede_editar_un_egreso_que_ya_traia_la_palabra_vale` (`:853`).

### I-18 · Lo que no pasó por la caja no la toca

- Egresos `payment_source='none'` y vales históricos sin fuente quedan fuera (`apps/cashflow/services.py:545-567`; `compute_outflows`). `none` solo lo registra un socio (`apps/cashflow/views.py:890`).
- Pruebas: `ConciliacionCajaTests.test_los_materiales_en_efectivo_restan_de_la_caja`, `test_los_materiales_que_no_pasaron_por_caja_no_restan` (`:422, 430`).

### I-19 · Liquidar paga el neto del período, nunca negativo, con fuente, y enlaza lo que cubrió

- `apps/cashflow/views.py:1886-1940`; borrar la liquidación revierte exactamente eso (`:1963-2028`).
- Pruebas: `BarberPaymentTests.test_liquidar_deja_constancia_del_pago`, `test_superadmin_borra_el_pago_y_revierte_lo_que_cubrio`, `test_borrar_un_pago_no_toca_liquidaciones_anteriores` (`:75, 151, 173`); `ConciliacionCajaTests.test_liquidar_por_transferencia_sale_de_la_caja_correcta`, `test_liquidar_sin_indicar_la_fuente_falla` (`:467, 551`).

### I-20 · Solo se deshace el último corte de caja, y nunca el punto de partida

- `preview_cash_cut_revert` (`apps/cashflow/services.py:1073, 1081`) y re-chequeo en `revert_cash_cut` (`:1195`).
- Pruebas: `ConciliacionCajaTests.test_un_corte_arranca_el_periodo_de_cero` (`:402`) cubre el corte; el deshacer no tiene prueba.

## ROI, sellos, analítica

### I-21 · El ROI excluye del gasto operativo solo el "Pago Diario: Franko"

- `apps/roi/services.py:131-134` con `Expense.OPERATIONAL_TYPES` (`apps/cashflow/models.py:371-372`). Un tipo de egreso nuevo que no esté ahí ni sea `fixed` desaparece del ROI.
- Pruebas: `CategoriasDeEgresoTests.test_el_roi_cuenta_materiales_y_no_duplica_el_pago_a_frank`, `test_un_bono_a_un_barbero_si_pesa_en_el_roi` (`apps/cashflow/tests.py:609, 629`).

### I-22 · Un sello solo cuenta con venta aprobada, con cita, desde el precio mínimo y no gratis

- `apps/clients/loyalty.py:44-60`; los sellos se recalculan, nunca se guardan.
- Pruebas: `TarjetaDeSellosTests.test_solo_suma_la_venta_aprobada_en_caja`, `test_suman_servicios_desde_30000_y_el_gratis_no` (`apps/clients/tests.py:60, 68`) y el resto de la clase.

### I-23 · El barbero solo ve lo que gana

- `include_sales_amounts=is_admin` en `stats/barber/` (`apps/analytics/views.py:270-273`); 403 en `stats/revenue/` y `stats/services/` (`:28-31, 61-62`).
- Pruebas: `BarberStatsTests.test_el_barbero_solo_recibe_lo_que_gana`, `test_el_admin_si_ve_lo_vendido` (`apps/analytics/tests.py:83, 105`).

### I-24 · Estadísticas del barbero por día del servicio; caja y cierre por fecha de cobro

- `apps/analytics/barber_stats.py:1-43` vs `compute_cash_box` (`created_at`, `apps/cashflow/services.py:520-526`).
- Pruebas: `BarberStatsTests.test_cuenta_el_dia_del_servicio_y_separa_vendido_de_ganado`, `test_dashboard_del_barbero_usa_el_dia_del_servicio` (`apps/analytics/tests.py:55, 118`).

## Cuentas, arranque e infraestructura

### I-25 · Exactamente dos socios activos al 50 %

- `seed.py:719-751` en cada arranque. Pruebas: sin prueba.

### I-26 · Borrar un barbero solo da de baja cuentas que son solo de barbero

- `apps/barbers/accounts.py:19-49`, `apps/barbers/views.py:266-275`.
- Pruebas: `CuentasDeBarberoTests` (`apps/barbers/tests.py:132`).

### I-27 · La comisión de Frank es 50 %

- `seed.py:455-465`; el checkout toma `Barber.commission_percentage` (`apps/cashflow/views.py:98-104`). Pruebas: sin prueba.

### I-28 · Correos después del commit; cada aviso programado sale una vez aunque haya dos workers

- Hilo de correos fuera del `atomic` (`apps/bookings/views.py:244-264`); recordatorio con reclamo atómico (`apps/bookings/scheduler.py:145-159`); `CashflowAlertLog` único (`apps/cashflow/models.py:534-536`); `close_alert_sent`.
- Pruebas: ninguna, por convención (no se prueba el scheduler en proceso).

### I-29 · WhiteNoise ≥ 6.8

- `requirements.txt:8` (6.12.0). Prueba: `VideoPorPartesNoCierraLaConexionTests` (`apps/analytics/tests.py:128`).

### I-30 · El teléfono del cliente lo ve todo el personal

- `BookingAdminSerializer` no lo oculta (`apps/bookings/serializers.py:43-45`). Prueba: `BookingBlockTests.test_barbero_ve_el_telefono_de_sus_clientes` (`apps/bookings/tests.py:235`).

### I-31 · Un barbero solo recibe los servicios que presta, por cualquier camino (spec 007)

- Lista "Servicios que presta" = `Barber.specialties`; vacía = presta todos; solo cuentan los servicios activos (los de "Servicio manual" nacen inactivos y no los limita). El exclusivo (spec 002) manda primero.
- Una sola función: `service_barber_problem()` (`apps/bookings/validators.py`). La usan `_create_booking` (reserva web y walk-in), "El primero libre" (filtra candidatos con `barber_offers`), `admin_manual_service_view` (`apps/users/views.py`) y el `PATCH` de la cita (solo si cambia barbero o servicio).
- Pruebas: `ServiciosPorBarberoReservaTests` (`apps/bookings/tests.py`), `ServiciosQuePrestaTests` (`apps/barbers/tests.py`).

### I-32 · `/reservar/` muestra a todos los barberos disponibles; el orden nunca oculta a nadie (spec 007)

- `booking_ranking()` (`apps/barbers/ranking.py`) lista todo `Barber` con `is_available=True` (incluido el independiente) y solo filtra por servicio cuando el cliente ya eligió uno. Sin horas en 14 días → al final con `proxima: null`. La respuesta pública no trae conteos de citas.
- Pruebas: `OrdenReservaTests` (`apps/barbers/tests.py`).
