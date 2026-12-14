# 002 · Servicio de keratina — Diseño

- **Estado:** Implementada en la rama `feat/keratina` (13-dic-2026, falta merge). El cuerpo de abajo es el diseño **anterior** al cambio P-5; lo que se implementó de verdad está en "Cambio P-5" justo aquí, y manda sobre lo de abajo.

## Cambio P-5 (Juan, 11-dic-2026): lo que se implementó

Keratina va **a consulta, como Color**: la web abre WhatsApp y la cita se agenda desde "Servicio manual" con su precio (mano de obra + materiales). Por eso no existe `price_to_define` ni nada de lo que colgaba de esa marca.

| Diseño anterior (abajo) | Implementado |
|---|---|
| `services 0009_service_price_to_define_and_more` con `price_to_define` + `ends_before_close` | `services 0009_service_ends_before_close`: solo `ends_before_close`. |
| Keratina reservable con "Según valoración" | `requires_consultation=True`, 240 min, precio 0, exclusiva de Frank, `ends_before_close=True`. |
| `Barber.booking_window_for(service, fecha)` | `Barber.window_for_service(fecha, service)` (quita `last_start`), `Barber.closing_time(fecha)` y `closing_problem()` en `apps/bookings/validators.py`, que también valida "Servicio manual" y el walk-in aunque el barbero no atienda ese día. |
| Excepción del 60 % de Keratina a mano en el modal | `services 0010_keratina_y_60_de_frank`: crea Keratina si falta y la excepción de Frank una sola vez (`get_or_create`). Va en `services` para no chocar con `barbers 0022` de la spec 005. |
| `/reservar/`, `/services/`, "Tu reserva", agenda, cobro ("Precio acordado") y correo con "precio a definir" | No aplica. La tarjeta de Keratina es "A consulta" en crema neutro (`consultClass()`); el cobro no cambia. |
| Walk-in con "Keratina — precio a definir" | El walk-in oculta los exclusivos de otro barbero; a Frank le muestra Keratina y Color desactivadas, con enlace a "Servicio manual". |

Sin cambios frente al diseño: el catálogo único en `apps/services/catalog.py` (§1), Frank `max(120, …)` (§2), solo Frank por cualquier camino (§3) y "Servicio manual" prefiere el servicio activo.
- **Fecha:** 2026-12-11
- **Origen:** WhatsApp 11-dic-2026 (Cristian → Juan). Requisitos en `requirements.md`.
- **Actualización (11-dic-2026, noche):** P-1 y P-2 respondidas (Cristian, confirmado por Juan): keratina y Color son **solo de Frank** y Color se queda. Se quitó la opción "varios barberos" (`specialists_only`) y el cambio de duración de Frank pasó de opcional a obligatorio.

Convención: **[VERIFICADO]** = leído en el código de `HEAD` o reproducido con el cliente de pruebas de Django (base de datos de prueba en memoria; no se tocó `bookings.db`). **[SUPUESTO]** = no se puede confirmar desde el repo.

---

## 1. Estado actual (verificado)

### 1.1 Cómo está modelado un servicio "a consulta" (Color)

- `Service` ([apps/services/models.py:22-47](../../apps/services/models.py)): `price` es `DecimalField` **NOT NULL** (no hay "precio nulo"); `duration_minutes` (por defecto 60); `exclusive_barber` es un FK a **un solo** barbero (`SET_NULL`); `requires_consultation` es booleano y su `help_text` dice "el botón 'reservar' abre WhatsApp en lugar de iniciar el flujo de reserva". El comentario de `category='vip'` (líneas 12 y 19) habla de "keratinas" como servicios exclusivos de Frank, pero hoy no existe ningún servicio de keratina en el catálogo. [VERIFICADO]
- Color = `price=0`, `duration_minutes=120`, `category='vip'`, `requires_consultation=True` ([seed.py:117-121](../../seed.py), migración `services 0006`). [VERIFICADO]
- Qué hace "a consulta" en cada lugar [VERIFICADO]:
  - Servidor: `_create_booking` rechaza con 400 cualquier servicio con `requires_consultation` ([apps/bookings/views.py:140-148](../../apps/bookings/views.py)). El walk-in pasa por la misma función y también se rechaza.
  - `/reservar/`: la tarjeta lleva la clase `is-consult` (verde), dice "A consulta / WhatsApp" ([static/js/reserva.js:316-325](../../static/js/reserva.js)) y al elegirla abre WhatsApp ([reserva.js:559-563](../../static/js/reserva.js)).
  - `/services/`: tarjeta "A consulta", "Según el trabajo" y botón de WhatsApp ([static/js/paginas.js:74-96](../../static/js/paginas.js)); los servicios a consulta se ordenan al final ([paginas.js:130-132](../../static/js/paginas.js)).
  - Inicio: `featured()` los excluye ([static/js/inicio.js:97-110](../../static/js/inicio.js)).
  - Walk-in del panel: la lista los muestra como "Color - $0" ([templates/admin/bookings.html@HEAD:913-920](../../templates/admin/bookings.html)) y luego el servidor los rechaza.
