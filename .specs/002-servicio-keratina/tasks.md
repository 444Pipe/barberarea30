# 002 · Servicio de keratina — Tareas

- **Estado:** Implementada en la rama `feat/keratina` (11-dic-2026, falta merge). Código, pruebas y `requirements.md` listos; en pausa desde el 12-dic-2026 con la documentación a medias (ver T6.7).
- **Fecha:** 2026-12-11
- **Origen:** WhatsApp 11-dic-2026 (Cristian → Juan). Ver `requirements.md` y `design.md`.

> **Cambio de diseño P-5 (Juan, 11-dic-2026):** Keratina es **a consulta, como Color**: en la web abre WhatsApp y se agenda desde "Servicio manual" con 240 minutos y su precio. Las tareas que dependían del campo `price_to_define` quedan como **"No aplica (P-5: Keratina a consulta como Color, Juan 11-dic-2026)"**; no se borran, para que se vea la historia.
> La comisión del 60 % de Frank en Keratina y Color va en la spec 006; aquí solo se crea, una vez, la excepción de Keratina (T1.6).
> Pruebas siempre con `python manage.py test apps` o `apps.<app>`; nunca `manage.py test` sin etiqueta.

## Fase 0 · Decisiones
- [x] **T0.1** Llevar a Cristian las preguntas que siguen abiertas (P-2b, P-3 a P-6 y P-8 a P-11) y anotar las respuestas en `requirements.md`. P-1, P-2 y P-7 ya están respondidas.
  - Verificación: cada pregunta tiene su respuesta y la fecha.
  - **Hecho:** respondidas por Juan el 11-dic-2026 y anotadas en `requirements.md`.

## Fase 1 · Catálogo oficial que no se pierda
- [x] **T1.1** Agregar los campos `price_to_define` y `ends_before_close` *(P-3)* a `Service`, junto con `Service.clean()` (no se permiten `price_to_define` y `requires_consultation` a la vez).
  - Archivos: `apps/services/models.py`, `apps/services/migrations/0009_*.py` (`makemigrations services`).
  - Verificación: `python manage.py makemigrations --check` no deja nada pendiente y `migrate` corre en limpio sobre una **copia** de `bookings.db`.
  - **Hecho solo `ends_before_close`** (`services 0009_service_ends_before_close`). `price_to_define` y `Service.clean()`: **No aplica (P-5: Keratina a consulta como Color, Juan 11-dic-2026).** `migrate` probado sobre una copia de `bookings.db`.
- [x] **T1.2** Crear `apps/services/catalog.py` con `CANONICAL_SERVICES` (los 10 actuales + Keratina) y `sync_canonical_services()`, que conserva el precio de lo que ya existe.
  - Archivos: `apps/services/catalog.py` (nuevo).
  - Verificación: prueba `CatalogoOficialTests` (T6.1).
  - **Hecho:** 11 servicios (Keratina va después de Color). Se comprobó con un script que la lista es igual a las dos que había en `seed.py` y `seed_services`. También trae `is_official()`.
- [x] **T1.3** Hacer que `seed.py` (líneas 76-187) y `seed_services` usen `sync_canonical_services()`. `seed_services` deja de sobrescribir precios.
  - Archivos: `seed.py`, `apps/services/management/commands/seed_services.py`.
  - Verificación: correr `python seed.py` dos veces sobre una copia de `bookings.db` (`DATABASE_URL=sqlite:///<copia>`, más `SECRET_KEY` de prueba, porque con `DATABASE_URL` las settings exigen clave): keratina sigue activa y los precios no cambian.
  - **Hecho:** probado dos veces sobre una copia. Keratina activa, un precio cambiado a mano se conserva, un servicio que no es oficial se desactiva y la segunda corrida no cambia nada. Además, la normalización de Frank en `seed.py` ahora sube a 120 **solo** las citas más cortas: antes habría recortado una keratina de 240 a 120 en cada despliegue.
- [x] **T1.4** Autocuración en `seed.py` de las dos columnas nuevas (patrón de las líneas 227-241), puesta **antes** de la sincronización de servicios.
  - Archivos: `seed.py`.
  - Verificación: en una copia de la base sin la columna (borrada a mano en la copia), `seed.py` la crea y la sincronización no falla.
  - **Hecho** con la única columna nueva (`ends_before_close`), justo después del bloque de 006. Probado borrando la columna en la copia.
