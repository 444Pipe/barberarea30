# Dominio: panel de administración

Hecho a mano (HTML + JS vanilla + Tailwind por CDN), no es el admin de Django. Convención para una página nueva: vista en `apps/users/views.py`, plantilla en `templates/admin/`, endpoint JSON en el `urls_admin*.py` de la app (`CLAUDE.md`, "Conventions").

## Páginas (`apps/users/urls.py`, vistas en `apps/users/views.py`)

| Ruta `/admin-panel/…` | Decorador | Quién entra | Plantilla |
| --- | --- | --- | --- |
| `login/`, `logout/` | — | público | `admin/login.html` |
| `''` (dashboard) | `staff_required` (`:41`) | todo el personal | `admin/dashboard.html` |
| `calendar/` | `staff_required` (`:156`) | todos | `admin/calendar.html` |
| `bookings/` | `staff_required` (`:186`) | todos (barbero ve las suyas) | `admin/bookings.html` (+ modal walk-in, `_walkin_context` `:169-184`) |
| `mis-reservas/` | `staff_required` (`:200`) | todos | — |
| `barbers/` | `admin_required` (`:222`) | admin, operativo, socios | `admin/barbers.html` |
| `barbers/my-agenda/` | `staff_required` (`:232`) | todos | `admin/barber_agenda.html` (`/api/admin/my-agenda/`) |
| `mis-estadisticas/` | `staff_required` (`:243`) | todos | `admin/barber_stats.html` |
| `clients/` | `admin_required` (`:254`) | admin+ | `admin/clients.html` |
| `sellos/` | `admin_required` (`:264`) | admin+ | `admin/loyalty.html` |
| `charts/` | `admin_required` (`:278`) | admin+ | `admin/charts.html` |
| `settings/` | `role_required('superadmin','admin')` (`:288`) | socios y admin (servicios: escribir solo socios) | `admin/settings.html` |
| `gallery/`, `reels/` | `staff_required` (`:298, 308`) | todos (escribir: admin+, `P-B15`) | `admin/gallery.html`, `admin/reels.html` |
| `cashflow/` | `operational_admin_required` (`:326`) | operativo y socios | `admin/cashflow.html` |
| `expenses/` ("Salidas de dinero") | `operational_admin_required` (`:435`) | operativo y socios | `admin/expenses.html` |
| `inventory/` | `operational_admin_required` (`:572`) | operativo y socios | `admin/inventory.html` |
| `reports/` | `superadmin_required` (`:592`) | socios | `admin/reports.html` |
| `audit-log/` | `role_required('superadmin','admin')` (`:606`) | socios y admin | `admin/audit_log.html` |
| `reviews/` | `superadmin_required` (`:618`) | socios | `admin/reviews.html` |
| `manual-service/` | `operational_admin_required` (`:642`) | operativo y socios | `admin/manual_service.html` (POST a la misma URL) |
| `roi/…` | `superadmin_required` | socios | `admin/roi_dashboard.html` |

Sin permiso, `role_required` deja la sesión y redirige al dashboard (o a la agenda si es barbero) con un mensaje (`apps/users/decorators.py:7-28`).

Context processors: `admin_badges` (contadores) y `admin_role_badge` (insignia, **en curso, sin commitear**) (`apps/users/context_processors.py`).

## Reglas de UI vigentes

- El teléfono del cliente se muestra a todo el personal; enlaces con `window.phoneLinks()` (`templates/admin/base_admin.html:314`).
- El barbero ve "Ganas" en vez del precio y nunca lo vendido (`apps/analytics/barber_stats.py`, `include_sales_amounts=False`).
- El modal de walk-in del barbero solo lo muestra a él (`_walkin_context`, prueba `test_modal_walkin_del_barbero_solo_muestra_su_nombre`).

### Estructura responsiva (dic-2026) — **en curso, sin commitear**

Cambios en `static/css/admin.css` (bloque "Estructura responsiva"), `templates/admin/base_admin.html` y 12 plantillas más, `templates/admin/_role_chip.html`, `static/images/logo_area30_panel.webp`, más la sección correspondiente de `CLAUDE.md`. Reglas: logo original en el menú, insignia de perfil, `.admin-content { overflow-x: clip }`, rejillas con `minmax(0, 1fr)`, centrado seguro de modales, `.rtable` (tablas → tarjetas bajo 768 px), campos a 16 px en táctil, menú lateral que se cierra con Esc / toque fuera. Verificación exigida: 320–1920 px y celular acostado. Producción todavía no lo tiene.

## Endpoints que consume

Ver cada dominio. Todas las llamadas del panel usan sesión + `X-CSRFToken`.

## Pruebas

- `InsigniaDePerfilTests` (`apps/users/tests.py:51`, sin commitear): etiquetas por rol, soporte, socio-barbero, sin sesión, panel con logo e insignia.
- `BarberPaymentTests.test_la_pantalla_de_caja_renderiza_el_boton_de_detalle` (`apps/cashflow/tests.py:200`), `ConciliacionCajaTests.test_la_pantalla_de_salidas_muestra_el_mismo_total` (`:390`), `TarjetaDeSellosTests.test_pagina_del_panel` (`apps/clients/tests.py:184`), `BookingBlockTests.test_modal_walkin_del_barbero_solo_muestra_su_nombre` (`apps/bookings/tests.py:186`).

## Huecos de prueba

- Acceso por rol a cada página (decoradores) sin pruebas sistemáticas.
- El JS del panel no tiene pruebas; los anchos de pantalla se verifican a mano.
