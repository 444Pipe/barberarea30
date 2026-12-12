# Dominio: reservas y disponibilidad

## Modelos (`apps/bookings/models.py`)

### `Booking` (`:10-151`)

| Campo | Notas |
| --- | --- |
| `client_name`, `client_phone`, `client_email` | Solo nombre obligatorio en el modelo; la página pública exige nombre y WhatsApp |
| `is_walk_in` | Lo decide el endpoint, nunca el cliente (`apps/bookings/views.py:130-131`) |
| `privacy_accepted`, `marketing_opt_in` | Habeas Data obligatorio salvo walk-in; promociones opcional (`:24-30`) |
| `barber` | FK `SET_NULL` |
| `service` | FK `SET_NULL` |
| `date`, `time`, `duration_minutes` | Duración efectiva: la del servicio, o 120 si es Frank (`Barber.effective_duration_minutes`) |
| `status` | `pending`, `confirmed`, `completed`, `cancelled` |
| `price` | Lo fija el servidor desde `Service.price`; tras el checkout pasa a `Sale.final_price` |
| `manual_labor_cost`, `manual_materials_cost` | Servicio manual (ver [servicios.md](servicios.md)) |
| `reminder_sent`, `survey_sent`, `close_alert_sent` | Banderas de correos y alertas |
| `completed_at` | Lo pone el checkout |

- Restricción en BD: `UniqueConstraint(barber, date, time)` con `status IN (pending, confirmed)` (`:65-71`).
- `clean()` (`:73-124`) revisa cruce por rango y bloqueos, pero **ninguna ruta de la app lo llama** (no hay `full_clean()` en `apps/`); solo lo ejecutarían los formularios del admin de Django. Ver `P-M5`.
- `can_cancel` (`:139-151`): no completada ni cancelada, y faltan ≥ 2 h.
- `phone_digits` (`:126-134`): dígitos con `57` para enlaces `tel:`/`wa.me`.

### Otros

- `Review` (`:154-179`): 1:1 con la reserva, `barber_rating` y `shop_rating` 1–5 (se recortan en la vista, `apps/bookings/views.py:382-389`), `is_public` automático si ambas ≥ 4. Actualiza `Barber.rating` con el promedio.
- `BlockedDate` (`:182-199`): un día del local cerrado (sin horas) o con horario especial (`start_time`/`end_time`). `date` único.
- `Suggestion` (`:202-216`): buzón público.

## Validación de disponibilidad (`apps/bookings/validators.py`)

- `check_booking_conflict` (`:113-193`): en orden, (1) `BlockedDate` (cerrado o fuera de la franja del local), (2) bloqueo de inactividad del barbero (opcional), (3) cruce por rango con citas activas del mismo barbero. Usa `occupied_minutes` (Frank = 120 siempre).
- `unavailability_conflict` (`:41-67`): cruce real con `BarberUnavailability`.
- `parse_booking_date/time` (`:37-38`): si no se puede leer, la vista responde 400 (antes se saltaban los chequeos).
- `bookings_in_unavailability` (`:70-110`): auditoría de citas activas dentro de bloqueos (comando `find_bookings_in_blocks`).

## Flujos

### Crear reserva: `_create_booking` (`apps/bookings/views.py:115-272`)

Compartido por el público y el walk-in:

1. Habeas Data (salvo walk-in) → servicio activo → no "a consulta" → fecha/hora legibles (`:125-160`).
2. Barbero: específico (activo, y respetando `exclusive_barber`) o "el primero libre" (`:162-193`).
3. `transaction.atomic()` + `select_for_update()` sobre el `Barber` (`:199-200`) y **segundo** chequeo con `_slot_problem` (`:202-218`).
4. `BookingCreateSerializer` y `save(price=service.price, duration_minutes=efectiva)` (`:220-231`).
5. Correos en un hilo **después** del commit (`:244-264`).

`_slot_problem` (`:76-112`) es el chequeo único de la creación: `check_booking_conflict` sin bloqueos → horario del barbero recortado por el del local (`window_violation(window=booking_window(...))`, los walk-in están exentos) → bloqueo de inactividad. Devuelve `conflict` / `schedule` / `block`.

**No** se valida que la fecha no esté en el pasado (la página solo oculta las horas pasadas de hoy). Ver `P-B17`.

### "El primero libre" (`:162-184`)

Candidatos `is_available=True` (filtrados por `exclusive_barber`), se quedan los que pasan `_slot_problem`, gana el que tenga menos citas no canceladas ese día; empate por `(display_order, id)`. Nunca fuerza sobre un bloqueo.

### Walk-in (`:288-321`)

`POST /api/admin/bookings/walk-in/`, sesión + CSRF. Un barbero puro solo a su nombre: otro `barber_id` → 403; vacío o `any` → él mismo; sin perfil de barbero → 403. Admin, operativo y socios asignan a cualquiera. Si el único problema es un bloqueo de inactividad, responde 409 `requires_override` y con `force=true` agenda dejando nota de quién lo forzó (`:204-213, 233-241`). El horario del barbero no se valida para walk-in.

