# 007 · Reserva con el barbero primero — Diseño

- **Estado:** **Desplegada** (21-dic-2026), después de que Juan la revisó en local y en su celular. Incluye la optimización móvil (fotos en miniatura, sin Tailwind del CDN: 15,4 MB → 0,3 MB). 387 pruebas en verde (`test apps`). Datos de producción revisados antes de subir: ningún barbero tenía "servicios que presta"; la presentación "Freestyle" de Saban se reemplaza por su texto. Pendiente de Cristian: abrir horarios en su agenda (si no, sale de último con "Sin horarios esta semana") y su presentación (P-5).
- **Fecha:** 2026-12-21
- **Origen:** `requirements.md` de esta carpeta (Cristian, 18-dic-2026; decisiones de Juan del 21-dic-2026).

Convención: **[VERIFICADO]** = leído en `HEAD` `d0c5380` (= `origin/main`). **[PRODUCCIÓN]** = visto en la base de producción el 21-dic-2026 con consultas de solo lectura que corrió Juan. **[SUPUESTO]** = no se puede confirmar desde el repo.

---

## 1. Estado actual

### 1.1 La página `/reservar/` [VERIFICADO]

- Ruta: `apps/bookings/urls_pages.py:13` → `templates/public/reservar.html` + `static/js/reserva.js` + `static/css/reserva.css`.
- Hoy tiene **tres pasos** en una pantalla (`reservar.html:57-61`): **1 Servicio** (`#rsv-blk-svc`, `:78-83`) → **2 Día y hora** (`#rsv-blk-when`, `:85-104`), que adentro tiene "¿Con quién? *Opcional*" (`#rsv-barbers`, `:90-93`), el día y la hora → **3 Tus datos**. El resumen lateral dice "Barbero: El primero libre" por defecto (`:147`).
- Estado del JS (`reserva.js:47-53`): `S.barber = 'any'` desde el arranque (`:50`). `DAYS_AHEAD = 14` (`:28`).
- Datos (`reserva.js:181-194`): `GET /api/servicios-nativos/` (`apps/services/views.py:42-52`, ordenados por precio, con `exclusive_barber_id` y `requires_consultation`), `GET /api/barberos-nativos/` (`apps/barbers/views.py:446-462`, orden `display_order, id`, con `independiente`) y `GET /api/blocked-dates/`.
- `barbersFor(svc)` (`reserva.js:196-201`): si el servicio es exclusivo, solo su barbero; si no, todos. **No mira `specialties`.**
- `loadDay(svc, date)` (`reserva.js:208-240`) pide `GET /api/barbers/<id>/availability/?date=&service_id=` **por cada barbero** y junta las horas libres.
- `slotFree` (`reserva.js:248-254`): con `'any'` ignora las horas del independiente (spec 005, P-D4c).
- `renderBarbers` (`reserva.js:403-440`): pinta "El primero libre" de primero y luego los barberos como fichas (`.rsv-chip`) en una fila con `overflow-x: auto` (`reserva.css:137-139`; solo de 1024 px en adelante se envuelve). En celular aparece "Desliza para ver los N barberos" (`:434-439`).
- `selectService` (`reserva.js:566-587`): un servicio a consulta abre WhatsApp con "Quiero agendar el servicio *X* (a consulta)…" y no sigue. `openWhatsApp` en `:562-564`; número `WHATSAPP = '573112651032'` en `:25`.
- `renderServices` (`reserva.js:314-333`): los a consulta dicen "A consulta" y en el precio "WhatsApp".
- Enlaces directos `applyUrl` (`reserva.js:763-776`): `?barbero=<id|nombre>` y `?servicio=<id|slug>` o `#slug`.

### 1.2 "El primero libre" en el servidor [VERIFICADO]

`_create_booking` (`apps/bookings/views.py:146-320`):
- `any_barber` (`:195`) → candidatos `Barber.objects.locales().filter(is_available=True)` (`:199`), es decir sin el independiente. Si el servicio es exclusivo, solo ese barbero (`:200-203`).
- Entre los que no tienen problema según `_slot_problem` (`:76-118`), gana el de **menos citas ese día**, y si empatan, el de `display_order, id` (`:204-218`).
- Barbero específico (`:219-227`): `exclusive_barber_problem` (`apps/bookings/validators.py:46-60`).
- Servicio a consulta → 400 con `requires_consultation: True` (`:170-178`).

### 1.3 Disponibilidad pública [VERIFICADO]

