# Producto: qué es y qué hace

## El negocio

**Área 30 Barber Club**, barbería de una sola sede en Restrepo (Meta, Colombia). El sistema cubre tres frentes:

1. **Sitio público** en español para que el cliente vea servicios, equipo y trabajos, y **reserve en línea** (`/reservar/`).
2. **Panel de administración** hecho a mano (no es el admin de Django) para agenda, barberos, clientes, caja y reportes.
3. **Back-office financiero**: cobro de servicios (checkout), comisiones, vales y liquidaciones a barberos, cierre diario, control de caja por efectivo/transferencia, inventario, y ROI mensual repartido entre los dos socios.

Moneda: COP sin centavos (`DecimalField(decimal_places=0)`). Zona horaria: `America/Bogota` (`config/settings/base.py:87`).

Una segunda sede (Cumaral) se construyó en nov-2026 y se **quitó** en dic-2026 porque no abrió (`git log`: `6b2b6f6`, `8e279a2`; migraciones `bookings 0013/0014`, `services 0008`, `barbers 0019`). Hoy no existe ningún concepto de sede en el código. Ver [CLAUDE.md](../../CLAUDE.md) ("Una sola sede").

## Actores

| Actor | Quién es hoy | Cómo entra |
| --- | --- | --- |
| Cliente | Público | Sitio público, sin cuenta. Se identifica por nombre + WhatsApp en cada reserva |
| Socio (superadmin) | Camilo (`camilorf`), Cristian (`cristian.admin`, también barbero) | `/admin-panel/login/` |
| Soporte (superadmin) | `soporte_tecnico` (lo crea `seed.py`) y `soporte` (lo crea `createsoporte`) | idem |
| Admin operativo | Frank (`frank`), líder de piso y barbero | idem |
| Admin de barbería | Rol previsto; no hay cuenta canónica en `seed.py` | idem |
| Barbero | Cada barbero con su `User` enlazado a `Barber.user` | idem; aterriza en su agenda (`apps/users/views.py:26-28`) |
| Sistema | Tareas programadas (APScheduler) y `seed.py` en cada arranque | — |

Juan David (`juandavid.castro`) es ex socio: queda **inactivo** y nunca se borra porque sus cortes de caja y cierres lo referencian con `PROTECT` (`seed.py:689-702`, `apps/cashflow/models.py:419-421,550-552`).

## Roles y permisos

Cuatro roles en `UserProfile.role` (`apps/users/models.py:37-44`): `superadmin`, `operational_admin`, `admin`, `barber`.

### Propiedades de `UserProfile`

Fuente: `apps/users/models.py:62-133`. La última columna dice si alguna vista o plantilla **la consulta de verdad** (búsqueda en `apps/` y `templates/`).

| Propiedad | superadmin | operational_admin | admin | barber | ¿Se usa? |
| --- | :-: | :-: | :-: | :-: | --- |
| `is_superadmin` | ✓ | | | | Sí |
| `is_operational_admin` | | ✓ | | | Sí |
| `is_admin` | ✓ | ✓ | ✓ | | Sí, mucho |
| `is_admin_only` | | | ✓ | | **No** |
| `is_barber` | | | | ✓ | Sí |
| `can_modify_prices` | ✓ | | | | **No** (se aplica con `IsSuperAdminOrReadOnly`) |
| `can_manage_promotions` | ✓ | | | | Sí (sellos) |
| `can_manage_fixed_expenses` | ✓ | | | | **No** (se aplica con `EXPENSE_TYPES_BY_ROLE`) |
| `can_view_audit_log` | ✓ | | | | **No** (página y API dejan entrar también a `admin`: `apps/users/views.py:606`, `apps/analytics/views.py:319-320`) |
| `can_confirm_sales` | ✓ | ✓ | | | Sí (`apps/users/views.py`) |
| `can_do_daily_close` | ✓ | ✓ | | | **No** (se aplica con `IsOperationalAdminOrAbove`) |
| `can_manage_inventory` | ✓ | ✓ | ✓ | | **No** (la API de inventario excluye a `admin`) |
| `can_add_tips` | ✓ | ✓ | | | **No** (un barbero puede mandar propina en su checkout; queda pendiente de aprobación) |
| `can_modify_client_data` | ✓ | | ✓ | | **No** |
| `can_manage_staff` | ✓ | | | | **No** (`admin` puede crear, editar y borrar barberos) |