- **No existe el caso "reservable con precio por definir".** Un servicio con `price=0` y sin `requires_consultation` aparecería como **"$0"**: `money(s.price)` en [reserva.js:311,322,483,489,706](../../static/js/reserva.js), "Valor $0" en [templates/public/booking_detail.html:53](../../templates/public/booking_detail.html) y "- $0" en el walk-in. [VERIFICADO]
- `/api/servicios-nativos/` y `/api/services/` ordenan por precio ([apps/services/views.py:29,57](../../apps/services/views.py)), así que un servicio con precio 0 sale **de primero** en `/reservar/` (hoy le pasa a Color). [VERIFICADO]

### 1.2 `seed.py` y `seed_services`: amenaza confirmada para un servicio nuevo

- [seed.py:172](../../seed.py) ejecuta `Service.objects.update(is_active=False)` en **cada arranque**. Las líneas 174-187 reactivan solo los slugs de `services_data`: a los que ya existen les copian **todos los campos menos el precio** (línea 182) y crean los que faltan. **[CONFIRMADO]** Un servicio que no esté en esa lista queda inactivo en el siguiente despliegue; reproducido simulando ese bloque en una prueba temporal (`is_active=False` al terminar). Esto incluye cualquier servicio creado desde Configuración (`POST /api/services/`, [templates/admin/settings.html:178-192](../../templates/admin/settings.html)).
- Por la misma razón, si se edita desde el panel el nombre, la descripción o la **duración** de un servicio oficial, el cambio se revierte en el siguiente arranque. Solo el precio sobrevive. [VERIFICADO]
- `seed_services` ([apps/services/management/commands/seed_services.py:102-109](../../apps/services/management/commands/seed_services.py)) hace lo mismo, pero con `update_or_create(defaults={...})`, que **sí sobrescribe el precio**. Lo ejecuta `/init-soporte/` ([config/urls.py:22-24](../../config/urls.py)), así que usar ese endpoint de rescate devolvería los precios a los valores escritos en el código. [VERIFICADO]
- Las dos listas se mantienen **a mano** ("tiene que estar sincronizado", [seed.py:76-80](../../seed.py)). Hoy son 10 servicios; CLAUDE.md dice 9. [VERIFICADO]
- Orden de las autocuraciones: la que crea la columna `requires_consultation` ([seed.py:227-241](../../seed.py)) corre **después** de sincronizar los servicios (172-187). Si esa columna faltara, la sincronización ya habría fallado antes de llegar ahí. Para columnas nuevas, la autocuración tiene que ir **antes**. [VERIFICADO]

### 1.3 Cupos con una duración de 240 minutos

- Disponibilidad pública `GET /api/barbers/<id>/availability/` ([apps/barbers/views.py:66-232](../../apps/barbers/views.py)): toma la duración de `barber.effective_duration_minutes(svc)` (línea 102), ofrece horas cada 30 minutos y la ventana sale de `booking_window` (línea 116).
  - Sin `last_start`: el servicio debe terminar antes del cierre (línea 179).
  - Con `last_start` (domingos y festivos por defecto, `SUNDAY_SCHEDULE` [apps/barbers/models.py:18-22](../../apps/barbers/models.py)): se ofrecen horas hasta las 6:30 p.m. **aunque el servicio termine después del cierre** (líneas 163-169).
