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
python manage.py createsoporte                 # ensures the "soporte_tecnico" superuser
python manage.py seed_services                 # syncs the 9 canonical services
python manage.py send_post_sale_surveys        # apps/bookings — manual trigger of the survey job
python manage.py fix_frank_history             # apps/cashflow — backfill for Frank's commissions
python manage.py reset_roi                     # apps/roi — wipe ROI snapshots
python manage.py audit_cash_box                # apps/cashflow — audita el cuadre de caja (solo lectura)
python manage.py convert_expense_to_advance --expense-id N --barber-id N --apply
python manage.py find_bookings_in_blocks [--barber frank]   # apps/bookings — citas activas dentro de bloqueos (solo lectura)
python manage.py merge_user_accounts --keep A --remove B [--apply]  # apps/users — une dos cuentas sin perder historial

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

- Re-creates the canonical 9 services and the two `PaymentMethod`s.
- Re-creates/updates the canonical superusers (`camilorf`, `cristian.admin`, `soporte_tecnico`) and the operational user `frank`. `juandavid.castro` is kept but deactivated (ex-socio; his cash cuts reference him with PROTECT, so never delete him).
- Forces `Partner` rows to exactly the two socios (Camilo + Cristian at 50/50). Cristian inherited Juan David's `Partner` row (same id, investments and history). Since oct-2026 `cristian.admin` is his **only** account: superadmin + socio + barber profile (the old `cristiang` barber login was merged into it with `python manage.py merge_user_accounts`; never delete a user that owns a `Barber` — it cascades commissions).
- Contains **schema-repair fallbacks** that use `connection.schema_editor()` to add tables/columns (e.g. `bookings_blockeddate`, `cashflow_sale.approval_status`) when a migration silently failed in production. If you add a new field that production-might-be-missing, follow this pattern rather than relying on `migrate` alone — Railway's migration history has been unreliable here in the past.

The URL [/init-soporte/](config/urls.py) is a one-shot web endpoint that runs `createsoporte` + `seed_services` from the browser — used to recover access if a deploy goes sideways.

## Architecture

### Apps and their responsibilities

All apps live under [apps/](apps/) and are registered as `apps.<name>` in [INSTALLED_APPS](config/settings/base.py).

| App | Owns | Key models |
| --- | --- | --- |
| [users](apps/users/) | Auth, roles, sedes (`Barbershop`), **all admin panel HTML views** | `Barbershop`, `UserProfile` |
| [services](apps/services/) | The 9 canonical service offerings | `Service` |
| [barbers](apps/barbers/) | Barber profiles, weekly schedules, traslados entre sedes, gallery, reels | `Barber`, `BarberUnavailability`, `BarberTransfer`, `GalleryImage`, `Reel` |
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

Bloqueos de inactividad (`BarberUnavailability`, una fila por día): toda creación pasa por `_slot_problem()` en [apps/bookings/views.py](apps/bookings/views.py), que usa los helpers de [validators.py](apps/bookings/validators.py). Si la fecha/hora no se puede parsear se responde 400 — nunca seguir sin chequear. El público (`/api/bookings/`) jamás es walk-in ni fuerza; el walk-in del panel va por `/api/admin/bookings/walk-in/` (sesión + CSRF) y puede forzar con confirmación. Para auditar producción: `python manage.py find_bookings_in_blocks [--barber frank]`.

Además del bloqueo existe el **horario de trabajo** (`BarberWorkHours`): "del X al Y trabaja de H1 a H2". Recorta la ventana en `Barber.day_window` (source=`custom`), así que la web, la validación y la agenda lo respetan solas. Nunca amplía el horario semanal. Con `Barber.only_custom_hours` ("horario a elección", Cristian desde oct-2026) el barbero NO atiende ningún día salvo las franjas que abra; se activa en la pestaña Horario del modal de Barberos y desde "Mi horario" en su agenda.

