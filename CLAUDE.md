# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project

Django 5.1 backend + server-rendered admin panel for **Área 30 Barber Club** (Restrepo - Meta). Public booking site in Spanish, role-based admin panel, REST API (DRF + SimpleJWT), and a financial back-office (sales, commissions, daily cash close, ROI for partners). Deployed on Railway with PostgreSQL + Cloudinary media + WhiteNoise static

Language of the domain, models, comments, and UI is **Spanish**. Keep new user-facing strings in Spanish; code identifiers can stay English. Currency is COP (stored as `DecimalField(decimal_places=0)`).

## Settings module gotcha (important)

[manage.py](manage.py) defaults `DJANGO_SETTINGS_MODULE` to **`config.settings.production`**, not `development`. The production module is tolerant — it falls back to `sqlite:///bookings.db` when `DATABASE_URL` is unset and turns `DEBUG=True` when local — so most commands "just work" without `DATABASE_URL`. But this means:

- Local SQLite for `manage.py` lives in `bookings.db`, **not** `db.sqlite3`. The latter is what `config.settings.development` uses.
- **IMPORTANTE — `bookings.db` es solo para pruebas locales.** Su contenido (reservas, ventas, usuarios) es data de prueba desechable, **no** datos reales de producción (producción corre en PostgreSQL vía `DATABASE_URL`). No trates sus filas como fuente de verdad y, salvo que se pida explícitamente, **no commitees** los cambios de `bookings.db` (migraciones aplicadas localmente o filas de prueba): es ruido local, no cambios de código.
- To force the dev settings (real `db.sqlite3`, permissive CORS): `DJANGO_SETTINGS_MODULE=config.settings.development python manage.py <cmd>`.
- [config/settings/build.py](config/settings/build.py) exists only for the Railway/Docker build phase (`collectstatic`) and uses in-memory SQLite + dummy email so the build doesn't need runtime secrets.

## Common commands

```powershell
# Local dev (uses production settings → bookings.db SQLite)
python manage.py runserver

# Explicit dev settings (uses db.sqlite3, CORS open, DEBUG=True)
$env:DJANGO_SETTINGS_MODULE = "config.settings.development"; python manage.py runserver

python manage.py migrate
python manage.py makemigrations <app>
python manage.py createsuperuser
python manage.py collectstatic --noinput

# Custom management commands
python manage.py createsoporte                 # ensures the "soporte" superuser (password from SOPORTE_PASSWORD)
python manage.py seed_services                 # syncs the 11 official services (apps/services/catalog.py; never overwrites prices)
python manage.py send_post_sale_surveys        # apps/bookings — manual trigger of the survey job
python manage.py reset_roi                     # apps/roi — wipe ROI snapshots
python manage.py audit_cash_box                # apps/cashflow — audita el cuadre de caja (solo lectura)
python manage.py convert_expense_to_advance --expense-id N --barber-id N --apply
python manage.py find_bookings_in_blocks [--barber frank]   # apps/bookings — citas activas dentro de bloqueos (solo lectura)
python manage.py merge_user_accounts --keep A --remove B [--apply]  # apps/users — une dos cuentas sin perder historial (nunca la de un independiente)
python manage.py crear_perfil_independiente --username cristian.barber --nombre-publico "cristian.barber" --misma-persona-que cristian.admin [--mover-portafolio]  # apps/independientes — lo corre soporte una vez

# Full idempotent seed run on every Railway boot (see Procfile)
python seed.py
```

Tests live inside the apps (e.g. `apps/bookings/tests.py`, `ConciliacionCajaTests` in cashflow). Run them with **`python manage.py test apps`** — always with the `apps` label: a bare `manage.py test` also discovers the `test_*.py` files at the repo root, which are one-off REPL-style smoke scripts (`test_api.py`, `test_adjust.py`, `test_err.py`, `test_upload.py`) that hit a live server, overwrite `t.html` and drop files in `media/inventory/`. Do not treat those as a regression suite. New tests go inside the relevant app.

There is no linter or formatter configured.

## Deploy (Railway)

[railpack.toml](railpack.toml) and [Procfile](Procfile) define the same start command (`railpack.toml` wins on Railway, `Procfile` is the fallback):

```
collectstatic → migrate → python seed.py → gunicorn
```

`seed.py` runs on **every** boot. It is intentionally idempotent and is also the project's self-healing layer:

- Re-creates the 11 official services (single list in [apps/services/catalog.py](apps/services/catalog.py), see "Catálogo oficial" below) and the two `PaymentMethod`s.
- Re-creates/updates the canonical superusers (`camilorf`, `cristian.admin`, `soporte_tecnico`) and the operational user `frank`. `juandavid.castro` is kept but deactivated (ex-socio; his cash cuts reference him with PROTECT, so never delete him).
- Forces `Partner` rows to exactly the two socios (Camilo + Cristian at 50/50). Cristian inherited Juan David's `Partner` row (same id, investments and history). Since oct-2026 `cristian.admin` is his **only** account: superadmin + socio + barber profile (the old `cristiang` barber login was merged into it with `python manage.py merge_user_accounts`; never delete a user that owns a `Barber` — it cascades commissions).
- Contains **schema-repair fallbacks** that use `connection.schema_editor()` to add tables/columns (e.g. `bookings_blockeddate`, `cashflow_sale.approval_status`) when a migration silently failed in production. If you add a new field that production-might-be-missing, follow this pattern rather than relying on `migrate` alone — Railway's migration history has been unreliable here in the past.

The URL [/init-soporte/](config/urls.py) is a one-shot web endpoint that runs `createsoporte` + `seed_services` from the browser — used to recover access if a deploy goes sideways.

**WhiteNoise ≥ 6.8 (no bajarla).** Con 6.7, cada vez que el video del inicio se servía por partes (`Range` → 206), el recolector de basura de Python disparaba más tarde `request_finished` en medio de otra petición, y con `CONN_MAX_AGE=0` Django le cerraba la conexión: `OperationalError: the connection is closed` en `/api/barbers/<id>/availability/`, `/api/barberos-nativos/` y el panel (abr–dic 2026). Prueba: `VideoPorPartesNoCierraLaConexionTests`. En psycopg 3, "the connection is closed" = la cerró el propio proceso; un corte del servidor dice "the connection is lost".

