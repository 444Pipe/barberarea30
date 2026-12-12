# Dominio: analítica, reportes y auditoría

## Estadísticas del barbero (`apps/analytics/barber_stats.py`)

- Regla de atribución (oct-2026): una venta cuenta el **día del servicio** (`Booking.date`), no el del cobro (`Sale.created_at`) (`:1-18`). Caja y cierre siguen por fecha de cobro: no mezclar las dos vistas.
- "Vendido" = `final_price` (sin propina); "Ganado" = `Commission.total_earnings`. Rechazadas fuera; pendientes cuentan pero se informan aparte (`sales_for_period`, `:30-43`).
- `compute_barber_stats` (`:102-227`) con comparación contra el período anterior; `_only_earnings` (`:229-240`) quita todo monto de venta para el barbero.
- La usan `GET /api/admin/stats/barber/` (`apps/analytics/views.py:232-279`, `include_sales_amounts=is_admin`, `show_sold`, `can_pick_barber`) y el dashboard del barbero. Qué barbero se consulta lo resuelve `resolve_target_barber` (`apps/barbers/access.py:16-42`): el barbero solo el suyo; admin+ cualquiera con `?barber=`.

## Endpoints (`/api/admin/`, `apps/analytics/urls.py`)

| Ruta | Permiso | Notas |
| --- | --- | --- |
| `stats/dashboard/` | `IsBarberOrAbove` | tarjetas del dashboard (`views.py:132-230`) |
| `stats/barber/` | `IsBarberOrAbove` | ver arriba |
| `stats/revenue/` | `IsBarberOrAbove`, barbero puro → 403 | basado en `Sale.final_price` aprobadas (`views.py:16-55`) |
| `stats/services/` | `IsBarberOrAbove`, barbero puro → 403 | cuenta `Booking` `completed` por servicio (`views.py:57-73`) |
| `stats/barbers/performance/`, `stats/heatmap/` | `IsAdminOrAbove` | `views.py:75-130` |
| `notifications/` | `IsAdminOrAbove` | `views.py:281-308` |
| `audit/logs/` | `IsAdminOrAbove` + solo `superadmin`/`admin` en la vista | `views.py:310-346` |
| `reports/monthly/` | `IsAdminOrAbove` + solo `superadmin` en la vista | `views.py:348-…`; desglosa egresos por categoría |
| `/api/admin/barbers/<id>/stats/` | `IsAdminOrAbove` | `apps/barbers/views.py:277-318` |

## Bitácora

- `AuditLog` (`apps/analytics/models.py:5-58`): usuario, acción (`create`, `update`, `delete`, `login`, `logout`, `price_change`, `promotion`, `daily_close`, `payment`, `refund`, `inventory`, `commission`…), modelo, id, `changes`, IP, `extra_data`.
- `log_audit(...)` (`:61-…`): la llaman el checkout, aprobar/rechazar, liquidaciones, cambios de estado de reservas, ventas de inventario, cierres.
- Página `/admin-panel/audit-log/`: socios y admin. `UserProfile.can_view_audit_log` (solo socios) no se usa (`P-M1`).

## Middleware de errores

`CatchAllExceptionMiddleware` (`apps/analytics/middleware.py:10-33`), último de `MIDDLEWARE` (`config/settings/base.py:52`): deja pasar `Http404`/`PermissionDenied`; cualquier otra excepción se registra y responde JSON 500, con detalle solo si `DEBUG`. Ojo: algunas vistas capturan la excepción antes y devuelven su texto igualmente (p. ej. checkout, `apps/cashflow/views.py:125-126`; servicio manual).

## Invariantes

- I-23 (el barbero solo ve lo que gana) e I-24 (día del servicio vs fecha de cobro) en [../invariantes.md](../invariantes.md).

## Pruebas

- `BarberStatsTests` (`apps/analytics/tests.py:24`): día del servicio, vendido vs ganado, rechazadas fuera y pendientes marcadas, solo las del barbero, el barbero solo recibe lo que gana, el admin sí ve lo vendido, dashboard del barbero por día del servicio.
- `VideoPorPartesNoCierraLaConexionTests` (`apps/analytics/tests.py:128`).

## Huecos de prueba

- Reporte mensual, heatmap, rendimiento, notificaciones, bitácora.
- 403 de `stats/revenue/` para el barbero (sí está la de `stats/barber/`).