- Validación en el servidor: `_slot_problem` ([apps/bookings/views.py:76-112](../../apps/bookings/views.py)) llama a `window_violation` ([apps/barbers/models.py:215-270](../../apps/barbers/models.py)), que con `last_start` **solo revisa la hora de inicio** (262-264).
- **[CONFIRMADO con prueba temporal]**, barbero de prueba con el horario por defecto y un servicio de 240 minutos:
  - domingo 18:30 → aceptado (terminaría a las 10:30 p.m.); la disponibilidad ofrece 17:30, 18:00 y 18:30;
  - martes 16:00 → aceptado; martes 16:30 → rechazado ("no alcanza a terminar");
  - sábado 17:00 → aceptado; sábado 17:30 → rechazado.
- Horario especial del local (`BlockedDate` con horas): `check_booking_conflict` exige que la cita termine dentro de la franja ([apps/bookings/validators.py:153-167](../../apps/bookings/validators.py)), y `booking_window` anula `last_start` si el local cierra antes que el barbero ([apps/barbers/models.py:174-178](../../apps/barbers/models.py)). Funciona bien con 240 minutos. [VERIFICADO]

### 1.4 Cruces

`Booking.clean()` ([apps/bookings/models.py:73-...](../../apps/bookings/models.py)), `check_booking_conflict`, `unavailability_conflict`, la disponibilidad, el reagendar (`admin_reschedule_booking_view`, [apps/bookings/views.py:841-990](../../apps/bookings/views.py)) y la agenda (`admin_my_agenda_view`, línea 541) calculan el fin con `barber.occupied_minutes(duration_minutes)`. Para un barbero que no es Frank, eso es la duración guardada (240), así que el cruce funciona bien. [VERIFICADO]

### 1.5 Frank: la keratina quedaría en 2 horas

`effective_duration_minutes` devuelve **120 siempre** para Frank y `occupied_minutes` también ([apps/barbers/models.py:272-300](../../apps/barbers/models.py)). **[CONFIRMADO con prueba temporal]**: keratina con Frank → `effective_duration_minutes = 120`, `occupied_minutes(240) = 120` y la disponibilidad ofrece hasta las 18:00. Si Frank hace keratina, la página le bloquearía 2 horas y no 4.

### 1.6 ¿Existe la relación barbero-servicio?

- Para reservar solo cuenta `Service.exclusive_barber` (uno solo): [apps/bookings/views.py:168-171, 179-181](../../apps/bookings/views.py), `barbersFor` en [reserva.js:191-196](../../static/js/reserva.js) y `nextFreeSlot` en [inicio.js](../../static/js/inicio.js). [VERIFICADO]
- `Barber.specialties` (M2M a `Service`, [apps/barbers/models.py:42](../../apps/barbers/models.py)) existe, pero **solo se muestra**: como texto en `/api/barberos-nativos/` ([apps/barbers/views.py:321-334](../../apps/barbers/views.py)), en `/profesionales/` ([paginas.js:156](../../static/js/paginas.js)) y en la lista de Barberos. El serializer acepta `specialty_ids` para escribir, pero **el panel no tiene ningún control para editarlo**. No filtra reservas. [VERIFICADO]
- "El primero libre" ([apps/bookings/views.py:165-186](../../apps/bookings/views.py)) toma como candidatos a todos los barberos disponibles, o solo al exclusivo si lo hay. [VERIFICADO]

### 1.6b ¿Alcanza el "barbero exclusivo" para "solo Frank"? (respuesta a P-1)

**Alcanza como dato, pero no cubre todos los caminos.** [VERIFICADO]