## Architecture

### Apps and their responsibilities

All apps live under [apps/](apps/) and are registered as `apps.<name>` in [INSTALLED_APPS](config/settings/base.py).

| App | Owns | Key models |
| --- | --- | --- |
| [users](apps/users/) | Auth, roles, the barbershop entity, **all admin panel HTML views** | `Barbershop`, `UserProfile` |
| [services](apps/services/) | The 11 official service offerings (`catalog.py`) | `Service` |
| [barbers](apps/barbers/) | Barber profiles, weekly schedules, gallery, reels | `Barber`, `BarberUnavailability`, `GalleryImage`, `Reel` |
| [bookings](apps/bookings/) | Reservations, reviews, blocked dates, suggestions, **email + scheduler** | `Booking`, `Review`, `BlockedDate`, `Suggestion` |
| [clients](apps/clients/) | Client master data (derived from bookings) | — |
| [cashflow](apps/cashflow/) | Checkout/sale confirmation, commissions, daily close, expenses, inventory sales | `Sale`, `Commission`, `Expense`, `DailyClose`, `InventorySale`, `PaymentMethod` |
| [inventory](apps/inventory/) | Stock items consumed by services / sold directly | `InventoryItem` |
| [roi](apps/roi/) | Partner investments + monthly ROI snapshots | `Partner`, `PartnerInvestment`, `MonthlyROISnapshot` |
| [analytics](apps/analytics/) | Stats endpoints + `CatchAllExceptionMiddleware` (returns JSON 500s) | — |

### URL layout ([config/urls.py](config/urls.py))

- `/` — public booking site (Spanish, server-rendered templates from [templates/public/](templates/public/)).
- `/barbero/` — barber-self-service pages.
- `/admin-panel/` — staff admin panel (server-rendered, all HTML views live in [apps/users/views.py](apps/users/views.py); templates in [templates/admin/](templates/admin/)). **Not** Django's built-in admin.
- `/admin-panel/roi/` — partner ROI dashboard.
- `/django-admin/` — Django's stock admin, kept as a fallback.
- `/api/` — public API (services, barbers, bookings create).
- `/api/admin/` — staff API, JWT-protected via role permissions.
- `/init-soporte/` — recovery endpoint, see Deploy section.

### Role model (critical for any feature touching the admin/API)

[UserProfile](apps/users/models.py) has four roles with **non-overlapping permission properties**:

```
superadmin         → Camilo, Cristian: prices, promos, fixed expenses, audit, staff mgmt
operational_admin  → Frank: confirm sales, tips, daily close, inventory
admin              → standard shop admin: client master data, basic ops
barber             → own agenda + pre-approved discounts only
```

Permission checks live in two places — always use them, do not reinvent:

1. Granular `@property` methods on `UserProfile` (`can_modify_prices`, `can_confirm_sales`, `can_do_daily_close`, `can_manage_inventory`, …). Use these inside views/templates.
2. DRF permission classes in [apps/users/permissions.py](apps/users/permissions.py): `IsSuperAdmin`, `IsOperationalAdminOrAbove`, `IsAdminOrAbove`, `IsBarberOrAbove`, `HasProfilePermission` (drives off a `required_permission` attr on the view). Use these on `APIView`/`ViewSet`s.

Note the asymmetry: `is_admin` returns True for `admin`, `operational_admin`, and `superadmin`. `is_admin_only` is the one that returns True **just** for plain admin. Don't mix them up.

### Una sola sede (dic-2026: Cumaral no se abrió)

En nov-2026 se armó una segunda sede (Cumaral: carta propia, tema "urbano", traslados de barberos entre sedes, citas "solo agenda" sin caja). La empresa confirmó en dic-2026 que **esa sede no se abrió** y se quitó todo: no hay `sede` en `Barber`, `Service` ni `Booking`, no existe `BarberTransfer`, ni `apps/barbers/sedes.py`, ni `tema_sede.css`, ni el botón "Atendida". `bookings 0013` solo limpia datos (borra citas de Cumaral sin venta y sus servicios; desactiva barberos de Cumaral salvo los trasladados a Restrepo) y `bookings 0014`, `services 0008` y `barbers 0019` quitan las columnas: van separadas porque en PostgreSQL borrar filas y hacer ALTER TABLE de la misma tabla en una sola migración falla ("pending trigger events"). `seed.py` quita las columnas a mano solo si su migración quedó registrada sin correr. Si algún día se abre otra sede, el diseño anterior está en los commits `2b4fbac`, `96dbaf9` y `fcf8b39`, pero no se puede revertir tal cual (esos commits también traen el rediseño del sitio público).

- **Cuenta de acceso del barbero** ([apps/barbers/accounts.py](apps/barbers/accounts.py), dic-2026): borrar un `Barber` no borra su `User`, y antes quedaba una cuenta huérfana que seguía entrando al panel sin agenda ("Tu usuario no tiene un perfil de barbero asociado") — pasó en producción con Saban al eliminarlo y volverlo a crear. Ahora eliminar un barbero **da de baja** su cuenta (inactiva, usuario liberado; nunca la de un socio/admin), y crear o editar un barbero con el usuario de una cuenta huérfana se la **enlaza** en vez de decir "ya está en uso". `seed.py` reconecta una vez la cuenta `saban30`. Pruebas: `CuentasDeBarberoTests`.
- **Sin tope de barberos** (dueño, 1-dic-2026; antes 8).

### Salidas de dinero: una sola lista

La plata sale por cuatro modelos distintos: `Expense`, `BarberAdvance` (vales),
`BarberPayment` (liquidaciones) y `CashMovement` (retiros/traslados). Antes cada
pantalla sumaba su propio subconjunto y los números no cuadraban.

