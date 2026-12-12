# 002 · Servicio de keratina — Tareas

- **Estado:** Borrador
- **Fecha:** 2026-12-11
- **Origen:** WhatsApp 11-dic-2026 (Cristian → Juan). Ver `requirements.md` y `design.md`.

> **Antes de empezar:** P-1 y P-2 ya están respondidas (Cristian, 11-dic-2026, confirmado por Juan): keratina y Color son **solo de Frank** y Color se queda. Falta **P-3** (domingos). Las tareas marcadas con *(P-n)* dependen de esa respuesta. Las demás se pueden hacer ya.
> La comisión del 60 % de Frank en Keratina y Color va en la spec 006; aquí no se toca.
> Pruebas siempre con `python manage.py test apps` o `apps.<app>`; nunca `manage.py test` sin etiqueta.
> `templates/admin/bookings.html` y `barbers.html` tienen cambios sin commitear de otro trabajo: hay que trabajar sobre ese estado, no revertirlo.

## Fase 0 · Decisiones
- [ ] **T0.1** Llevar a Cristian las preguntas que siguen abiertas (P-2b, P-3 a P-6 y P-8 a P-11) y anotar las respuestas en `requirements.md`. P-1, P-2 y P-7 ya están respondidas.
  - Verificación: cada pregunta tiene su respuesta y la fecha.

## Fase 1 · Catálogo oficial que no se pierda
- [ ] **T1.1** Agregar los campos `price_to_define` y `ends_before_close` *(P-3)* a `Service`, junto con `Service.clean()` (no se permiten `price_to_define` y `requires_consultation` a la vez).
  - Archivos: `apps/services/models.py`, `apps/services/migrations/0009_*.py` (`makemigrations services`).
  - Verificación: `python manage.py makemigrations --check` no deja nada pendiente y `migrate` corre en limpio sobre una **copia** de `bookings.db`.
- [ ] **T1.2** Crear `apps/services/catalog.py` con `CANONICAL_SERVICES` (los 10 actuales + Keratina) y `sync_canonical_services()`, que conserva el precio de lo que ya existe.
  - Archivos: `apps/services/catalog.py` (nuevo).
  - Verificación: prueba `CatalogoOficialTests` (T6.1).
- [ ] **T1.3** Hacer que `seed.py` (líneas 76-187) y `seed_services` usen `sync_canonical_services()`. `seed_services` deja de sobrescribir precios.
  - Archivos: `seed.py`, `apps/services/management/commands/seed_services.py`.
  - Verificación: correr `python seed.py` dos veces sobre una copia de `bookings.db` (`DATABASE_URL=sqlite:///<copia>`, más `SECRET_KEY` de prueba, porque con `DATABASE_URL` las settings exigen clave): keratina sigue activa y los precios no cambian.
- [ ] **T1.4** Autocuración en `seed.py` de las dos columnas nuevas (patrón de las líneas 227-241), puesta **antes** de la sincronización de servicios.
  - Archivos: `seed.py`.
  - Verificación: en una copia de la base sin la columna (borrada a mano en la copia), `seed.py` la crea y la sincronización no falla.
- [ ] **T1.5** Clave `exclusive_to_frank` en Keratina **y en Color**: `sync_canonical_services` asigna `exclusive_barber = get_frank_barber()` solo si está vacío. Si no encuentra a Frank, no hace nada y no falla.
  - Archivos: `apps/services/catalog.py`.
  - Verificación: `CatalogoOficialTests` (con Frank, sin Frank y con otro exclusivo ya guardado).

## Fase 2 · Duración y horario
- [ ] **T2.1** **(Obligatoria: keratina es solo de Frank.)** Frank: `effective_duration_minutes` y `occupied_minutes` usan `max(120, …)`.
  - Archivos: `apps/barbers/models.py:277-300`.
  - Verificación: `DuracionFrankTests` y las pruebas de bloqueos de `apps/bookings/tests.py` siguen en verde (`test_bloqueo_parcial_cuenta_las_2h_de_frank`).