- [x] **T1.5** Clave `exclusive_to_frank` en Keratina **y en Color**: `sync_canonical_services` asigna `exclusive_barber = get_frank_barber()` solo si está vacío. Si no encuentra a Frank, no hace nada y no falla.
  - Archivos: `apps/services/catalog.py`.
  - Verificación: `CatalogoOficialTests` (con Frank, sin Frank y con otro exclusivo ya guardado).
  - **Hecho.**
- [x] **T1.6** *(nueva)* Migración de datos `services 0010_keratina_y_60_de_frank`: crea la Keratina oficial si falta (por slug) y la excepción de Frank al 60 % (`get_or_create`: no pisa una regla que ya exista, no hace nada sin Frank). Depende de `barbers 0021`. Hace falta porque en el despliegue `migrate` corre **antes** que `seed.py`, y la `0021` de 006 solo crea excepciones para servicios que ya existen. `seed.py` no la vuelve a crear: un socio la puede quitar a propósito.
  - **Hecho.** Pruebas: `MigracionKeratinaTests`. En la copia de `bookings.db`, después de `migrate`, Frank queda con Color 60 % y Keratina 60 %.

## Fase 2 · Duración y horario
- [x] **T2.1** **(Obligatoria: keratina es solo de Frank.)** Frank: `effective_duration_minutes` y `occupied_minutes` usan `max(120, …)`.
  - Archivos: `apps/barbers/models.py:277-300`.
  - Verificación: `DuracionFrankTests` y las pruebas de bloqueos de `apps/bookings/tests.py` siguen en verde (`test_bloqueo_parcial_cuenta_las_2h_de_frank`).
  - **Hecho.**
- [x] **T2.2** *(P-3)* `Barber.booking_window_for(service, fecha)`, que quita `last_start` cuando el servicio tiene `ends_before_close`. Usarlo en la disponibilidad, en `_slot_problem` y en reagendar.
  - Archivos: `apps/barbers/models.py`, `apps/barbers/views.py:116`, `apps/bookings/views.py:101-105, 912-914`.
  - Verificación: `KeratinaTests` (el domingo termina a las 15:00; un servicio de 60 minutos sigue ofreciendo 18:30).
  - **Hecho con otros nombres:** `Barber.window_for_service(fecha, servicio)` (ventana sin `last_start`) y `Barber.closing_time(fecha)`, más `closing_problem()` en `apps/bookings/validators.py`, que exige que el servicio **termine** antes del cierre. Se usa en la disponibilidad, en `_slot_problem` (también el walk-in), en reagendar, en el `PATCH` de la cita y en "Servicio manual". Si el barbero descansa ese día, se toma el horario por defecto del local. Responde 409 con un mensaje en español.
- [x] **T2.3** Regla única `exclusive_barber_problem(service, barber)` y usarla en los caminos que hoy no revisan la exclusividad: servicio manual y `PATCH` de la cita. `_create_booking` la usa para el mensaje ("Keratina solo la hace Franko").
  - Archivos: `apps/bookings/validators.py`, `apps/bookings/views.py:192-193, 765-780`, `apps/users/views.py:691`.
  - Verificación: `SoloFrankTests` (ver `design.md` §4).
  - **Hecho.** El mensaje quedó "El servicio Keratina solo lo hace Franko." (sirve también para "El servicio Color…"; el nombre sale de `display_name`).

## Fase 3 · API y sitio público
- [x] **T3.1** Exponer `price_to_define` y `ends_before_close` (`exclusive_barber_id` ya sale en `servicios-nativos`).
  - Archivos: `apps/services/serializers.py`, `apps/services/views.py:54-60`.
  - Verificación: prueba sobre `/api/servicios-nativos/`.
  - `price_to_define`: **No aplica (P-5: Keratina a consulta como Color, Juan 11-dic-2026).** `ends_before_close` no se expone en el API (la web no agenda keratina; "Servicio manual" lo recibe en su contexto). **Hecho en su lugar:** `/api/services/` trae `is_official` (para Configuración). Prueba: `servicios-nativos` trae Keratina a consulta, 240 minutos, exclusiva de Frank.
- [ ] **T3.2** `/reservar/`: helpers `priceText`/`durText`; tarjetas, resumen y confirmación ("Según valoración", "4 h", "Se define en el local"); ordenar en el navegador (precio fijo → a definir → a consulta). `barbersFor` ya muestra solo a Frank por `exclusive_barber_id`: comprobarlo, sin cambios.
  - **No aplica (P-5: Keratina a consulta como Color, Juan 11-dic-2026).** Revisado con Playwright: Keratina sale como "A consulta / WhatsApp", nunca "$0", y al tocarla abre WhatsApp con "*Keratina* (a consulta)".
