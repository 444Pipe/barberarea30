# 009 · Servicio manual de Franko al 60 % — Diseño

- **Estado:** **Desplegada** (22-dic-2026).

- **Dato:** `Barber.manual_service_percentage` (nuevo, opcional). Migración `barbers 0024` lo pone en 60 para el barbero "Frank*" del local (no el independiente). Vacío = el % del perfil.
- **Cómo se reconoce una cita de Servicio manual:** `Booking.manual_labor_cost` no es nulo (solo lo guarda `admin_manual_service_view`; el walk-in de Keratina/Color con precio acordado no lo usa).
- **Regla única:** `resolve_commission_rate(barber, service, rules=None, manual=False)` (`apps/cashflow/services.py`). Paso 0 nuevo: con `manual=True` y `barber.manual_service_percentage` → `(pct, 'service')`. Al devolver `'service'`, `process_checkout` ya calcula sobre el total (los materiales no bajan la base) y "Recalcular pendientes" / el detector de diferencias no la tocan (solo miran `'profile'`).
- **Llamadas:** `process_checkout` (manual = `booking.manual_labor_cost is not None`; la nota de auditoría dice "(Servicio manual)") y el estimado de la agenda (`apps/bookings/views.py`).
- **Página:** `templates/admin/manual_service.html`: la opción del barbero lleva `data-manual-pct`; `refreshCommissionHints()` muestra el aviso `#ms-manual-notice` y cambia los textos de mano de obra y materiales.
- **Pruebas:** `apps/cashflow/tests.py::ServicioManualFrankoTests` (8).
