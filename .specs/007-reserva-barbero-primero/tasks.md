# 007 · Reserva con el barbero primero — Tareas

- **Estado:** **Desplegada** (21-dic-2026), después de que Juan la revisó en local y en su celular. Incluye la optimización móvil (fotos en miniatura, sin Tailwind del CDN: 15,4 MB → 0,3 MB). 387 pruebas en verde (`test apps`). Datos de producción revisados antes de subir: ningún barbero tenía "servicios que presta"; la presentación "Freestyle" de Saban se reemplaza por su texto. Pendiente de Cristian: abrir horarios en su agenda (si no, sale de último con "Sin horarios esta semana") y su presentación (P-5).
- **Fecha:** 2026-12-21
- **Origen:** `requirements.md` y `design.md` de esta carpeta.

Reglas para quien implemente (agente en VS Code abriendo `Documents\Antigravity\barberarea30-wt`):
- Lee primero `requirements.md` y `design.md` completos, `.specs/README.md` y `.specs/001-proyecto/invariantes.md`.
- **`main` en Railway = producción.** Hacer merge a `main` despliega. Se trabaja en una rama, se sube y se abre PR: el merge y el despliegue los decide Juan.
- **No tocar la base de producción** ni correr comandos contra Railway. Las consultas de `design.md` §5 las corre Juan.
- `git add <archivo>` explícito, nunca `git add -A` ni `git add .`. No commitear `bookings.db`.
- Pruebas con `python manage.py test apps.<app>` mientras se avanza y `python manage.py test apps` al final (siempre con `apps`).
- Las preguntas abiertas (P-1 a P-10) tienen recomendación: se implementa la recomendación y se anota en el PR. Si Juan responde otra cosa, el cambio es chico (está dicho en cada P).
- Textos de cara al cliente en español, tuteando, igual que el resto de `/reservar/`.

## Fase 0 · Preparación

- [ ] **0.1** Leer la spec completa. Revisar que la rama de trabajo arranca de `origin/main`: `git fetch` y `git log --oneline -1 origin/main` (en la spec, `d0c5380`).
- [ ] **0.2** Crear la rama: `git switch -c feat/reserva-barbero-primero`. La carpeta `.specs/007-reserva-barbero-primero/` (sin commitear) viaja con el cambio de rama. Primer commit: solo la spec, con `git add .specs/007-reserva-barbero-primero .specs/README.md`.
- [ ] **0.3** Correr `python manage.py test apps` y anotar cuántas pruebas hay y que todo está en verde **antes** de tocar nada.
- [ ] **0.4** Pedirle a Juan (o buscar en el PR) el resultado de las consultas 1 y 2 de `design.md` §5. No bloquea programar, pero sí desplegar (R-1).

## Fase 1 · Disponibilidad reutilizable (sin cambiar comportamiento)

- [ ] **1.1** Prueba primero: `DisponibilidadSinCambiosTests` en `apps/barbers/tests.py`. Guarda la respuesta actual de `GET /api/barbers/<id>/availability/` en 4 casos (`design.md` §4) con `freeze` de la hora (`unittest.mock.patch` de `django.utils.timezone.localtime`/`now`). Debe pasar **antes** del refactor.
- [ ] **1.2** Crear `apps/barbers/availability.py` con `service_duration_for`, `day_slots`, `next_free_slot` y `upcoming_load` (`design.md` §2.A). Mover la lógica de `barber_availability_view` (`apps/barbers/views.py:79-248`) a `day_slots` y dejar la vista como envoltura.
  - Verificación: 1.1 sigue en verde. `WorkHoursTests`, `PrimeroLibreTests`, `MismaSillaTests` y `KeratinaTests` (`apps/bookings/tests.py`) y `CustomHoursModeTests` (`apps/barbers/tests.py`) en verde.
- [ ] **1.3** `ProximaHoraLibreTests` (todos los casos de `design.md` §4), incluido el tope de consultas con `CaptureQueriesContext`.