**Asimetría `is_admin` vs `is_admin_only`**: `is_admin` es verdadero para `admin`, `operational_admin` y `superadmin` (`apps/users/models.py:71-73`); `is_admin_only` solo para `admin` (`:75-78`). En el código casi todo usa `is_admin` o compara `role` a mano; `is_admin_only` no lo usa nadie.

Las propiedades **se solapan** (no son "non-overlapping" como dice `CLAUDE.md`) y la mayoría está muerta: la autorización real vive en las clases DRF, en los decoradores de páginas y en comparaciones `profile.role in (...)` dentro de las vistas. Ver `P-M1`.

### Clases DRF (`apps/users/permissions.py`)

| Clase | Deja pasar | Dónde se usa |
| --- | --- | --- |
| `IsSuperAdmin` (`:5`) | superadmin | caja (movimientos, cortes, borrar cierre/egreso/pago, recalcular), sellos (deshacer canje) |
| `IsSuperAdminOrReadOnly` (`:14`) | lectura: todos; escritura: superadmin | `/api/services/` |
| `IsBatmanOrSuperadmin` (`:30`) | superadmin, admin | borrado masivo de reservas (deshabilitado) y alguna vista de barberos |
| `IsAdminOrAboveWithWriteBatman` (`:39`) | lectura: `is_admin`; escritura: superadmin, admin (**sin** operativo) | `/api/admin/barbers/` |
| `IsOperationalAdminOrAbove` (`:55`) | superadmin, operational_admin | casi toda la caja, inventario, canje de sellos |
| `IsAdminOrAbove` (`:64`) | `is_admin` | clientes, bloqueos, horarios, galería/reels (escritura), stats de admin, auditoría |
| `IsBarberOrAbove` (`:73`) | cualquiera con `profile` | agenda, reservas propias, walk-in, checkout, stats propias |
| `HasProfilePermission` (`:82`) | según `required_permission` | **No se usa** |

Decoradores de páginas del panel (`apps/users/decorators.py`): `staff_required`, `admin_required`, `operational_admin_required`, `superadmin_required`, `role_required(...)`. `permission_required` existe pero no se usa.

### Matriz efectiva (lo que cada rol puede hacer hoy)

Leída de los endpoints, no de las propiedades. ✓ = puede; "propio" = solo lo suyo.

