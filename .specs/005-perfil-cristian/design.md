# 005 — Perfil independiente de Cristian: diseño

- **Estado:** Borrador
- **Fecha:** 2026-12-11
- **Origen:** `requirements.md` de esta carpeta, que sigue la corrección de Juan del 11-dic-2026 ("crear OTRO perfil… como trabajador independiente"). **Reemplaza por completo** el diseño anterior, que quitaba la contabilidad a `cristian.admin`. Los hallazgos sobre la cuenta actual de Cristian se conservan en §8.

---

## 1. Cómo se verificó

- **Lectura de código** de `apps/users`, `apps/barbers`, `apps/bookings`, `apps/cashflow`, `apps/analytics`, `apps/clients`, `apps/inventory`, `apps/roi`, `config/urls.py`, las plantillas del panel, `static/js/reserva.js`, `static/js/inicio.js` y `seed.py`. Se comparó con `git show HEAD:<ruta>` donde había cambios sin commitear.
- **Conteos con `grep`** sobre `apps/`, `config/` y `seed.py`, sin migraciones ni pruebas. Sirven de evidencia para la decisión D3 (§3.3).
- **Script temporal** fuera del repo: `C:\Users\ardil\AppData\Local\Temp\claude\s\140799958590\scratchpad\agente-cristian\verify.py`.
  - Corre sobre una BD de pruebas **en memoria** (`DiscoverRunner.setup_databases`). No tocó `bookings.db`.
  - Arma a `cristian.admin` como superadmin + `Partner` + `Barber` y recorre el panel y la API. Sus resultados son la base de §8.
- **Línea base:** `python manage.py test apps.users` da 7 pruebas OK, incluidas las `InsigniaDePerfilTests` sin commitear.
- **Marcas.** **[verificado]** = ejecutado en el script. **[código]** = deducido leyendo. **[supuesto]** = no se pudo comprobar. No se usó producción.

## 2. Punto de partida: cómo funciona hoy

### 2.1 Una sola agenda [código]

- Todas las citas viven en `Booking`.
  - La restricción única `(barber, date, time)` aplica a `pending`/`confirmed` (`apps/bookings/models.py:66-68`).
  - `clean()` revisa que no haya cruce de horas (`models.py:80`).
  - La disponibilidad pública (`apps/barbers/views.py:66`, consulta en `:134`) y `_slot_problem` (`apps/bookings/views.py:76`) usan esas mismas filas.
- **"El primero libre" se decide en dos lados:**
  - En el servidor: `bookings/views.py:166-185` toma `Barber.objects.filter(is_available=True)` y elige al de menos citas.
  - En el navegador: `static/js/reserva.js:205-235` (y `inicio.js:140`) une la disponibilidad de **cada** barbero de `/api/barberos-nativos/` para pintar las horas libres.
- **Correos de una reserva nueva** (`bookings/views.py:245-251`):
  - confirmación al cliente;
  - aviso al **buzón del local** `localarea30barberclub@gmail.com` (`apps/bookings/emails.py:96-125`);
  - aviso al barbero, a `barber.user.email` (`emails.py:127-155`).
- **Recordatorio** al cliente ~2 h antes: `apps/bookings/scheduler.py:32`.

### 2.2 La plata del local tiene una sola puerta [código]

- `process_checkout` es el **único** lugar que crea `Sale` (`apps/cashflow/services.py:1287`) y `Commission` (`:1306`). Lo llama el cobro del panel (`apps/cashflow/views.py:54-85`).
- La caja cuenta solo ventas aprobadas (`services.py:516`); el ingreso es `final_price + tip_amount` (`:539-543`).
- `compute_outflows` es la única lista de salidas y `close_blockers` frena el cierre si hay ventas pendientes (`services.py:190-194`).
- La alerta "servicio sin cerrar" mira **citas**, no ventas: `get_unclosed_bookings` toma todas las `pending`/`confirmed` de hoy y ayer (`apps/cashflow/alerts.py:45-69`). Se usa en el correo (`alerts.py:72-120`) y en la campana del panel (`cashflow/views.py:1145-1190`).

Conclusión: si las citas de Indep **nunca** pasan por `process_checkout`, ningún número del local cambia. Las únicas excepciones son las que leen `Booking` directamente; están en la tabla de §3.5.

### 2.3 No existe un nivel de privacidad entre el personal [código]

- **Panel.** Superadmin, admin y operativo ven **todas** las citas, con búsqueda por nombre y teléfono (`bookings/views.py:644-651`). Un admin puede pedir la agenda de cualquier barbero (`apps/barbers/access.py:24-25`).
- **`/django-admin/`.** `Booking` está registrado tal cual (`apps/bookings/admin.py:4`), igual que `Barber`, `UserProfile` y el `User` por defecto.
  - `seed.py:678-679` fuerza `is_staff=True` e `is_superuser=True` a `camilorf`, `cristian.admin` y `soporte_tecnico` en **cada** arranque.
  - Un superusuario de Django puede leer cualquier fila y cambiar la contraseña o los permisos de cualquier usuario.
- **Soporte se deduce por nombre de usuario.** `SUPPORT_USERNAMES = {'soporte', 'soporte_tecnico'}` (`apps/users/context_processors.py:6`).
  - Es **trabajo sin commitear** y solo pinta la insignia.
  - El rol de soporte es `superadmin`, igual al de los socios (`apps/users/management/commands/createsoporte.py:39-40`).
- **Bitácora.** El `AuditLog` lo leen los superadmins (`apps/analytics/views.py:282-307` notificaciones, `:311` API). Hoy registra el cambio de estado (`bookings/views.py:823`), el reagendamiento (`:977`) y la cancelación hecha por el cliente, con su nombre (`:1114`).
- **Correo.** La cancelación hecha por el cliente avisa al buzón del local con nombre, servicio y barbero (`bookings/views.py:1135-1150`).

### 2.4 Cuentas de barbero [código]

- `Barber.user` es `OneToOne` con `related_name='barber_profile'` y `on_delete=CASCADE` (`apps/barbers/models.py:35-37`). `barber_profile` aparece **30 veces en 12 archivos**.
- **Cuenta "solo de barbero".** `es_login_de_barbero` (`apps/barbers/accounts.py:19-24`) la define como `role='barber'` y sin `is_staff`/`is_superuser`. Si a una cuenta así le borran el `Barber`, `retirar_login` la da de baja.
- **Horario propio.** Un barbero puro **no** puede manejar sus franjas: los endpoints de horario de trabajo son `IsAdminOrAbove` (`apps/barbers/views.py:709-809`) y su agenda trae `can_edit_hours = is_admin` (`bookings/views.py:631`) [verificado: `False` para un barbero puro].
- **Walk-in.** Un barbero solo registra walk-in a su nombre (`bookings/views.py:288-321`, `apps/users/views.py:169-183`).