| Camino | ¿Revisa `exclusive_barber`? | Dónde |
| --- | --- | --- |
| Reserva web con barbero elegido | Sí → 400 "Este servicio exclusivo solo puede ser realizado por otro barbero." | [apps/bookings/views.py:192-193](../../apps/bookings/views.py) |
| Reserva web "El primero libre" | Sí: solo el exclusivo es candidato | [apps/bookings/views.py:168-171](../../apps/bookings/views.py) |
| Walk-in del panel | Sí en el servidor (usa `_create_booking`). **La lista del modal no filtra**: un barbero ve keratina y recibe el 400 al guardar | [templates/admin/bookings.html@HEAD:913-920](../../templates/admin/bookings.html) |
| `/reservar/` e inicio | Sí (`barbersFor`, `nextFreeSlot` con `exclusive_barber_id`) | [static/js/reserva.js:191-196](../../static/js/reserva.js), [static/js/inicio.js:130](../../static/js/inicio.js) |
| Servicio manual | **No**: el barbero sale del formulario y el servicio se busca por nombre | [apps/users/views.py:670-691](../../apps/users/views.py) |
| Editar cita (`PATCH`, operativo y socios) | **No**: cambia `barber` y `service` sin revisarlo | [apps/bookings/views.py:765-780](../../apps/bookings/views.py) |
| Reagendar | No hace falta: solo cambia fecha y hora | [apps/bookings/views.py:841+](../../apps/bookings/views.py) |

Además:
- **Nadie lo asigna para servicios nuevos.** El panel no lo expone (`ServiceSerializer` no lo trae, [apps/services/serializers.py:5-12](../../apps/services/serializers.py)) y `seed.py` no lo escribe. Tampoco lo pisa: los diccionarios del catálogo no lo incluyen, así que lo que tenga guardado sobrevive a cada arranque. El precedente es la migración `services 0004_fix_dama_exclusive_barber`, que se lo puso a Frank en los servicios de Dama.
- **Color no tiene barbero exclusivo**: la migración `services 0006_create_color_service` no lo fija. [VERIFICADO en el código; el valor en producción no se revisó]
- Frank se reconoce por el nombre (`get_frank_barber()`, [apps/cashflow/services.py:366-369](../../apps/cashflow/services.py); pendiente P-M2 de la línea base). Una vez guardado, el FK apunta al id y ya no depende del nombre.

### 1.7 Walk-in, servicio manual, agenda y cobro

- Walk-in (`admin_walkin_booking_view`, [apps/bookings/views.py:288-321](../../apps/bookings/views.py)): usa `_create_booking`, no revisa el horario (`is_walk_in`), guarda `price=service.price` y la duración efectiva (223-228). [VERIFICADO]
- Servicio manual ([apps/users/views.py:642-790](../../apps/users/views.py)): busca el servicio por nombre con `name__iexact(...).first()` (línea 691). Si alguien escribe "Keratina", usa el servicio oficial y con él la duración de 240 minutos (que no es Frank) (720-724). El precio es mano de obra + materiales. **[SUPUESTO]** En producción puede existir ya un servicio manual inactivo llamado "Keratina" con slug aleatorio. Si existe, `.first()` podría tomar ese en vez del oficial.
- Agenda: bloque de 4 horas (por `occupied_minutes`). El estimado "Ganas" es `price × %` ([apps/bookings/views.py:558](../../apps/bookings/views.py)), así que daría ~$0 ([templates/admin/barber_agenda.html:137-138](../../templates/admin/barber_agenda.html)). [VERIFICADO]
- Cobro: `process_checkout` usa `base_price = booking.price` ([apps/cashflow/services.py:1282-1285](../../apps/cashflow/services.py)). Solo los admins o Frank pueden mandar materiales y mano de obra ([apps/cashflow/views.py:80-99](../../apps/cashflow/views.py)). El modal ([templates/admin/bookings.html@HEAD:638-745](../../templates/admin/bookings.html)) muestra el precio de la reserva, que en keratina es $0. Hoy la única forma de cobrarla sería "valor agregado": queda `base_price=0` y entonces **no suma sello** (`base_price >= min_service_price`, [apps/clients/loyalty.py:47-56](../../apps/clients/loyalty.py)). La comisión sí incluye el valor agregado ([apps/cashflow/models.py:176-191](../../apps/cashflow/models.py)). [VERIFICADO]
- Una venta que cobra un barbero sin rol de admin queda pendiente de aprobación ([apps/cashflow/services.py:1276-1280](../../apps/cashflow/services.py)). [VERIFICADO]

### 1.8 Correos, calendario, recordatorios y estadísticas

