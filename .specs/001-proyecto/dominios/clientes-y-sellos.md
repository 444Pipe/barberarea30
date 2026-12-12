# Dominio: clientes y tarjeta de sellos

## Clientes

No hay un maestro de clientes en uso: la lista se **deriva de las reservas** agrupando por teléfono (`apps/clients/views.py:10-83`): visitas, gastado (Σ `Booking.price` de citas no canceladas), última visita; nombre y correo de la cita más reciente; tope de 100 filas. Historial por teléfono en `clients/<phone>/history/` (`:85-116`).

Los modelos `Client` y `MembershipTier` (`apps/clients/models.py:5-51`) existen pero **ningún código los usa** (`P-B9`). `UserProfile.can_modify_client_data` tampoco (`P-M1`).

El teléfono del cliente lo ve todo el personal, barberos incluidos (decisión del dueño oct-2026): `BookingAdminSerializer` no lo oculta (`apps/bookings/serializers.py:43-45`); en JS se usa `window.phoneLinks()` (`templates/admin/base_admin.html:314`), en plantillas `Booking.phone_digits`.

## Tarjeta de sellos (prueba, nov-2026, solo panel)

Página `/admin-panel/sellos/` (`templates/admin/loyalty.html`, vista `admin_loyalty_view`, `apps/users/views.py:264-276`), API en `apps/clients/views_loyalty.py`, cálculo en `apps/clients/loyalty.py`. **El cliente no ve nada** y no debe conectarse al sitio público sin que el dueño lo pida (`CLAUDE.md`).

### Modelos

- `LoyaltySettings` (`apps/clients/models.py:54-83`): una fila (`load()`); `stamps_required` 10, `min_service_price` 30.000, `expiry_months` 6 (0 = no vencen), `reward_note`.
- `LoyaltyRedemption` (`:85-…`): canje por `phone` normalizado, `stamps_used`, `redeemed_at`, `redeemed_by`.

### Reglas (`apps/clients/loyalty.py`)

- Un sello = una venta **aprobada** (`approval_status='approved'`), ligada a una cita no cancelada, con `base_price >= min_service_price` y `final_price > 0` (el premio cobrado en $0 no suma) (`:44-60`).
- Los sellos **no se guardan**: se recalculan cada vez; una venta rechazada deja de contar sola y un cambio de reglas aplica de inmediato.
- Clave de la tarjeta: `phone_key` = solo dígitos, sin el 57 si son 12 dígitos (`:29-35`).
- Cada sello vence `expiry_months` después del **día del servicio** (`add_months`, `:38-42`).
- Un canje gasta, en su fecha, los sellos vigentes más antiguos (`_build_card`, `:63-…`).

### Permisos

| Acción | Quién | Dónde |
| --- | --- | --- |
| Ver tarjetas y una tarjeta | `IsAdminOrAbove` | `views_loyalty.py:30, 57` |
| Canjear | operativo y socios (`IsOperationalAdminOrAbove` ≈ `can_confirm_sales`) | `:69` |
| Deshacer un canje | socios | `:101` |
| Cambiar reglas | `IsAdminOrAbove` + `can_manage_promotions` (socios) | `:111-124` |

## Endpoints (`/api/admin/`)

`clients/`, `clients/<phone>/history/`, `loyalty/`, `loyalty/settings/`, `loyalty/redemptions/<pk>/`, `loyalty/<phone>/`, `loyalty/<phone>/redeem/` (`apps/clients/urls.py`; `settings/` y `redemptions/` van antes de `<phone>/`).

## Invariantes

- I-22 (sello solo con venta aprobada) en [../invariantes.md](../invariantes.md).

## Pruebas

`TarjetaDeSellosTests` (`apps/clients/tests.py:27`): solo suma la venta aprobada, desde 30.000 y el gratis no, mismo celular escrito distinto, vencimiento a 6 meses, fin de mes, cambiar reglas recalcula, canje gasta los más antiguos, permisos del canje, deshacer canje, solo socios cambian reglas, lista y búsqueda, página del panel.

`UnaSolaSedeTests.test_clientes_cuenta_visitas_y_gastado` (`apps/bookings/tests.py:554`).

## Huecos de prueba

- Historial por teléfono; tope de 100 clientes sin paginar.
