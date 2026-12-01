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

## Fase 2: Cumaral en la web y plata por sede (pendiente de P1–P3)

Se arranca solo cuando Cristian responda las preguntas abiertas de
[requirements.md](requirements.md#preguntas-abiertas-para-cristian).

- [ ] Guardar `sede` en `Booking` (y heredarla en `Sale`) con backfill desde `sede_on()`.
- [ ] Selector de sede en `/reservar/` (+ `?sede=` en enlaces), dirección y WhatsApp por sede en la página y en los correos.
- [ ] Agenda y lista de citas del panel filtrables por sede.
- [ ] `BlockedDate` por sede (o global si `sede` vacía).
- [ ] Caja, cierre diario, egresos y ROI por sede, si P2 dice que van separados. Ojo con el invariante de `compute_outflows` (ver `CLAUDE.md`).
- [ ] Revisar el límite de 8 barberos (P3).
