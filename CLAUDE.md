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
| [users](apps/users/) | Auth, roles, the barbershop entity, **all admin panel HTML views** | `Barbershop`, `UserProfile` |
| [services](apps/services/) | The 9 canonical service offerings | `Service` |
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

### Sedes: Restrepo + Cumaral (nov-2026)

`Barber.sede` es la **sede base** del barbero (por defecto `restrepo`). **Cada cita guarda su propia sede** (`Booking.sede`, columna desde dic-2026) y es la de su **servicio**, porque cada sede tiene su carta: la sede de una cita NO se deduce del barbero, que se traslada. La única lista de sedes está en [apps/barbers/sedes.py](apps/barbers/sedes.py) (nombre, dirección, `caja`, `logo`); para abrir otra sede se agrega ahí y se genera la migración.

- **Traslados entre sedes** (pedido de Cristian, dic-2026; [views_sedes.py](apps/barbers/views_sedes.py), modelo `BarberTransfer`): un barbero va a trabajar a otra sede unos días **sin otro perfil** — "Fulano en Restrepo sábados y domingos, un finde sí y otro no, del X al Y" (`date_from`/`date_to`, `weekdays`, `every_weeks` 1 o 2). `Barber.sede_on(fecha)` dice dónde atiende ese día (el traslado más reciente que lo cubre manda; uno a su propia base sirve para "ese día se queda"); al terminar el rango vuelve solo a su base. Se programan en **Barberos → botón de flechas de la tarjeta** (admin, operativo y socios; el barbero no): `GET/POST /api/admin/barbers/<id>/transfers/`, `DELETE …/<tid>/`.
  - **Web:** el barbero sale en la lista de toda sede donde tenga base o un traslado vigente (`sedes` en `/api/barberos-nativos/`), y cada día solo tiene horas en la sede donde está: `/api/barbers/<id>/availability/` responde `day_off` + `away` + `away_sede_label` si el servicio pedido es de otra sede ("En Restrepo ese día"). `POST /api/bookings/` rechaza con 409 a un barbero que ese día no está en la sede del servicio, y "El primero libre" reparte solo entre los que sí están.
  - **Plata: manda la sede de la CITA.** Un barbero de Cumaral trasladado a Restrepo atiende servicios de Restrepo → esas citas se cobran, generan venta y comisión; sus citas de Cumaral siguen siendo solo agenda. Por eso todo filtro contable va por `Booking.sede` (`q_citas_con_caja()` en `sedes.py`), nunca por `barber__sede`. `Barber.uses_cashflow` ahora significa "puede tener plata aquí" (base con caja **o** algún traslado a una sede con caja) y solo decide qué se le muestra (Ganas, Mis Estadísticas, vales, pagos).
  - **Un traslado no cancela ni mueve citas.** Las citas activas que quedan en una sede donde el barbero ya no va a estar se devuelven en `conflicts`, salen en rojo en su tarjeta ("N citas por revisar"), en Reservas ("Barbero en otra sede") y en su agenda, para que alguien llame al cliente o las reasigne. Lo mismo al cambiar la sede base.
  - El personal no se bloquea por sede: el walk-in y la edición de una cita en el panel aceptan cualquier barbero; la cita queda en la sede de su servicio (si se le cambia el servicio por uno de otra sede, cambia de sede — salvo que ya tenga cobro).
  - `seed.py` crea la tabla de traslados y la columna `Booking.sede` si faltan y llena las citas sin sede. Pruebas: `TrasladosSedeTests`.