### 2.5 Producción contra copia de trabajo

- **Sin commitear:** la insignia de perfil (`admin_role_badge`, `_role_chip.html`, `InsigniaDePerfilTests`) y `SUPPORT_USERNAMES`. En producción (HEAD de `main`) no existe ninguna noción de soporte.
- **Consecuencia para este plan:** `es_soporte` (§3.6) **no** debe importarse de `context_processors.py`. Vive en `settings` y en un módulo propio, y la insignia pasa a usarlo cuando ese trabajo se commitee.
- El resto de lo citado (vistas, servicios, `seed.py`) no tiene cambios sin commitear.

---

## 3. Diseño

### 3.1 D1 — Cuenta aparte, y cómo no repetir el problema de oct-2026

**Recomendación: cuenta aparte.** Por ejemplo `cristian.independiente`:

- `User` nuevo con `UserProfile.role='barber'`, `is_staff=False` e `is_superuser=False`;
- `Barber` nuevo con `es_independiente=True`.

Se reutiliza el rol `barber` a propósito: hereda todas las restricciones del barbero puro (§2.4), y un rol nuevo haría caer en bucle a `role_required` (`apps/users/decorators.py:20-25`), que redirige a cualquier rol desconocido al inicio.

**Alternativas descartadas:**

| Opción | Por qué no |
|---|---|
| (b) Segundo perfil dentro de `cristian.admin`, con un selector "perfil activo" en la sesión | `Barber.user` es `OneToOne`: un segundo `Barber` en el mismo `User` obliga a cambiarlo a `ForeignKey` y revisar los 30 usos de `barber_profile`. Además, la cuenta es superadmin: **cada** endpoint que mire `profile.role` en vez del "perfil activo" le mostraría al socio los datos privados, y viceversa. La privacidad dependería de no olvidar ninguno |
| (c) `cristian.admin` se "hace pasar" por la cuenta independiente | Mismo problema: la sesión sigue siendo de un superadmin |

**Por qué esto no repite oct-2026.** En oct-2026 había dos logins del **mismo** papel (barbero del local). El historial quedaba partido entre ellos sin una regla, y el seed buscaba "el barbero de Cristian" por nombre (`seed.py:776-785`). Aquí:

1. **Papeles disjuntos por diseño.** La cuenta principal nunca tiene datos independientes y la independiente nunca tiene datos del local. No hay nada que "unir" después: el corte es la fecha F (D2), que queda registrada.
2. **Nada busca por nombre.** Todo lo que identifica a una de las dos cuentas usa `username` o `Barber.pk`. Se corrige `seed.py:776-785` (§3.9).
3. **Reglas que se validan en el código** (`Barber.clean()` y el serializer del modal):
   - un `Barber` con `es_independiente=True` debe pertenecer a una cuenta con `role='barber'`, sin `is_staff` ni `is_superuser`, y sin `Partner`;
   - no se puede marcar como independiente un `Barber` que ya tenga `Sale` o `Commission`, así el historial del local nunca cambia de bando.
4. **`merge_user_accounts` se niega** si alguna de las dos cuentas tiene un `Barber` independiente (CA-27). Hoy ya aborta cuando las dos tienen `Barber` [código], pero el mensaje debe ser explícito.
5. **Un solo "Cristian" visible al público.** El `Barber` del local queda `is_available=False` desde F, así que en `/profesionales/` y `/reservar/` aparece solo el independiente (P-D1c).

### 3.2 D2 — `Barber.es_independiente` y la transición

**Modelo:** `Barber.es_independiente = BooleanField(default=False, db_index=True)`, con migración nueva en `barbers`.

- `Barber` se carga en todas las peticiones públicas. Si la columna faltara en producción, se caería `/api/barbers/`.
- Por eso se agrega el **respaldo del seed** de siempre: `schema_editor().add_field` si la columna no existe, como en `seed.py:243-258`.

**Comando `crear_perfil_independiente`** (en `apps/independientes/management/commands/`, idempotente):

- **Argumentos:** `--username`, `--nombre-publico`, `--email` y `--copiar-de <username>`.
- **Crea** el `User`, el `UserProfile(role='barber')` y el `Barber(es_independiente=True, is_available=False)`. Imprime una contraseña aleatoria, como hace `seed.py`.
- **`--copiar-de cristian.admin`** copia la ficha pública: foto, especialidades, bio, color, `display_order`, horario semanal y `only_custom_hours`.
- El barbero queda **oculto** hasta la transición.

**Comando `pasar_a_independiente --de cristian.admin --a cristian.independiente --desde AAAA-MM-DD [--apply]`:**

- **Sin `--apply`** (CA-24) lista:
  - citas del `Barber` local con `date >= F`, `status in (pending, confirmed)` y **sin** `Sale`, que se van a mover;
  - citas con fecha ≥ F que **ya tienen** `Sale` (no se mueven: son del local);
  - franjas (`BarberWorkHours`) y bloqueos (`BarberUnavailability`) con fecha ≥ F;
  - fotos de galería y reels (P-D2e).
- **Con `--apply`** (CA-25), todo en una transacción:
  1. Cambia `booking.barber` con `save()`, para que pasen `clean()` y la restricción única. El `Barber` nuevo no tiene citas, así que no hay choques.
  2. Parte las franjas que cruzan F: lo anterior queda en el local y lo de F en adelante pasa al independiente. Mueve los bloqueos con fecha ≥ F.
  3. Si P-D2e = sí, reasigna galería y reels. Son FK `SET_NULL` (`apps/barbers/models.py:369,396`) y no son datos privados.
  4. Pone `is_available=False` al `Barber` local y `is_available=True` al independiente.
  5. Escribe un `EventoIndependiente` y un `AuditLog` del local con **solo** conteos ("N citas pasaron a agenda independiente desde F"), sin clientes.
- **Al cliente no se le avisa:** sigue viendo "Cristian", y su enlace `/reserva/<token>/` sigue sirviendo porque se firma con el id de la cita.
- **Nunca** borra el `Barber` local ni toca sus `Sale`, `Commission`, `BarberAdvance` o `BarberPayment` (I-4).

**Si P-D2c dice que sigue haciendo trabajos del local:** el `Barber` local queda visible y hay que impedir que se crucen citas entre los dos perfiles de la misma persona. Haría falta un `Barber.misma_persona_que` (FK) que `_slot_problem` y `clean()` revisen. Queda fuera de la fase 1 salvo que la respuesta lo pida.

### 3.3 D3 — Aislamiento: app propia (i) contra bandera en `Sale` (ii)

Conteos con `grep` (sin migraciones ni pruebas):