## Fase 2 · Una sola regla de "qué servicios presta"

- [ ] **2.1** En `apps/bookings/validators.py`: `barber_offers`, `service_barber_problem` y `services_for` (`design.md` §2.C). `exclusive_barber_problem` se queda como está y la usa `service_barber_problem`.
- [ ] **2.2** Cambiar a `service_barber_problem` en:
  - la reserva web y el walk-in con barbero (`apps/bookings/views.py:224-227`);
  - el `PATCH` de la cita (`:936-938`);
  - "Servicio manual" (`apps/users/views.py:772-773`, P-8).
- [ ] **2.3** "El primero libre" (`apps/bookings/views.py:197-218`): filtrar candidatos con `barber_offers`; si no queda nadie, 400 "Ningún barbero disponible presta ese servicio.". No tocar `.locales()` (P-3).
- [ ] **2.4** Pruebas `ServiciosPorBarberoReservaTests` (`apps/bookings/tests.py`) y la parte de reglas de `ServiciosQuePrestaTests` (`apps/barbers/tests.py`).
  - Verificación: `python manage.py test apps.bookings apps.barbers apps.users` en verde.

## Fase 3 · Panel: "Servicios que presta" y arreglo H-1

- [ ] **3.1** Prueba de regresión H-1: `PUT` multipart a `/api/admin/barbers/<id>/` sin `specialty_ids` **no** cambia `specialties` (hoy la borra). Debe fallar antes del arreglo.
- [ ] **3.2** `BarberAdminSerializer.update` (`apps/barbers/serializers.py:235-280`): tocar `specialties` solo si `'specialty_ids' in self.initial_data`. 3.1 pasa a verde.
- [ ] **3.3** Endpoint `GET/PUT /api/admin/barbers/<id>/servicios/` (`apps/barbers/views.py` + `apps/barbers/urls_admin.py`):
  - permisos y `get_queryset` iguales a `BarberAdminDetailView` (`:298-308`);
  - `log_audit` con antes y después;
  - valida que los ids existan y estén activos (si no, 400).
- [ ] **3.4** Modal de Barberos (`templates/admin/barbers.html`):
  - sección "Servicios que presta" (grupos Hombre / Dama / A consulta; exclusivos de otro deshabilitados con "Solo lo hace X"; la nota "Si no marcas ninguno, presta todos los servicios");
  - se guarda llamando al endpoint de 3.3 **después** del `PUT` de la ficha;
  - la etiqueta "Bio / Especialidades" pasa a "Presentación", con el placeholder nuevo;
  - la tarjeta dice "Presta todos los servicios" o "N servicios" (`:219`).
- [ ] **3.5** Pruebas de permisos y bitácora de `ServiciosQuePrestaTests` (socio/admin escriben; operativo/barbero 403; independiente: 404 para el local y 200 para soporte).
- [ ] **3.6** `/profesionales/` (`static/js/paginas.js:161-162`): el "rol" ya no lista servicios ("Barbero del club", o "Estilista" si presta algo de dama).

## Fase 4 · Orden de los barberos y endpoint público

- [ ] **4.1** `apps/barbers/ranking.py` con `booking_ranking(now=None, service=None)` (`design.md` §2.B): claves 0 a 4, rotación diaria por `id` y duración de referencia = el servicio reservable más corto que presta.
- [ ] **4.2** `GET /api/reserva/barberos/[?servicio=<id>]` en `apps/barbers/urls.py`: `AllowAny`, respuesta de `design.md` §2.B, **sin** conteos de citas, con caché de 60 s (`django.core.cache`).
- [ ] **4.3** `OrdenReservaTests` (todos los casos de `design.md` §4). `cache.clear()` en `setUp`.
  - Verificación: `python manage.py test apps.barbers` en verde.

## Fase 5 · Servicios a consulta nuevos