- Aviso al barbero: muestra "Duración aprox. 240 min" y oculta el precio si es 0 ([templates/emails/barber_new_booking_notification.html:51-52, 100](../../templates/emails/barber_new_booking_notification.html)). La confirmación al cliente no muestra precio. [VERIFICADO]
- "Agregar a mi calendario" usa el `duration_minutes` que responde el servidor ([reserva.js:684-693](../../static/js/reserva.js) ← [apps/bookings/views.py:262-271](../../apps/bookings/views.py)), así que da 240 minutos, salvo con Frank (§1.5). `/reserva/<token>/` usa `booking.duration_minutes`. [VERIFICADO]
- Recordatorio: se cuenta desde la hora de inicio ([apps/bookings/scheduler.py:21-22](../../apps/bookings/scheduler.py)). "Sin cerrar": `inicio + duración guardada + margen` ([apps/cashflow/alerts.py:66-67](../../apps/cashflow/alerts.py)). Las dos funcionan con 240 minutos. [VERIFICADO]
- Estadísticas del barbero: cuentan por el día del servicio, con "Vendido" = `final_price` y "Ganado" = `Commission`. Si el precio se escribe al cobrar, salen bien. [VERIFICADO]

---

## 2. Diseño propuesto

### A. Modelo (`services 0009_service_price_to_define_and_more`)

| Campo nuevo en `Service` | Tipo | Para qué |
| --- | --- | --- |
| `price_to_define` | `BooleanField(default=False)` | "Precio según valoración": se reserva en línea y el precio se escribe al cobrar. `price` sigue en 0 (no se toca la columna NOT NULL). |
| `ends_before_close` | `BooleanField(default=False)` | "Debe terminar antes del cierre": no usa la "última cita" de domingos y festivos. Solo si P-3 = sí. |

- `Service.clean()`: `price_to_define` y `requires_consultation` no pueden estar activos a la vez.
- Todos los campos arrancan apagados: los servicios que ya existen no cambian de comportamiento.

### B. Catálogo oficial en un solo lugar

- Crear `apps/services/catalog.py` con `CANONICAL_SERVICES` (la lista) y `sync_canonical_services(stdout=None)`. La función replica lo que hoy hace [seed.py:172-187](../../seed.py): desactiva lo que no está en la lista, crea lo que falta y actualiza todo menos el precio de lo que ya existe.
- `seed.py` y `seed_services` llaman a esa función. **Cambio de comportamiento a propósito:** `seed_services` (y con él `/init-soporte/`) deja de sobrescribir precios.
- Keratina entra a la lista (borrador; el texto depende de P-9):
  ```python
  {'name': 'Keratina', 'slug': 'keratina', 'category': 'vip', 'price': 0,
   'duration_minutes': 240, 'requires_consultation': False,
   'price_to_define': True, 'ends_before_close': True,      # ← P-3
   'exclusive_to_frank': True,                               # ← P-1 respondida
   'description': 'Alisado con keratina. El precio depende del largo y del estado del cabello: lo definimos contigo en la valoración, al llegar.',
   'features': ['Valoración del cabello', 'Keratina profesional', 'Sellado y peinado']}
  ```
- **Solo Frank (P-1):** el diccionario no puede llevar un FK. La clave `exclusive_to_frank: True` (en Keratina **y en Color**) hace que `sync_canonical_services` asigne `exclusive_barber = get_frank_barber()` **solo si el campo está vacío**. Si no encuentra a Frank, no falla y lo deja como está. Nunca cambia un exclusivo que ya tenga otro valor. La clave no se copia al modelo.
- Alternativa mínima (si no se quiere refactorizar): agregar el mismo diccionario en `seed.py` **y** en `seed_services.py`. No se recomienda, porque el problema de las dos listas a mano sigue ahí.
- Opcional: una migración de datos `services 0010_create_keratina`, como la `0006` de Color, para que un `migrate` local también la cree. `seed.py` igual la crea en producción.

### C. Duración y horario

1. **Frank — obligatorio** ([apps/barbers/models.py:277-300](../../apps/barbers/models.py)). Como keratina es solo de Frank, sin este cambio **nunca** bloquearía 4 horas (§1.5):
   ```python
   def effective_duration_minutes(self, service):
       base = (service.duration_minutes if service else 60) or 60
       return max(120, base) if self.is_frank else base
   def occupied_minutes(self, stored):
       return max(120, stored or 60) if self.is_frank else (stored or 60)
   ```
   Para los servicios de 2 horas o menos no cambia nada (Frank sigue en 120).