| Qué hay que tocar | (i) App propia | (ii) Bandera en `Sale` |
|---|---|---|
| Que su plata no entre a la caja, el cierre, las comisiones, el ROI y los reportes | **1 guardia:** `process_checkout` se niega, más el 400 en `cashflow/views.py:61` | `Sale.objects`: **29 sitios en 10 archivos**. `Commission.objects`: **24 en 8**. Lookups relacionados (`sale__`, `commission__`, `.sales.`…): **~55 líneas**. Total **~108 filtros** |
| Que el local no vea sus citas (`Booking`) | **~22 sitios** de visibilidad, de 43 consultas (§3.5) | Los **mismos ~22**: la agenda es compartida en las dos opciones |
| Qué pasa si se olvida un filtro | El local ve que "existe una cita" en una pantalla: fuga de privacidad, **sin plata** | Su plata entra a la caja o al ROI y rompe la conciliación (`ConciliacionCajaTests`). Además el local ve los montos |
| Efectos secundarios | Ninguno sobre `Sale` | `Commission.save` calcula comisión con su %. Habría que poner 100 % o no crear la comisión. Su venta pendiente frena el cierre del local (`close_blockers`). `Sale.save` recalcula precios. La aprobación de ventas la haría un socio que lo **ve** |
| Trabajo nuevo | App con 3 modelos, ~8 endpoints y 3 páginas | Reusa el cobro del panel, que muestra comisiones y aprobación: no sirve para un independiente |

**Recomendación: (i), la app `apps/independientes`.**

- El riesgo que importa (plata en la caja del local) se concentra en **una** guardia con prueba.
- El riesgo de privacidad es el mismo en las dos opciones, y se cubre con el helper central (§3.5) y la prueba de fugas (§6).

### 3.4 Contabilidad independiente: `apps/independientes` (RF-4)

Se registra como `apps.independientes` en `INSTALLED_APPS` (`config/settings/base.py`). Todo el dinero va en `DecimalField(max_digits=10, decimal_places=0)`, porque el COP no tiene centavos.

**Modelos**

```text
CobroIndependiente
  barber            FK Barber, PROTECT, limit_choices_to={'es_independiente': True}
  booking           OneToOne Booking, SET_NULL, null   # null = trabajo sin cita
  fecha             DateField          # día del servicio (= booking.date), como barber_stats
  cliente_nombre    CharField          # copia: el historial no depende de la cita
  servicio_nombre   CharField          # copia
  precio            Decimal            # lo que cobró de verdad (no toca booking.price)
  descuento         Decimal default 0
  propina           Decimal default 0
  total             Decimal            # calculado en save(): precio - descuento + propina
  metodo            efectivo | transferencia | otro          (P-7)
  referencia, notas
  anulado, anulado_en, motivo_anulacion
  creado_por        FK User, PROTECT
  creado_en, actualizado_en
  Restricción: UniqueConstraint(booking) cuando anulado=False (un cobro vivo por cita)

GastoIndependiente
  barber FK Barber PROTECT · fecha · categoria (productos | pago_local | herramientas | otros)
  descripcion · monto · metodo · anulado/anulado_en/motivo · creado_por · creado_en

EventoIndependiente            # bitácora privada (CA-18)
  barber FK Barber PROTECT · user FK User SET_NULL null · accion · objeto_id · datos JSON · creado_en
  acciones: cobro_creado, cobro_anulado, gasto_creado, gasto_anulado,
            cita_cancelada_por_cliente, cita_reagendada, exportacion, consulta_soporte, transicion
```

- **`PROTECT` hacia `Barber`.** Su historial nunca se borra en cascada. Si alguien intenta borrar el `Barber`, falla, y además el modal lo impide (§3.5, fila 14).

**Reglas**

- **Cobrar una cita.** Solo el dueño puede, y la cita debe ser de su `Barber`, estar `pending`/`confirmed` y no tener un cobro vivo.
  - La cita queda `completed` con `completed_at`, igual que el cobro del local. Así deja de contar como "sin cerrar" y libera la restricción única.
  - `booking.price` (precio publicado) **no** se toca.
- **Trabajo sin cita.** Se permite un cobro con `booking=null` para trabajos fuera de agenda (H-I4).
- **No se edita un cobro.** Se anula y se registra de nuevo, para que quede rastro (CA-11).
  - Al anular, la cita vuelve a `confirmed`.
  - Si eso chocara con otra cita suya creada después, la cita se queda `completed`, el cobro igual se anula y la respuesta trae un aviso.
- **Gastos.** Mismas reglas de anulación.
  - `pago_local` es lo que él le paga al local. El local registra **su** ingreso por separado, en otro spec (P-D5b): ninguna tabla del local lee esta.
- **Resumen.** Una sola función, `resumen(barber, desde, hasta, agrupar='dia'|'mes')` en `apps/independientes/services.py`, siguiendo el patrón de `compute_outflows`. Devuelve:
  - servicios cobrados, ingresos (`precio - descuento`) y propinas;
  - total por método;
  - gastos por categoría;
  - neto = total cobrado − gastos;
  - "efectivo en mano" = cobros en efectivo − gastos en efectivo (P-7).

  Excluye lo anulado. Las pantallas y el CSV usan esta función: nada suma por su cuenta (CA-13).
- **Exportación CSV** (CA-14). Se justifica por tres razones:
  - como independiente declara sus ingresos por su cuenta y su contador necesita el detalle;
  - es el **único** dueño de esos datos, y nadie del local puede sacarle un respaldo;
  - si deja el local, se lleva su historial.

  Cada exportación queda en su bitácora.

**Endpoints** en `apps/independientes/urls_admin.py`, montados en `/api/admin/independiente/` (sesión + CSRF, como el resto del panel):

| Método y ruta | Dueño | Soporte | Resto |
|---|---|---|---|
| `GET citas-por-cobrar/` | Sí | Lectura, `?barber=<id>` | 403 |
| `GET, POST cobros/` y `POST cobros/<id>/anular/` | Sí | Solo `GET` | 403 |
| `GET, POST gastos/` y `POST gastos/<id>/anular/` | Sí | Solo `GET` | 403 |
| `GET resumen/?desde&hasta&agrupar` | Sí | Sí | 403 |
| `GET exportar.csv?desde&hasta` | Sí | Sí (queda en la bitácora) | 403 |
| `GET bitacora/` | Sí | Sí | 403 |

- Un objeto ajeno responde **404**, no 403, para no confirmar que existe.
- **Permiso:** una sola clase DRF, `EsDuenoIndependienteOSoporte`, que llama a `puede_ver_privado` (§3.5). Las escrituras exigen `es_dueno`.

**Páginas del panel** (vista en `apps/users/views.py` y plantilla en `templates/admin/`, según la convención de CLAUDE.md):