- [ ] **T2.2** *(P-3)* `Barber.booking_window_for(service, fecha)`, que quita `last_start` cuando el servicio tiene `ends_before_close`. Usarlo en la disponibilidad, en `_slot_problem` y en reagendar.
  - Archivos: `apps/barbers/models.py`, `apps/barbers/views.py:116`, `apps/bookings/views.py:101-105, 912-914`.
  - Verificación: `KeratinaTests` (el domingo termina a las 15:00; un servicio de 60 minutos sigue ofreciendo 18:30).
- [ ] **T2.3** Regla única `exclusive_barber_problem(service, barber)` y usarla en los caminos que hoy no revisan la exclusividad: servicio manual y `PATCH` de la cita. `_create_booking` la usa para el mensaje ("Keratina solo la hace Franko").
  - Archivos: `apps/bookings/validators.py`, `apps/bookings/views.py:192-193, 765-780`, `apps/users/views.py:691`.
  - Verificación: `SoloFrankTests` (ver `design.md` §4).

## Fase 3 · API y sitio público
- [ ] **T3.1** Exponer `price_to_define` y `ends_before_close` (`exclusive_barber_id` ya sale en `servicios-nativos`).
  - Archivos: `apps/services/serializers.py`, `apps/services/views.py:54-60`.
  - Verificación: prueba sobre `/api/servicios-nativos/`.
- [ ] **T3.2** `/reservar/`: helpers `priceText`/`durText`; tarjetas, resumen y confirmación ("Según valoración", "4 h", "Se define en el local"); ordenar en el navegador (precio fijo → a definir → a consulta). `barbersFor` ya muestra solo a Frank por `exclusive_barber_id`: comprobarlo, sin cambios.
  - Archivos: `static/js/reserva.js` (65, 191-196, 307-326, 474-490, 682-707), `static/css/reserva.css` si hace falta.
  - Verificación manual: reservar keratina en celular y computador; no abre WhatsApp; el evento de calendario dura 4 h.
- [ ] **T3.3** `/services/`: tarjeta de keratina con "Según valoración" y botón Reservar.
  - Archivos: `static/js/paginas.js:74-96, 130-132`.
  - Verificación manual: `/services/` con el filtro "Otros".
- [ ] **T3.4** "Tu reserva": "Se define en el local" mientras el precio sea 0.
  - Archivos: `templates/public/booking_detail.html:53`.
  - Verificación: prueba de plantilla en `KeratinaTests`.
- [ ] **T3.5** *(P-9 = verde)* Si se decide color verde, cambiarlo a la par en `tierClass`/`tierOf` de `reserva.js`, `inicio.js` y `paginas.js` (y en sus CSS).
  - Verificación manual: las tres páginas muestran el mismo color.

## Fase 4 · Panel
- [ ] **T4.1** Walk-in: "Keratina — precio a definir" en la lista, y ocultar los servicios cuyo `exclusive_barber_id` es otro barbero que el elegido (o el propio, si entra un barbero).
  - Archivos: `templates/admin/bookings.html` (relleno de `#walkin-service`).
  - Verificación manual: entrar como un barbero que no es Frank (no ve Keratina ni Color) y como Frank (sí los ve).
- [ ] **T4.2** Agenda: `price_to_define` en cada cita y "Precio por definir" en lugar de "Ganas ~$0".
  - Archivos: `apps/bookings/views.py:540-570`, `templates/admin/barber_agenda.html:137-138, 504`.
  - Verificación: prueba sobre el JSON de la agenda + revisión manual.
- [ ] **T4.3** Cobro: el campo obligatorio "Precio acordado" en el modal; `service_price` en `checkout_booking_view`; `base_price_override` en `process_checkout`; registro en la bitácora.
  - Archivos: `apps/bookings/serializers.py` (`service_price_to_define`), `templates/admin/bookings.html` (`openCheckout`, `updateCheckoutTotal`, envío), `apps/cashflow/views.py:53-139`, `apps/cashflow/services.py:1243-1300`.
  - Verificación: `CobroPrecioADefinirTests`; el modal revisado de 320 a 1920 px y con el celular acostado.