`barber_availability_view` (`apps/barbers/views.py:79-248`) calcula las horas de **un día** de **un barbero**:
- duración: `barber.effective_duration_minutes(svc)`; sin servicio, 30 min (Frank, 120);
- ventana: `barber.window_for_service(date, svc)` (`apps/barbers/models.py:263-274`), que pasa por `booking_window` → `day_window`. En "horario a elección" sin franja devuelve `None` (`models.py:205-207`). Si el local está cerrado todo el día también es `None`;
- ocupado: citas `pending`/`confirmed` de **toda la silla** (`barber.silla_ids()`, spec 005) y bloqueos `BarberUnavailability`;
- horas pasadas de hoy quedan no disponibles (`timezone.localtime()`).

La lógica está escrita **dentro de la vista**: no hay función que diga "¿cuál es la próxima hora libre de este barbero?".

### 1.4 Servicios y quién los presta [VERIFICADO]

- `Service` (`apps/services/models.py`): `category` (`individual`, `silver`, `gold`, `diamond`, `vip`), `exclusive_barber` (FK, "solo lo hace X"), `requires_consultation` ("el botón reservar abre WhatsApp"), `ends_before_close`.
- **El catálogo es fijo:** `apps/services/catalog.py` (`CANONICAL_SERVICES`) lo aplica `seed.py:164-173` en **cada arranque**. Lo que no está en la lista queda **inactivo**, lo que está queda activo y con esos datos **menos el precio**, que manejan los socios. Por eso un servicio nuevo **tiene que** entrar en `CANONICAL_SERVICES`: si no, el siguiente arranque lo apaga. "10.22 Kuul" se creó desde "Servicio manual" (`apps/users/views.py:742-755`, nace inactivo).
- Servicios oficiales hoy (slug → nombre):
  - `diseno-de-cejas`, `diseno-de-barba`, `silver-premium`, `silver-premium-barba`, `gold-exclusive` y `diamond-vip` → **"de hombre"**;
  - `servicio-silver-dama`, `servicio-gold-dama` y `servicio-diamond-vip-dama` → **dama**;
  - `color-cabello` y `keratina` → **a consulta, exclusivos de Frank**.
- Orden de arranque en Railway (`Procfile`): `collectstatic` → **`migrate`** → **`seed.py`** → `gunicorn` (2 workers). Una migración de datos corre **antes** de que `seed.py` sincronice el catálogo (lo explica `apps/services/migrations/0010_keratina_y_60_de_frank.py:1-20`).

### 1.5 `Barber.specialties` y la presentación [VERIFICADO]

- `Barber.specialties = ManyToManyField(Service, blank=True, related_name='specialist_barbers')` (`apps/barbers/models.py:53`). Hoy es **decorativo**:
  - el modal de Barberos lo muestra como texto (`templates/admin/barbers.html:219`, "Sin especialidades");
  - `/profesionales/` lo usa como "rol" (`static/js/paginas.js:161-162`);
  - `crear_perfil_independiente` lo copia del perfil del local al independiente (`crear_perfil_independiente.py:137`).

  **Nada filtra por él.**
- `Barber.bio` (`models.py:56`) existe y se edita en el modal (campo "Bio / Especialidades", `barbers.html:102-105`; se carga en `:318` y se manda en `:361`). Las dos APIs públicas ya lo exponen: `BarberListSerializer` (`apps/barbers/serializers.py:23-32`) lo incluye; `barberos-nativos` **no**.
- `BarberAdminSerializer` acepta `specialty_ids` (`serializers.py:44-48`) y en `update` hace `instance.specialties.set(...)` si viene (`:236`, `:276-277`). El modal **no manda** `specialty_ids` (`barbers.html:352-378`).
- **Hallazgo H-1 (bug latente):** el modal guarda con `PUT` multipart. Con DRF 3.15.2, `ManyRelatedField.get_value` en un formulario HTML devuelve `getlist('specialty_ids')`, o sea `[]`, cuando el campo no viene y el `PUT` no es parcial (verificado leyendo `rest_framework.relations.ManyRelatedField.get_value`). Entonces **cada "Guardar" del modal deja al barbero sin especialidades**. Hoy no se nota porque nada las usa; con esta spec dejaría a un barbero "prestando todo" sin que nadie lo decida. Se corrige en §2.C.

### 1.6 Barberos en producción [PRODUCCIÓN]

- Excepciones de comisión (`barbers_barberservicecommission`, 21-dic-2026): Franko (Color 60, Keratina 60); Saban, Santiago y Sebastian (Diseño de cejas 100). Así que los nombres en producción son **Franko, Saban, Santiago, Sebastian** y el perfil independiente de Cristian.
- El nombre público del independiente es `cristian.barber` (spec 005, P-D1b/c) [SUPUESTO: no se ha cambiado].
- No sabemos qué `specialties`, `bio` ni `display_order` tienen hoy. Por H-1, lo más probable es que las listas estén vacías. Se revisan con la consulta de §5 antes de desplegar.