- `/admin-panel/independiente/caja/`: citas por cobrar, botón "Cobrar", cobros del día y anular.
- `/admin-panel/independiente/gastos/`.
- `/admin-panel/independiente/resumen/`: día y mes, con exportación.
- `/admin-panel/soporte/independientes/`: las mismas vistas en solo lectura, con selector de barbero independiente.
- **Decoradores:**
  - `independiente_required` exige `es_dueno` y si no, manda al inicio;
  - `soporte_required` exige `es_soporte`.
- Las páginas siguen las reglas de [admin.css](../../static/css/admin.css) ("Estructura responsiva", de 320 a 1920 px): `minmax(0,1fr)`, `.rtable` en tablas y campos de 16 px en pantallas táctiles.

**Lo que ve Indep en el panel:**

- **Al entrar:** su agenda. `apps/users/views.py:27` ya manda ahí a un barbero puro. El inicio (`/admin-panel/`) lo redirige a la agenda, porque el "día del barbero" sale de `Commission` y le mostraría ceros.
- **Menú** (`templates/admin/base_admin.html:50-110`), con la variable `es_independiente` del context processor: Mi agenda, Mi caja, Mis gastos y Resumen.
  - Se ocultan Calendario, Reservas y Mis estadísticas: esas pantallas son del local y las estadísticas salen de `Commission`.
  - `/admin-panel/mis-estadisticas/` lo redirige a Resumen.
- **Mi agenda** (`bookings/views.py:457-635`):
  - `can_edit_hours` pasa a `is_admin or es_dueno(user, barber)`;
  - "Ganas" (`:510-517`, hoy sale de `Commission` × %) usa el `total` del cobro si ya cobró, y si no, el precio publicado.
- **Insignia:** "Independiente", con un color nuevo de la paleta, en `admin_role_badge` y `_role_chip.html`, cuando ese trabajo esté commiteado.

### 3.5 Privacidad: un solo lugar decide, y lista de caminos de fuga

**Helper central** en `apps/independientes/acceso.py` (I-5):

```python
def es_soporte(user) -> bool                     # §3.6
def es_dueno(user, barber) -> bool               # barber.es_independiente and barber.user_id == user.id and user.is_active
def puede_ver_privado(user, barber) -> bool:
    # Barberos del local: no aplica, mandan los roles de siempre.
    if barber is None or not barber.es_independiente:
        return True
    return es_dueno(user, barber) or es_soporte(user)

def citas_visibles(user, qs)        # local: qs.del_local(); dueño: las suyas; soporte: todas (lectura)
def bloque_ocupado(booking) -> dict # {'barber_id', 'date', 'start', 'end', 'tipo': 'ocupado'}, sin id
```

**Querysets** (sin cambiar los managers por defecto: la disponibilidad y la restricción única necesitan **todas** las filas, I-3):

- `Barber.objects.locales()` = `filter(es_independiente=False)`.
- `Booking.objects.del_local()` = `exclude(barber__es_independiente=True)`. Conserva las citas sin barbero, porque `exclude` sobre una FK nula no las quita.
- Se implementan con un `QuerySet.as_manager()` que conserva el comportamiento de `.all()`.

**"Ocupado" con endpoint propio.** Las horas ocupadas de Indep llegan por `GET /api/admin/agenda/ocupados/?desde&hasta`, que devuelve solo `bloque_ocupado(...)`.

- El calendario (`templates/admin/calendar.html:150`, hoy pide `/api/admin/bookings/` sin filtros), la agenda y el inicio las pintan como "Ocupado".
- Así ningún serializador de citas tiene que acordarse de enmascarar campos, y la búsqueda por nombre o teléfono nunca encuentra a un cliente de Indep.

**Caminos de fuga y tratamiento.** "Local" = cualquiera que no sea el dueño ni soporte, incluido `cristian.admin`.