### Cambiar una reserva desde el panel

- `PATCH /api/admin/bookings/<id>/` (`:701-833`): barbero solo las suyas (y solo `notes`); cambiar estado es de socios y operativo; `completed` a mano solo socios; fecha/hora/cliente/servicio/precio solo socios y operativo; una completada solo la toca un socio. Si cambia la franja o se reactiva, revisa `check_booking_conflict` (sin `select_for_update` ni horario del barbero).
- `POST /api/admin/bookings/<id>/reschedule/` (`:841-990`): socios y operativo; valida horario del barbero (`booking_window`, `:912-916`), cruces y bloqueos con `select_for_update` (`:937-942`).
- `DELETE /api/admin/bookings/<id>/` (`:834-839`): solo socios; borra en cascada su `Sale` y `Commission` (`P-M6`). El borrado masivo está deshabilitado (`:1047-1051`).

### Cancelar (cliente)

- `POST /api/bookings/<token>/cancel/` (`:324-350`) y `POST /reserva/<token>/` con `action=cancel` (`:1087-…`). Token = `Signer` sobre el id (sin caducidad). Solo con ≥ 2 h. El segundo camino avisa al barbero por correo (`:1133-1135`); el primero no.

### Calificar

`POST /api/bookings/<token>/review/` (`:353-405`): solo citas `completed`, una por reserva. Reseñas públicas: `is_public` y `barber_rating >= 4` (`:426-455`).

### Agenda y listados

- `GET /api/admin/my-agenda/` (`:456-638`): agenda del barbero (o de cualquiera con `?barber=` si es admin, vía `resolve_target_barber`, `apps/barbers/access.py`). Devuelve `can_edit_hours = is_admin` (`:630`).
- `GET /api/admin/bookings/` (`:639-700`): barbero solo las suyas.
- `GET /api/admin/bookings/export/` (`:992-1045`): CSV, `IsAdminOrAbove`.

### Fechas bloqueadas del local

`/api/admin/blocked-dates/` (`IsAdminOrAbove`, `:1056-1083`) y `/api/blocked-dates/` público (`:54-73`). Un día con horario especial **recorta** a cada barbero, nunca lo amplía (`Barber.booking_window`, `apps/barbers/models.py:151-185`).

## Endpoints

| Ruta | Permiso |
| --- | --- |
| `POST /api/bookings/` | público, sin autenticación ni CSRF (`authentication_classes([])`) |
| `POST /api/bookings/<token>/cancel/`, `/review/` | público con token |
| `GET /api/blocked-dates/`, `GET /api/reviews/`, `POST /api/suggestions/` | público |
| `GET /api/barbers/<id>/availability/?date=&service_id=` | público (`apps/barbers/views.py:64-230`) |
| `POST /api/admin/bookings/walk-in/` | `IsBarberOrAbove` + reglas de arriba |
| `GET/PATCH/DELETE /api/admin/bookings/<id>/`, `POST …/reschedule/` | ver arriba |
| `GET /api/admin/bookings/`, `/my-agenda/` | `IsBarberOrAbove` |
| `GET /api/admin/bookings/export/`, `/blocked-dates/…` | `IsAdminOrAbove` |
| `DELETE /api/admin/reviews/<id>/` | `IsAdminOrAbove` |

## Invariantes

Ver [../invariantes.md](../invariantes.md) I-1 a I-6.

## Pruebas

- `BookingBlockTests` (`apps/bookings/tests.py:32`): público no reserva sobre bloqueo, no puede mandar walk-in/force, formatos raros = 400, 2 h de Frank, "cualquiera" no asigna al bloqueado, walk-in exige sesión y puede forzar, **walk-in del barbero solo a su nombre** (5 pruebas), reactivar cancelada sobre bloqueo se rechaza, teléfono visible al barbero, agenda.
- `WorkHoursTests` (`:275`): horario de trabajo recorta ventana, web y validación.
- `AgendaCortaTests` (`:341`): reserva solo con nombre y WhatsApp, casilla de promociones, Habeas Data, `/reservar/` y redirecciones de `/booking/`.
- `PrimeroLibreTests` (`:404`): reparto por carga, empate, canceladas no cuentan, nunca al bloqueado, horario especial del local no abre a quien descansa ni amplía.
- `UnaSolaSedeTests` (`:507`): sin tope de barberos, Frank por nombre, servicios sin cerrar, clientes, página vieja que manda `sede`.

## Huecos de prueba

- No hay prueba del cruce por rango entre dos citas normales ni de la `UniqueConstraint`; la carrera con `select_for_update` no es comprobable en SQLite.
- `PATCH` de reserva y `reschedule`: sin pruebas de horario, permisos por rol ni cruces.
- Cancelación por token (2 h), reseñas, fechas pasadas.