- [ ] **T3.3** `/services/`: tarjeta de keratina con "Según valoración" y botón Reservar.
  - **No aplica (P-5: Keratina a consulta como Color, Juan 11-dic-2026).** Revisado: tarjeta "A consulta", "Según el trabajo" y botón de WhatsApp que nombra Keratina.
- [ ] **T3.4** "Tu reserva": "Se define en el local" mientras el precio sea 0.
  - **No aplica (P-5: Keratina a consulta como Color, Juan 11-dic-2026).** La cita se crea con su precio desde "Servicio manual".
- [x] **T3.5** *(P-9 = verde)* Si se decide color verde, cambiarlo a la par en `tierClass`/`tierOf` de `reserva.js`, `inicio.js` y `paginas.js` (y en sus CSS).
  - **Hecho al revés (P-9 = crema neutro, Juan 11-dic-2026):** los servicios a consulta van en verde, salvo Keratina. `consultClass()` en `reserva.js` y `paginas.js` le pone `is-consult is-plain` (crema), y lo acompañan sus reglas en `reserva.css` y `paginas.css`. En `inicio.js` solo se anota, porque el inicio no muestra servicios a consulta. Revisado con Playwright en `/reservar/` y `/services/`.

## Fase 4 · Panel
- [x] **T4.1** Walk-in: "Keratina — precio a definir" en la lista, y ocultar los servicios cuyo `exclusive_barber_id` es otro barbero que el elegido (o el propio, si entra un barbero).
  - Archivos: `templates/admin/bookings.html` (relleno de `#walkin-service`).
  - Verificación manual: entrar como un barbero que no es Frank (no ve Keratina ni Color) y como Frank (sí los ve).
  - **Hecho (adaptado a P-5):** se ocultan los exclusivos de otro barbero. Keratina y Color salen desactivadas como "a consulta (Servicio manual)", con un aviso que lleva enlace a "Servicio manual" (para el operativo y los socios, botón de 44 px). Revisado con Playwright: con Carlos no aparecen; con Frank aparecen desactivadas con el aviso.
- [ ] **T4.2** Agenda: `price_to_define` en cada cita y "Precio por definir" en lugar de "Ganas ~$0".
  - **No aplica (P-5: Keratina a consulta como Color, Juan 11-dic-2026).** El bloque de 4 horas ya sale por `occupied_minutes` (prueba en `KeratinaTests`).
- [ ] **T4.3** Cobro: el campo obligatorio "Precio acordado" en el modal; `service_price` en `checkout_booking_view`; `base_price_override` en `process_checkout`; registro en la bitácora.
  - **No aplica (P-5: Keratina a consulta como Color, Juan 11-dic-2026).** El cobro no cambia.
- [x] **T4.4** Servicio manual, formulario: aviso en vivo si el nombre es "Keratina" o "Color" y el barbero elegido no es Frank (el servidor igual lo rechaza, T2.3).
  - **Hecho**, y además (P-4): sugiere los servicios a consulta al escribir, fija la duración (Keratina 240, Color 120, Frank mínimo 120) y avisa de la regla del cierre. Revisado con Playwright en los 9 tamaños.
- [x] **T4.5** Configuración: mostrar "Según valoración" y la nota de que lo demás de los servicios oficiales se repone en cada despliegue.
  - **Hecho (adaptado a P-5):** "A consulta" en vez de $0 o "Según valoración". También: aviso de la lista oficial (P-11) en la página y en el modal de crear, nota en el modal de editar, aviso en las filas que no son oficiales, nombres escapados y botones de editar/eliminar siempre visibles de 44 px (antes solo con el cursor encima). Revisado con Playwright en los 9 tamaños.
- [x] **T4.6** Servicio manual: preferir el servicio activo al buscar por nombre.
  - **Hecho.** Prueba con una "Keratina" inactiva y la oficial activa: usa la oficial.

## Fase 5 · Correos (opcional)
- [ ] **T5.1** Línea "El precio se define en el local" en la confirmación al cliente cuando `price_to_define`.
  - **No aplica (P-5: Keratina a consulta como Color, Juan 11-dic-2026).**