| # | Camino | Dónde | Hoy | Tratamiento |
|---|---|---|---|---|
| 1 | Lista de reservas y búsqueda | `bookings/views.py:641-700` (`:644`) | Admins ven todo y buscan por nombre o teléfono | `citas_visibles`: el local no las recibe |
| 2 | Detalle y edición de una cita | `bookings/views.py:702-840` (`:706`); bitácora en `:823` | Admins editan cualquiera | Local: 404. Dueño: sí; su cambio de estado va a `EventoIndependiente`, no a `log_audit` |
| 3 | Reagendar | `bookings/views.py:842-990` (`:851`); bitácora en `:977` | Admins reagendan cualquiera | Local: 404. Dueño: sí, con evento privado |
| 4 | Exportar reservas (CSV) | `bookings/views.py:993-1045` (`:996`) | Todas | `del_local()` |
| 5 | Walk-in | `bookings/views.py:288-321`; modal en `users/views.py:169-183` | Admins asignan a cualquiera | Local: 403 si `barber_id` es de Indep (P-D4b); el modal lo excluye; "cualquiera" usa `locales()`. Dueño: walk-in a su nombre (regla de barbero) |
| 6 | Mi agenda con `?barber=` | `bookings/views.py:457-635` (`:492`, `:510-517`); `barbers/access.py:20-43` | Un admin ve la agenda de cualquiera, con clientes y precios | Local con `?barber=<indep>`: solo bloques "Ocupado", sin "Ganas" ni totales. Lo ve en el selector marcado "independiente" |
| 7 | Inicio del panel | `users/views.py:42-127` (`:66`) | Cuenta y lista todas las citas del día | Cifras con `del_local()`; agenda del día con "Ocupado" |
| 8 | Estadísticas del inicio y kanban | `analytics/views.py:133-230` (`:151`) | `Booking.objects.all()` | Ídem |
| 9 | Calendario | `users/views.py:156`; `calendar.html:150,203,252` | Lista completa y abre el detalle al hacer clic | Lista sin Indep (fila 1) + `ocupados/`; los bloques "Ocupado" no se abren |
| 10 | `/barbero/` (reservas generales) | `barbers/views.py:925-944` | Usa `/api/admin/bookings/` | Cubierto por la fila 1 |
| 11 | Estadísticas por barbero | `barbers/views.py:277-315` (`:288`) | Cualquier admin, con citas | Local: 403 para Indep |
| 12 | Bloqueos: lista, alta, baja, conflictos | `barbers/views.py:340-660` (`:401`, `:543`, `:647`) | Admins, con datos de citas en conflicto | Local: 403 al crear, borrar o ver conflictos de Indep; la lista muestra "Bloqueado" sin motivo. Dueño: todo (nuevo permiso, H-I3) |
| 13 | Horario de trabajo | `barbers/views.py:709-809` (`:767`) | Solo admins | Dueño: todo (CA-05). Local: solo lectura de horas, sin conflictos con clientes |
| 14 | Modal de Barberos | `barbers/views.py:232-274`; `barbers/serializers.py:124-164` | Superadmin cambia usuario, contraseña y %; admin borra | Para Indep: 403 en credenciales, % y borrar; `is_available` solo si P-D2d lo aprueba (CA-20). La lista muestra nombre y estado, no datos privados |
| 15 | Servicio manual | `users/views.py:642-783` (selector `:776`, crea en `:755`) | Cualquier barbero | Selector con `locales()`; el servidor rechaza a Indep |
| 16 | Consumibles de una cita | `inventory/views.py:294-320` (`:305`) | Cualquier cita | 400 si la cita es de Indep (D6) |
| 17 | Cobro del local | `cashflow/views.py:54-85` (`:61`); `services.py:1287,1306` | Cualquier cita | 400 "Esta cita es de agenda independiente" + `process_checkout` lanza `ValidationError` (CA-08) |
| 18 | Servicios sin cerrar (correo + campana) | `cashflow/alerts.py:45-69` (`:57`), `:72-120`; `cashflow/views.py:1145-1190` | Todas las citas `pending`/`confirmed` | `del_local()` (H-L3) |
| 19 | Clientes | `clients/views.py:15,44,57,89` | Derivados de todas las citas | `del_local()` |
| 20 | Gráficas: servicios, desempeño, mapa de calor | `analytics/views.py:58-63`, `:76-82`, `:105-109` | Todas las citas o todos los barberos | `del_local()` y `Barber.objects.locales()` |
| 21 | Estadísticas del barbero | `analytics/views.py:233`; `analytics/barber_stats.py` | Un admin pide cualquier barbero | Local con `?barber=<indep>`: 403. Dueño: lo redirige a Resumen |
| 22 | Reporte mensual | `analytics/views.py:347-363`, `:444` | Recorre todos los barberos | `locales()` |
| 23 | ROI: citas sin cobrar | `roi/services.py:183-189` | Todas las citas | `del_local()` |
| 24 | Bitácora: escrituras | `bookings/views.py:823`, `:977`, `:1114` | Cambio de estado, reagendamiento y cancelación del cliente (con nombre) | Si la cita es de Indep → `EventoIndependiente` (CA-18) |
| 25 | Bitácora: lectura | `analytics/views.py:282-307`, `:311` | Superadmins | Sin cambios: no hay entradas de Indep por la fila 24. La prueba de fugas lo confirma |
| 26 | Correo de reserva nueva al local | `bookings/views.py:249`; `emails.py:96-125` | Siempre | No se envía si el barbero es Indep. La confirmación al cliente y el aviso al barbero sí (CA-03) |
| 27 | Correo de cancelación al local | `bookings/views.py:1135-1150` | Siempre | No se envía para Indep; se escribe un evento privado |
| 28 | Encuesta posventa | `send_post_sale_surveys.py:17`; `cashflow/views.py:132` | Toda cita `completed` con correo | Excluir Indep (P-D6b). El segundo camino nunca ocurre (fila 17) |
| 29 | Reseñas | `users/views.py:618-640`; `bookings/views.py:429` | Todas | Sin encuesta no hay reseñas; filtro defensivo `exclude(booking__barber__es_independiente=True)` |
| 30 | Tarjeta de sellos | `apps/clients/loyalty.py` | Desde ventas aprobadas | Nada que hacer: Indep no tiene `Sale` (D6a se cumple solo) |
| 31 | `/django-admin/` | `bookings/admin.py:4`, `barbers/admin.py:4`, `users/admin.py:4-5`, `User` por defecto | Superusuarios ven y cambian todo | §3.6 |
| 32 | API pública | `barbers/views.py:56-62` (`/api/barbers/`), `:320-337` (`/api/barberos-nativos/`), `:66` (disponibilidad) | Solo horas libres y ficha | Se agrega `independiente: true` para que la web lo saque de "El primero libre" (§3.7). No exponen clientes |
| 33 | Comandos de consola | `find_bookings_in_blocks`, `find_booking_overlaps`, `block_barber_range` | Imprimen nombres de clientes | Solo los corre quien tiene Railway: fuera de alcance (P-6) |

**Lo que el local sí sigue viendo** (no son datos privados): el nombre público y la foto de Indep, que está disponible, y a qué horas está ocupado.

### 3.6 Cómo se identifica a soporte, y `/django-admin/`

**Problema.** Hoy "soporte" es un nombre de usuario, y los socios son superusuarios de Django. Un superusuario puede:

- renombrar su cuenta a `soporte`;
- agregarse a cualquier grupo;
- cambiar la contraseña de la cuenta de soporte o de Indep y entrar con ella.

Ningún chequeo por nombre o por grupo resiste eso (CA-22).

**Diseño:**

1. **`is_superuser` de Django queda solo para soporte:**

   ```python
   es_soporte(user) = user.is_active and user.is_superuser and user.username in settings.SOPORTE_USERNAMES
   ```

   `SOPORTE_USERNAMES` vive en `config/settings/base.py` (código versionado, no la BD); por defecto `{'soporte', 'soporte_tecnico'}`. Se piden **las dos** condiciones: renombrarse no basta sin ser superusuario, y ser superusuario no basta sin estar en la lista.
2. **Quitar a los socios de superusuarios:**
   - `seed.py:678-679` deja de forzar `is_superuser=True` a `camilorf` y `cristian.admin`, y **lo pone en `False`** (siguen con `is_staff=True`, que `accounts.py:21` usa para protegerlas, y con `role='superadmin'` en el panel);
   - `merge_user_accounts.py:101-103` deja de dar `is_superuser` al rol superadmin.

   **Nada del panel ni de la API lee `is_superuser`** [código: grep]. El único efecto es que pierden `/django-admin/` (P-2).
3. **`/django-admin/` para soporte:**
   - `BookingAdmin.get_queryset` excluye las citas de Indep si el usuario no es `es_soporte`;
   - los modelos de `apps/independientes` se registran con `has_module_permission = es_soporte`, en solo lectura salvo P-3;
   - `UserAdmin` impide que alguien que no es soporte edite a Indep o a soporte (contraseña, grupos, `is_superuser`).

   Hoy, con el paso 2, solo soporte entra a `/django-admin/`. Aun así se protege por si algún día se le da `is_staff` con permisos a otro.
4. **La insignia** (`context_processors.py:6`) pasa a usar `es_soporte` cuando se commitee.

**Quién puede volverse soporte igual** (riesgos que se documentan, no se resuelven aquí):

- quien tenga Railway: variables `SEED_SOPORTE_PASSWORD` (`seed.py:661-673`) y `SOPORTE_PASSWORD`, consola o BD (P-6);
- quien tenga `INIT_SOPORTE_TOKEN`: `/init-soporte/` (`config/urls.py:10-27`) corre `createsoporte`, que imprime la contraseña si viene por variable.

