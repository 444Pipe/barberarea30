# Dominio: servicios

## Modelo `Service` (`apps/services/models.py:4-66`)

| Campo | Notas |
| --- | --- |
| `name`, `slug` (único), `description`, `features` (JSON) | La web pública arma las viñetas desde `description` |
| `category` | `individual`, `silver`, `gold`, `diamond`, `vip`. El **color** en la web no sale de aquí sino del nombre (ver abajo) |
| `price` | COP; lo edita solo un socio |
| `duration_minutes` | Base de la duración de la cita (salvo Frank: 120) |
| `is_active` | Solo los activos se listan y se reservan |
| `exclusive_barber` | Si está, solo ese barbero lo ofrece (`apps/bookings/views.py:166-171, 192-193`) |
| `requires_consultation` | "A consulta": no se reserva en línea, el botón abre WhatsApp; el API responde 400 (`apps/bookings/views.py:139-148`) |
| `includes_beverage` | Dice "descuenta bebida del inventario al confirmar venta" pero **ningún código lo lee** (`P-B9`) |
| `is_popular`, `display_order` | Presentación |

## Catálogo canónico

`seed.py:81-169` define **10** servicios (no 9 como dice `CLAUDE.md`, `P-B3`), espejados en `apps/services/management/commands/seed_services.py:18-100`:

| Slug | Nombre | Precio en código | Min |
| --- | --- | --: | --: |
| `diseno-de-cejas` | Diseño de cejas | 5.000 | 15 |
| `diseno-de-barba` | Diseño de barba | 15.000 | 20 |
| `silver-premium` | Silver Premium | 30.000 | 60 |
| `servicio-silver-dama` | Servicio Silver Dama | 35.000 | 60 |
| `color-cabello` | Color (a consulta, `vip`) | 0 | 120 |
| `silver-premium-barba` | Silver premium + Barba | 40.000 | 80 |
| `servicio-gold-dama` | Servicio Gold Dama | 50.000 | 90 |
| `gold-exclusive` | Gold Exclusive | 65.000 | 90 |
| `servicio-diamond-vip-dama` | Servicio Diamond VIP Dama | 70.000 | 120 |
| `diamond-vip` | Diamond VIP | 115.000 | 120 |

Los precios de producción pueden ser otros: `seed.py` **no** pisa el precio de un servicio existente (`seed.py:178-182`). Pero en cada arranque:

- desactiva **todos** los servicios y reactiva solo los 10 (`seed.py:171-187`): un servicio creado por un socio desde Configuración se apaga en el siguiente deploy; apagar uno canónico no dura (`P-M3`);
- sobreescribe nombre, descripción, características y duración de los canónicos con los del código (`seed.py:183-185`);
- borra por nombre una lista de servicios de prueba (`seed.py:193-197`).

`seed_services` (y `/init-soporte/`) hace lo mismo pero **sí pisa el precio** (`update_or_create` con `price` en `defaults`, `seed_services.py:105-109`) y además crea el usuario `admin`/`admin123` (`P-A3`).

## Servicio manual (`/admin-panel/manual-service/`)

Vista `admin_manual_service_view` (`apps/users/views.py:642-783`), operativo y socios. Crea una cita `confirmed`, `is_walk_in=True`, con mano de obra + materiales como precio (`manual_labor_cost`, `manual_materials_cost`). Si el nombre del servicio no existe, **crea un `Service` nuevo inactivo** con precio 0 (`:688-699`). Sin barbero elegido, por defecto Frank. Valida cruces y bloqueos con `check_booking_conflict` (el bloqueo de inactividad se puede forzar) pero no el horario del barbero ni bloquea la fila del barbero (`P-M5`). Desde mayo-2026 se crea `confirmed`, no `completed`, para que pase por checkout (`git show 6770249`).

En el checkout, mano de obra y materiales reemplazan `base_price` y los materiales generan un egreso (ver [caja-y-comisiones.md](caja-y-comisiones.md#checkout)).

## Color por nombre en la web

Silver = plata `#c9ced6`, Gold = oro `#C9A24A`, Diamond = diamante `#8fd3e8`; sin nivel = crema; "a consulta" = verde. Se decide por el nombre en tres funciones que deben ir a la par: `tierClass` (`static/js/reserva.js:78`), `tierOf` (`static/js/inicio.js:90`), `tierOf` (`static/js/paginas.js:61`), con sus CSS. Ver `CLAUDE.md`.

## Endpoints

| Ruta | Permiso | Notas |
| --- | --- | --- |
| `GET /api/services/` | público | activos, por precio, sin paginar (`apps/services/views.py:15-31`) |
| `POST /api/services/` | superadmin | slug único generado del nombre |
| `GET/PUT/PATCH/DELETE /api/services/<id>/` | lectura pública; escritura superadmin (`:34-38`) | `DELETE` borra de verdad; reservas y ventas quedan con `service=NULL` |
| `GET /api/servicios-nativos/` | público | lista ligera para JS (`:42-52`) |

## Invariantes

- El precio de una reserva sale de `Service.price`, nunca del request (I-2).
- Solo un socio cambia precios (`IsSuperAdminOrReadOnly`, `apps/users/permissions.py:14-27`).

## Pruebas

No hay clase de prueba propia. Indirectas: `AgendaCortaTests` y `BookingBlockTests` reservan servicios; `UnaSolaSedeTests` (`apps/bookings/tests.py:507`).

## Huecos de prueba

- Permisos de escritura del API de servicios (SEC-05 de la auditoría).
- Servicios "a consulta" y `exclusive_barber` en la creación.
- `seed.py` / `seed_services`: activación, precios.