Un día con **horario especial del local** (`BlockedDate` con horas) **recorta** el horario de cada barbero, nunca lo amplía: `Barber.booking_window(fecha)` = su `day_window` ∩ la franja del local. La usan la disponibilidad pública, `_slot_problem` y el cambio de hora de una cita; antes esos días se usaba solo la franja del local y aparecían libres (y se asignaban) barberos que descansan o están en "horario a elección". `window_violation` sin `window=` sigue usando el horario propio (lo necesitan los avisos de choque del horario de trabajo).

**"El primero libre"** (`barber_id: "any"`, nov-2026): entre los barberos sin cruces, dentro de su horario y sin bloqueo, se asigna el que tenga **menos citas ese día** (no canceladas); empate → `display_order`, `id`. Antes se llevaba todo el primero de la lista (Franko). Pruebas: `PrimeroLibreTests`.

Para dejar a un barbero sin reservas web en un rango: `python manage.py block_barber_range --barber frank --from AAAA-MM-DD --to AAAA-MM-DD --replace [--apply]` (bloqueo de día completo; no cancela citas, las lista).

**Estadísticas del barbero** ([apps/analytics/barber_stats.py](apps/analytics/barber_stats.py), página `/admin-panel/mis-estadisticas/`, API `/api/admin/stats/barber/`): una venta cuenta el **día del servicio** (`Booking.date`), no el del cobro (`Sale.created_at`); "Vendido" = `final_price`, "Ganado" = `Commission.total_earnings`. El dashboard del barbero usa la misma función. Caja/Cierre siguen por fecha de cobro — no mezclar las dos vistas. **El barbero solo ve lo que gana**: para él el servidor quita todo monto de venta (`include_sales_amounts=False`, `show_sold`), la agenda le muestra "Ganas" en vez del precio y `/stats/revenue/` y `/stats/services/` le responden 403. Admin, operativo y socios sí ven lo vendido.

El teléfono del cliente lo ve **todo** el personal del panel (barberos incluidos, decisión del dueño oct-2026). En JS usa `window.phoneLinks()` de `base_admin.html`; en plantillas server-side, `Booking.phone_digits`.

Statuses recently changed: manual-service bookings are now created as **`confirmed`** (not `completed`) so they remain manageable. See commit `6770249`.

### Sedes y traslados (dic-2026, Fase 1)

Spec completa en [.specs/traslados-sedes/](.specs/traslados-sedes/) (los cambios grandes se planean ahí: requisitos → diseño → tareas, ver [.specs/README.md](.specs/README.md)).

- **Sede = `Barbershop`** (campo `city` = nombre corto). `Barber.barbershop` es la **sede base**. La **sede principal** (Restrepo, la de la web) es `Barbershop.main()`: nunca uses `Barbershop.objects.first()` (sin orden en Postgres). `Barbershop.resolve(id)` → sede activa o la principal.
- **`BarberTransfer`**: "del X al Y, estos días, cada 1 o 2 semanas, atiende en la sede Z". Mismo molde que `BarberWorkHours` (el más reciente gana). `Barber.sede_on(fecha)` dice dónde está. **No cambia el horario.**
- La web pública es la de la sede principal: la disponibilidad (`?sede=`) responde `away_sede` si ese día está en otra sede, `_slot_problem(sede=…)` rechaza la reserva y "El primero libre" solo reparte entre los de la sede. El walk-in del panel no se revisa por sede. `/api/barberos-nativos/` incluye a visitantes con traslado vigente; la página de inicio solo a los de base en la principal.
- La sede de una cita **se deriva** (barbero + fecha); no hay columna en `Booking` todavía. Decisión del dueño (1-dic-2026): **Cumaral reservará por esta web pero no lleva caja** (solo la sede principal tiene caja). Eso es la Fase 2 de la spec, aún sin construir. `BlockedDate` sigue siendo global.
- **No hay límite de barberos** (antes 8; quitado en dic-2026 por la sede de Cumaral).
- `seed.py` consolida la fila duplicada de Restrepo ("Area 30" + "Área 30 Barber Club"): la deja inactiva y pasa sus barberos a la principal, sin borrar (`apps/users/sedes.py`). Pruebas: `TrasladosSedeTests`, `ConsolidarSedesTests`.

### Reserva pública: página `/reservar/` en una sola pantalla (nov-2026)