**Hallazgo aparte.** `seed_services` (`apps/services/management/commands/seed_services.py:126-147`) crea el usuario `admin` con contraseña `admin123` si no existe, y le fuerza `role='superadmin'` en cada corrida. Se llama desde `/init-soporte/`. Como superadmin del panel **no** vería datos privados con este diseño, pero es una puerta abierta al resto del local. Se recomienda quitarlo (§8, R-9).

### 3.7 Agenda compartida

- **Disponibilidad e integridad.** Sin cambios: el motor ve todas las citas (I-3). Por eso Indep no puede tener dos citas a la misma hora, ni con clientes del local ni con los suyos (CA-06).
- **"El primero libre"** (CA-04):
  - **Servidor:** en `bookings/views.py:167`, los candidatos pasan a `Barber.objects.locales().filter(is_available=True)`.
  - **Navegador:** `reserva.js:205-235` e `inicio.js:140` ignoran a los barberos con `independiente: true` al unir horas libres para "El primero libre". Así no se ofrece una hora que solo él tiene libre. Si un cliente lo elige por nombre, sus horas salen normales.
- **Servicio exclusivo.** Si un `Service.exclusive_barber` apunta a Indep (`services/models.py:35`; se usa en `bookings/views.py:168,192`), "cualquiera" fallaría. El modal de Servicios no debe permitir asignarle un servicio exclusivo en la fase 1.
- **Lo que ve el local** (D4): "Ocupado" con inicio y fin en calendario, agenda e inicio (§3.5, filas 6-9). Ni walk-in, ni reagendar, ni cancelar (P-D4b).
- **Cierres del local** (`BlockedDate`). Le aplican: `Barber.booking_window` recorta con la franja del local. Es el mismo edificio (P-D7).
- **Correos.** El aviso de reserva nueva y de cancelación le llega a él, a `barber.user.email` (P-5). Al buzón del local no.

### 3.8 Catálogo, pago al local, sellos, encuestas, inventario (D5, D6)

- **Catálogo (fase 1).**
  - La reserva usa los servicios del local: duración y precio publicado en `booking.price`.
  - El precio real va en su cobro.
  - **No** se crean servicios propios: `seed.py:172` desactiva cada arranque todo `Service` fuera de los 9 canónicos y se los llevaría.
  - Precios propios en la web son fase 2 (P-D5a). Requieren `Service.barber_propio` y que `seed.py:172` los excluya.
- **Pago al local** (P-D5b). Para él, un `GastoIndependiente(categoria='pago_local')`. Para el local, un ingreso que hoy **no tiene dónde registrarse**: `CashMovement` solo tiene `deposit` ("Inyección de dinero"), `withdrawal`, `transfer` y `adjustment`, y ninguno es "ingreso de un tercero". Va en un spec aparte, sin leer nada de `apps/independientes`.
- **Sellos.** Fuera por construcción (fila 30).
- **Encuestas y reseñas.** Fuera (filas 28-29, P-D6b).
- **Inventario.** Si usa productos del local, Frank los registra como venta de inventario normal a nombre de Cristian, como cualquier cliente. El consumo por cita queda bloqueado para sus citas (fila 16, P-D6c).

### 3.9 Seed y comandos (D7)

- **No tocar el perfil independiente:**
  - `cristian.independiente` **no** entra en `users_to_create` (`seed.py:658-685`);
  - ningún bloque del seed lo crea, lo desactiva ni lo modifica;
  - el borrado de barberos de prueba por nombre (`seed.py:190-191`) se revisa para que no pueda alcanzarlo.
- **Correo de `cristian.admin`.** Se fija por usuario: `User.objects.filter(username='cristian.admin')`, en lugar de `Barber… display_name__icontains='cristian'` (`seed.py:776-785`). La línea `:662` y la `:782` quedan con una sola fuente.
- **Horario dominical forzado** (`seed.py:612-627`): el bucle pasa a `Barber.objects.locales()` (CA-26). Si P-D5c dice que su domingo es el del local, se quita la exclusión.
- **Respaldos de esquema:**
  - `Barber.es_independiente`: `add_field` si falta;
  - las 3 tablas nuevas: `create_model` si faltan, siguiendo el patrón de `bookings_blockeddate` en `seed.py`.
- **`merge_user_accounts`** se niega con independientes (CA-27).

---

## 4. Permisos

✅ = sí · 👁 = solo lectura · ⬛ = solo "Ocupado" · ❌ = no

| Acción | Indep (dueño) | Soporte | `cristian.admin` y Camilo (socios) | Frank (operativo) | Admin | Barbero del local |
|---|---|---|---|---|---|---|
| Ver sus citas con cliente y servicio | ✅ | 👁 | ⬛ | ⬛ | ⬛ | ❌ (solo ve las suyas) |
| Crear, reagendar o cancelar sus citas | ✅ | ❌ (P-3) | ❌ | ❌ (P-D4b) | ❌ | ❌ |
| Sus franjas, modo "a elección" y bloqueos | ✅ | 👁 | ❌ | ❌ | ❌ | ❌ |
| Cobrar sus citas, anular, gastos | ✅ | ❌ (P-3) | ❌ | ❌ | ❌ | ❌ |
| Resumen, exportación, bitácora privada | ✅ | 👁 | ❌ | ❌ | ❌ | ❌ |
| Cobrar sus citas por la caja del local | ❌ | ❌ | ❌ | ❌ | ❌ | ❌ |
| Cambiar su usuario, contraseña o %; borrarlo | ❌ | Por consola | ❌ | ❌ | ❌ | ❌ |
| Ocultar o mostrar su ficha pública | ✅ | ✅ | P-D2d | P-D2d | ❌ | ❌ |
| Ver pantallas del local (caja, ROI, reportes, clientes) | ❌ | Como hoy (superadmin) | ✅ | según su rol | según su rol | ❌ |
| `/django-admin/` | ❌ | ✅ | ❌ (P-2) | ❌ | ❌ | ❌ |

Soporte sigue siendo `superadmin` en el panel: ve todo lo del local, como hoy, y además lo privado en solo lectura.

## 5. Invariantes y cómo se garantizan