### 1.7 Horario a elección y avisos [VERIFICADO]

- `only_custom_hours` (`models.py:79-85`); se cambia con `POST /api/admin/barbers/<id>/work-hours/mode/` (`apps/barbers/views.py:913`), y las franjas con `/work-hours/` (`:838`). Permiso `HorarioDelBarbero` (`apps/independientes/permissions.py:23-43`): para el independiente, solo él y soporte.
- "Mi agenda" (`templates/admin/barber_agenda.html`) ya marca por día "Sin horario abierto" (`:337`) y enlaza "Mi horario" → `/admin-panel/barbers/?horario=<id>` (`:46`, `:275`). No hay aviso de "nadie te puede reservar esta semana".
- La tarjeta de Barberos ya tiene la insignia "Horario a elección" (`barbers.html:223`).

---

## 2. Diseño

### A. Una sola función de disponibilidad: `apps/barbers/availability.py` (nuevo)

Mover **sin cambiar** el cálculo de `barber_availability_view` a funciones reutilizables:

```python
SLOT_SIZE = 30

def service_duration_for(barber, service):
    """Igual que hoy: duración efectiva; sin servicio 30 min (Frank 120)."""

def day_slots(barber, target_date, service=None, *, now=None, prefetched=None):
    """Lo que hoy arma la vista: {'day_off': bool, 'slots': [{'time','available'}],
    'available_count', 'total_slots', 'availability_status', 'service_duration',
    'slots_needed'}. `prefetched` (opcional) trae citas de la silla, bloqueos,
    BarberWorkHours y BlockedDate del rango, para no consultar día por día."""

def next_free_slot(barber, service=None, *, horizon_days=14, now=None):
    """(date, 'HH:MM') del primer slot libre desde `now`, o None. Precarga una vez
    las citas de la silla, los bloqueos, los BarberWorkHours y los BlockedDate del
    horizonte (4 consultas por barbero) y recorre los días con `day_slots`."""

def upcoming_load(barber, *, days=7, today=None):
    """Citas pending/confirmed de la silla (barber.silla_ids()) entre hoy y hoy+6."""
```

- `barber_availability_view` queda como una envoltura: parsea parámetros, llama a `day_slots` y arma la misma respuesta (CA-29). Se escribe una prueba de **igualdad de salida** antes de mover el código.
- `booking_window` consulta `BlockedDate` por día (`models.py:241`). Para no hacer 14 consultas, `day_slots` acepta la ventana ya calculada: `prefetched['window_by_date']`, calculado en `next_free_slot` con un solo `BlockedDate.objects.filter(date__range=…)` y `work_hours` precargados (`day_window(target_date, work_hours=lista)` ya acepta la lista, `models.py:189`).
- **Duración de referencia para "próxima hora libre"** (sin servicio elegido todavía): la del servicio **más corto que ese barbero presta y se puede reservar de al menos 30 min** (sin los a consulta), con `effective_duration_minutes`; así la hora de la tarjeta sirve para un corte (Silver, 60) y no solo para Diseño de cejas (15) o de barba (20). Si solo presta servicios cortos, el más corto. Si no presta ninguno, 30 min. Frank siempre 120 (I-6). *(Ajuste del 21-dic-2026 al implementar.)*

### B. Orden de los barberos: `apps/barbers/ranking.py` (nuevo) y `GET /api/reserva/barberos/`

```python
def booking_ranking(*, now=None, service=None):
    """Lista de dicts en el orden de la web. Barberos: Barber.objects.filter(is_available=True)
    (incluye al independiente; no usa `.locales()`). Si `service`, solo los que lo prestan."""
    today = localdate(now)
    ids = sorted(b.id for b in barbers)
    k = today.toordinal() % len(ids)          # rotación diaria determinista
    rot = {bid: i for i, bid in enumerate(ids[k:] + ids[:k])}
    for b in barbers:
        nf = next_free_slot(b, ref_service(b), horizon_days=14, now=now)
        load = upcoming_load(b, days=7, today=today)
        key = (0, nf.date, load, nf.time, rot[b.id]) if nf else (1, None, 0, None, rot[b.id])
    return sorted(...)
```

Clave final (CA-9 y CA-10):

| # | Clave | Para qué |
| --- | --- | --- |
| 0 | Tiene hora libre en 14 días (sí antes que no) | Quien no tiene horas va al final, **pero visible** (CA-5) |
| 1 | Día de la próxima hora libre | "Agenda libre más próxima" (Juan) |
| 2 | Citas activas de hoy a +6 días (menos primero) | "Menos servicios" (Juan, supuesto P-1): reparte la carga |
| 3 | Hora de la próxima hora libre | Desempate fino dentro del mismo día |
| 4 | Rotación diaria por `id` | Nadie queda siempre último por nombre o `display_order` |