[`compute_outflows()`](apps/cashflow/services.py) es ahora la **única** función
que arma esa lista. De ella cuelgan `compute_cash_box_detail()` y la pantalla
`/admin-panel/expenses/`. El invariante es:

```
Σ compute_outflows(source=X)  ==  compute_cash_box()[f'{X}_out']
```

Lo verifica `ConciliacionCajaTests`. Si agregas una forma nueva de sacar plata,
va en `compute_outflows` o los dos números dejan de cuadrar. Ver
[PLAN_CONCILIACION_CAJA.md](PLAN_CONCILIACION_CAJA.md) y, para el uso diario,
[GUIA_CAJA.md](GUIA_CAJA.md).

`Expense.payment_source` admite `'none'` (no salió de caja): se registra el costo
pero no descuenta del saldo. Los tipos `materials` y `barber_payment` los asigna
el sistema; el ROI excluye del gasto operativo **solo** el "Pago Diario: Franko"
automático, no la categoría entera.

### Tarjeta de sellos (prueba, nov-2026 — solo panel)

Página `/admin-panel/sellos/` ([loyalty.html](templates/admin/loyalty.html)), API `/api/admin/loyalty/…` ([views_loyalty.py](apps/clients/views_loyalty.py)), cálculo en [apps/clients/loyalty.py](apps/clients/loyalty.py). **El cliente todavía no ve nada** (decisión del dueño): no la conectes al sitio público ni a `/reservar/` sin que lo pida.

- Regla del dueño: un sello cuenta **solo cuando la venta queda aprobada en caja** (`Sale.approval_status='approved'`). Reservar, cancelar, no venir, venta pendiente o rechazada: no suma.
- Los sellos **no se guardan**: se recalculan desde las ventas aprobadas (con cita, `base_price >= min_service_price`, `final_price > 0` → el servicio de premio cobrado en $0 no suma). Solo se guardan las reglas (`LoyaltySettings`, una fila) y los canjes (`LoyaltyRedemption`, que gastan los sellos vigentes más antiguos).
- La tarjeta es por celular normalizado (`phone_key`: solo dígitos, sin el 57).
- Reglas por defecto: 10 sellos, desde $30.000, vencen a los 6 meses, premio sin definir. Las cambian los socios (`can_manage_promotions`) desde la misma página; canjea quien confirma ventas (`can_confirm_sales`); deshacer un canje es solo de socios. Pruebas: `TarjetaDeSellosTests`.

### Booking integrity

[Booking](apps/bookings/models.py) enforces no-double-booking in two layers — both matter:

1. DB-level `UniqueConstraint(barber, date, time)` filtered to `status IN (pending, confirmed)`.
2. Model `clean()` checks **time-range overlap** using `duration_minutes`, since the unique constraint only catches exact start-time collisions.

If you bypass the constraint (e.g. `update()` instead of `save()`), you also bypass the overlap check. Prefer the serializer path.

Bloqueos de inactividad (`BarberUnavailability`, una fila por día): toda creación pasa por `_slot_problem()` en [apps/bookings/views.py](apps/bookings/views.py), que usa los helpers de [validators.py](apps/bookings/validators.py). Si la fecha/hora no se puede parsear se responde 400 — nunca seguir sin chequear. El público (`/api/bookings/`) jamás es walk-in ni fuerza; el walk-in del panel va por `/api/admin/bookings/walk-in/` (sesión + CSRF) y puede forzar con confirmación. **Un barbero solo registra walk-in a su nombre** (dic-2026): el servidor rechaza con 403 otro `barber_id` y convierte "cualquiera" en él mismo; el modal le muestra solo su nombre (`_walkin_context` en [apps/users/views.py](apps/users/views.py)). Admin, operativo y socios asignan a cualquiera. Para auditar producción: `python manage.py find_bookings_in_blocks [--barber frank]`.

Además del bloqueo existe el **horario de trabajo** (`BarberWorkHours`): "del X al Y trabaja de H1 a H2". Recorta la ventana en `Barber.day_window` (source=`custom`), así que la web, la validación y la agenda lo respetan solas. Nunca amplía el horario semanal. Con `Barber.only_custom_hours` ("horario a elección", Cristian desde oct-2026) el barbero NO atiende ningún día salvo las franjas que abra; se activa en la pestaña Horario del modal de Barberos y desde "Mi horario" en su agenda.

Un día con **horario especial del local** (`BlockedDate` con horas) **recorta** el horario de cada barbero, nunca lo amplía: `Barber.booking_window(fecha)` = su `day_window` ∩ la franja del local. La usan la disponibilidad pública, `_slot_problem` y el cambio de hora de una cita; antes esos días se usaba solo la franja del local y aparecían libres (y se asignaban) barberos que descansan o están en "horario a elección". `window_violation` sin `window=` sigue usando el horario propio (lo necesitan los avisos de choque del horario de trabajo).

**"El primero libre"** (`barber_id: "any"`, nov-2026): entre los barberos sin cruces, dentro de su horario y sin bloqueo, se asigna el que tenga **menos citas ese día** (no canceladas); empate → `display_order`, `id`. Antes se llevaba todo el primero de la lista (Franko). Pruebas: `PrimeroLibreTests`.

Para dejar a un barbero sin reservas web en un rango: `python manage.py block_barber_range --barber frank --from AAAA-MM-DD --to AAAA-MM-DD --replace [--apply]` (bloqueo de día completo; no cancela citas, las lista).

**Estadísticas del barbero** ([apps/analytics/barber_stats.py](apps/analytics/barber_stats.py), página `/admin-panel/mis-estadisticas/`, API `/api/admin/stats/barber/`): una venta cuenta el **día del servicio** (`Booking.date`), no el del cobro (`Sale.created_at`); "Vendido" = `final_price`, "Ganado" = `Commission.total_earnings`. El dashboard del barbero usa la misma función. Caja/Cierre siguen por fecha de cobro — no mezclar las dos vistas. **El barbero solo ve lo que gana**: para él el servidor quita todo monto de venta (`include_sales_amounts=False`, `show_sold`), la agenda le muestra "Ganas" en vez del precio y `/stats/revenue/` y `/stats/services/` le responden 403. Admin, operativo y socios sí ven lo vendido.