| Acción | superadmin | operativo | admin | barbero | Dónde |
| --- | :-: | :-: | :-: | :-: | --- |
| Ver reservas | ✓ | ✓ | ✓ | propio | `apps/bookings/views.py:641-652` |
| Registrar walk-in | ✓ cualquiera | ✓ cualquiera | ✓ cualquiera | solo a su nombre | `apps/bookings/views.py:288-321` |
| Cancelar / reactivar cita | ✓ | ✓ | — | — | `apps/bookings/views.py:733-737` |
| Marcar cita completada a mano | ✓ | — | — | — | `apps/bookings/views.py:738-739` |
| Editar fecha/hora/cliente/precio | ✓ | ✓ | — | — | `apps/bookings/views.py:743-752` |
| Reagendar (endpoint dedicado) | ✓ | ✓ | — | — | `apps/bookings/views.py:845-848` |
| Borrar reserva | ✓ | — | — | — | `apps/bookings/views.py:834-839` |
| Checkout (cobrar) | ✓ aprobada | ✓ aprobada | ✓ aprobada | propio, queda pendiente | `apps/cashflow/views.py:53-81`, `apps/cashflow/services.py:1276-1279` |
| Aprobar / rechazar venta | ✓ | ✓ | — | — | `apps/cashflow/views.py:1219-1340` |
| Cierre diario | ✓ (elige fecha, bloqueos→avisos) | ✓ jornada en curso | — | — | `apps/cashflow/views.py:147-200` |
| Borrar cierre diario | ✓ | — | — | — | `apps/cashflow/views.py:584` |
| Registrar egreso | ✓ todos los tipos | `variable`, `materials` | — | — | `apps/cashflow/services.py:99-108`, `apps/cashflow/views.py:833` |
| Egreso "no salió de caja" | ✓ | — | — | — | `apps/cashflow/views.py:890` |
| Borrar egreso | ✓ | — | — | — | `apps/cashflow/views.py:919` |
| Dar / anular vale | ✓ | ✓ | — | — | `apps/cashflow/views.py:1750,1826` |
| Liquidar barbero | ✓ | ✓ | — | — | `apps/cashflow/views.py:1854` |
| Borrar liquidación | ✓ | — | — | — | `apps/cashflow/views.py:1963` |
| Movimientos de caja, cortes, punto de partida | ✓ | — | — | — | `apps/cashflow/views.py:2234-2475` |
| Recalcular comisiones pendientes | ✓ | — | — | — | `apps/cashflow/views.py:2179` |
| Inventario (CRUD, ajustes, ventas) | ✓ | ✓ | — | — | `apps/inventory/views.py`, `apps/cashflow/views.py:1488` |
| Crear / editar / borrar barberos | ✓ | solo lectura | ✓ | — | `apps/barbers/views.py:232-275` |
| Bloqueos y horarios de barberos | ✓ | ✓ | ✓ | — | `apps/barbers/views.py:340-811` |
| Precios y catálogo de servicios | ✓ | — | — | — | `apps/services/views.py:15-38` |
| Fechas bloqueadas del local | ✓ | ✓ | ✓ | — | `apps/bookings/views.py:1056-1083` |
| Clientes | ✓ | ✓ | ✓ | — | `apps/clients/views.py` |
| Sellos: ver / canjear / reglas / deshacer | ✓/✓/✓/✓ | ✓/✓/—/— | ✓/—/—/— | — | `apps/clients/views_loyalty.py` |
| ROI | ✓ | — | — | — | `apps/roi/views.py` (`@superadmin_required`) |
| Estadísticas propias (lo ganado) | ✓ | ✓ | ✓ | ✓ | `apps/analytics/views.py:232` |
| Lo vendido (revenue/services) | ✓ | ✓ | ✓ | 403 | `apps/analytics/views.py:17-66` |

## Capacidades por área y reglas vigentes

Detalle, modelos y pruebas en [dominios/](dominios/). Resumen:

### Sitio público ([dominios/sitio-publico.md](dominios/sitio-publico.md))

- Inicio, servicios, profesionales, galería, reels, política de datos, "Tu reserva" (`/reserva/<token>/`) y calificación (`/rate/<token>/`) (`apps/bookings/urls_pages.py`).
- Estilo sobrio (sin 3D ni brillos), fondo de mármol esmeralda, tipografía fija Playfair Display + Montserrat (decisiones del dueño nov-2026, ver `CLAUDE.md`).
- El color de cada servicio se decide por su nombre (Silver/Gold/Diamond) en tres sitios que deben ir a la par: `static/js/reserva.js:78`, `static/js/inicio.js:90`, `static/js/paginas.js:61`.

### Reserva `/reservar/` ([dominios/reservas-y-disponibilidad.md](dominios/reservas-y-disponibilidad.md))

- Una sola página en tres pasos: servicio → día y hora (barbero opcional) → datos. Solo nombre y WhatsApp obligatorios; aceptar datos es obligatorio (`privacy_accepted`), promociones es casilla aparte (`marketing_opt_in`).
- El precio lo pone siempre el servidor (`apps/bookings/views.py:226-231`, `apps/bookings/serializers.py:17-19`).
- "El primero libre": entre los barberos sin cruce, dentro de horario y sin bloqueo, gana el que tenga menos citas no canceladas ese día; empate por `display_order`, `id` (`apps/bookings/views.py:162-184`).
- Servicios "a consulta" no se reservan en línea (400 con `requires_consultation`) (`apps/bookings/views.py:139-148`).
- El cliente cancela desde su enlace firmado con al menos 2 h de anticipación (`apps/bookings/models.py:139-151`).