- `display_order` deja de usarse en `/reservar/`. Se conserva en el inicio, `/profesionales/` y los selectores del panel.
- **Endpoint público** `GET /api/reserva/barberos/[?servicio=<id>]` en `apps/barbers/urls.py` (montado en `/api/`, `config/urls.py:45`), `AllowAny`:

  ```json
  {"fecha": "2026-12-21", "horizonte_dias": 14, "barberos": [
    {"id": 7, "nombre": "Franko", "avatar": "https://…", "bio": "…", "independiente": false,
     "proxima": {"date": "2026-12-21", "time": "15:00"},
     "servicios": [1, 2, 3, 5, 6]}
  ]}
  ```

  - `servicios`: ids de los servicios **activos** que presta, incluidos los a consulta, ya filtrados por §2.C. Es la única fuente para el paso "Servicio".
  - `proxima: null` → "Sin horarios esta semana".
  - **No** expone el conteo de citas (CA-12).
- **Costo:** con 5 barberos, cada uno corta en el primer día con hora libre. El peor caso es un barbero sin horas: 14 días en memoria con 4 consultas precargadas, más 1 consulta de carga. Son unas 25 consultas en total. Caché opcional `django.core.cache` (LocMem por worker, no hay `CACHES` en `config/settings`) con clave `reserva:barberos:<servicio>:<YYYY-MM-DD HH:MM>` y 60 s de vida (CA-11). La reserva **siempre** se vuelve a validar en el servidor, así que un orden de hace un minuto no causa dobles reservas (I-1). En pruebas: `cache.clear()` en `setUp`.

### C. Servicios que presta cada barbero (una sola regla)

**Regla** en `apps/bookings/validators.py`, junto a `exclusive_barber_problem`:

```python
def barber_offers(barber, service):
    """True si `barber` presta `service`:
    - si el servicio es exclusivo de otro barbero → False (spec 002, manda siempre);
    - si el barbero no tiene `specialties` → True (lista vacía = presta todo);
    - si no → service.id in specialties."""

def service_barber_problem(service, barber):
    """Mensaje del 400 o None. Primero exclusive_barber_problem (mensaje de siempre);
    luego, si no lo presta: 'El servicio {service.name} no lo presta {barber.display_name}.'"""

def services_for(barber, qs=None):
    """Servicios activos que presta (para la API del orden y para el modal)."""
```

- Reemplazar las **tres llamadas** a `exclusive_barber_problem` por `service_barber_problem`: reserva web y walk-in con barbero (`apps/bookings/views.py:224-227`), `PATCH` de la cita (`:936-938`) y "Servicio manual" (`apps/users/views.py:772-773`). Esta última, según P-8 (recomendado: sí).
- **"El primero libre"** (`apps/bookings/views.py:197-218`): después de filtrar por exclusivo, `candidates = [b for b in candidates if barber_offers(b, service)]`. Si no queda nadie: 400 "Ningún barbero disponible presta ese servicio.".
- `barber_offers` usa `barber.specialties.all()` y respeta el `prefetch_related('specialties')`: en las listas, los ids se calculan una vez.
- Arreglar **H-1**: en `BarberAdminSerializer.update` (`serializers.py:235-280`), tocar `specialties` **solo si** `'specialty_ids' in self.initial_data`. Si no vino, no se cambia la lista.
- **Endpoint del modal** `GET/PUT /api/admin/barbers/<id>/servicios/` (JSON `{"service_ids": [..]}`) en `apps/barbers/urls_admin.py`. Mismo permiso y mismo `get_queryset` que `BarberAdminDetailView` (`apps/barbers/views.py:298-308`: escriben admin y socios, el independiente solo para soporte). Hace `log_audit(user, 'update', barber, changes={'specialties': [antes, después]}, extra_data={'msg': 'Servicios que presta Saban: …'})`. Para el independiente, el evento va a su bitácora privada, como `_evento_cita` en `apps/bookings/views.py:125-133`; si eso complica, solo `log_audit` y se anota.
  - Se separa del `PUT` de la ficha porque con multipart no se puede mandar una lista vacía, y "ninguno marcado" es un estado válido ("presta todo"). El modal llama a este endpoint después de guardar la ficha.