El teléfono del cliente lo ve **todo** el personal del panel (barberos incluidos, decisión del dueño oct-2026). En JS usa `window.phoneLinks()` de `base_admin.html`; en plantillas server-side, `Booking.phone_digits`.

Statuses recently changed: manual-service bookings are now created as **`confirmed`** (not `completed`) so they remain manageable. See commit `6770249`.

### Catálogo oficial, Keratina y Color (dic-2026, spec 002)

- **Una sola lista:** `CANONICAL_SERVICES` en [apps/services/catalog.py](apps/services/catalog.py) (13 servicios: Hidratación y Peinado para eventos llegaron con la spec 007). `seed.py` y `seed_services` llaman a `sync_canonical_services()`; antes había dos copias a mano. Lo que no está en la lista queda **inactivo** (no se borra), también lo creado desde Configuración: el panel lo advierte. Nombre, duración, descripción y banderas se reponen en cada arranque; **el precio no**: el de un servicio que ya existe lo manejan los socios desde el panel (`seed_services` ya no pisa precios).
- **Keratina y Color van "a consulta"** (Juan, 11-dic-2026): la web no los reserva, abre WhatsApp (Keratina en crema neutro, Color en verde). Se agendan desde **"Servicio manual"** escribiendo "Keratina" o "Color"; el formulario los sugiere, fija la duración y avisa de las reglas. **Solo Frank** los hace (`Service.exclusive_barber`, que el catálogo asigna solo si está vacío): el servidor rechaza otro barbero por cualquier camino (`exclusive_barber_problem` en [validators.py](apps/bookings/validators.py)) y el walk-in oculta los exclusivos de otro barbero.
- **Keratina dura 240 minutos y tiene que terminar antes del cierre** (`Service.ends_before_close`): `Barber.window_for_service()` le quita la "última cita" y `closing_problem()` rechaza la que se pase de `Barber.closing_time()`. El domingo y festivo (cierre 7 p. m.) su último inicio es 3:00 p. m.; los demás servicios siguen con la última cita a las 6:30 p. m.
- **Frank: `max(120, duración)`** en `effective_duration_minutes` y `occupied_minutes`: mínimo 2 h, pero un servicio más largo (Keratina) dura lo que dura. Un barbero puede tener tiempos propios (`Barber.service_durations` por slug y `slot_minutes`, spec 011: Cristian independiente, Silver 40 y turnos cada 40).
- La migración `services 0010` crea Keratina si falta y la excepción de Frank al 60 % en Keratina una sola vez (en el despliegue `migrate` corre antes de `seed.py`, así que `barbers 0021` no la encontraba). Pruebas: `CatalogoOficialTests`, `MigracionKeratinaTests`, `KeratinaTests`, `SoloFrankTests`, `DuracionFrankTests`.

### Reserva pública: página `/reservar/` en una sola pantalla (nov-2026)

El asistente de 4 pasos de `/booking/` ya no existe. La reserva es una **página propia** (no un modal, decisión del dueño nov-2026): [reservar.html](templates/public/reservar.html) + [reserva.js](static/js/reserva.js) + [reserva.css](static/css/reserva.css). En computador, formulario a la izquierda y tarjeta "Tu reserva" fija a la derecha; en celular, una columna con barra fija abajo. `/reservar/?servicio=<id|slug>&barbero=<id>` es el enlace directo para Google / Instagram / WhatsApp; `/booking/` (y `/booking`, `/booking.html`) redirige a `/reservar/` conservando los parámetros, y el `#slug` de los enlaces viejos también elige el servicio.

- **Guiada en tres pasos que se abren solos** (nov-2026): 1 Servicio → 2 Día y hora (¿con quién? opcional, día, hora) → 3 Tus datos. `reserva.js` (`setStep`) pone `.is-active` / `.is-done` / `.is-locked` en cada `section.rsv-step` y en el indicador de avance `#rsv-prog`; el paso que aún no toca queda plegado (`inert`) y al resolver uno la página baja al siguiente. Sigue siendo una sola pantalla, no un asistente con "Siguiente".
- Tras elegir servicio se consultan en segundo plano los primeros 10 días (`prefetchDays`, uno a la vez) para marcar "Lleno" los que no tienen cupo.
- Mismo **estilo sobrio** del inicio (dorado plano, sin doble marco, sombras ni grano): `reserva.css` redefine `--a30-foil` en `.rsv-page-body`.
- **En celular los barberos son tarjetas que se deslizan hacia la derecha** (pedido nov-2026): foto arriba y nombre abajo, angostas para que se vean tres y media — la que asoma indica que hay más. Además el borde de la fila se difumina del lado donde queda contenido (`.can-left` / `.can-right`, las pone `syncRow` en `reserva.js`; también en la fila de días) y sale el aviso "Desliza para ver los N barberos" hasta el primer deslizamiento. En computador siguen como fichas en varias filas.
- Usa las mismas APIs públicas y el mismo `POST /api/bookings/`; `barber_id: "any"` = "El primero libre" (el servidor asigna).
- Solo nombre y WhatsApp; correo y nota opcionales. Tocar Reservar = aceptar datos (texto bajo el botón → `privacy_accepted=true`); las promociones son una casilla aparte → `Booking.marketing_opt_in`.
- "¿Lo de siempre?": el cliente se recuerda **solo en su navegador** (`localStorage` `a30.cliente`), nunca en el servidor.
- **Interacción** (bloque "Interacción" al final de `reserva.css` + `picked()`, `setVal()`, `setPrice()` en `reserva.js`): lo que se toca se hunde, lo recién elegido salta (`.is-pop`), los datos del resumen entran al cambiar (`.is-new`) y el precio cuenta, el botón Reservar pulsa una vez al quedar todo listo (`.is-ready`), la barra de abajo en celular lleva una línea de avance (`--rsv-prog`), los días con 1–3 horas libres dicen "Últimas", ← → recorren las opciones con teclado y la confirmación trae "Agregar a mi calendario" (Google Calendar). Todo plano (sin 3D ni brillos) y se apaga con `prefers-reduced-motion`. `render()` reemplaza los botones: por eso `picked()` repite la marca tras el repintado. **No** dar formato al teléfono mientras se escribe (cambiaría cómo se guarda).

