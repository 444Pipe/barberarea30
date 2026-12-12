# Arquitectura

Django 5.1 + DRF 3.15 + SimpleJWT, plantillas server-side para el sitio público y el panel, JS vanilla (sin framework), Tailwind por CDN. Desplegado en Railway con PostgreSQL, Cloudinary (media) y WhiteNoise (estáticos). Dependencias en `requirements.txt`; Python 3.12.7 (`runtime.txt`).

## Apps y responsabilidades

Todas bajo `apps/`, registradas como `apps.<nombre>` (`config/settings/base.py:30-39`).

| App | Responsabilidad | Modelos | Última migración |
| --- | --- | --- | --- |
| `users` | Login, roles, **todas las vistas HTML del panel** (`apps/users/views.py`), decoradores, context processors | `Barbershop`, `UserProfile` | `0002` |
| `services` | Catálogo de servicios | `Service` | `0008_remove_service_sede` |
| `barbers` | Perfiles, horario semanal, horarios de trabajo, bloqueos, galería, reels, cuentas de barbero, páginas `/barbero/` | `Barber`, `BarberWorkHours`, `BarberUnavailability`, `GalleryImage`, `Reel` | `0019_quitar_sedes` |
| `bookings` | Reservas, reseñas, fechas bloqueadas del local, buzón, correos, scheduler de recordatorios, páginas públicas | `Booking`, `Review`, `BlockedDate`, `Suggestion` | `0014_remove_booking_sede` |
| `clients` | Clientes derivados de reservas, tarjeta de sellos | `LoyaltySettings`, `LoyaltyRedemption` (+ `Client`, `MembershipTier` **sin uso**) | `0002_tarjeta_de_sellos` |
| `cashflow` | Checkout, ventas, comisiones, vales, pagos, egresos, cierre diario, control de caja, alertas | `PaymentMethod`, `Sale`, `Commission`, `BarberAdvance`, `BarberPayment`, `InventorySale`, `Expense`, `CashCut`, `CashMovement`, `CashflowAlertLog`, `DailyClose` | `0017_expense_types_materials_barber_payment` |
| `inventory` | Stock, receta por servicio, movimientos | `InventoryItem`, `ServiceInventoryItem`, `InventoryMovement` | `0002` |
| `roi` | Socios, aportes, snapshot mensual, scheduler mensual | `Partner`, `PartnerInvestment`, `MonthlyROISnapshot`, `PartnerMonthlyShare` | `0003` |
| `analytics` | Endpoints de estadísticas y reportes, bitácora, middleware de errores JSON | `AuditLog` | `0001` |

`CLAUDE.md` describe `clients` "sin modelos" y no menciona `AuditLog` ni `BarberWorkHours` en la tabla; ver `P-B5`.

## Mapa de URLs

Raíz: `config/urls.py`.

| Prefijo | Incluye | Qué es |
| --- | --- | --- |
| `/` | `apps/bookings/urls_pages.py` | Sitio público: `''`, `services/`, `gallery/`, `reservar/`, `booking/`→redirige a `/reservar/`, `reserva/<token>/`, `politica-datos/`, `rate/<token>/`, `reels/`, `profesionales/` y alias sin barra / `.html` |
| `/barbero/` | `apps/barbers/urls_pages.py` | Páginas viejas del barbero (`dashboard/`, `reservas-generales/`, `pagos-vales/`, `finalizar-cita/`, `salir/`) con plantillas `templates/barberos/` |
| `/admin-panel/` | `apps/users/urls.py` | Login/logout, `api/token/` (JWT), y las páginas del panel (ver [dominios/panel-admin.md](dominios/panel-admin.md)) |
| `/admin-panel/roi/` | `apps/roi/urls.py` | Dashboard ROI y sus acciones (solo superadmin) |
| `/django-admin/` | admin de Django | Respaldo |
| `/init-soporte/` | `config/urls.py:10-27` | Recuperación: corre `createsoporte` + `seed_services`. **Exige `?token=` igual a `INIT_SOPORTE_TOKEN`**; sin variable queda deshabilitado (403) |
| `/api/` | `services/urls.py`, `barbers/urls.py`, `bookings/urls_api.py` | API pública: servicios, `servicios-nativos/`, barberos, disponibilidad, `barberos-nativos/`, galería, reels, crear reserva, cancelar/reseñar con token, fechas bloqueadas, sugerencias, reseñas públicas |
| `/api/admin/` | `bookings/urls_admin_api.py`, `barbers/urls_admin.py`, `clients/urls.py`, `analytics/urls.py`, `cashflow/urls.py` | API del personal (sesión + CSRF desde el panel; también acepta JWT) |
| `/api/admin/inventory/` | `inventory/urls_admin.py` | Inventario |
| `/media/` | `django.views.static.serve` (`config/urls.py:57-62`) | Sirve `MEDIA_ROOT` en **todos** los entornos |

Autenticación DRF por defecto: JWT + sesión; permiso por defecto `IsAuthenticatedOrReadOnly`; paginación 50 (`config/settings/base.py:113-123`). JWT: acceso 12 h, refresco 7 días con rotación (`:126-130`).

## Settings