- **Cumaral es solo agenda** (decisión del dueño): la caja, las comisiones, los sellos y el ROI son **solo de Restrepo**. `Barber.uses_cashflow` / `Booking.uses_cashflow` lo dicen. El candado está en `cashflow.services.process_checkout`, que rechaza cualquier cita de una sede sin caja: como todo lo contable cuelga de `Sale`, sin venta no hay comisión, sello ni ingreso. Además se excluyen de la alerta de "servicios sin cerrar", de las reservas por cobrar del ROI, del ranking y los servicios más vendidos de Gráficas, de Servicio Manual y de los vales. Si agregas algo que sume plata a partir de `Booking`, filtra por `SEDES_CON_CAJA`.
- Una cita de Cumaral se puede cerrar con **"Atendida"** (`POST /api/admin/bookings/<id>/attend/`), no con "Cobrar": queda `completed` sin `Sale`. Es opcional (el dueño dijo que pueden quedarse abiertas: ninguna alerta ni cierre las espera). El barbero que solo ha estado en Cumaral ve su agenda sin "Ganaste / Ganas" ni "Mis Estadísticas".
- **"El primero libre" reparte solo dentro de una sede** (la del servicio) y entre los barberos que estén en ella ese día.
- Sitio público: `/api/barberos-nativos/` sin parámetro devuelve solo Restrepo; `?sede=todas` trae todos y la lista `sedes` (solo las que tienen barberos **activos**). `/reservar/` muestra "¿En qué sede te atendemos?" únicamente cuando esa lista tiene más de una; `?sede=cumaral` llega elegida. Mientras Cumaral no tenga barberos activos, el cliente no ve nada nuevo.
- **Cada sede tiene su carta y sus precios** (`Service.sede`, dueño nov-2026). Restrepo: los de siempre (Silver, Gold, Diamond, dama, barba, cejas, color). **Cumaral: solo cuatro** — Cejas $4.000, Corte base $25.000, Corte solo tijera $30.000 y Corte + barba $32.000 — definidos en [catalogo_cumaral.py](apps/services/catalogo_cumaral.py), que entra a la lista oficial de `seed.py` **y** de `seed_services` (los dos desactivan en cada arranque lo que no esté en su lista: un servicio de Cumaral que no figure ahí desaparece al siguiente deploy). Las duraciones de Cumaral no las dio el dueño: copian las del equivalente de Restrepo.
  - Un servicio solo se reserva con un barbero de **su misma sede**: lo valida `_create_booking` y el cambio de barbero/servicio de una cita en el panel. Con "El primero libre", **el servicio decide la sede**.
  - `/api/servicios-nativos/` sin parámetro devuelve solo Restrepo (inicio, páginas en caché); `?sede=cumaral` o `?sede=todas` para lo demás. `/reservar/` y `/services/` piden `todas` y filtran; `/services/?sede=cumaral` y `/reservar/?servicio=<id de Cumaral>` llegan con la sede elegida. El walk-in del panel lista los servicios agrupados por sede.
  - Por eso en Cumaral no hay servicios de dama ni de niveles. (`exclusive_sede` queda como respaldo: un servicio exclusivo de un barbero no sale en otra sede.)
- **Tema por sede** (dueño, nov-2026): al elegir la sede el sitio cambia de estilo con un fundido. **Restrepo = elegante** (el estilo base: mármol esmeralda, dorado, Playfair). **Cumaral = urbano**: muro de concreto ([urbano_concreto.webp](static/images/urbano_concreto.webp), generado por código), verde lima `#c8f031`, títulos en **Bebas Neue** en mayúsculas y una franja de señalización. Todo está en [tema_sede.css](static/css/tema_sede.css): `reserva.js` (`applyTheme`) y `paginas.js` (catálogo) solo ponen `<html data-sede="cumaral">` y el CSS redefine las variables `--a30-*`; no hay un segundo juego de componentes. El mármol vive en `body::before` y el concreto en `body::after` (opacidad 0 → 1). Aplica en `/reservar/` y `/services/`; el inicio y las demás páginas siempre van en el estilo elegante. Bebas Neue es la única excepción a "la tipografía se queda en Playfair + Montserrat" y vale solo dentro de ese tema. Un componente nuevo que use `var(--a30-gold)` / `var(--a30-display)` toma el tema solo; si usa un color fijo, no.
- **Candados extra de separación** (auditoría nov-2026, todos con prueba en `SedesTests`):
  - La **sede base se cambia libremente** (dic-2026): como cada cita guarda su sede, mover al barbero no reescribe su historia. (Antes se prohibía con historia y el aviso mandaba a crear otro perfil: así se perdió el acceso de Saban.) **Nunca** crear un segundo perfil para la otra sede: para eso están los traslados.
  - **"Frank" solo existe en la sede con caja**: `Barber.is_frank` y `get_frank_barber()` exigen sede con caja, así un "Franklin" de Cumaral no hereda los turnos de 2 h ni el pago diario.
  - Liquidar pago (`pay_barber_view`), vales e **insumos de inventario** (`register_consumables_view`) rechazan barberos/citas de Cumaral.
  - Clientes: las visitas cuentan en cualquier sede, pero **"gastado" suma solo citas de sedes con caja**.