### Reserva con el barbero primero (dic-2026, spec 007)

Cristian, 18-dic-2026: "nadie se agenda conmigo hace 3 días"; Juan, 21-dic-2026: "que salgan todos los barberos, los que tengan la agenda más próxima libre y menos servicios, de primeras". `/reservar/` ahora va **barbero → sus servicios → día y hora**, y "El primero libre" deja de venir marcado. Spec completa: [.specs/007-reserva-barbero-primero/](.specs/007-reserva-barbero-primero/). Esto reemplaza el orden de pasos y la fila deslizable de barberos de la sección anterior.

- **Orden de los barberos:** [apps/barbers/ranking.py](apps/barbers/ranking.py) `booking_ranking()`, servido por `GET /api/reserva/barberos/[?servicio=<id>]` (público, caché 60 s). Clave: tiene hora libre en 14 días → día de la próxima hora libre → menos citas activas de hoy a +6 días (las dos agendas de la misma persona) → hora más temprana → rotación diaria por id. **Nunca oculta a nadie** (I-32): el que no tiene horas va al final con `proxima: null`. La respuesta **no** trae conteos de citas. `display_order` ya no ordena la web.
- **Próxima hora libre:** [apps/barbers/availability.py](apps/barbers/availability.py) `next_free_slot()`. Es el mismo cálculo que `GET /api/barbers/<id>/availability/` (`day_slots()`; la vista solo lo envuelve y responde igual que antes, `DisponibilidadSinCambiosTests`), con las citas, bloqueos y franjas del rango cargados una vez. Sin servicio elegido se mide con el reservable más corto que presta el barbero (`ranking.reference_service`).
- **"Servicios que presta"** = `Barber.specialties`. **Lista vacía = presta todos.** Solo cuentan los servicios **activos** marcados: los que crea "Servicio manual" nacen inactivos y no los limita la lista (solo el exclusivo). **Regla única** (I-31): `service_barber_problem()` en [validators.py](apps/bookings/validators.py), primero el exclusivo (spec 002, mismo mensaje) y después la lista. La usan la reserva web, el walk-in, "El primero libre" (filtra candidatos; si nadie lo presta, 400 "Ningún barbero disponible presta ese servicio."), "Servicio manual" y el `PATCH` de la cita (este solo si cambia el barbero o el servicio, para no trabar la edición de citas viejas).
- **Se editan** en Barberos → modal → "Servicios que presta", con su propio endpoint `GET/PUT /api/admin/barbers/<id>/servicios/` (mismo permiso y alcance que la ficha: escriben admin y socios; el independiente solo para soporte). Auditoría: `log_audit` en el local, `EventoIndependiente` `servicios_editados` en el independiente. El PUT multipart de la ficha **ya no borra la lista** si no manda `specialty_ids` (era el H-1: cada "Guardar" la vaciaba).
- **Hidratación y Peinado para eventos:** servicios del catálogo oficial, **a consulta** (precio 0, "Consulta" → WhatsApp) y solo de Frank, igual que Color y Keratina. Los crea `services 0011` si faltan (en el despliegue `migrate` corre antes que `seed.py`). Sin excepción de comisión: el 60 % es de la spec 008.
- **Datos de arranque:** `barbers 0023` (una sola vez, idempotente, imprime lo que hizo en los logs de Railway): Franko con la lista vacía; Saban ("Samir" en los audios), Santiago, Sebastián y los dos perfiles de Cristian con los 6 de hombre (cejas y barba incluidas); presentaciones de Saban, Franko, Santiago y Sebastián; la de Cristian solo si está vacía. Si falta uno de los 6 servicios de hombre no asigna listas; si un nombre coincide con dos barberos no toca a ninguno. **No va en `seed.py`**: pisaría lo que un socio cambie en el modal.
- **`sin_horas_7d`** (insignia "Sin horas libres en 7 días"): en la lista de Barberos del panel y en la respuesta de Mi agenda. La lista también trae `servicios_count` (0 = presta todos). `/api/servicios-nativos/` agrega `slug` y `category`.
- Pruebas: `ProximaHoraLibreTests`, `OrdenReservaTests`, `DisponibilidadSinCambiosTests`, `ServiciosQuePrestaTests`, `ServiciosQuePrestaEndpointTests`, `GuardarFichaNoBorraServiciosTests`, `SinHorasEnSieteDiasTests`, `ServiciosYPresentacionesMigracionTests` (barbers); `ServiciosPorBarberoReservaTests` (bookings); `HidratacionYPeinadoTests`, `MigracionHidratacionYPeinadoTests` (services).

### Inicio del sitio público (rediseño nov-2026)

[index.html](templates/public/index.html) ya no lleva estilos ni scripts propios (salvo la pantalla de carga): el diseño está en [inicio.css](static/css/inicio.css) (clases `in-*`, mobile first) y el comportamiento en [inicio.js](static/js/inicio.js). Orden: hero con barra de datos → banda de palabras → El Club (video) → Servicios (tarjetas Silver/Gold/Diamond) → Equipo (`barbers` de `HomeView`) → Trabajos → Reseñas → Visítanos → llamada final → pie.

- **Estilo sobrio, sin efecto 3D** (pedido nov-2026: "más profesional y serio"): en el inicio no hay oro metálico con brillo, doble marco, sombras, resplandores, grano, luz que sigue al cursor ni elementos que se levantan; tampoco las imágenes renderizadas del letrero y la silla (`hero_area30.webp`, `letrero_area30.webp`, `area30_silla.jpeg`) — solo la foto real del local y el video. Los botones del inicio son `.in-solid` / `.in-ghost` (dorado plano), **no** `.gold-btn`. `inicio.css` aplana la hoja de oro redefiniendo `--a30-foil` en `.in-page`; las demás páginas públicas siguen con el estilo de `letrero.css`.