El asistente de 4 pasos de `/booking/` ya no existe. La reserva es una **página propia** (no un modal, decisión del dueño nov-2026): [reservar.html](templates/public/reservar.html) + [reserva.js](static/js/reserva.js) + [reserva.css](static/css/reserva.css). En computador, formulario a la izquierda y tarjeta "Tu reserva" fija a la derecha; en celular, una columna con barra fija abajo. `/reservar/?servicio=<id|slug>&barbero=<id>` es el enlace directo para Google / Instagram / WhatsApp; `/booking/` (y `/booking`, `/booking.html`) redirige a `/reservar/` conservando los parámetros, y el `#slug` de los enlaces viejos también elige el servicio.

- Usa las mismas APIs públicas y el mismo `POST /api/bookings/`; `barber_id: "any"` = "El primero libre" (el servidor asigna).
- Solo nombre y WhatsApp; correo y nota opcionales. Tocar Reservar = aceptar datos (texto bajo el botón → `privacy_accepted=true`); las promociones son una casilla aparte → `Booking.marketing_opt_in`.
- "¿Lo de siempre?": el cliente se recuerda **solo en su navegador** (`localStorage` `a30.cliente`), nunca en el servidor.

Efectos "letrero dorado" del sitio público: [letrero.css](static/css/letrero.css) se carga al **final** del `<head>` de las páginas públicas (el admin no la carga). Solo efectos (latón `#C9A24A` en hoja de oro, doble filete en botones dorados, cinco estrellas en separadores, grano): **la tipografía se queda en Playfair Display + Montserrat (+ Italianno en el hero)**, decisión del dueño nov-2026. No cambiar fuentes desde esa capa.

### Sale / Commission auto-calculation

[Sale.save()](apps/cashflow/models.py) recomputes `final_price = base_price + added_value_amount - discount_amount` and `total_paid = final_price + tip_amount` on every save. [Commission.save()](apps/cashflow/models.py) recomputes `basis_amount` from the parent `Sale` based on `discount_assumed_by` (`company` / `barber` / `shared` / `none`) and applies `percentage` from the barber's profile. **Do not set these computed fields manually** — set the inputs, then save.

### Email + background jobs

- Booking emails ([apps/bookings/emails.py](apps/bookings/emails.py)) use SMTP via `SMTP_*` env vars (prefixed to avoid clashing with Railpack's `EMAIL_*` build secrets — see [base.py](config/settings/base.py)).
- An APScheduler `BackgroundScheduler` is started inside [BookingsConfig.ready()](apps/bookings/apps.py) and runs [send_upcoming_reminders](apps/bookings/scheduler.py) every 15 minutes (sends a reminder ~2 hours before each appointment). It is suppressed in tests via `settings.TESTING` and guarded against Django's dev-server double-start with `RUN_MAIN`. Since it lives in `ready()`, **any process that imports the app starts the scheduler** — keep it idempotent and side-effect-light.

### Media storage

[base.py](config/settings/base.py) wires up Cloudinary as the `default` storage when `CLOUDINARY_CLOUD_NAME` is set; locally and during build it falls back to filesystem (`media/`). [apps/barbers/models.py](apps/barbers/models.py) explicitly uses `RawMediaCloudinaryStorage` for the `Reel.video` field to bypass Pillow's image validation. If you add another video/raw upload, do the same.

## Conventions

- New apps go under `apps/<name>/` and are registered as `apps.<name>`.
- Monetary fields use `DecimalField(max_digits=10-12, decimal_places=0)` — COP has no cents.
- The admin panel is hand-rolled HTML/JS (no SPA framework), not Django's admin. Add new pages by: view in [apps/users/views.py](apps/users/views.py), template in [templates/admin/](templates/admin/), and a JSON endpoint in the relevant app's `urls_admin*.py`.
- Timezone is `America/Bogota` and `USE_TZ=True`; combine date+time with `timezone.make_aware(...)` (see `Booking.can_cancel`).
- Don't write any tests against the in-process scheduler; gate scheduler-touching code on `settings.TESTING`.