- **Cuenta de acceso del barbero** ([apps/barbers/accounts.py](apps/barbers/accounts.py), dic-2026): borrar un `Barber` no borra su `User`, y antes quedaba una cuenta huérfana que seguía entrando al panel sin agenda ("Tu usuario no tiene un perfil de barbero asociado") — pasó en producción con Saban al eliminarlo y volverlo a crear para cambiarlo de sede. Ahora eliminar un barbero **da de baja** su cuenta (inactiva, usuario liberado; nunca la de un socio/admin), y crear o editar un barbero con el usuario de una cuenta huérfana se la **enlaza** en vez de decir "ya está en uso". `seed.py` reconecta una vez la cuenta `saban30`. Pruebas: `CuentasDeBarberoTests`.
- **Cada sede tiene su logo** (dueño, nov-2026): Restrepo el de siempre, Cumaral "Área 30 MS Urban". Ruta en `SEDES[...]['logo']` (versiones livianas en `static/images/logos/sede_*.webp`; el original de Cumaral es `logo sede cumaral.jpeg`); `sedes_json` lo manda como `logo` y lo pintan las tarjetas de sede de `/reservar/` y el selector de `/services/`. El menú de arriba sigue con el logo de Restrepo.
- Panel: en Barberos, pestañas por sede base, campo "Sede base" en la ficha, chip "Hoy en …" y botón de traslados; **sin tope de barberos** (dueño, 1-dic-2026; antes 8). En Reservas, filtro por la sede de la cita y etiqueta en las de Cumaral.
- Pendiente: la dirección de Cumaral (vacía en `sedes.py`; los correos dicen "Sede Cumaral"). Decisiones del dueño (nov-2026): **los mismos administradores manejan Cumaral** (no crear un rol limitado a esa sede) y **los horarios son iguales a los de Restrepo** — mismo horario semanal por defecto y `BlockedDate` (cierres y horario especial) uno solo para todo el club, no por sede. Pruebas: `SedesTests`.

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
- **Profesionales:** cada tarjeta lleva a `/reservar/?barbero=<id>`; con más de una sede aparece el filtro por sede. No se inventa biografía ni especialidad si el barbero no la tiene.
- **Galería:** filtro por barbero y visor con flechas, teclado (← → Esc) y deslizar. Todo lo de la API se escapa (antes se interpolaba en `onclick`).
- **"Tu reserva"** (`/reserva/<token>/`, enlace del correo de confirmación): la cita como un tiquete (estado, día y hora, "Faltan N días", servicio, barbero, sede y valor), con "Agregar al calendario" (Google Calendar, armado en el navegador), "Cómo llegar" (solo si la sede tiene dirección) y WhatsApp. Cancelar pide confirmación en un `<dialog>` nativo y sigue siendo el mismo `POST action=cancel`. El `<dialog>` necesita `margin: auto` explícito: el reset de Tailwind lo deja en 0 y se va a la esquina.
- **"Califica tu visita"** (`/rate/<token>/`, correo de encuesta): estrellas que se tocan, muestran vista previa al pasar el cursor y se manejan con flechas, con la palabra al lado (Malo … Excelente). Llega en 5, como antes; mismo `POST /api/bookings/<token>/review/`.
- Esas dos páginas llevan `pg-task` en el `<body>`: no muestran la barra "Reservar" del celular.
- `/reservar/` usa el mismo mármol y la paleta verde (en `reserva.css`, `.rsv-page-body`), con la barra de arriba sólida.
- **`/reels/`** (nov-2026): mismo mármol y botones planos; en computador el video va en una columna tipo teléfono con flechas ↑ ↓ al lado, y en celular sale el aviso "Desliza para ver más". "Reservar" lleva a `/reservar/?barbero=<id>` si el reel tiene barbero. Es un visor a pantalla completa con su propio menú (no usa `_nav.html` / `_pie.html`) y su lógica sigue dentro de la plantilla; los textos del panel se escapan antes de pintarse.
- **Acabados generales** al final de [letrero.css](static/css/letrero.css) (la cargan todas las páginas públicas): desplazamiento suave, barra de desplazamiento fina en los tonos del sitio, color de selección y foco de teclado. Usan las variables `--a30-*`, así que siguen el tema de cada sede.

**Color de cada servicio según su nombre** (pedido nov-2026): Silver = plata `#c9ced6`, Gold = oro `#C9A24A`, Diamond = diamante `#8fd3e8`; los que no llevan nivel (cejas, barba) quedan en crema neutro y los "a consulta" siguen en verde. Colores planos, sin brillo. Se decide por el nombre en tres sitios que deben ir a la par: `tierClass` en [reserva.js](static/js/reserva.js) (+ `reserva.css`), `tierOf` en [inicio.js](static/js/inicio.js) (+ `inicio.css`) y `tierOf` en [paginas.js](static/js/paginas.js) (+ `paginas.css`, catálogo `/services/`). Un servicio nuevo con "Silver/Gold/Diamond" en el nombre toma el color solo.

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