- [ ] **5.1** Agregar "Hidratación" y "Peinado para eventos" a `CANONICAL_SERVICES` (`apps/services/catalog.py`), después de Keratina (`design.md` §2.E).
- [ ] **5.2** Migración `services 0011_hidratacion_y_peinado` (patrón de `0010_keratina_y_60_de_frank.py`): crea por slug si faltan, con exclusivo Frank si existe, y no toca lo que ya está.
- [ ] **5.3** Casos nuevos en `CatalogoOficialTests` (`apps/services/tests.py:50`): activos, a consulta, exclusivos de Frank y un segundo `sync` no los apaga.
  - Verificación: `python manage.py makemigrations --check --dry-run` limpio.

## Fase 6 · Datos iniciales: listas y presentaciones

- [ ] **6.1** Migración `barbers 0023_servicios_y_presentaciones` (`design.md` §2.F), que depende de `barbers 0022` y `services 0011`. Usa los textos exactos de `requirements.md` CA-25.
- [ ] **6.2** `ServiciosYPresentacionesMigracionTests` (`apps/services/tests.py` o `apps/barbers/tests.py`, con el patrón de `MigracionKeratinaTests`, `apps/services/tests.py:152`).
- [ ] **6.3** Probar en una **copia** de `bookings.db` (en una carpeta temporal, nunca la original): `DATABASE_URL=sqlite:///<copia> python manage.py migrate` y después `python seed.py`. Revisar lo que imprime la migración y que el catálogo no apaga los servicios nuevos.

## Fase 7 · Página `/reservar/` (barbero primero)

- [ ] **7.1** `templates/public/reservar.html` (`design.md` §2.D):
  - cuatro pasos en `#rsv-prog`;
  - sección `#rsv-blk-barber` con `#rsv-barber-box` y `#rsv-any`;
  - "Servicio" pasa a paso 2;
  - se quita "¿Con quién?" de "Día y hora";
  - en el resumen, "Barbero" va primero;
  - el subtítulo dice "Cuatro pasos".
- [ ] **7.2** `static/js/reserva.js`: `S.barber = null`, `loadData` con `/api/reserva/barberos/`, `renderBarberCards`, `selectBarber` (pliega y abre servicios), `renderServices` filtrado y con "Consulta", WhatsApp con barbero, `barbersFor` de un solo barbero, `applyUrl` y "¿Lo de siempre?" (CA-7, CA-8), y `missing()` pide el barbero primero. Borrar `renderBarbers` y la parte de barberos de las filas deslizables. Actualizar el comentario del encabezado (`:1-18`).
- [ ] **7.3** `static/css/reserva.css`: `.rsv-bcards` y `.rsv-bcard` mobile-first (1 → 2 → 3 columnas), presentación recortada a 3 líneas con "Ver más", `.is-off` y estado elegido en dorado. Respetar `prefers-reduced-motion`.
- [ ] **7.4** Revisión manual en el navegador, con `python manage.py runserver` y una copia de `bookings.db` con 5 barberos de prueba (uno independiente en "horario a elección" sin franjas):
  - anchos de `design.md` §4 (320 a 1920 px y celular acostado);
  - flujo completo hasta crear la reserva;
  - "El primero libre";
  - un servicio a consulta abre WhatsApp con el texto y el barbero;
  - los enlaces `?barbero=` y `?servicio=`, y el `#gold-exclusive` viejo;
  - "¿Lo de siempre?";
  - teclado (Tab y Enter) y lector de pantalla básico (`aria-pressed`, `aria-expanded`).

## Fase 8 · Avisos de "sin horas libres"

- [ ] **8.1** `sin_horas_7d` en la lista de Barberos (`BarberAdminListCreateView` / `BarberAdminSerializer`) y la insignia ámbar en la tarjeta (`barbers.html:221-224`).
- [ ] **8.2** `sin_horas_7d` en `admin_my_agenda_view` (`apps/bookings/views.py:512-711`) y el aviso en `templates/admin/barber_agenda.html` con el enlace a "Mi horario".
- [ ] **8.3** `SinHorasEnSieteDiasTests`.