- **Modal** (`templates/admin/barbers.html`):
  - sección "Servicios que presta" después de "Comisión por servicio" (`:78-101`), con casillas de ≥ 44 px, agrupadas en **Hombre** (categorías que no son `vip` y sin "dama" en el slug), **Dama** (slug con `dama`) y **A consulta** (`requires_consultation`), con la nota "Si no marcas ninguno, presta todos los servicios";
  - los exclusivos de otro barbero salen deshabilitados, con "Solo lo hace Franko";
  - la etiqueta "Bio / Especialidades" pasa a **"Presentación"** (`:103`) con el placeholder "Lo que haces, en una o dos frases. Sale en la web al reservar.";
  - la tarjeta (`:219`) dice "Presta todos los servicios" o "N servicios" en vez de la lista.
- **`/profesionales/`** (`static/js/paginas.js:161-162`): el "rol" deja de listar servicios y dice "Barbero del club", o "Estilista" si presta algún servicio de dama. La presentación ya sale debajo (`:173`).

### D. Página `/reservar/` (barbero primero)

**Plantilla** (`templates/public/reservar.html`):
- `#rsv-prog` con cuatro pasos: `barber` Barbero · `svc` Servicio · `when` Día y hora · `data` Tus datos. Subtítulo: "Cuatro pasos y listo. Todo en esta pantalla."
- Nueva sección `#rsv-blk-barber` (paso 1, activa al cargar) con `#rsv-barber-box` (tarjetas) y el botón pequeño `#rsv-any` "¿Te da igual? **El primero libre**".
- `#rsv-blk-svc` pasa a paso 2, bloqueado con "Primero elige un barbero.".
- En `#rsv-blk-when` se quita la fila "¿Con quién?" (`:89-94`), porque el barbero ya se eligió.
- En el resumen lateral, "Barbero" va primero y su valor inicial es "—".

**JS** (`static/js/reserva.js`):
- `S.barber = null` al arrancar (`:50`). `null` = sin elegir, `'any'` = el primero libre, número = barbero.
- `loadData` (`:181-194`) cambia `barberos-nativos` por `GET /api/reserva/barberos/` y guarda `S.barbers` (en el orden que llega) y `S.offers[id] = Set(servicios)`. Si `?servicio=` viene en la URL, pide `?servicio=<id>`.
- `renderBarberCards()` (nuevo) pinta las tarjetas: avatar, nombre, `bio` (3 líneas con "Ver más"), y `proxima` formateada con `dayShort`/`hourLabel` como "Hoy …", "Mañana …" o "Mié 24 dic · …". Sin `proxima`: tarjeta `.is-off` con "Sin horarios esta semana".
- `selectBarber(v)` (`:596-606`): guarda, pliega el paso 1 en `.rsv-picked` con "Cambiar" (mismo patrón que el servicio, `:316-321`) y abre el paso 2 (`goToStep('svc')`). Si el servicio ya elegido no lo presta, lo borra.
- `renderServices` (`:314-333`): muestra solo `S.services` con `id` en `S.offers[S.barber]`. Con `'any'`, la unión de los barberos que no son independientes. Los a consulta: precio **"Consulta"** y debajo "Por WhatsApp" (CA-22).
- `selectService` (`:566-587`), a consulta: `openWhatsApp('Hola Área 30 👋\n\nQuiero consultar por *' + svc.name + '*' + (barbero ? ' con ' + barbero.nombre : '') + '. ¿Me cuentan precio y disponibilidad?')`.
- `barbersFor(svc)` (`:196-201`): si `S.barber` es un número, `[ese barbero]`. Así `loadDay` pide la disponibilidad de **un solo** barbero, una mejora de rendimiento. Con `'any'`, los que lo prestan según `S.offers`.
- `renderBarbers` (`:403-440`) se borra. Las "filas deslizables" (`:441-469`) atienden a barberos **y** días: se quita solo lo de barberos (`el.barbers`, `el.barbersHint`, `shownBarber`) y la fila de días queda igual.
- `applyUrl` (`:763-776`), "¿Lo de siempre?" (`againService`, `:297-312`) y `recall/remember`: CA-7 y CA-8.
- `missing()` (`:471`) pide primero el barbero: "Elige un barbero".

**CSS** (`static/css/reserva.css`), mobile-first y con la estética oscura actual (`--a30-ink`, `--a30-gold`, `--rsv-edge`):

```css
.rsv-bcards { display: grid; grid-template-columns: 1fr; gap: 10px; }
@media (min-width: 640px)  { .rsv-bcards { grid-template-columns: repeat(2, 1fr); } }
@media (min-width: 1024px) { .rsv-bcards { grid-template-columns: repeat(3, 1fr); } }
.rsv-bcard { min-height: 44px; display: grid; grid-template-columns: 56px 1fr; gap: 12px; text-align: left; … }
.rsv-bcard[aria-pressed="true"] { border-color: var(--a30-gold); background: rgba(201,162,74,.12); }
.rsv-bcard .rsv-bio { display: -webkit-box; -webkit-line-clamp: 3; -webkit-box-orient: vertical; overflow: hidden; }
.rsv-bcard.is-off { opacity: .6; }
```