2. **`ends_before_close`**: un helper `Barber.booking_window_for(service, fecha)` que devuelve `booking_window(fecha)` y, si `service.ends_before_close`, quita `last_start`. Se usa en tres lugares:
   - disponibilidad ([apps/barbers/views.py:116](../../apps/barbers/views.py));
   - `_slot_problem` ([apps/bookings/views.py:101-105](../../apps/bookings/views.py));
   - reagendar ([apps/bookings/views.py:912-914](../../apps/bookings/views.py), `booking.barber.booking_window(req_date)`).

   El walk-in sigue sin revisar el horario, como hoy.
3. El paso de 30 minutos no cambia.

### D. Solo Frank (P-1 y P-2 respondidas)

Se usa el `exclusive_barber` que ya existe (asignado por §B) y se cierran los caminos que hoy no lo revisan (§1.6b):

1. **Una sola regla:** `exclusive_barber_problem(service, barber)` en [apps/bookings/validators.py](../../apps/bookings/validators.py). Devuelve `None` o el texto "<Servicio> solo la hace <Nombre del exclusivo>". `_create_booking` la usa en lugar del mensaje actual (líneas 192-193; el comportamiento no cambia, solo el texto).
2. **Servicio manual** ([apps/users/views.py](../../apps/users/views.py), después de resolver el servicio en la línea 691): si hay problema, responde 400. No se puede forzar: no es un bloqueo de agenda, es quién sabe hacer el servicio.
3. **`PATCH` de la cita** ([apps/bookings/views.py:765-780](../../apps/bookings/views.py)): si cambió `barber` o `service`, revisar la regla con los valores nuevos antes de guardar. 400 si no se cumple.
4. **Walk-in, lista del modal**: con el barbero ya elegido (o el propio, si es un barbero), ocultar los servicios cuyo `exclusive_barber_id` es otro. Si el barbero es "Cualquiera", se dejan (el servidor asigna a Frank).
5. **Servicio manual, formulario**: aviso en vivo si el nombre escrito es "Keratina" o "Color" y el barbero elegido no es Frank.

Lo que no cambia: el filtro de "El primero libre", el de `/reservar/` y el del inicio, que ya funcionan con `exclusive_barber`. Si Frank no está disponible para reservas, keratina no se puede reservar en línea (es lo esperado).

### E. API

- `ServiceSerializer.fields` y `obtener_servicios_nativos().values(...)`: agregar `price_to_define` y `ends_before_close`. `exclusive_barber_id` ya sale en `servicios-nativos`.
- Orden en `/reservar/`: no se toca el orden del API (lo usan el walk-in y otras pantallas). En `reserva.js` se ordena en el navegador: precio fijo, luego "según valoración", luego "a consulta".

### F. Sitio público

- `reserva.js`:
  - helpers `priceText(s)` (devuelve "Según valoración" si `price_to_define`) y `durText(min)` (devuelve "4 h" si `min >= 120` y `min % 60 == 0`; si no, "N min");
  - usarlos en `renderServices` (311-325), en el resumen (`setPrice` acepta texto cuando el servicio es a definir: 483 y 489) y en `showDone` (706), que debe decir "Se define en el local";
  - `tierClass` no cambia: keratina queda neutra salvo que P-9 diga otra cosa. Si se decide verde, se cambia a la par en `reserva.js`, `inicio.js` y `paginas.js`, como pide CLAUDE.md.
- `paginas.js` `serviceCard`: si `price_to_define`, etiqueta "Club", precio "Según valoración", duración `durText` y botón "Reservar" (no WhatsApp).
- `booking_detail.html:53`: `{% if booking.service.price_to_define and not booking.price %}Se define en el local{% else %}$…{% endif %}`.
- `inicio.js`: sin cambios (keratina no es destacada).

### G. Panel