- **Fondo de mármol esmeralda** (pedido nov-2026): `.in-page::before` fijo con [marmol_esmeralda.webp](static/images/marmol_esmeralda.webp) (textura generada por código, 18 KB) bajo un velo oscuro; `inicio.css` cambia `--a30-ink/-panel/-panel-2` a verde casi negro para que tarjetas y paneles combinen. El hero y los encabezados son transparentes y las franjas `.is-alt` llevan un velo, así la piedra se ve detrás. Vale para todas las páginas `in-page` (inicio, servicios, profesionales, galería); `/reservar/` sigue en negro cálido. No usar `background-attachment: fixed` (salta en iPhone).
- **El video del club va en un marco de iPhone** (`.in-phone` > `.in-phone-screen`, pedido nov-2026): marco plano hecho en CSS, sin brillos. El resto del estilo sobrio sigue igual.
- **Orden:** las secciones del inicio van numeradas (01, 02…) con un contador CSS en `.in-home > .in-sec`, todos los encabezados van alineados a la izquierda (`.in-head.is-split`, con el enlace o los botones a la derecha) y la fila del equipo reparte las columnas según cuántos barberos haya.
- La barra del hero muestra la **próxima hora libre real** (mismas APIs que `/reservar/`, para el primer servicio destacado). Si falla, se queda en "Reserva en línea": nunca inventa una hora.
- El **horario está escrito una sola vez**, en la tabla `#in-hours` de "Visítanos" (`data-dow` = días de la semana, 0 = domingo). `inicio.js` marca la fila de hoy y la copia al hero. Si cambia el horario, se cambia ahí.
- El menú de escritorio aparece desde `lg` (1024px); en tablet se usa el menú de celular. En celular hay una barra "Reservar cita" fija que aparece al pasar el hero y deja libre la esquina del botón flotante de redes. Mientras está oculta va con `opacity: 0` + `visibility: hidden`, **no** corrida bajo el borde con `translateY`: en iPhone (Safari 26) la página se dibuja detrás de la barra flotante del navegador y lo "escondido" ahí abajo se ve como una mancha dorada.

### Páginas interiores del sitio público (nov-2026): `/services/`, `/profesionales/`, `/gallery/`

Mismo **estilo sobrio** del inicio. Comparten tres parciales — [_head.html](templates/public/_head.html), [_nav.html](templates/public/_nav.html) (`{% include … with activo="servicios" %}`) y [_pie.html](templates/public/_pie.html) (pie, barra "Reservar" del celular, botón de redes, crédito) — que también usa el inicio: **el menú y el pie se cambian en un solo sitio**. Diseño en [paginas.css](static/css/paginas.css) (clases `pg-*`, sobre la base `in-*` de `inicio.css`), datos e interacción en [paginas.js](static/js/paginas.js); lo común a todas (menú, scroll, aparición `[data-reveal]`, buzón) vive en [sitio.js](static/js/sitio.js), no en `inicio.js`.

- **Servicios:** filtro por nivel con contador (`/services/#gold` abre ese nivel) y botón directo a `/reservar/?servicio=<id>`. La versión anterior quedaba **en blanco** (las tarjetas llevaban `.fade-in-up`, que solo se ve con `.visible`, y nadie se la ponía): no reintroducir esa clase. `[data-reveal]` es seguro — solo oculta lo que el JS va a revelar.
- **Profesionales:** cada tarjeta lleva a `/reservar/?barbero=<id>`. No se inventa biografía ni especialidad si el barbero no la tiene.
- **Galería:** filtro por barbero y visor con flechas, teclado (← → Esc) y deslizar. Todo lo de la API se escapa (antes se interpolaba en `onclick`).
- **"Tu reserva"** (`/reserva/<token>/`, enlace del correo de confirmación): la cita como un tiquete (estado, día y hora, "Faltan N días", servicio, barbero, dirección y valor), con "Agregar al calendario" (Google Calendar, armado en el navegador), "Cómo llegar" y WhatsApp. Cancelar pide confirmación en un `<dialog>` nativo y sigue siendo el mismo `POST action=cancel`. El `<dialog>` necesita `margin: auto` explícito: el reset de Tailwind lo deja en 0 y se va a la esquina.
- **"Califica tu visita"** (`/rate/<token>/`, correo de encuesta): estrellas que se tocan, muestran vista previa al pasar el cursor y se manejan con flechas, con la palabra al lado (Malo … Excelente). Llega en 5, como antes; mismo `POST /api/bookings/<token>/review/`.
- Esas dos páginas llevan `pg-task` en el `<body>`: no muestran la barra "Reservar" del celular.
- `/reservar/` usa el mismo mármol y la paleta verde (en `reserva.css`, `.rsv-page-body`), con la barra de arriba sólida.
- **`/reels/`** (nov-2026): mismo mármol y botones planos; en computador el video va en una columna tipo teléfono con flechas ↑ ↓ al lado, y en celular sale el aviso "Desliza para ver más". "Reservar" lleva a `/reservar/?barbero=<id>` si el reel tiene barbero. Es un visor a pantalla completa con su propio menú (no usa `_nav.html` / `_pie.html`) y su lógica sigue dentro de la plantilla; los textos del panel se escapan antes de pintarse.
- **Acabados generales** al final de [letrero.css](static/css/letrero.css) (la cargan todas las páginas públicas): desplazamiento suave, barra de desplazamiento fina en los tonos del sitio, color de selección y foco de teclado. Usan las variables `--a30-*`.