## Fase 9 · Cierre

- [ ] **9.1** `python manage.py test apps` completo, en verde. Anotar en este archivo cuántas pruebas quedaron (base de 0.3 + nuevas).
- [ ] **9.2** `CLAUDE.md`: sección corta "Reserva con el barbero primero":
  - orden de los barberos y dónde vive (`apps/barbers/ranking.py`);
  - "Servicios que presta" (lista vacía = todo; una sola regla en `service_barber_problem`);
  - un servicio nuevo **tiene que** ir en `CANONICAL_SERVICES`;
  - los a consulta van por WhatsApp.
- [ ] **9.3** `.specs/001-proyecto/invariantes.md`: agregar I-31 e I-32 (`design.md` §2.H) con sus pruebas.
- [ ] **9.4** Marcar las tareas hechas aquí, poner el estado en los tres archivos y actualizar la fila 007 de `.specs/README.md`.
- [ ] **9.5** Subir la rama y abrir el PR con:
  - resumen;
  - respuestas de P-1 a P-10 aplicadas (recomendación o lo que dijo Juan);
  - capturas en 375 px y 1280 px;
  - el resultado de las consultas de `design.md` §5, si Juan ya las corrió;
  - el texto "Falta la presentación de Cristian (P-5)".

## Verificación

- `python manage.py test apps` en verde.
- `python manage.py makemigrations --check --dry-run` sin cambios pendientes.
- `/reservar/` en 320, 375, 414, 768, 1024, 1280, 1440 y 1920 px y con el celular acostado: las 5 tarjetas sin scroll horizontal y objetivos táctiles de ≥ 44 px.
- Barberos (panel) en 320–1920 px: la sección "Servicios que presta" no se desborda y las casillas miden ≥ 44 px.
- `GET /api/reserva/barberos/` responde en < 300 ms en local con 5 barberos y no trae conteos de citas.
- `GET /api/barbers/<id>/availability/` igual que antes (prueba 1.1).

## Lista de despliegue (la decide y la hace Juan)

- [ ] Antes del merge, Juan corre las consultas 1 y 2 de `design.md` §5 y confirma:
  - que los 6 slugs de hombre están activos;
  - cómo están hoy las listas (R-1);
  - que el barbero de la presentación larga es Saban (P-4, ya confirmado por Juan el 21-dic-2026: "Samir" es Saban).
- [ ] Soporte cambia el nombre público `cristian.barber` a "Cristian", si Juan lo aprueba (P-6).
- [ ] Merge a `main` → Railway corre `migrate` (`services 0011`, `barbers 0023`) y después `seed.py`. En los logs del arranque revisar:
  - las líneas de la migración 0023: a quién le puso lista y presentación;
  - "OK N servicios oficiales activos";
  - que no hay ningún "⚠".
- [ ] Un socio abre Barberos y revisa:
  - Franko: "Presta todos los servicios";
  - Saban, Santiago y Sebastián: "6 servicios";
  - presentaciones correctas.
- [ ] Soporte revisa el perfil independiente de Cristian: 6 servicios y presentación temporal.
- [ ] **Tarea operativa (CA-27):** Cristian abre franjas en "Mi horario" para las próximas semanas, o soporte pasa su perfil a horario fijo (Barberos → su ficha → Horario → quitar "horario a elección"). Sin esto, su tarjeta sale de última con "Sin horarios esta semana".
- [ ] Abrir `/reservar/` en un celular real:
  - las 5 tarjetas;
  - el orden tiene sentido (quien tiene hora libre hoy va primero);
  - reservar una cita de prueba con Cristian y cancelarla desde "Tu reserva";
  - tocar "Hidratación" con Franko → WhatsApp con el mensaje prellenado.
- [ ] Cuando Juan tenga la presentación de Cristian (P-5), ponerla desde Barberos → su ficha → "Presentación". No hace falta desplegar.