- "Ver más" es un `<button>` aparte dentro de la tarjeta, con `aria-expanded`, y no elige al barbero (`stopPropagation`).
- Respetar `prefers-reduced-motion`, como ya hace `calmo()`.

### E. Servicios nuevos a consulta: Hidratación y Peinado para eventos

- Entran en `CANONICAL_SERVICES` (`apps/services/catalog.py`), después de Keratina:

  ```python
  {'name': 'Hidratación', 'slug': 'hidratacion', 'category': 'vip', 'price': 0,
   'duration_minutes': 90, 'requires_consultation': True, 'exclusive_to_frank': True,
   'description': 'Hidratación profunda para cabello de hombre o mujer, según el diagnóstico capilar. El precio depende del largo y del estado del cabello: lo coordinamos contigo por WhatsApp.',
   'features': ['Diagnóstico capilar', 'Hidratación profesional', 'Secado y estilismo']},
  {'name': 'Peinado para eventos', 'slug': 'peinado-para-eventos', 'category': 'vip', 'price': 0,
   'duration_minutes': 120, 'requires_consultation': True, 'exclusive_to_frank': True,
   'description': 'Peinados estructurados para grados, matrimonios y eventos. El precio depende del estilo y del largo del cabello: lo coordinamos contigo por WhatsApp.',
   'features': ['Asesoría de estilo', 'Peinado estructurado', 'Fijación de larga duración']},
  ```

  Descripciones propuestas (P-7); se editan después desde Configuración.
- **Migración** `services 0011_hidratacion_y_peinado`: crea los dos por slug si faltan, con `exclusive_barber` = Frank si existe (mismo criterio que `services 0010`: `display_name__icontains='frank'`). Hace falta porque `migrate` corre antes que `seed.py` y la migración de §2.F los necesita. Si ya existen, no los toca.
- **No** se crea `BarberServiceCommission` para ellos: si Frank los cobra por "Servicio manual", va al 50 % de su perfil. Que entren al 60 % lo decide la spec de comisiones (008).
- **No se agrega un campo nuevo a `Service`.** `requires_consultation` ya es el "modo WhatsApp" (`apps/services/models.py:42-48`) y lo respetan la web, `_create_booking` y "Servicio manual" (`known_services.consult`, `apps/users/views.py:847-855`). Cualquier servicio de consulta futuro solo necesita esa bandera.

### F. Datos iniciales: migración `barbers 0023_servicios_y_presentaciones`

Depende de `barbers 0022_barber_independiente` y `services 0011_hidratacion_y_peinado`. Idempotente, no borra nada y no falla si falta un barbero o un servicio.

1. **Servicios de hombre:** `HOMBRE = ['diseno-de-cejas', 'diseno-de-barba', 'silver-premium', 'silver-premium-barba', 'gold-exclusive', 'diamond-vip']`. Si **no están los 6 activos**, no asigna ninguna lista e imprime "⚠ 007: faltan servicios de hombre; asigne las listas desde Barberos". Así, en una base nueva no deja listas a medias, y una lista a medias sería peor que "presta todo".
2. **Quién** (comparando sin tildes ni mayúsculas en `display_name` o `user.username`):
   - **Franko** (`frank`): `specialties.clear()` → presta todo;
   - **Saban** (`saban` o `samir`, P-4), **Santiago**, **Sebastián** (`sebastian`) y **Cristian** (`cristian`, **todos** sus `Barber`: el independiente y el del local): `specialties.set(HOMBRE)`.

   Si un nombre coincide con más de un barbero que no es Cristian, no toca ninguno e imprime el aviso.
3. **Presentaciones (CA-25):** se sobrescriben las de Saban, Franko, Santiago y Sebastián (lo pidió Cristian). La de Cristian solo se pone si está vacía (P-5).
4. Imprime una línea por barbero tocado, que queda en los logs de Railway.
5. `reverse_code = migrations.RunPython.noop`.

**Por qué migración y no `seed.py`:** `seed.py` corre en cada arranque y volvería a pisar lo que un socio cambie desde el modal (mismo motivo que `services 0010`).

### G. Avisos de "sin horas libres en 7 días"