**Color de cada servicio según su nombre** (pedido nov-2026): Silver = plata `#c9ced6`, Gold = oro `#C9A24A`, Diamond = diamante `#8fd3e8`; los que no llevan nivel (cejas, barba) quedan en crema neutro y los "a consulta" siguen en verde, **salvo Keratina, que va en crema neutro** (Juan, 11-dic-2026: `consultClass()` en `reserva.js` y `paginas.js`). Colores planos, sin brillo. Se decide por el nombre en tres sitios que deben ir a la par: `tierClass` en [reserva.js](static/js/reserva.js) (+ `reserva.css`), `tierOf` en [inicio.js](static/js/inicio.js) (+ `inicio.css`) y `tierOf` en [paginas.js](static/js/paginas.js) (+ `paginas.css`, catálogo `/services/`). Un servicio nuevo con "Silver/Gold/Diamond" en el nombre toma el color solo.

Efectos "letrero dorado" del sitio público: [letrero.css](static/css/letrero.css) se carga al **final** del `<head>` de las páginas públicas (el admin no la carga). Solo efectos (latón `#C9A24A` en hoja de oro, doble filete en botones dorados, cinco estrellas en separadores, grano): **la tipografía se queda en Playfair Display + Montserrat (+ Italianno en el hero)**, decisión del dueño nov-2026. No cambiar fuentes desde esa capa.

### Panel admin: estructura responsiva (dic-2026)

Reglas globales en [admin.css](static/css/admin.css) (bloque "Estructura responsiva") que valen para **todas** las páginas de `base_admin.html`; verificadas de 320 a 1920 px, con celular acostado incluido:

- **Logo original** en el menú y en la barra del celular: [logo_area30_panel.webp](static/images/logo_area30_panel.webp) es `AREA 30.png` recortado y con fondo transparente (generado por código). No volver al texto "ÁREA 30 / Admin Panel".
- **Insignia del perfil** bajo el nombre (y en la barra del celular): la calcula el context processor `admin_role_badge` ([context_processors.py](apps/users/context_processors.py)) → `panel_role`; se pinta con [_role_chip.html](templates/admin/_role_chip.html). Colores de la paleta del sitio: Socio oro, **Soporte** diamante (`soporte` / `soporte_tecnico` son superadmin pero se ven como Soporte), Administrador esmeralda, Admin operativo cobre, Barbero plata. Un socio o admin con agenda (Cristian) muestra además "Barbero". Pruebas: `InsigniaDePerfilTests`.
- `.admin-content` lleva `overflow-x: clip`: ningún contenido puede correr el panel de lado (pasó en Caja: el motivo largo de un vale ensanchaba la rejilla `repeat(4, 1fr)` ~480 px). En rejillas propias usa **`minmax(0, 1fr)`**, nunca `1fr` a secas; las tablas anchas van en `overflow-x-auto`.
- **Modales**: centrado seguro global (si el modal es más alto que la pantalla arranca arriba y el fondo se desplaza). Sirve para los dos estilos que hay (`fixed inset-0 flex items-center` y velo `absolute inset-0` + panel `absolute top-1/2 -translate-y-1/2`); un modal nuevo con cualquiera de los dos queda cubierto.
- **Tablas en celular**: `.rtable` (cada `<td data-label="…">`, título con `.rtable-title`) convierte filas en tarjetas bajo 768 px (Clientes). Reservas tiene su propia disposición en tarjetas (`.bk-*` en `bookings.html`) y su menú "Acciones" va fijo a la pantalla (antes se cortaba dentro de la tabla).
- En pantallas táctiles los campos van a 16 px (si no, el iPhone hace zoom al escribir). El menú lateral se cierra con Esc, al tocar fuera o al pasar a escritorio. La barra superior en escritorio solo existe para socios (campana).

### Perfil independiente (dic-2026, spec 005)

Cristian atiende también como **barbero independiente**: su propia cuenta (`cristian.barber`, rol `barber`), su agenda y su plata, que el local **no ve**. App [apps/independientes](apps/independientes/). La cuenta la crea soporte una sola vez con `crear_perfil_independiente`; el seed nunca la toca ni la crea.

- **Dos `Barber`, una silla.** El independiente es otro `Barber` con `es_independiente=True` y `misma_persona` → el `Barber` del local de la misma persona (CristianLocal, que queda `is_available=False`). La disponibilidad pública y los cruces miran **las dos** agendas como una sola (`_slot_problem`, `Barber.silla_ids`): no se le puede reservar a la vez en las dos. "El primero libre" nunca asigna al independiente. Nadie puede volver a poner disponible a CristianLocal desde el panel; solo soporte (`/django-admin/` o consola).
- **Un solo lugar decide quién ve qué:** [apps/independientes/acceso.py](apps/independientes/acceso.py). Lo privado (citas, clientes, cobros, gastos) lo ven **solo el dueño y soporte**. Soporte = `settings.SOPORTE_USERNAMES` (hoy solo `soporte`, cuenta compartida de Juan y Felipe); no depende del rol ni de `is_superuser`. Los socios, aunque sean superadmin y superusuarios de Django, son "el local". En el panel se filtra con `Barber.objects.locales()`, `Booking.objects.del_local()`, `citas_visibles()` y `barberos_visibles()`: **toda consulta nueva del panel o del API sobre barberos o citas tiene que pasar por ahí**, o el independiente aparece en pantallas del local. La API responde 404 para lo suyo.
- **`/django-admin/` filtrado modelo por modelo** (los socios siguen siendo superusuarios): `UsuarioAdmin` no lista ni deja tocar las cuentas de soporte ni las del independiente y rechaza los nombres de soporte; `Barber` y `Booking` excluyen al independiente; los modelos de `apps/independientes` solo los ve soporte, en solo lectura.
- **Su plata nunca toca `apps/cashflow` ni el ROI.** Cobra en "Mi caja" (`CobroIndependiente`), registra gastos en "Mis gastos" (`GastoIndependiente`) y todo cambio queda en `EventoIndependiente`. La caja del local se niega a cobrar sus citas por cualquier camino (`process_checkout` incluido). Su cobro usa el **precio vigente** del servicio (la caja del local usa `booking.price`); si difieren, la pantalla muestra "Reservó a $X; precio actual $Y". No hay comisión ni pago al local.
- **Mis cortes** (Juan, 13-dic-2026; reemplaza "Resumen"): lo cobrado por Hoy, Semana (desde el lunes), Mes, Año o entre dos fechas, con cada corte (día y hora), totales y exportar CSV. Todo sale de `services.resumen()` y del listado de cobros. **Sin ROI**: no registra inversiones; el ROI del local sigue siendo de los socios y él no lo ve desde esta cuenta.
- Menú propio: Mi agenda, Mi horario, Mi caja, Mis gastos, Mis cortes. Insignia "Independiente".
- Pruebas: `FugasIndependienteTests` (busca marcadores privados en todas las pantallas, el API, los correos y **todo** `/django-admin/` como cada cuenta del local: si registras un modelo nuevo con citas o clientes, esta prueba lo detecta), `AccesoIndependienteTests`, `ContabilidadIndependienteTests`, `DjangoAdminIndependienteTests`, `MismaSillaTests`, `IndependienteNoTocaCajaTests`, `IndependienteNoTocaROITests`, `PerfilIndependienteTests`.