| Invariante | Cómo se garantiza | Qué prueba lo cuida |
|---|---|---|
| I-1: nada de Indep en las tablas del local | Guardia en `process_checkout` + 400 en el cobro + la app propia no importa `apps.cashflow` | `test_process_checkout_rechaza_indep`, `test_cobro_indep_no_crea_tablas_del_local` |
| I-2: `Σ compute_outflows == compute_cash_box[X_out]` | Consecuencia de I-1. No se toca ninguna de las dos funciones | `test_caja_identica_con_y_sin_indep` (incluye el invariante) |
| I-3: una sola agenda | Managers por defecto sin cambios; `del_local()` solo en sitios de visibilidad | `test_no_doble_reserva_indep`, `test_disponibilidad_ve_citas_indep` |
| I-4: nunca se borra historial | `PROTECT`, anulación en vez de borrado, el modal no borra a Indep, el comando no borra | `test_no_se_puede_borrar_barbero_indep`, `test_anular_no_borra` |
| I-5: un solo lugar decide | `puede_ver_privado` + `citas_visibles` + `del_local()`; ningún `role ==` nuevo | Prueba de fugas (§6) |

## 6. Plan de pruebas

Todas con `python manage.py test apps.<app>`, nunca sin etiqueta.

**Fixture común:** `apps/independientes/tests.py` define un mixin `EscenarioIndependiente` que reusan las demás pruebas. Crea:

- `camilorf` (superadmin + `Partner`);
- `cristian.admin` (superadmin + `Partner` + `Barber` local con ventas y comisiones previas);
- `frank` (operativo + `Barber`);
- `santiago` (barbero);
- `soporte_tecnico` (`is_superuser` + en `SOPORTE_USERNAMES`);
- `cristian.independiente` (barbero + `Barber(es_independiente=True)`);
- un servicio, citas de Indep y del local, cobros y gastos de Indep.

**Marcadores.** Los datos de Indep llevan marcadores únicos, por ejemplo cliente `ZZ_PRIV_CLIENTE`, teléfono `3009990001`, nota `ZZ_PRIV_NOTA`, servicio cobrado `ZZ_PRIV_SERV` y precio `987654`.

| Archivo | Clase | Casos |
|---|---|---|
| `apps/independientes/tests.py` | `ContabilidadIndependienteTests` | Cobrar cita propia (CA-09): cita `completed`, sin `Sale`, `Commission`, `Expense`, `BarberAdvance`, `BarberPayment` ni `CashMovement`. Cobro sin cita. Un cobro vivo por cita. Anular (CA-11): cita vuelve a `confirmed`, evento privado. Gasto (CA-12). `resumen` día/mes (CA-13) cuadra con la suma. CSV solo con lo suyo (CA-14) |
| `apps/independientes/tests.py` | `AccesoIndependienteTests` | Cada endpoint de §3.4 como dueño, soporte (solo `GET`), `cristian.admin`, Camilo, Frank, admin y Santiago: códigos esperados. Objeto ajeno → 404. Renombrar a `soporte` sin `is_superuser` → sin acceso (CA-22). `is_superuser` sin estar en la lista → sin acceso |
| `apps/independientes/tests.py` | `FugasIndependienteTests` (CA-23) | Como Camilo, `cristian.admin`, Frank y admin: GET a todas las páginas `/admin-panel/…` y a todos los `GET` de `/api/admin/…`, recorriendo `get_resolver()` y sustituyendo ids por los de Indep. Incluye `?barber=<indep>`, exportaciones y `/django-admin/` con sus listas. Ninguna respuesta contiene un marcador. Además: `mail.outbox` tras crear, cancelar y alertar sin marcadores ni citas de Indep en correos al local (CA-17), y `AuditLog` sin marcadores (CA-18) |
| `apps/independientes/tests.py` | `TransicionIndependienteTests` | `pasar_a_independiente` sin `--apply` no cambia nada (CA-24). Con `--apply` mueve solo las citas ≥ F sin `Sale`, parte franjas, mueve bloqueos y oculta el `Barber` local (CA-25). El historial del local queda igual. Correr dos veces no duplica |
| `apps/cashflow/tests.py` | `IndependienteNoTocaCajaTests` (CA-10) | Mismo escenario con y sin cobros y gastos de Indep: `compute_cash_box`, `compute_outflows`, `compute_cash_box_detail` y `close_blockers` idénticos. Invariante por fuente. Checkout de cita de Indep → 400; `process_checkout` directo → error (CA-08). `get_unclosed_bookings` sin citas de Indep |
| `apps/roi/tests.py` | `IndependienteNoTocaROITests` | `generate_monthly_snapshot` y `get_dashboard_context` iguales con y sin Indep |
| `apps/analytics/tests.py` | `IndependienteFueraDeEstadisticasTests` | Reporte mensual, servicios, desempeño, mapa de calor y `compute_barber_stats` de barberos del local iguales. `?barber=<indep>` → 403 |
| `apps/bookings/tests.py` | `AgendaIndependienteTests` | Reserva web con Indep por nombre (CA-03): correos al cliente y a Indep, **no** al buzón del local. "Cualquiera" nunca asigna a Indep (CA-04). Sin doble reserva (CA-06). Walk-in del local a Indep → 403; del dueño → 201. Detalle y reagendar del local → 404 (CA-07). `ocupados/` devuelve solo horas (CA-15). Cancelación por el cliente → evento privado, sin `AuditLog` ni correo al local. La encuesta excluye a Indep |
| `apps/barbers/tests.py` | `BarberoIndependienteTests` | El dueño maneja franjas, modo y bloqueos (CA-05); el local 403. Modal: credenciales, % y borrar → 403 (CA-20). `Barber.clean` rechaza independiente con `is_staff`, `Partner` o ventas previas. `/api/barberos-nativos/` trae `independiente` |
| `apps/users/tests.py` | `PerfilIndependienteTests` | Login de Indep → su agenda; menú solo con lo suyo (CA-02); `/admin-panel/` y `mis-estadisticas` redirigen. `cristian.admin` sigue con ROI y reportes (CA-28). `merge_user_accounts` se niega (CA-27). `es_soporte` en sus combinaciones. `InsigniaDePerfilTests` sigue verde |
| `apps/users/tests.py` | `SeedNoPisaIndependienteTests` | Correr los bloques del seed en una BD de prueba con Indep: Indep sin cambios; correo de `cristian.admin` por usuario; socios con `is_superuser=False` (CA-26). Si correr `seed.py` entero en pruebas resulta pesado, se extraen los bloques a funciones y se prueban esas |

**JS de la web** (`reserva.js`, `inicio.js`): no hay pruebas de JS en el repo. Se verifica a mano en `/reservar/` con "El primero libre" y una hora que solo Indep tiene libre (tasks, fase 6).

**Regresión:** `python manage.py test apps` completo verde, en especial `ConciliacionCajaTests`, `PrimeroLibreTests`, `CuentasDeBarberoTests`, `TarjetaDeSellosTests` y `VideoPorPartesNoCierraLaConexionTests`.

## 7. Riesgos