## Fase 6 · Pruebas y documentación
- [x] **T6.1** `apps/services/tests.py` (nuevo): `CatalogoOficialTests` (más `MigracionKeratinaTests`).
- [x] **T6.2** `apps/barbers/tests.py`: `DuracionFrankTests`.
- [x] **T6.3** `apps/bookings/tests.py`: `KeratinaTests` y `SoloFrankTests` (ver `design.md` §4).
- [x] **T6.4** `apps/cashflow/tests.py`: `CobroPrecioADefinirTests`; `ConciliacionCajaTests` sin cambios y en verde.
  - `CobroPrecioADefinirTests`: **No aplica (P-5: Keratina a consulta como Color, Juan 11-dic-2026).** `ConciliacionCajaTests` y `ComisionPorServicioTests` en verde (a esta última solo se le ajustó el `setUp`, porque Keratina ya existe por la migración).
- [x] **T6.5** `apps/clients/tests.py`: sello por keratina aprobada.
- [x] **T6.6** Correr `python manage.py test apps` completo, todo en verde: `Ran 170 tests … OK` (12-dic-2026).
- [ ] **T6.7** Actualizar CLAUDE.md (lo hace quien implementa): número de servicios oficiales, ~~la marca "precio a definir"~~ (P-5) Keratina a consulta, solo Frank, 240 minutos y agendada desde "Servicio manual", la regla de domingo para servicios largos, Frank `max(120, …)`, que `seed_services` ya no pisa precios, el catálogo en `apps/services/catalog.py` y el párrafo "Color de cada servicio" (Keratina en crema neutro).
  - **En pausa (12-dic-2026): falta** T6.7 (CLAUDE.md), poner al día `design.md` (estado y notas del cambio P-5: `window_for_service` / `closing_time` / `closing_problem` en vez de `booking_window_for`, `services 0009` y `0010`, sin `price_to_define`) y anotar en `.specs/006-comision-por-servicio/tasks.md` que la excepción de Keratina ahora la crea `services 0010`.

## Lista de despliegue
- [x] P-1 y P-2 aplicadas (solo Frank, Color se queda). P-3 respondida (o el valor por defecto aceptado por escrito).
- [ ] **Revisión de producción en modo solo lectura** (la hace Juan por la vía de siempre; no se escribe nada): `Service.objects.filter(name__icontains='keratin').values('id','slug','name','is_active','price','duration_minutes')`, `Service.objects.filter(slug='keratina').exists()` y `Service.objects.filter(slug__in=['color-cabello','keratina']).values('slug','exclusive_barber__display_name')` (el slug real de Color es `color-cabello`). Si Color ya tiene un exclusivo que no es Frank, decidir antes con Juan (la sincronización no lo cambia). Si aparece un "Keratina" manual inactivo, decidir si se deja así (T4.6 hace que el oficial gane).
- [x] `python manage.py makemigrations --check` limpio y `python manage.py test apps` en verde.
- [x] Commit sin `bookings.db`.
- [ ] Después del despliegue, revisar en el log de Railway que `seed.py` no muestre "⚠" de columnas y que `migrate` aplicó `services 0009` y `services 0010`.
- [ ] Un socio abre Barberos → Frank → "Comisión por servicio" y confirma **Color 60 %** y **Keratina 60 %**.
- [ ] Revisión en vivo: ~~`/api/servicios-nativos/` trae Keratina con `price_to_define: true`~~ `/api/servicios-nativos/` trae Keratina con `requires_consultation: true`, `duration_minutes: 240` y el exclusivo de Frank. En `/reservar/` y `/services/` sale "A consulta" en crema, sin "$0", y abre WhatsApp con "Keratina".
- [ ] ~~Reserva de prueba con "El primero libre"~~ Cita de prueba desde "Servicio manual" con un nombre que se note ("PRUEBA – borrar"), servicio "Keratina", Frank, un día entre semana: queda de 4 h en su agenda; un domingo a las 3:30 p. m. la rechaza. Luego **cancelarla** desde el panel.
- [ ] Avisarles a Cristian y a Frank: ~~cómo se cobra (el "Precio acordado")~~ que Keratina se agenda desde "Servicio manual" escribiendo exactamente "Keratina" (4 h fijas, termina antes del cierre, el precio es mano de obra + materiales), que solo Frank puede tenerla (igual Color) y que Frank ahora bloquea la duración real en servicios de más de 2 horas.
- [ ] Reiniciar el servicio una vez más y confirmar que keratina sigue activa con su precio.