- Walk-in ([bookings.html](../../templates/admin/bookings.html), relleno de `#walkin-service`): "Keratina — precio a definir".
- Agenda: `admin_my_agenda_view` agrega `price_to_define` a cada cita; `barber_agenda.html` muestra "Precio por definir" en vez de "Ganas ~$0".
- Cobro:
  - `BookingAdminSerializer` expone `service_price_to_define` (read-only).
  - Modal (`openCheckout`/`updateCheckoutTotal`): si la cita es de precio a definir y `price == 0`, aparece un campo obligatorio "Precio acordado", con foco. El total se calcula con ese valor y se envía como `service_price`.
  - `checkout_booking_view`: lee `service_price` y lo pasa a `process_checkout(base_price_override=...)`. Regla: solo vale si `booking.service.price_to_define` y `booking.price == 0`. En ese caso es obligatorio que sea > 0, salvo que lleguen costos de Frank (materiales + mano de obra), que siguen mandando como hoy. En cualquier otro caso se ignora.
  - Se registra en la bitácora ("Precio acordado $X").
  - **Porcentaje de comisión:** lo resuelve la spec 006 (Frank 60 % sobre el total en Keratina y Color). Esta spec no lo toca. Si 002 sale antes que 006, la keratina se cobra al 50 % del perfil de Frank y no se recalcula después (decisión de Juan en 006: no se recalcula lo cobrado antes del cambio).
- Configuración (`settings.html`): mostrar "Según valoración" en vez de $0, y una nota en el modal de editar: "Nombre, duración y descripción de los servicios oficiales se reponen en cada despliegue; solo el precio se guarda". Se puede quitar si P-11 cambia la regla.
- Servicio manual: buscar primero el servicio activo, `Service.objects.filter(name__iexact=…).order_by('-is_active', 'id').first()`, para que "Keratina" use el oficial (y con él la exclusividad de §D y la comisión de la spec 006).

### H. Permisos (sin roles nuevos)

| Acción | Quién | Dónde se aplica |
| --- | --- | --- |
| Reservar keratina en línea | Público | `/api/bookings/` |
| Walk-in de keratina | Barbero (solo a su nombre); admin, operativo y socios (a cualquiera) | `admin_walkin_booking_view` (regla actual) |
| Escribir el precio acordado al cobrar | Quien puede cobrar esa cita: barbero (las suyas, venta pendiente), operativo y socios (venta aprobada) | `checkout_booking_view` (`IsBarberOrAbove` + chequeo IDOR actual) |
| Cambiar el precio guardado de la cita antes de cobrar | Operativo y socios | `PATCH /api/admin/bookings/<id>/` (regla actual) |
| Que keratina y Color sean de Frank | Nadie desde el panel: lo fija el código en el arranque (§B), solo si el campo está vacío | `sync_canonical_services` |

### I. Correos

La confirmación al cliente puede llevar, opcionalmente, la línea "El precio se define en el local tras la valoración" si `price_to_define`. Los demás correos no cambian.

---

## 3. Riesgos y compatibilidad con producción (Railway + PostgreSQL)