| Módulo | Cuándo | Base de datos | Notas |
| --- | --- | --- | --- |
| `config/settings/base.py` | Común | — | `SECRET_KEY` con default de desarrollo (`:15`); correo SMTP con prefijo `SMTP_*` (`:142-152`); context processors `admin_badges` (+ `admin_role_badge`, **en curso, sin commitear**) |
| `config/settings/production.py` | **Por defecto** de `manage.py` (`manage.py:9`) y en Railway | `DATABASE_URL`, o `sqlite:///bookings.db` si falta (`:40`) | Sin `DATABASE_URL` → `IS_LOCAL`: `DEBUG=True`, hosts locales, cookies no seguras (`:17-58`). Con `DATABASE_URL` exige `SECRET_KEY` (`:21-26`). `CONN_MAX_AGE=0` + health checks (`:41-48`). Cloudinary como storage `default` solo si hay `CLOUDINARY_CLOUD_NAME` (`:87-95`) |
| `config/settings/development.py` | Explícito | `db.sqlite3` | `DEBUG=True`, `ALLOWED_HOSTS=['*']`, CORS abierto |
| `config/settings/build.py` | Fase de build en Railway (`railpack.toml` `[variables]`) | SQLite en memoria | Solo para `collectstatic`; correo dummy, sin Cloudinary |

**Gotcha**: `python manage.py <cmd>` sin variable usa *production* y por tanto `bookings.db` (datos de prueba, no se commitean), no `db.sqlite3`. Ver `CLAUDE.md`, "Settings module gotcha".

`settings.TESTING` **no existe** en ningún módulo; `apps/bookings/apps.py:34` lo consulta con `getattr(..., False)`. Lo que de verdad evita el scheduler en pruebas es el chequeo de `argv` (`apps/bookings/apps.py:19-25`). Ver `P-B6`.

## Arranque en Railway

`railpack.toml` (manda en Railway) y `Procfile` (respaldo) tienen el mismo comando:

```
collectstatic --noinput → migrate --noinput → python seed.py → gunicorn config.wsgi:application --workers 2 --timeout 120
```

encadenado con `&&`: si cualquier paso falla, gunicorn no arranca. El build usa `config.settings.build` y `MISE_PYTHON_GITHUB_ATTESTATIONS=false` (`railpack.toml:1-8`).

### `seed.py`: capa de autorreparación

Corre en **cada** arranque (`seed.py`, 821 líneas, `DJANGO_SETTINGS_MODULE` production por defecto). Es idempotente y además repara lo que Railway dejó a medias. En orden:

| Líneas | Qué hace |
| --- | --- |
| 13-64 | Limpieza de la sede Cumaral si su migración quedó registrada sin correr (solo PostgreSQL) |
| 66-67 | Lee `data.json` (no usa el resultado; si el archivo falta, el arranque falla) |
| 69-73 | Asegura `Barbershop` id=1 |
| 77-187 | **Catálogo canónico de 10 servicios**: desactiva *todos* los servicios y reactiva los de la lista; conserva el precio de los existentes, sobreescribe el resto de campos |
| 189-197 | Borra barberos, usuarios y servicios "de prueba" por nombre |
| 200-453 | Reparaciones de esquema con `connection.schema_editor()` (tablas o columnas que una migración "aplicada" no creó): `BlockedDate`, `BarberWorkHours`, `requires_consultation`, `only_custom_hours`, `marketing_opt_in`, `approval_status`, campos de ROI, `BarberAdvance`, `BarberPayment`, enlaces de liquidación, `CashflowAlertLog`, `close_alert_sent`, tablas de sellos |
| 455-465 | Comisión de Frank = 50 % |
| 467-508 | Backfill del ledger de Frank (`BarberPayment` por cierre viejo) |
| 510-604 | Más reparaciones: `ledger_reset_at`, `payment_source`, `CashCut`/`CashMovement`, `is_starting_point` + backfill |
| 606-627 | **Impone el horario dominical 14:00–19:00 (última 18:30) a todos los barberos** |
| 629-645 | Citas activas de Frank a 120 min |
| 646-649 | Métodos de pago `efectivo` y `transferencia` |
| 651-684 | Superusuarios `camilorf`, `cristian.admin`, `soporte_tecnico`: clave de `SEED_*_PASSWORD` o aleatoria impresa al log solo al crearlos |
| 686-717 | Borra usuarios viejos por nombre; retira a `juandavid.castro` y pasa su `Partner` a Cristian |
| 719-751 | Exactamente dos socios activos al 50 % (los demás `is_active=False`, nunca se borran) |
| 753-764 | Usuario `frank` como `operational_admin` |
| 766-786 | Correos de notificación de dos barberos, escritos en el código |
| 788-799 | Reconecta la cuenta huérfana `saban30` (una vez) |
| 801-821 | Reclasifica `expense_type` de materiales y "Pago Diario: Franko" |

Patrón para campos nuevos que producción podría no tener: ver `CLAUDE.md` ("schema-repair fallbacks") y cualquiera de los bloques 200-453 como plantilla. Riesgos de esta capa en `P-A4`, `P-M3`, `P-M10`.