### Panel ([dominios/panel-admin.md](dominios/panel-admin.md))

- Agenda propia del barbero, reservas, calendario, barberos (horarios, bloqueos, cuentas), clientes, sellos, gráficas, configuración (servicios y fechas bloqueadas), galería, reels, caja, salidas de dinero, inventario, reportes, auditoría, reseñas, servicio manual.
- El teléfono del cliente lo ve todo el personal, barberos incluidos (decisión del dueño oct-2026; `apps/bookings/serializers.py:43-45`).
- El barbero solo ve lo que gana, nunca lo vendido (`apps/analytics/views.py:31-32, 61-62`).

### Caja y comisiones ([dominios/caja-y-comisiones.md](dominios/caja-y-comisiones.md))

- Checkout atómico: crea `Sale` + `Commission`, descuenta inventario por receta, marca la cita `completed` (`apps/cashflow/services.py:1243-1402`).
- Venta del barbero queda **pendiente** hasta que la apruebe operativo o socio; la de admin/operativo/socio nace aprobada (`apps/cashflow/services.py:1276-1279`). Rechazar **borra** la venta y devuelve la cita a `pending` (`apps/cashflow/views.py:1249-1340`).
- Comisión: porcentaje del perfil del barbero (default de modelo 40 %; Frank 50 %, forzado por `seed.py:455-465`). Quién asume el descuento cambia la base (`apps/cashflow/models.py:176-191`). Propina 100 % al barbero.
- Frank cobra en el **cierre diario** (monto editable, puede diferir de lo sugerido; su saldo se deriva, nunca se guarda: `apps/cashflow/services.py:372-446`). El resto se **liquida** desde Caja por período (30 días o mes), indicando efectivo o transferencia (`apps/cashflow/views.py:1856-1962`).
- Control de caja por período entre cortes que deciden los socios (`CashCut`), separado en efectivo y transferencia (`apps/cashflow/services.py:482-604`).

### Salidas de dinero ([dominios/salidas-de-dinero.md](dominios/salidas-de-dinero.md))

- Cuatro modelos: `Expense`, `BarberAdvance` (vale), `BarberPayment` (liquidación / pago de cierre), `CashMovement` (retiro, traslado, inyección, ajuste). Una sola lista: `compute_outflows` (`apps/cashflow/services.py:633`).
- Un egreso cuyo texto parece un vale se rechaza y se manda a "Dar vale" (`apps/cashflow/services.py:42-45,126-133`).
- Los materiales de un servicio piden de qué caja salieron; `none` = no salió de caja (costo sí, saldo no).

### Inventario ([dominios/inventario.md](dominios/inventario.md))

- Productos con stock, mínimo, costo y precio de venta; receta por servicio (`ServiceInventoryItem`) que el checkout descuenta; ventas directas (`InventorySale`) que entran a la caja.

### ROI ([dominios/roi-socios.md](dominios/roi-socios.md))

- Dos socios al 50 % (Camilo, Cristian), forzado en cada arranque (`seed.py:737-768`). Snapshot mensual: bruto − comisiones − egresos operativos − fijos; si hay utilidad se reparte y amortiza aportes (`apps/roi/services.py`). Consolidación automática el día 1 a las 00:05 (`apps/roi/scheduler.py:59-67`).

### Tarjeta de sellos ([dominios/clientes-y-sellos.md](dominios/clientes-y-sellos.md))

- Solo panel (el cliente no la ve, decisión del dueño). Un sello = venta **aprobada** con cita, `base_price >= min_service_price`, `final_price > 0`. Los sellos se recalculan, no se guardan; solo se guardan reglas y canjes (`apps/clients/loyalty.py:1-17`).

### Analítica ([dominios/analitica.md](dominios/analitica.md))

- Estadísticas del barbero por **día del servicio** (`Booking.date`); caja y cierre por **fecha de cobro** (`Sale.created_at`). No mezclarlas (`apps/analytics/barber_stats.py`).
- Bitácora de auditoría (`AuditLog`, `log_audit`) para cobros, aprobaciones, liquidaciones y cambios de estado.