1. **`seed.py` corre en cada arranque** (`collectstatic → migrate → seed.py → gunicorn`). Si keratina no está en la lista oficial, queda inactiva en el siguiente despliegue [CONFIRMADO]. Además, las banderas (`price_to_define`, `ends_before_close`, etc.) y la duración las impone el código en cada arranque. Si alguien las cambia desde el panel, se revierten.
2. **Columnas nuevas y migraciones poco confiables en Railway:** agregar en `seed.py` una autocuración de `price_to_define` y `ends_before_close` (patrón de [seed.py:227-241](../../seed.py)), **antes** de la sincronización de servicios (§1.2). Sin las columnas, cualquier consulta a `Service` revienta, incluido el sitio público.
3. **"Keratina" vieja en producción** [SUPUESTO]: antes de desplegar, revisar en modo solo lectura si ya hay servicios con ese nombre (ver la lista de despliegue en `tasks.md`). Si existe uno con slug `keratina`, la sincronización lo adopta (le pone duración, banderas y `is_active=True`, y conserva su precio).
4. **Cambio de Frank (`max(120, …)`):** las citas que ya existen de Frank se guardaron con 120 (`effective_duration_minutes` siempre devolvía 120), así que el cambio no las mueve. Lo que sí cambia: un servicio manual de Frank con duración mayor a 120 ahora bloquea su duración real. Es lo correcto, pero hay que avisarle a Frank.
5. **Domingo:** la regla nueva solo aplica a los servicios con `ends_before_close`. Diamond y los demás siguen pudiendo empezar a las 6:30 p.m.
6. **`seed_services` deja de sobrescribir precios.** Es un cambio de comportamiento de `/init-soporte/`. Es deseable (hoy un rescate pisaría los precios de los socios), pero hay que anotarlo en CLAUDE.md.
7. **Precio 0 en reportes:** las citas de keratina activas suman $0 en "valor" de la agenda hasta que se cobran. Es aceptable.
8. **Exclusividad:** si en producción Color o Keratina ya tienen un exclusivo distinto de Frank, la sincronización no lo cambia (a propósito). Se revisa en la lista de despliegue. Si Frank se desactiva (`is_available=False`), keratina deja de reservarse en línea y el walk-in de "Cualquiera" responde que el barbero no está disponible. Es lo esperado, pero hay que avisarlo.
8b. **Reversa:** los campos quedan en False y se puede quitar keratina de la lista: el siguiente arranque la desactiva sin borrar sus citas (`Booking.service` es `SET_NULL`, pero no se borra nada).
9. **Árbol de trabajo:** `templates/admin/bookings.html` y `templates/admin/barbers.html` tienen cambios sin commitear de otro trabajo (panel responsivo). Hay que implementar encima de ese trabajo cuando entre, no sobre `HEAD`.

---

## 4. Plan de pruebas

Siempre con `python manage.py test apps` (o `apps.<app>`).

| Archivo | Clase / casos |
| --- | --- |
| `apps/services/tests.py` (nuevo) | `CatalogoOficialTests`: keratina queda activa después de 2 sincronizaciones; un servicio que no está en la lista se desactiva; el precio guardado se conserva; banderas y duración se reponen; `seed_services` usa la misma lista y ya no pisa precios; `servicios-nativos` trae `price_to_define`. `Service.clean()` rechaza `price_to_define` + `requires_consultation`. **Exclusividad:** con Frank presente, Keratina y Color quedan con `exclusive_barber=Frank`; con otro exclusivo ya guardado, no se cambia; sin Frank, la sincronización no falla. |
| `apps/barbers/tests.py` | `DuracionFrankTests`: `effective_duration_minutes` de Frank = 240 con keratina y 120 con un servicio de 60; `occupied_minutes(240)=240` y `occupied_minutes(60)=120`. |
| `apps/bookings/tests.py` | `KeratinaTests` (con `@mock.patch('threading.Thread')` como las demás): la reserva pública responde 201 con `duration_minutes=240` y `price=0`; la disponibilidad del martes termina a las 16:00; la del domingo termina a las 15:00 con `ends_before_close` y un servicio de 60 sigue ofreciendo 18:30; una cita a las 13:00 sobre una keratina de 11:00 da 409 (web, walk-in y reagendar); la keratina de Frank bloquea 4 h; `/reserva/<token>/` muestra "Se define en el local". `SoloFrankTests`: "El primero libre" de keratina asigna a Frank aunque otro barbero tenga menos citas; elegir a otro barbero da 400; walk-in de un barbero que no es Frank da 400; servicio manual "Keratina" o "Color" para otro barbero da 400 y para Frank da 200; `PATCH` que cambia el barbero de una keratina, o el servicio a Color con otro barbero, da 400 y no guarda. |
| `apps/cashflow/tests.py` | `CobroPrecioADefinirTests`: el cobro sin `service_price` da 400; con `service_price=180000` → `base_price=180000`, la comisión al % del barbero y `booking.price=final_price`; en un servicio de precio fijo `service_price` se ignora; si cobra un barbero, la venta queda pendiente; `ConciliacionCajaTests` sigue en verde. |
| `apps/clients/tests.py` | Keratina cobrada en $180.000 y aprobada suma sello; pendiente o rechazada, no. |

Revisión manual: `/reservar/` en celular y computador (la lista dice "Según valoración" y "4 h", no abre WhatsApp, la confirmación está bien), el modal de cobro de 320 a 1920 px con el celular acostado (regla "panel responsivo estricto") y la agenda con el bloque de 4 horas.