- `BarberAdminSerializer` gana el campo de solo lectura `sin_horas_7d` = `next_free_slot(b, ref, horizon_days=7) is None`, solo si `is_available`. Va solo en la **lista** (`BarberAdminListCreateView`) para no hacerlo en cada `PUT`. Si la lista se pone lenta, se calcula en la vista con una sola carga de citas.
- Tarjeta de Barberos (`barbers.html:221-224`): insignia ámbar "Sin horas libres en 7 días", junto a "Horario a elección".
- "Mi agenda" (`apps/bookings/views.py:512-711`, `admin_my_agenda_view`) agrega `sin_horas_7d` a la respuesta y `barber_agenda.html` muestra el aviso de CA-26 con el enlace a "Mi horario" (`:275`).

### H. Invariantes

| Invariante | Efecto | Cómo se conserva |
| --- | --- | --- |
| I-1 No doble reserva | Ninguno | La creación sigue pasando por `_slot_problem` dentro de `transaction.atomic()` + `_bloquear_silla` |
| I-2 Precio del servidor | Ninguno | `price=service.price` sin cambios |
| I-4 Ventana del barbero | La "próxima hora libre" la usa | `day_slots` usa la misma `window_for_service`; prueba de igualdad de la disponibilidad |
| I-5 Bloqueos | Ninguno | "El primero libre" sigue descartando con `_slot_problem` |
| I-6 Frank 120 min | La "próxima hora libre" la usa | `effective_duration_minutes` |
| Spec 005 P-D4c | Se mantiene (salvo P-3) | `.locales()` en "El primero libre" y `slotFree` sin cambios |
| **Nuevo I-31** | Un barbero solo recibe servicios que presta, por cualquier camino | `service_barber_problem`, una sola función. Agregar a `001-proyecto/invariantes.md` al cerrar |
| **Nuevo I-32** | `/reservar/` muestra a todos los barberos disponibles; el orden nunca oculta a nadie | `booking_ranking` no filtra por horas. Agregar al cerrar |

---

## 3. Riesgos

| # | Riesgo | Mitigación |
| --- | --- | --- |
| R-1 | En producción hay listas `specialties` "decorativas" (por ejemplo, Frank con solo Color) y al volverse filtro le quitan servicios | La migración §2.F deja a Frank sin lista y a los otros cuatro con la de hombre. Antes de desplegar, Juan corre la consulta 1 de §5 y la pega en el PR |
| R-2 | Un nombre no coincide (P-4 ya resuelta: "Samir" es Saban) | La migración imprime a quién tocó y a quién no. El socio completa desde el modal. |
| R-3 | H-1: el modal borra la lista al guardar | Se corrige en §2.C, con prueba de regresión |
| R-4 | El orden cambia muy seguido y confunde | La clave es estable dentro del mismo minuto (caché de 60 s) y la rotación cambia una vez al día |
| R-5 | Rendimiento del endpoint del orden | Precarga por barbero, corte en el primer día libre y caché de 60 s. Medir con `django.test.utils.CaptureQueriesContext` (≤ 30 consultas con 5 barberos) |
| R-6 | Cristian sigue sin franjas y queda de último con "Sin horarios esta semana" | Es correcto mostrarlo, pero el problema de fondo es operativo. Tarea de despliegue + aviso del panel (CA-26/27) |
| R-7 | Los servicios nuevos los apaga `seed.py` | Van en `CANONICAL_SERVICES` (§2.E). Prueba en `CatalogoOficialTests` |
| R-8 | El walk-in o el "Servicio manual" empiezan a rechazar algo que el personal hacía | P-8. El mensaje del 400 dice qué servicio y qué barbero. Se arregla marcando la casilla en el modal |
| R-9 | Un enlace viejo `?barbero=` de un barbero dado de baja | Se ignora y se abre el paso 1 normal (como hoy, `reserva.js:769-770`) |
| R-10 | El nombre `cristian.barber` se ve feo en la tarjeta | P-6: soporte lo cambia desde el modal |

---

## 4. Pruebas (`python manage.py test apps`)

**`apps/barbers/tests.py`**
- `DisponibilidadSinCambiosTests`: la salida de `GET /api/barbers/<id>/availability/` es igual a una fotografía tomada **antes** del refactor, en 4 casos:
  - día normal;
  - Frank con servicio;
  - "horario a elección" sin franja (`day_off`);
  - día con horario especial del local.
- `ProximaHoraLibreTests`:
  - hoy con horas pasadas → la siguiente hora futura;
  - "horario a elección" sin franjas → `None`;
  - con una franja abierta el jueves → ese jueves;
  - local cerrado todo el día → se lo salta;
  - una cita de la **misma silla** (Cristian del local) ocupa la hora del independiente;
  - Frank usa 120 min;
  - el bloqueo `BarberUnavailability` cuenta;
  - el horizonte de 14 días se respeta;
  - número de consultas acotado.
