# Traslados de barberos entre sedes: tareas

Requisitos: [requirements.md](requirements.md) · Diseño: [design.md](design.md).
Cada tarea dice qué criterios cubre. Se marca `[x]` cuando su prueba pasa con
`python manage.py test apps`.

## Fase 1: traslados y web de Restrepo (esta rama: `feat/traslados-sedes`)

### Modelo y datos
- [x] **T1** `Barbershop.city`, `label`, `main()`, `resolve()` + migración `users/0003`. *(1.2)*
- [x] **T2** `BarberTransfer` + `applies_to` (días, cada N semanas) + migración `barbers/0017`. *(3.1, 3.2)*
- [x] **T3** `Barber.transfer_on()` / `sede_on()`, el más reciente gana. *(3.3, 3.5)*
- [x] **T4** `apps/users/sedes.py::consolidate_legacy_sedes()` + llamarla en `seed.py`; autocuración de `city` y de la tabla nueva **antes** del `get_or_create(id=1)`. *(1.1)*
- [x] **T5** `seed_services` y `BarberAdminSerializer.create()` usan `Barbershop.main()`. *(2.1)*

### Reglas de reserva
- [x] **T6** `barber_availability_view` con `?sede=` → `away` / `away_sede`. *(4.1, 4.2)*
- [x] **T7** `_slot_problem(sede=…)` + `_create_booking` (público con sede, walk-in sin sede, "El primero libre"). *(4.3, 4.4, 4.5)*
- [x] **T8** `obtener_barberos_nativos`, `BarberPublicListView`, `HomeView` filtran por sede. *(4.6, 4.7)*

### API del panel
- [x] **T9** `sedes/` (GET, POST) y `sedes/<id>/` (PATCH) con permisos y validaciones de desactivar. *(1.2, 1.3, 1.4)*
- [x] **T10** `barbers/<id>/transfers/` (GET, POST con `conflicts`), `…/<tid>/` (DELETE), `…/home/` (POST). *(2.2, 3.1, 3.4–3.7)*
- [x] **T11** `admin_my_agenda_view`: `sede` por día. `BarberAdminSerializer`: `sede`, `sede_today`. *(5.1, 5.2)*

### Pantallas
- [x] **T12** Modal de Barberos: pestaña **Sede** (sede base, formulario de traslado con vista previa, lista, conflictos, bloque de sedes para socios). *(2.2, 3.x)*
- [x] **T13** Tarjetas de barberos: chip de sede base y "Hoy en …". *(5.2)*
- [x] **T14** Agenda del barbero: chip "En …" en día y semana. *(5.1)*
- [x] **T15** `/reservar/`: "En Cumaral este día" para el barbero fuera. *(4.1)*

### Cierre
- [x] **T16** `TrasladosSedeTests` (todos los criterios de arriba) y suite completa en verde.
- [x] **T17** `CLAUDE.md`: sección "Sedes y traslados".

> **Verificación (1-dic-2026):** 108 pruebas en verde (94 de antes + 14 nuevas).
> Prueba de humo contra `bookings.db`: consolidación de la sede duplicada,
> página de Barberos con la pestaña Sede, agenda, `/reservar/`, inicio y las
> APIs. El JS pasó `node --check`. **No se probó a mano en un navegador ni en
> el celular:** revisarlo antes de anunciarlo al equipo.

- [x] **T18** Quitar el límite de 8 barberos (serializer + botón del panel). *(6.1)*

## Fase 2: Cumaral recibe reservas por la web, sin caja

Decidido por el dueño el 1-dic-2026 (P1–P3, P5 y P6 en [requirements.md](requirements.md)).
**En espera: no se empieza hasta que Cristian revise esta spec (P6).**

### Datos
- [ ] **F2.1** `Booking.sede` (FK null) + migración con backfill a la principal + autocuración en `seed.py`. *(D7)*
- [ ] **F2.2** Se llena al crear (web: la pedida; walk-in y servicio manual: `sede_on`) y se recalcula al reagendar en el panel. *(7.3)*

### Web pública
- [ ] **F2.3** `GET /api/sedes/` pública (activas: id, ciudad, dirección, WhatsApp).
- [ ] **F2.4** `/reservar/`: paso "¿En qué sede?" si hay 2 o más; `?sede=` por id o ciudad; la sede viaja en barberos, disponibilidad y POST; el "¿Lo de siempre?" recuerda la sede. *(7.1–7.3)*
- [ ] **F2.5** Resumen, pantalla final, correo de confirmación, recordatorio y página de la cita con sede y dirección; WhatsApp de la sede. *(7.4, 7.5)*

### Panel
- [ ] **F2.6** Lista de citas y agenda: sede en cada cita y filtro por sede. *(7.6)*
- [ ] **F2.7** Editar dirección y WhatsApp de cada sede (socios). *(7.7)*
- [ ] **F2.8** Caja: excluir citas de sedes sin caja de "por cobrar", de la alerta de servicios sin cerrar y del chequeo del cierre del día. *(8.1)*
- ~~**F2.9** Botón "Atendida (sin cobro)"~~: descartado, las citas de Cumaral no se cierran (P5). *(8.2)*

### Cierre
- [ ] **F2.10** Pruebas por criterio (7.x, 8.x) + suite completa + `CLAUDE.md`.
- [ ] **F2.11** Probar a mano en el celular: reservar en Cumaral de punta a punta.