| # | Riesgo | Mitigación |
|---|---|---|
| 1 | Se olvida un sitio de visibilidad o se agrega uno nuevo más adelante | La prueba de fugas recorre **todas** las URLs del resolver, así que un endpoint nuevo entra solo. CLAUDE.md documenta "toda lista de citas para el local pasa por `citas_visibles`/`del_local()`" |
| 2 | La columna `es_independiente` falta en producción y se cae la web pública | Respaldo del seed (`add_field`) + prueba de que `/api/barbers/` responde |
| 3 | Las tablas nuevas faltan en producción | Respaldo `create_model` en el seed |
| 4 | Camilo pierde `/django-admin/` y no lo esperaba | P-2 antes de desplegar. Si no se acepta, se documenta que la privacidad frente a superusuarios de Django **no** está garantizada y se despliega igual el resto |
| 5 | Soporte o quien tenga Railway puede leerlo todo | Inevitable sin cifrado. Se dice claro (P-6) y la consulta de soporte desde el panel queda en la bitácora privada |
| 6 | Cristian confunde las dos cuentas (cobra por la caja del local una cita independiente o al revés) | La caja del local rechaza sus citas (400). En el panel de Indep no hay nada del local. La insignia "Independiente" las distingue |
| 7 | La transición mueve citas que no debía | Simulación obligatoria primero, lista impresa, transacción única y no toca citas con `Sale` |
| 8 | Choques con los specs 002-004 en paralelo (mismos archivos: `bookings/views.py`, `seed.py`, `base_admin.html`) | Coordinar el orden de merge. Los cambios aquí son acotados (filtros y guardias), no reescrituras |
| 9 | Hilos de correo: el aviso al local corre en otro hilo (`bookings/views.py:243-262`) | La decisión de no enviar se toma **antes** de lanzar el hilo, mirando `barber.es_independiente` |
| 10 | "Ocupado" deja deducir algo (por ejemplo, que un horario siempre está lleno) | Aceptado: el local necesita saber que no puede ofrecer esa hora (H-L1) |

---

## 8. Riesgos actuales de la cuenta `cristian.admin`

Valen hoy, con o sin el perfil independiente. La decisión es de los dueños (P-9, P-10). El perfil independiente **no** los resuelve: la cuenta principal sigue siendo superadmin y conserva su `Barber` del local con historial.

| # | Riesgo | Evidencia | Recomendación |
|---|---|---|---|
| R-1 | **El cobro de una cita de un superadmin se aprueba solo.** Su venta queda `approved` con `confirmed_by=cristian.admin`; la de Santiago queda `pending` [verificado]. Igual pasa con Frank (operativo con agenda) y con cualquier `admin` | `apps/cashflow/services.py:1276-1280` | Regla "nadie aprueba su propia venta": si `booking.barber.user == request.user`, queda `pending` para el otro socio |
| R-2 | **Puede ponerse un descuento que asume la empresa y conservar la comisión completa.** Con base $40.000, descuento $10.000 y propina $5.000 le quedan comisión $20.000 + propina = $25.000 [verificado] | `Commission.save` (`apps/cashflow/models.py`); `cashflow/views.py:83-85` (`can_send_frank_costs = is_admin`) | Entra en la misma regla de R-1 |
| R-3 | **Se da vales y se liquida a sí mismo.** Vale → 201; liquidación → 200, con un neto de $15.000 [verificado]. También puede anular su vale y borrar su liquidación [código] | `cashflow/views.py:1751-1824`, `:1855-1960`, `:1827`, `:1964` | Exigir que lo haga otra persona |
| R-4 | **Se cambia su % (50 → 90) sin auditoría** [verificado] y luego "recalcula pendientes", que sí se audita | `apps/barbers/serializers.py:157-159`; `cashflow/views.py:2180-2229`; no hay `log_audit` en `apps/barbers` ni señales en ninguna app [código] | Auditar todo cambio de %; prohibir cambiarse el propio |
| R-5 | **Se registra, edita o borra aportes en el ROI** (302, `PartnerInvestment` creado) [verificado] | `apps/roi/views.py:199-232`, `:287-345` | Aporte propio → confirmación del otro socio, o al menos auditoría |
| R-6 | **Renombrar `cristian.admin` o cambiarle la clave desde el modal de Barberos.** Camilo lo hizo en la prueba: quedó `'cristian'` con clave nueva (200) [verificado]. En el siguiente arranque [código]: `seed.py:669` crea un `cristian.admin` **nuevo** con clave aleatoria; `seed.py:732` **desactiva** el `Partner` real; `seed.py:746-749` crea un `Partner` nuevo **sin aportes** y el ROI pierde el historial del puesto | `apps/barbers/serializers.py:134-155`; `es_huerfano_reemplazable` solo cubre el re-enlace | El modal no cambia usuario ni clave de cuentas `is_staff` o con `Partner` (P-10) |
| R-7 | **Borrar su `Barber` desde el modal arrastra el historial.** Se borran en cascada `Commission`, `BarberAdvance` y `BarberPayment`; las `Sale` quedan sin barbero. Prueba: comisiones 1 → 0 (204) [verificado]. Pueden hacerlo superadmin y `admin` | `barbers/views.py:266-274`; `cashflow/models.py:52-53` (`SET_NULL`), `:141-142`, `:203-204`, `:270-271` (`CASCADE`) | Prohibir borrar un `Barber` con historial: solo ocultarlo (P-10) |
| R-8 | **Su correo se busca por nombre en el seed.** `Barber.objects.filter(display_name__icontains='cristian').first()`, sin orden: con un segundo "Cristian" (el perfil independiente lo sería) el correo puede caer en el equivocado, y si cambia su nombre se ignora en silencio. Hay dos fuentes del dato (`:662` y `:782`) | `seed.py:776-785` | Buscar por usuario (§3.9). **Obligatorio antes de crear el perfil independiente** |
| R-9 | **Usuario `admin`/`admin123`.** `seed_services` lo crea si no existe y le fuerza `role='superadmin'` en cada corrida; corre desde `/init-soporte/` | `apps/services/management/commands/seed_services.py:126-147` | Quitar esa creación o exigir una variable de entorno, como `seed.py` |
| R-10 | **El rol `admin` puede editarle el barbero** (%, disponibilidad, nombre); cambiarle el nombre rompía R-8 en silencio | `apps/users/permissions.py:39-52` | Entra en R-4 y R-8 |
| R-11 | **La insignia está sin commitear.** En producción Cristian ve solo el texto "Socio" | `context_processors.py`, `_role_chip.html`, `base_admin.html:183-191` (copia de trabajo) | Commitear antes de este spec. Este diseño le suma "Independiente" y `es_soporte` |

R-6, R-7 y R-8 tocan directamente este plan: con dos "Cristian" en el sistema, el riesgo de confusión sube. R-8 entra en la fase 0 de `tasks.md`, y R-6 y R-7 se recomiendan en la misma entrega.