- `OrdenReservaTests`:
  - el de hora libre más pronto va primero;
  - con el mismo día, el de menos citas en 7 días va primero;
  - con el mismo día y la misma carga, la hora más temprana;
  - empate total → la rotación cambia entre dos fechas y es la misma en dos llamadas del mismo día;
  - sin horas → al final y presente;
  - el independiente aparece;
  - `is_available=False` no aparece;
  - con `?servicio=`, solo los que lo prestan;
  - la respuesta no trae conteos de citas.
- `ServiciosQuePrestaTests`:
  - lista vacía = todo menos los exclusivos de otro;
  - con lista, solo esos;
  - el exclusivo manda aunque esté marcado;
  - `PUT /servicios/`: socio y admin escriben, operativo y barbero 403, independiente 404 para el local y 200 para soporte, queda en la bitácora;
  - **regresión H-1:** `PUT` multipart de la ficha sin `specialty_ids` no cambia la lista.
- `SinHorasEnSieteDiasTests`: la lista de Barberos trae `sin_horas_7d` y "Mi agenda" también.

**`apps/bookings/tests.py`**
- `ServiciosPorBarberoReservaTests`:
  - `POST /api/bookings/` con un servicio que el barbero no presta → 400 con el mensaje nuevo;
  - "El primero libre" nunca asigna a quien no lo presta, aunque tenga menos citas;
  - sin nadie que lo preste → 400;
  - walk-in con barbero → 400;
  - `PATCH` de una cita a un servicio que no presta → 400;
  - "Servicio manual" (P-8) → 400;
  - el servicio a consulta sigue dando 400 con `requires_consultation` (CA-24).
- `PrimeroLibreTests` (existente, `:433`) sigue en verde sin cambios.

**`apps/services/tests.py`**
- `CatalogoOficialTests` (existente, `:50`) + casos nuevos: "Hidratación" y "Peinado para eventos" quedan activos, a consulta y exclusivos de Frank después de `sync_canonical_services`, y un segundo `sync` no los apaga.
- `ServiciosYPresentacionesMigracionTests` (patrón de `MigracionKeratinaTests`, `:152`):
  - asigna las listas y las presentaciones;
  - deja a Frank sin lista;
  - Cristian: no pisa una presentación existente y llena la vacía;
  - sin los 6 servicios de hombre no asigna listas;
  - sin Frank no falla;
  - correrla dos veces deja lo mismo.

**Revisión manual (no automática):** `/reservar/` con Playwright o el navegador en 320, 375, 414, 768, 1024, 1280, 1440 y 1920 px, y con el celular acostado (667×375):
- las 5 tarjetas se ven sin scroll horizontal;
- "Ver más" funciona;
- los objetivos táctiles miden ≥ 44 px;
- elegir barbero → servicios filtrados → día y hora → datos → reserva creada;
- un servicio a consulta abre `wa.me/573112651032` con el texto prellenado y el nombre del barbero.

---

## 5. Consultas para Juan antes de desplegar (Railway → Postgres → Database → caja de consulta; una por vez, solo leen)

1. Barberos con su lista y su presentación actuales:

```sql
SELECT b.id, b.display_name, b.is_available, b.es_independiente, b.only_custom_hours, b.display_order, LEFT(b.bio, 50) AS bio, STRING_AGG(s.slug, ', ' ORDER BY s.slug) AS servicios FROM barbers_barber b LEFT JOIN barbers_barber_specialties bs ON bs.barber_id = b.id LEFT JOIN services_service s ON s.id = bs.service_id GROUP BY b.id ORDER BY b.display_order, b.id;
```

2. Servicios activos, con precio real y exclusivo:

```sql
SELECT s.id, s.slug, s.name, s.category, s.price, s.duration_minutes, s.requires_consultation, b.display_name AS exclusivo_de FROM services_service s LEFT JOIN barbers_barber b ON b.id = s.exclusive_barber_id WHERE s.is_active ORDER BY s.display_order;
```

3. Franjas abiertas de aquí en adelante (para ver si Cristian abrió alguna):

```sql
SELECT b.display_name, w.date_from, w.date_to, w.weekdays, w.start_time, w.end_time, w.reason FROM barbers_barberworkhours w JOIN barbers_barber b ON b.id = w.barber_id WHERE w.date_to >= CURRENT_DATE ORDER BY b.display_name, w.date_from;
```

**Regla de mapeo** con el resultado de la 2:
- son "de hombre" los 6 slugs de §2.F, cualquiera que sea su precio;
- son "dama" los que tienen `dama` en el slug;
- son "a consulta" los de `requires_consultation = true`.

Si aparece un servicio activo que no está en el catálogo oficial (no debería: `seed.py` los apaga), se anota en el PR y se decide con Juan.
