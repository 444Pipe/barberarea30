# Dominio: barberos y horarios

## Modelos (`apps/barbers/models.py`)

### `Barber` (`:33-300`)

| Campo | Notas |
| --- | --- |
| `user` | 1:1 `CASCADE`, `related_name='barber_profile'` |
| `display_name` | Además de nombre visible, **identifica a Frank** (`is_frank`, `:272-275`). Ver `P-M2` |
| `specialties` | M2M con `Service` |
| `is_available` | Si es falso no sale en la web ni recibe reservas |
| `schedule` | JSON por día `{"start","end","last_start"?}`; `null` = descansa. Default L–V 10–20, sáb 9–21, dom 14–19 (`:81-91`) |
| `commission_percentage` | Default 40 (`:57-60`); Frank 50 lo fuerza `seed.py:455-465` |
| `ledger_reset_at` | Punto de partida del saldo (solo se cuentan comisiones/vales/pagos posteriores) |
| `only_custom_hours` | "Horario a elección": sin franja abierta, no atiende (`:68-71`). Solo se cambia por `/work-hours/mode/` |
| `display_order`, `color_tag`, `rating`, `total_cuts` | Presentación; `rating` lo actualizan las reseñas |

Métodos clave:

- `_base_day_window` (`:187-213`): horario semanal; un **festivo colombiano** usa el horario del domingo (`apps/bookings/holidays.py`).
- `day_window` (`:113-149`): base ∩ `BarberWorkHours` vigente (gana el más reciente). Con `only_custom_hours` y sin franja → `None`.
- `booking_window` (`:151-185`): `day_window` ∩ horario especial del local (`BlockedDate` con horas). Local cerrado → `None`. Nunca amplía.
- `window_violation` (`:215-270`): mensaje si la cita no cabe. Con `last_start` (domingo/festivo: 18:30) el límite es la hora de inicio; sin él, el servicio debe terminar antes del cierre.
- `effective_duration_minutes` / `occupied_minutes` (`:277-300`): Frank = 120 siempre.

`SUNDAY_SCHEDULE = 14:00–19:00, última 18:30` (`:22`), impuesto a **todos** los barberos en cada arranque por `seed.py:606-627` (`P-A4`). El inicio público dice otra cosa (`P-M4`).

### `BarberWorkHours` (`:303-338`)

"Del X al Y trabaja de H1 a H2", con días de semana opcionales (0 = lunes). Recorta la ventana; nunca la amplía.

### `BarberUnavailability` (`:341-361`)

Bloqueo de inactividad: una fila por día con rango de horas. No impide citas existentes; el público y "cualquiera" no lo pisan; walk-in y servicio manual pueden forzarlo con confirmación.

### `GalleryImage`, `Reel` (`:364-409`)

Trabajos en foto y video. `Reel.video` usa `RawMediaCloudinaryStorage` (`:386-390`).

## Flujos

- **Alta/edición/baja de barbero**: ver [usuarios-y-roles.md](usuarios-y-roles.md#cuentas-de-barbero-appsbarbersaccountspy). Sin tope de barberos (`apps/barbers/serializers.py:50`). La baja borra el `Barber` y arrastra en cascada `Commission`, `BarberAdvance`, `BarberPayment`, `BarberWorkHours`, `BarberUnavailability`; las reservas y ventas quedan con `barber=NULL` (`P-A1`).
- **Bloqueos**: individual o por lote, borrado por lote, y reporte de **conflictos** (citas activas que quedaron dentro de un bloqueo o fuera de un horario de trabajo) (`apps/barbers/views.py:340-695`).
- **Horario de trabajo y modo a elección**: `apps/barbers/views.py:709-811`. En el panel se manejan desde la pestaña Horario del modal de Barberos; el enlace "Mi horario" de la agenda solo aparece a quien es `is_admin` (`apps/bookings/views.py:630`, `templates/admin/barber_agenda.html:216-223`): un barbero puro no abre sus franjas (`P-B13`).
- **Bloquear un rango por consola**: `python manage.py block_barber_range --barber frank --from … --to … --replace [--apply]` (`apps/barbers/management/commands/block_barber_range.py`): bloqueo de día completo; no cancela citas, las lista.
- **Disponibilidad pública**: `GET /api/barbers/<id>/availability/` (`apps/barbers/views.py:64-230`): slots de 30 min dentro de `booking_window`, ocupados por citas `pending/confirmed` y bloqueos, horas pasadas de hoy no disponibles.
- **Páginas viejas `/barbero/`** (`apps/barbers/views.py:896-995`, plantillas `templates/barberos/`): dashboard, reservas generales, pagos/vales, finalizar cita. Conviven con la agenda nueva del panel.

## Endpoints

| Ruta | Permiso |
| --- | --- |
| `GET /api/barbers/`, `/barberos-nativos/`, `/gallery/`, `/reels/` | público |
| `GET /api/barbers/<id>/availability/` | público |
| `GET/POST /api/admin/barbers/`, `GET/PUT/PATCH/DELETE /api/admin/barbers/<id>/` | lectura `is_admin`; escritura superadmin + admin |
| `GET /api/admin/barbers/<id>/stats/` | `IsAdminOrAbove` |
| `/api/admin/barbers/<id>/unavailability/…` (lista, lote, borrar, conflictos) | `IsAdminOrAbove` |
| `/api/admin/barbers/<id>/work-hours/…` (lista, modo, borrar) | `IsAdminOrAbove` |
| `/api/admin/gallery/…`, `/api/admin/reels/…` | `IsAdminOrAbove` (las páginas del panel las ve cualquier staff, `P-B15`) |

## Invariantes

- La ventana de reserva nunca es más amplia que el horario propio del barbero (I-4).
- Frank ocupa 120 min (I-6).
- Con `only_custom_hours` y sin franja, no se atiende (`day_window` → `None`).

## Pruebas

- `CustomHoursModeTests` (`apps/barbers/tests.py:29`): modo a elección, interruptor, migración de Cristian.
- `BlockBarberRangeTests` (`apps/barbers/tests.py:96`).
- `CuentasDeBarberoTests` (`apps/barbers/tests.py:132`).
- `WorkHoursTests`, `PrimeroLibreTests` (`apps/bookings/tests.py:275, 404`): ventana recortada, horario especial del local.

## Huecos de prueba

- Festivo → horario dominical y `last_start` 18:30: sin prueba directa.
- `seed.py` y el horario dominical forzado.
- Efecto en caja de borrar un barbero.
- Permisos de galería/reels (SEC-07 de la auditoría) sin prueba.