## Almacenamiento

- **Estáticos**: WhiteNoise `CompressedManifestStaticFilesStorage` (`base.py:101-108`, `production.py:79-86`), con `WHITENOISE_USE_FINDERS=True` (`production.py:74`). WhiteNoise 6.12 (no bajar de 6.8; ver `CLAUDE.md` y `VideoPorPartesNoCierraLaConexionTests`).
- **Media**: Cloudinary (`MediaCloudinaryStorage`) en producción si hay credenciales; si no, `media/` en disco (`production.py:87-95`). Es `production.py`, **no** `base.py` como dice `CLAUDE.md` (`P-B4`).
- **Videos de reels**: `RawMediaCloudinaryStorage` para saltarse la validación de Pillow (`apps/barbers/models.py:7-14, 386-390`). Se instancia al importar el módulo, haya o no credenciales.

## Correo

SMTP vía `SMTP_HOST/PORT/USE_TLS/USER/PASSWORD/FROM` (prefijo para no chocar con secretos de build de Railpack) y `SMTP_ADMIN` (destinatario de avisos de reservas) y `SITE_URL` (`base.py:142-152`). Funciones en `apps/bookings/emails.py`:

| Correo | Cuándo |
| --- | --- |
| Confirmación al cliente, aviso al admin, aviso al barbero | Al crear una reserva, en un hilo aparte **después** del commit (`apps/bookings/views.py:244-264`) |
| Recordatorio ~2 h antes | Scheduler cada 15 min, reclamo atómico de `reminder_sent` (`apps/bookings/scheduler.py`) |
| Encuesta post-venta (`/rate/<token>/`) | En el checkout, de forma síncrona (`apps/cashflow/views.py:131-135`); también comando manual `send_post_sale_surveys` |
| Cancelación al barbero | Solo cuando el cliente cancela desde la página "Tu reserva" (`apps/bookings/views.py:1133-1135`), no desde la API de cancelar |
| Servicios sin cerrar / recordatorio de cierre 9 p.m. | Scheduler (`apps/cashflow/alerts.py`) a superadmins activos + operativo |

## Tareas programadas (APScheduler)

`BackgroundScheduler` dentro de procesos web. Se arrancan en `AppConfig.ready()`, salvo bajo `manage.py`, `django-admin`, `seed.py` o pytest, y bajo `runserver` solo en el proceso recargado (`RUN_MAIN`) (`apps/bookings/apps.py:9-26`, `apps/roi/apps.py:9-27`).

| Job | Frecuencia | Dedup entre workers | Dónde |
| --- | --- | --- | --- |
| `booking_reminders` | cada 15 min | `update(reminder_sent=True)` atómico | `apps/bookings/apps.py:41-47` |
| `unclosed_services_alert` | cada 15 min | `Booking.close_alert_sent` | `apps/bookings/apps.py:50-56` |
| `daily_close_reminder` | 21:00 Bogotá | `CashflowAlertLog` único por (tipo, día) | `apps/bookings/apps.py:59-66` |
| `roi_monthly_consolidation` | día 1, 00:05 | ninguno (la consolidación es idempotente) | `apps/roi/scheduler.py:59-67` |

Con `--workers 2` cada worker tiene su propio scheduler: los jobs corren dos veces y se apoyan en esos candados. `CLAUDE.md` solo menciona el de recordatorios (`P-B6`).

## Frontend

### Sitio público

- Plantillas en `templates/public/` con parciales `_head.html`, `_nav.html`, `_pie.html` (+ `_credito_af.html`).
- CSS: `inicio.css` (`in-*`), `paginas.css` (`pg-*`), `reserva.css` (`rsv-*`), `letrero.css` (efectos, cargada al final del `<head>`; el admin no la carga).
- JS: `sitio.js` (común), `inicio.js`, `paginas.js`, `reserva.js`.
- Herencia sin uso: `templates/*.html` en la raíz (`index.html`, `booking.html`, `services.html`, `gallery.html`, `admin_*.html`) y `static/js/booking.js`, `booking-modal.js`, `config.js`, `main.js`, `static/css/modal.css` solo se referencian entre sí (`P-B9`).

Detalle en [dominios/sitio-publico.md](dominios/sitio-publico.md).

### Panel

- `templates/admin/base_admin.html` + una plantilla por página; vista en `apps/users/views.py`, endpoint JSON en el `urls_admin*.py` de la app (convención de `CLAUDE.md`).
- `static/css/admin.css` (bloque "Estructura responsiva", **en curso, sin commitear**), `static/js/admin.js`.
- Helper `window.phoneLinks()` en `base_admin.html` para enlaces tel/WhatsApp.

Detalle en [dominios/panel-admin.md](dominios/panel-admin.md).

## Pruebas

`python manage.py test apps`: **118 pruebas en verde** el 11-dic-2026 en el árbol de trabajo (incluye las 5 de `InsigniaDePerfilTests`, sin commitear; en `HEAD` son 113). Tarda ~200 s. Clases por app en cada dominio y en [invariantes.md](invariantes.md). Los `test_*.py` de la raíz no son pruebas (golpean un servidor vivo y escriben archivos).