- [ ] **T4.4** Servicio manual, formulario: aviso en vivo si el nombre es "Keratina" o "Color" y el barbero elegido no es Frank (el servidor igual lo rechaza, T2.3).
  - Archivos: `templates/admin/manual_service.html`.
  - Verificación manual.
- [ ] **T4.5** Configuración: mostrar "Según valoración" y la nota de que lo demás de los servicios oficiales se repone en cada despliegue.
  - Archivos: `templates/admin/settings.html:233-260, 302-310`.
  - Verificación manual.
- [ ] **T4.6** Servicio manual: preferir el servicio activo al buscar por nombre.
  - Archivos: `apps/users/views.py:691`.
  - Verificación: prueba con un "Keratina" inactivo y el oficial activo; usa el oficial.

## Fase 5 · Correos (opcional)
- [ ] **T5.1** Línea "El precio se define en el local" en la confirmación al cliente cuando `price_to_define`.
  - Archivos: `templates/emails/booking_confirmation.html`.
  - Verificación: prueba con el backend de correo `locmem`.

## Fase 6 · Pruebas y documentación
- [ ] **T6.1** `apps/services/tests.py` (nuevo): `CatalogoOficialTests`.
- [ ] **T6.2** `apps/barbers/tests.py`: `DuracionFrankTests`.
- [ ] **T6.3** `apps/bookings/tests.py`: `KeratinaTests` y `SoloFrankTests` (ver `design.md` §4).
- [ ] **T6.4** `apps/cashflow/tests.py`: `CobroPrecioADefinirTests`; `ConciliacionCajaTests` sin cambios y en verde.
- [ ] **T6.5** `apps/clients/tests.py`: sello por keratina aprobada.
- [ ] **T6.6** Correr `python manage.py test apps` completo, todo en verde.
- [ ] **T6.7** Actualizar CLAUDE.md (lo hace quien implementa): número de servicios oficiales, la marca "precio a definir", la regla de domingo para servicios largos, Frank `max(120, …)`, que `seed_services` ya no pisa precios y el catálogo en `apps/services/catalog.py`.

## Lista de despliegue
- [ ] P-1 y P-2 aplicadas (solo Frank, Color se queda). P-3 respondida (o el valor por defecto aceptado por escrito).
- [ ] **Revisión de producción en modo solo lectura** (la hace Juan por la vía de siempre; no se escribe nada): `Service.objects.filter(name__icontains='keratin').values('id','slug','name','is_active','price','duration_minutes')` y `Service.objects.filter(slug='keratina').exists()` y `Service.objects.filter(slug__in=['color','keratina']).values('slug','exclusive_barber__display_name')`. Si Color ya tiene un exclusivo que no es Frank, decidir antes con Juan (la sincronización no lo cambia). Si aparece un "Keratina" manual inactivo, decidir si se deja así (T4.6 hace que el oficial gane).
- [ ] `python manage.py makemigrations --check` limpio y `python manage.py test apps` en verde.
- [ ] Commit sin `bookings.db`.
- [ ] Después del despliegue, revisar en el log de Railway que `seed.py` no muestre "⚠" de columnas y que `migrate` aplicó `services 0009`.
- [ ] Revisión en vivo: `/api/servicios-nativos/` trae Keratina con `price_to_define: true` y `duration_minutes: 240`; en `/reservar/` dice "Según valoración" y "4 h"; la disponibilidad de un martes termina a las 16:00.
- [ ] Reserva de prueba con un nombre que se note ("PRUEBA – borrar") con "El primero libre": queda asignada a Frank y su agenda pinta 4 h; luego **cancelarla** desde el panel.
- [ ] Avisarles a Cristian y a Frank: cómo se cobra (el "Precio acordado") y que Frank ahora bloquea la duración real en servicios de más de 2 horas.
- [ ] Reiniciar el servicio una vez más y confirmar que keratina sigue activa con su precio.