### Sale / Commission auto-calculation

[Sale.save()](apps/cashflow/models.py) recomputes `final_price = base_price + added_value_amount - discount_amount` and `total_paid = final_price + tip_amount` on every save. [Commission.save()](apps/cashflow/models.py) recomputes `basis_amount` from the parent `Sale` based on `discount_assumed_by` (`company` / `barber` / `shared` / `none`) and applies `percentage`, which is frozen at checkout (the barber's profile % or a per-service exception, see below). **Do not set these computed fields manually** — set the inputs, then save.

### Comisión por servicio (dic-2026, spec 006)

Un barbero puede ganar otro % en servicios puntuales: Frank gana **60 % en Color y Keratina** (pedido de Cristian, 11-dic-2026); en lo demás, el % de su perfil. Las excepciones viven en `BarberServiceCommission` (barbero + servicio + %, una por pareja) y se configuran en Barberos → modal del barbero → "Comisión por servicio": **solo los socios** las cambian; admin y operativo solo las ven (API `/api/admin/barbers/<id>/commission-rules/`). Todo cambio queda en la bitácora, también el del % del perfil.

- [`resolve_commission_rate()`](apps/cashflow/services.py) es el **único** punto que decide el %: con excepción, `Commission.rate_source='service'`; si no, el del perfil (`'profile'`). La usan el cobro, el "Ganas" de la agenda y los textos de Mis estadísticas, panel del barbero, cobro y servicio manual (`commission_label()` → "50% (60% en Color y Keratina)").
- Con excepción la comisión va **sobre el total cobrado**: los materiales separados no bajan la base (el egreso de materiales se registra igual). Con el % del perfil sigue la regla de siempre (base = mano de obra).
- El % se **congela en el cobro**: crear, cambiar o borrar una excepción no toca lo ya cobrado. Cuenta la fecha del cobro, no la de la reserva.
- El detector de comisiones mal calculadas y "Recalcular pendientes" (`recalculate_unpaid_commissions`, también el comando `fix_unpaid_commissions`) **ignoran** `rate_source='service'`: nunca las bajan al % del perfil.
- Las de Frank las crean **una sola vez** las migraciones `barbers 0021` (Color: slugs `color-cabello`/`color`) y `services 0010` (Keratina, que se crea en ese mismo paso), **no** `seed.py`: si un socio borra una, no vuelve. `seed.py` solo autocura la tabla y la columna `rate_source`. Pruebas: `ComisionPorServicioTests`, `ReglasDeComisionTests`, `MigracionKeratinaTests`.

### Email + background jobs

- Booking emails ([apps/bookings/emails.py](apps/bookings/emails.py)) use SMTP via `SMTP_*` env vars (prefixed to avoid clashing with Railpack's `EMAIL_*` build secrets — see [base.py](config/settings/base.py)).
- An APScheduler `BackgroundScheduler` is started inside [BookingsConfig.ready()](apps/bookings/apps.py) and runs [send_upcoming_reminders](apps/bookings/scheduler.py) every 15 minutes (sends a reminder ~2 hours before each appointment). It is suppressed in tests via `settings.TESTING` and guarded against Django's dev-server double-start with `RUN_MAIN`. Since it lives in `ready()`, **any process that imports the app starts the scheduler** — keep it idempotent and side-effect-light.

### Media storage

[base.py](config/settings/base.py) wires up Cloudinary as the `default` storage when `CLOUDINARY_CLOUD_NAME` is set; locally and during build it falls back to filesystem (`media/`). [apps/barbers/models.py](apps/barbers/models.py) explicitly uses `RawMediaCloudinaryStorage` for the `Reel.video` field to bypass Pillow's image validation. If you add another video/raw upload, do the same.

Borrar una foto de Galería o un reel desde el panel borra también sus archivos (Cloudinary en producción), después del commit: `_BorraArchivosAlEliminar` en [apps/barbers/views.py](apps/barbers/views.py) (spec 003, dic-2026). Si el almacenamiento falla, la fila igual se borra y el error queda en el log; un archivo que otra fila sigue usando no se toca. Pruebas: `GaleriaBorrarTests`, `ReelsBorrarTests` (simulan el almacenamiento: nunca suben ni borran en Cloudinary).

## Conventions

- New apps go under `apps/<name>/` and are registered as `apps.<name>`.
- Monetary fields use `DecimalField(max_digits=10-12, decimal_places=0)` — COP has no cents.
- The admin panel is hand-rolled HTML/JS (no SPA framework), not Django's admin. Add new pages by: view in [apps/users/views.py](apps/users/views.py), template in [templates/admin/](templates/admin/), and a JSON endpoint in the relevant app's `urls_admin*.py`.
- Timezone is `America/Bogota` and `USE_TZ=True`; combine date+time with `timezone.make_aware(...)` (see `Booking.can_cancel`).
- Don't write any tests against the in-process scheduler; gate scheduler-touching code on `settings.TESTING`.
