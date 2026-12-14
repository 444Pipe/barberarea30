# 005 — Perfil independiente de Cristian: diseño

- **Estado:** Implementada en la rama `feat/perfil-independiente` (13-dic-2026, falta merge; incluye 002, 006 y 003). P-9 se deja como está y "Resumen" pasa a ser **Mis cortes** (Juan, 13-dic-2026). P-10 (los dos candados, confirmados por Juan el 13-dic) va en `feat/p10-cuentas-y-borrado`, encima de esta rama.
- **Fecha:** 2026-12-11
- **Actualización 2 (11-dic-2026, noche):** Juan respondió lo que bloqueaba el despliegue: usuario y nombre público `cristian.barber` (P-D1b/c), **sin correo** (P-5), **no aparece** en el panel del local (P-D4a), **no entra** en "El primero libre" (P-D4c) y Juan y Felipe **comparten** la cuenta `soporte` (P-1). `soporte_tecnico` sigue sin respuesta: mientras tanto **no** cuenta como soporte (P-1b). Lo que sigue abierto tiene propuesta base y no bloquea.
- **Origen:** `requirements.md` de esta carpeta, que sigue la corrección de Juan del 11-dic-2026 ("crear OTRO perfil… como trabajador independiente"). **Reemplaza por completo** el diseño anterior, que quitaba la contabilidad a `cristian.admin`. Los hallazgos sobre la cuenta actual de Cristian se conservan en §8.
- **Actualización 11-dic-2026:** incorpora las respuestas de Juan (`requirements.md` §5 y §10). Cambios principales:
  - no se mueven citas y se elimina el comando de transición;
  - los dos `Barber` de Cristian comparten silla (§3.2);
  - precios del catálogo con descuento;
  - no hay pago al local;
  - soporte es la cuenta `soporte`;
  - los socios siguen siendo superusuarios de Django y `/django-admin/` se filtra modelo por modelo (§3.6).

---

## 1. Cómo se verificó

- **Lectura de código** en el worktree de `docs/specs-sdd`, que tiene el código de HEAD de `main`. Se revisaron:
  - `apps/users`, `apps/barbers`, `apps/bookings`, `apps/cashflow`, `apps/analytics`, `apps/clients`, `apps/inventory`, `apps/roi` y `apps/services`;
  - todos los `admin.py`, `config/urls.py`, las plantillas del panel, `static/js/reserva.js`, `static/js/inicio.js` y `seed.py`.
- **Conteos con `grep`** sobre `apps/`, `config/` y `seed.py`, sin migraciones ni pruebas. Son la evidencia de D3 (§3.3).
- **Script temporal** fuera del repo: `C:\Users\ardil\AppData\Local\Temp\claude\s\140799958590\scratchpad\agente-cristian\verify.py`.
  - Corre sobre una BD de pruebas **en memoria**. No tocó `bookings.db`.
  - Arma a `cristian.admin` como superadmin + `Partner` + `Barber` y recorre el panel y la API. Es la base de §8.
- **Línea base de pruebas:** `python manage.py test apps.users` da 7 pruebas OK en la copia de trabajo de `main`, incluidas las `InsigniaDePerfilTests` sin commitear.
- **Marcas:** **[verificado]** = ejecutado. **[código]** = deducido leyendo. **[supuesto]** = no se pudo comprobar. No se usó producción.

## 2. Punto de partida: cómo funciona hoy

### 2.1 Una sola agenda, con cruces por barbero [código]

- Todas las citas viven en `Booking`.
  - La restricción única `(barber, date, time)` cubre las `pending` y `confirmed` (`apps/bookings/models.py:66-68`).
- El chequeo de cruces es **por barbero**, en cuatro sitios, todos con `filter(barber=…)`:
  - `Booking.clean()` (`models.py:80-84`);
  - `check_booking_conflict` (`apps/bookings/validators.py:176-179`), que usan `_slot_problem` (`bookings/views.py:76`) y el servicio manual (`apps/users/views.py:728`);
  - la disponibilidad pública (`apps/barbers/views.py:134-137`);
  - el reagendamiento (`bookings/views.py:944-947`).
- Las peticiones concurrentes se ordenan bloqueando **la fila de ese barbero** (`bookings/views.py:200` al crear, `:942` al reagendar).
- **"El primero libre"** se decide en el servidor (`bookings/views.py:166-185`) y en el navegador (`reserva.js:205-235`, `inicio.js:140`).
- **Correos de una reserva nueva** (`bookings/views.py:245-251`):
  - al cliente;
  - al buzón del local (`apps/bookings/emails.py:96-125`);
  - al barbero (`emails.py:127-155`).

  El recordatorio sale de `scheduler.py:32`.

### 2.2 Qué hace hoy `Barber.is_available=False` [código]

Esa bandera ya resuelve casi todo "dejar de recibir reservas nuevas".

**La bandera saca al barbero de:**

- la lista pública (`barbers/views.py:58`, `:323`) y la disponibilidad (`:85`);
- "El primero libre" (`bookings/views.py:167`);
- la reserva por nombre **y el walk-in del panel**, que pasan por `_create_booking` (`bookings/views.py:189`);
- el inicio público (`bookings/views.py:40`) y el selector del servicio manual (`apps/users/views.py:776`).

**No la miran:**

- el cambio de barbero desde el detalle de una cita: `booking.barber_id = data['barber']`, solo para operativo y superadmin (`bookings/views.py:765-766`);
- el servidor del servicio manual, que acepta cualquier `barber_id` (`users/views.py:672-688`);
- el cobro en caja: no aparece en `apps/cashflow`. Las citas viejas de un barbero oculto se siguen cobrando con su comisión.

`seed.py` solo cambia `is_available` en la limpieza de Cumaral (`seed.py:37,51`). No reactiva a nadie.

### 2.3 La plata del local tiene una sola puerta [código]

- `process_checkout` es el **único** lugar que crea `Sale` (`apps/cashflow/services.py:1287`) y `Commission` (`:1306`).
  - El precio base es `booking.price`, el que vio el cliente al reservar (`services.py:1283`).
  - La caja cuenta solo ventas aprobadas (`:516`).
- La alerta "servicio sin cerrar" mira **citas**: `get_unclosed_bookings` (`apps/cashflow/alerts.py:45-69`), que alimenta el correo y la campana (`cashflow/views.py:1145-1190`).

### 2.4 Privacidad entre el personal [código]

- **Panel.** Superadmin, admin y operativo ven todas las citas, con búsqueda por nombre y teléfono (`bookings/views.py:644-651`). Un admin pide la agenda de cualquier barbero (`apps/barbers/access.py:24-25`).
- **`/django-admin/` registra hoy estos modelos.** Todos se ven y se editan sin filtros:

  | Modelo | Dónde |
  |---|---|
  | `User` | por defecto de Django |
  | `Group` | por defecto de Django |
  | `Barber` | `apps/barbers/admin.py:4` |
  | `Booking` | `apps/bookings/admin.py:4` |
  | `Service` | `apps/services/admin.py:4` |
  | `Barbershop` | `apps/users/admin.py:4` |
  | `UserProfile` | `apps/users/admin.py:5` |
  | `Partner` | `apps/roi/admin.py:12` |
  | `MonthlyROISnapshot` | `apps/roi/admin.py:29` |

  `seed.py:678-679` hace superusuarios de Django a `camilorf`, `cristian.admin` y `soporte_tecnico` en cada arranque. Eso **se mantiene** (D9).
- **Cuentas de soporte en el código:**
  - `soporte`, que crean `createsoporte` (`apps/users/management/commands/createsoporte.py:12`) y `/init-soporte/` (`config/urls.py:10-27`);
  - `soporte_tecnico`, que crea `seed.py:663`, con clave de `SEED_SOPORTE_PASSWORD`.

  CLAUDE.md dice que `createsoporte` asegura `soporte_tecnico`, pero el código crea `soporte`. Las dos tienen rol `superadmin`. `SUPPORT_USERNAMES` (`apps/users/context_processors.py:6`) es **trabajo sin commitear** y solo pinta la insignia.
- **Bitácora.** La leen los superadmins (`apps/analytics/views.py:282-307`, `:311`). Registra:
  - el cambio de estado (`bookings/views.py:823`);
  - el reagendamiento (`:977`);
  - la cancelación hecha por el cliente, con su nombre (`:1114`).

  Esa cancelación también avisa al buzón del local (`:1135-1150`).

### 2.5 Cuentas de barbero [código]

- `Barber.user` es `OneToOne` con `related_name='barber_profile'` y borra en cascada (`apps/barbers/models.py:35-37`). `barber_profile` aparece **30 veces en 12 archivos**.
- **Cuenta "solo de barbero".** `es_login_de_barbero` (`apps/barbers/accounts.py:19-24`) la define como `role='barber'` sin `is_staff` ni `is_superuser`. Si le borran el `Barber`, `retirar_login` la da de baja.
- **El modal de Barberos cambia usuario y contraseña** de la cuenta enlazada (`apps/barbers/serializers.py:134-155`). Es el único lugar del panel que lo hace: `grep set_password` solo lo encuentra ahí y en `accounts.py`.
- **Horario propio.** Un barbero puro no maneja sus franjas: los endpoints de horario son `IsAdminOrAbove` (`barbers/views.py:709-809`) y `can_edit_hours = is_admin` (`bookings/views.py:631`) [verificado].
- **Walk-in.** Un barbero solo lo registra a su nombre (`bookings/views.py:288-321`).

### 2.6 Servicios exclusivos [código]

- **Color** es `requires_consultation=True` (`seed_services.py:52-56`). `_create_booking` rechaza esos servicios en la web **y** en el walk-in (`bookings/views.py:140-148`). Solo entra por el servicio manual de Frank.
- **Exclusividad de barbero.** `Service.exclusive_barber` se respeta en la reserva (`bookings/views.py:168-169`, `:191-192`) y en `reserva.js:191-196`. El seed no asigna ningún `exclusive_barber`; si está puesto en producción es [supuesto].
- **Keratina** todavía no existe en el catálogo. El spec 002 decide cómo se restringe.

### 2.7 Producción contra copia de trabajo

- La insignia de perfil (`admin_role_badge`, `_role_chip.html`, `InsigniaDePerfilTests`) y `SUPPORT_USERNAMES` están **sin commitear** en `main`. En producción no existe ninguna noción de soporte.
- Por eso `es_soporte` (§3.6) vive en `settings` y en un módulo propio, no en `context_processors.py`.

---

## 3. Diseño

### 3.1 D1 — Cuenta aparte (RESPONDIDA)

**Qué se crea:** una cuenta propia, usuario `cristian.barber` (P-D1b), **sin correo** (P-5):

- `User` con `UserProfile.role='barber'`, sin `is_staff` ni `is_superuser`;
- `Barber` con `es_independiente=True`.

El rol `barber` hereda las restricciones del barbero puro (§2.5). Un rol nuevo haría caer en bucle a `role_required` (`apps/users/decorators.py:20-25`).

**Se descarta un segundo perfil en el mismo login:**

- `Barber.user` es `OneToOne`, y cambiarlo obliga a revisar 30 usos;
- la sesión sería de un superadmin, y cualquier chequeo de rol olvidado mostraría los datos privados.

**Por qué no se repite oct-2026.** En oct-2026 había dos logins del mismo papel y el seed buscaba por nombre. Aquí:

1. **Papeles disjuntos.**
   - CristianLocal guarda su historial y termina sus citas; Indep empieza de cero.
   - Nada se "une" después, porque cada cita pertenece a uno solo.
2. **Nada busca por nombre.** Se corrige `seed.py:776-785` (§3.9).
3. **`Barber.clean()` y el serializer del modal validan** que un `Barber` independiente:
   - pertenece a una cuenta `role='barber'`, sin `is_staff`, `is_superuser` ni `Partner`;
   - y que el propio `Barber` no tiene `Sale` ni `Commission`.
4. **`merge_user_accounts` se niega** con independientes (CA-30).
5. **Un solo "Cristian" en la web.** CristianLocal queda `is_available=False`.

### 3.2 D2 — Dos `Barber`, una silla (RESPONDIDA: "desde ya", "que empiece de 0")

**Modelo.** Se agregan dos campos en `apps/barbers/models.py`, con migración nueva y respaldo `add_field` en el seed:

```python
es_independiente = models.BooleanField(default=False, db_index=True)
misma_persona = models.OneToOneField(                # en el Barber independiente → CristianLocal
    'self', null=True, blank=True, on_delete=models.PROTECT, related_name='misma_persona_de')

def silla_ids(self) -> set[int]:
    """Ids de los Barber que son esta misma persona (incluido él). Se cachea por instancia."""
```

- **`PROTECT`:** CristianLocal no se puede borrar mientras exista el enlace. Así se cumple I-4, y de paso se cubre R-7 para Cristian.
- **Duración:** el enlace es permanente. Cuando CristianLocal ya no tenga citas futuras, el chequeo cruzado no encuentra nada y no cambia ningún resultado (solo agrega un id a `barber__in`).

**Cruces con la silla completa (RF-7, CA-07).** En los cuatro sitios de §2.1, `filter(barber=X)` pasa a `filter(barber_id__in=X.silla_ids())`:

| Sitio | Archivo:línea |
|---|---|
| `Booking.clean()` | `apps/bookings/models.py:80-84` |
| `check_booking_conflict`. Cubre `_slot_problem` (web y walk-in) y el servicio manual | `apps/bookings/validators.py:176-179` |
| Disponibilidad pública. La web de Indep no ofrece horas ocupadas por CristianLocal, ni al revés | `apps/barbers/views.py:134-137` |
| Reagendamiento | `apps/bookings/views.py:944-947` |

- **Duración de cada cita:** usa `occupied_minutes` de **su** barbero.
- **Mensaje de error:** "Cristian ya tiene una cita a esa hora", sin cliente ni servicio de la otra cita. Así una cita de Indep no se filtra al local por el mensaje.
- **Concurrencia.** `bookings/views.py:200` y `:942` bloquean **todas** las filas de `silla_ids()`, ordenadas por id para evitar abrazos mortales.
- **Lo que no cubre la BD.** La restricción única es por barbero, así que no ve el cruce entre los dos `Barber`. Pasa lo mismo hoy con los cruces que no son a la misma hora de inicio, que solo atrapa `clean()`. Por eso el bloqueo de filas es obligatorio.

**CristianLocal no recibe citas nuevas (CA-08).**

- `is_available=False` ya cubre la web por nombre, "El primero libre" y el walk-in, incluido el que `cristian.admin` se registre a su nombre (§2.2).
- Faltan dos guardias:
  - en el detalle, cambiar el barbero de una cita (`bookings/views.py:765-766`) solo se permite hacia un `Barber` con `is_available=True` y `es_independiente=False`;
  - el servidor del servicio manual (`users/views.py:672-688`) rechaza un `barber_id` no disponible o independiente.
- **Que no vuelva a la web por error.** El modal de Barberos no deja poner `is_available=True` a un `Barber` enlazado como `misma_persona` de un independiente. Hoy un `admin` o un socio puede hacerlo (R-10), y CristianLocal volvería a recibir reservas. Solo soporte puede, desde `/django-admin/`.
- **Sus citas viejas siguen como hoy.** Se pueden ver, reagendar (con el chequeo de silla), cancelar y **cobrar en caja con su comisión** (CA-09). `process_checkout` no mira `is_available`.

**Qué ve `cristian.admin` en Mi agenda.** Las citas que le quedan a CristianLocal. Las de Indep **no aparecen**, porque desde esa cuenta es local (H-S3, P-D4a).

**Sin comando de transición.** `pasar_a_independiente` se elimina:

- su trabajo principal era mover citas, y Juan decidió no moverlas;
- lo que queda (crear la cuenta, copiar la ficha pública, enlazar la silla y ocultar a CristianLocal) es parte de crear el perfil.

Queda **un solo comando**, `crear_perfil_independiente`, idempotente (CA-28), en `apps/independientes/management/commands/`:

```text
crear_perfil_independiente --username cristian.barber --nombre-publico "cristian.barber" [--email]
                           --misma-persona-que cristian.admin [--mover-portafolio]
```

1. Crea `User`, `UserProfile(role='barber')` y `Barber(es_independiente=True, misma_persona=CristianLocal)`.
2. Copia de CristianLocal la ficha pública: foto, especialidades, bio, color, `display_order`, horario semanal y `only_custom_hours=True`.
3. **No** copia franjas, bloqueos ni citas ("de cero"). Como está en "horario a elección", no tiene horas libres hasta que abra sus franjas. Hay que avisarle (checklist de `tasks.md`).
4. Pone `is_available=False` a CristianLocal y `True` a Indep.
5. Con `--mover-portafolio` (si P-D2e = sí), reasigna galería y reels: son FK `SET_NULL` (`barbers/models.py:369,396`) y no son datos privados.
6. Imprime una contraseña aleatoria y escribe un `EventoIndependiente(accion='creacion')`. Al `AuditLog` del local va solo "se creó un perfil independiente enlazado a CristianLocal".

**Cómo se deshace.** Soporte, desde `/django-admin/` o la consola, pone Indep en `is_available=False` y CristianLocal en `True`. Las citas y cobros de Indep se quedan con Indep (I-4).

### 3.3 D3 — Aislamiento: app propia (i) contra bandera en `Sale` (ii)

Conteos con `grep`, sin migraciones ni pruebas:

| Qué hay que tocar | (i) App propia | (ii) Bandera en `Sale` |
|---|---|---|
| Que su plata no entre a caja, cierre, comisiones, ROI y reportes | **1 guardia:** `process_checkout` se niega, más el 400 en `cashflow/views.py:61` | **~108 filtros:** `Sale.objects` en **29 sitios / 10 archivos**, `Commission.objects` en **24 / 8**, y lookups relacionados en **~55 líneas** |
| Que el local no vea sus citas | **~22 sitios** de 43 consultas a `Booking` (§3.5) | Los **mismos ~22** |
| Si se olvida un filtro | El local ve que "existe una cita": fuga **sin plata** | Su plata entra a la caja o al ROI y rompe `ConciliacionCajaTests` |
| Efectos secundarios | Ninguno sobre `Sale` | `Commission.save` le calcula comisión; su venta pendiente frena el cierre (`close_blockers`); la aprueba un socio que la **ve** |

**Decisión técnica: (i), la app `apps/independientes`.** Es coherente con la respuesta 3 de Juan ("nada de lo del perfil independiente entra a la contabilidad del local").

### 3.4 Contabilidad independiente: `apps/independientes` (RF-4)

La app se registra en `INSTALLED_APPS`. Todo el dinero va en `DecimalField(max_digits=10, decimal_places=0)`.

**Modelos**

```text
CobroIndependiente
  barber            FK Barber, PROTECT, limit_choices_to={'es_independiente': True}
  booking           OneToOne Booking, PROTECT        # todo cobro va con su cita (ver abajo)
  fecha             DateField                        # = booking.date (día del servicio, como barber_stats)
  cliente_nombre, servicio_nombre                    # copias: el historial no depende de la cita
  precio            Decimal   # precio VIGENTE de booking.service al cobrar; no editable por él
  precio_reserva    Decimal   # booking.price, el que vio el cliente; solo informativo
  descuento         Decimal default 0               # 0 ≤ descuento ≤ precio (D5a)
  propina           Decimal default 0
  total             Decimal   # save(): precio - descuento + propina
  metodo            efectivo | transferencia | otro  (P-7)
  referencia, notas
  anulado, anulado_en, motivo_anulacion
  creado_por        FK User, PROTECT ; creado_en, actualizado_en
  Restricción: UniqueConstraint(booking) cuando anulado=False

GastoIndependiente
  barber FK Barber PROTECT · fecha · categoria (productos | herramientas | otros)
  descripcion · monto · metodo · anulado/anulado_en/motivo · creado_por · creado_en

EventoIndependiente            # bitácora privada (CA-22)
  barber FK Barber PROTECT · user FK User SET_NULL null · accion · objeto_id · datos JSON · creado_en
  acciones: creacion, cobro_creado, cobro_anulado, gasto_creado, gasto_anulado, cita_creada_por_soporte,
            cita_cancelada (por él, soporte o cliente), cita_reagendada, exportacion, consulta_soporte
```

**Reglas**

- **Precio (D5a).**
  - Es el precio vigente del `Service` en el catálogo; lo cambian los socios.
  - Él solo pone el **descuento**.
  - **Ojo:** la caja del local usa `booking.price` (`services.py:1283`). Aquí se sigue la instrucción de Juan (precio vigente). Si los dos difieren, la pantalla muestra "Reservó a $X; precio actual $Y", y con el descuento puede respetar lo que vio el cliente.
- **Servicio (CA-18).** `servicios_para(barber)` devuelve el catálogo activo sin:
  - los "a consulta";
  - los exclusivos de otro barbero;
  - los que el spec 002 restrinja a otros (Keratina).

  Se usa en el walk-in de Indep y al cobrar.
- **Todo cobro va con su cita.** Se elimina el "trabajo sin cita" de la versión anterior. Si llega un cliente sin reserva, Indep registra un walk-in a su nombre: así la silla queda ocupada en la agenda (I-6) y el precio sale del catálogo.
- **Al cobrar.** La cita queda `completed` con `completed_at`, igual que el cobro del local: deja de contar como "sin cerrar" y libera el cupo. `booking.price` no se toca.
- **No se edita un cobro.** Se anula y se registra de nuevo (CA-14).
  - Al anular, la cita vuelve a `confirmed`.
  - Si chocara con otra cita de la silla, se queda `completed`, el cobro se anula y la respuesta avisa.
- **Gastos.** Mismas reglas. No existe la categoría "pago al local": Juan dijo que no paga nada (D5b).
- **Resumen.** Una sola función: `resumen(barber, desde, hasta, agrupar='dia'|'mes')` en `apps/independientes/services.py`. Devuelve:
  - servicios cobrados, ingresos brutos, descuentos y propinas;
  - total por método;
  - gastos por categoría;
  - neto;
  - "efectivo en mano" (P-7).

  Excluye lo anulado. Las pantallas y el CSV usan esta función (CA-16).
- **Exportación CSV** (CA-17). Se justifica por tres razones:
  - declara sus ingresos por su cuenta;
  - es el único dueño de los datos;
  - si se va, se los lleva.

  Cada exportación queda en la bitácora.

**Endpoints** en `/api/admin/independiente/` (sesión + CSRF):

| Método y ruta | Dueño | Soporte | Resto |
|---|---|---|---|
| `GET citas-por-cobrar/` | Sí | Lectura, `?barber=<id>` | 403 |
| `GET, POST cobros/` y `POST cobros/<id>/anular/` | Sí | `GET`; escribir solo si P-3 | 403 |
| `GET, POST gastos/` y `POST gastos/<id>/anular/` | Sí | `GET`; escribir solo si P-3 | 403 |
| `GET resumen/` · `GET exportar.csv` · `GET bitacora/` | Sí | Sí (queda en la bitácora) | 403 |

- Un objeto ajeno responde **404**.
- La clase de permiso `EsDuenoIndependienteOSoporte` llama a `puede_ver_privado`.
- La **agenda** de Indep (crear, reagendar, cancelar) no va aquí: usa los endpoints de citas de siempre, con la regla de §3.7.

**Páginas del panel** (vista en `apps/users/views.py` y plantilla en `templates/admin/`, según CLAUDE.md):

- `/admin-panel/independiente/caja/`, `gastos/` y `resumen/`, con el decorador `independiente_required`;
- `/admin-panel/soporte/independientes/` con `soporte_required`, en solo lectura salvo P-3.

Todas cumplen la estructura responsiva de `admin.css`, de 320 a 1920 px.

**Lo que ve Indep:**

- Al entrar llega a su agenda (`apps/users/views.py:27` ya lo hace). `/admin-panel/` y `/admin-panel/mis-estadisticas/` lo redirigen, porque salen de `Commission`.
- **Menú** (`base_admin.html:50-110`, variable `es_independiente`): Mi agenda (con Mi horario), Mi caja, Mis gastos y Resumen.
- **Mi agenda** (`bookings/views.py:457-635`):
  - `can_edit_hours = is_admin or es_dueno(...)` (`:631`);
  - "Ganas" (`:510-517`) sale del `total` del cobro, o del precio vigente si no ha cobrado.
- **Insignia:** "Independiente", con color propio, cuando se commitee el trabajo de la insignia.

### 3.5 Privacidad: un solo lugar decide, y lista de caminos de fuga

**Helper central** en `apps/independientes/acceso.py` (I-5):

```python
def es_soporte(user) -> bool                      # §3.6
def es_dueno(user, barber) -> bool                # barber.es_independiente and barber.user_id == user.id and user.is_active
def puede_ver_privado(user, barber) -> bool:      # barberos del local → True (mandan los roles de siempre)
    return (barber is None or not barber.es_independiente
            or es_dueno(user, barber) or es_soporte(user))
def puede_manejar_cita(user, booking) -> bool     # RF-8: dueño o soporte (el cliente va por su enlace firmado)
def citas_visibles(user, qs)                      # local: qs.del_local(); dueño: las suyas; soporte: todas
```

**Querysets** (con `QuerySet.as_manager()`, sin cambiar `.all()`):

- `Barber.objects.locales()` = `filter(es_independiente=False)`;
- `Booking.objects.del_local()` = `exclude(barber__es_independiente=True)`. Conserva las citas sin barbero.

La disponibilidad y las validaciones **siguen viendo todas las citas** (I-3, I-6).

**Sin "Ocupado"** (P-D4a, Juan: "no aparece"): no hay endpoint `ocupados/` ni `bloque_ocupado`. El local simplemente no recibe las citas de Indep (`del_local()`) ni lo ve en los selectores (`locales()`), así que ningún serializador de citas tiene que enmascarar campos.

**Caminos de fuga.** "Local" = cualquiera que no sea el dueño ni soporte, incluidos Camilo y `cristian.admin`.

| # | Camino | Dónde | Tratamiento |
|---|---|---|---|
| 1 | Lista de reservas y búsqueda | `bookings/views.py:641-700` (`:644`) | `citas_visibles`: el local no las recibe |
| 2 | Detalle y edición | `bookings/views.py:702-840` (`:706`, `:765-766`, bitácora en `:823`) | Local: 404. Dueño y soporte: sí, con `EventoIndependiente` en vez de `log_audit`. Mover una cita **hacia** Indep o hacia un barbero no disponible → 400 (§3.2) |
| 3 | Reagendar | `bookings/views.py:842-990` (`:851`, `:944`, `:977`) | Local: 404. Dueño y soporte: sí, con chequeo de silla y evento privado |
| 4 | Exportar reservas | `bookings/views.py:993-1045` (`:996`) | `del_local()` |
| 5 | Walk-in | `bookings/views.py:288-321`; modal en `users/views.py:169-183` | Local → 404 si `barber_id` es Indep; el modal no lo lista; "cualquiera" usa `locales()`. Dueño: a su nombre. Soporte: puede elegir a Indep (RF-8) |
| 6 | Mi agenda con `?barber=` | `bookings/views.py:457-635`; `barbers/access.py:20-43` | Local: 404; Indep no sale en el selector (P-D4a) |
| 7 | Inicio del panel | `users/views.py:42-127` (`:66`) | Cifras y agenda con `del_local()`: Indep no aparece |
| 8 | Estadísticas del inicio y kanban | `analytics/views.py:133-230` (`:151`) | Ídem |
| 9 | Calendario | `users/views.py:156`; `calendar.html:150,203,252` | Barberos con `locales()` y citas con `del_local()`: Indep no aparece |
| 10 | `/barbero/` reservas generales | `barbers/views.py:925-944` | Cubierto por la fila 1 |
| 11 | Estadísticas por barbero | `barbers/views.py:277-315` | Local: 404 para Indep |
| 12 | Bloqueos | `barbers/views.py:340-660` (`:401`, `:543`, `:647`) | Local: 404 en todo lo de Indep. Dueño y soporte: sí (H-I3) |
| 13 | Horario de trabajo | `barbers/views.py:709-809` (`:767`) | Dueño y soporte: sí (CA-05). Local: 404 |
| 14 | Modal de Barberos | `barbers/views.py:232-274`; `serializers.py:87-92,124-164` | Indep fuera de la lista y 404 en su detalle (CA-24). El serializer rechaza los nombres de `SOPORTE_USERNAMES` y no deja volver a mostrar a CristianLocal (§3.2) |
| 15 | Servicio manual | `users/views.py:642-783` (`:672-688`, `:776`) | Selector con `locales()`; el servidor rechaza Indep y no disponibles |
| 16 | Consumibles de una cita | `inventory/views.py:294-320` (`:305`) | 400 si la cita es de Indep (P-D6c) |
| 17 | Cobro del local | `cashflow/views.py:54-85` (`:61`); `services.py:1287,1306` | 400 + `ValidationError` en `process_checkout` (CA-11) |
| 18 | Servicios sin cerrar | `cashflow/alerts.py:57`, `:72-120`; `cashflow/views.py:1145-1190` | `del_local()` |
| 19 | Clientes | `clients/views.py:15,44,57,89` | `del_local()` |
| 20 | Gráficas | `analytics/views.py:58-63`, `:76-82`, `:105-109` | `del_local()` y `locales()` |
| 21 | Estadísticas del barbero | `analytics/views.py:233`; `barber_stats.py` | Local con `?barber=<indep>`: 404. Dueño: lo redirige a Resumen |
| 22 | Reporte mensual | `analytics/views.py:347-363`, `:444` | `locales()` |
| 23 | ROI: citas sin cobrar | `roi/services.py:183-189` | `del_local()` |
| 24 | Bitácora: escrituras | `bookings/views.py:823`, `:977`, `:1114` | Si la cita es de Indep → `EventoIndependiente` |
| 25 | Bitácora: lectura | `analytics/views.py:282-307`, `:311` | Sin entradas de Indep por la fila 24; la prueba de fugas lo confirma |
| 26 | Correo de reserva nueva al local | `bookings/views.py:249`; `emails.py:96-125` | No se envía para Indep. El del cliente y el de Indep sí |
| 27 | Cancelación por el cliente ("Tu reserva") | `bookings/views.py:1087-1150` | Se permite (RF-8). Sin `AuditLog` ni correo al local; evento privado; aviso a Indep |
| 28 | Encuesta posventa | `send_post_sale_surveys.py:17`; `cashflow/views.py:132` | Excluir Indep (P-D6b) |
| 29 | Reseñas | `users/views.py:618-640`; `bookings/views.py:429` | Filtro defensivo `exclude(booking__barber__es_independiente=True)` |
| 30 | Tarjeta de sellos | `apps/clients/loyalty.py` | Nada: sale de `Sale` aprobadas y Indep no tiene |
| 31 | `/django-admin/` | §2.4 | §3.6 |
| 32 | API pública | `barbers/views.py:56-62`, `:320-337`, `:66` | Se agrega `independiente: true`; no expone clientes |
| 33 | Comandos de consola | `find_bookings_in_blocks`, `find_booking_overlaps`, `block_barber_range` | Solo con Railway (P-6) |

### 3.6 Soporte y `/django-admin/` (RESPONDIDAS D8 y D9)

**Quién es soporte (D8):**

```python
SOPORTE_USERNAMES = {'soporte'}        # config/settings/base.py; 'soporte_tecnico' queda fuera (P-1b)
es_soporte(user) = user.is_active and user.username in settings.SOPORTE_USERNAMES
```

- Es una lista explícita en código versionado. **No** depende del rol, de `is_superuser` ni de grupos.
- `soporte_tecnico` **no** cuenta por ahora (P-1b sin respuesta; dejarla fuera es lo seguro): queda como cualquier superusuario de Django, sin acceso a lo privado. Si Juan dice que sí, se agrega a la lista y nada más cambia.

**La amenaza (D9).** Camilo y `cristian.admin` **siguen** siendo superusuarios de Django, y un superusuario puede editar cualquier modelo registrado. Una lista de usuarios solo resiste si nadie puede apoderarse de esos usuarios. Estos son los modelos registrados hoy y qué hacer con cada uno, para quien no sea soporte:

| Modelo | Qué podría hacer un superusuario | Tratamiento |
|---|---|---|
| `User` (por defecto) | Cambiar la contraseña de `soporte` o de Indep y entrar con ella; renombrarlos; renombrarse a sí mismo `soporte`; borrarlos | `UserAdmin` propio (`unregister` + `register` en `apps/users/admin.py`): `get_queryset` excluye Indep y las cuentas de soporte; `has_change_permission` y `has_delete_permission` en `False` sobre ellas; el formulario rechaza los nombres de `SOPORTE_USERNAMES` al crear o renombrar |
| `Barber` (`barbers/admin.py:4`) | Poner `user` del `Barber` de Indep a su cuenta y volverse "dueño"; desmarcar `es_independiente` y dejar todo visible; tocar `misma_persona` | `BarberAdmin`: `get_queryset` excluye independientes; `user`, `es_independiente` y `misma_persona` de solo lectura en todos los `Barber`; `is_available` de solo lectura en CristianLocal (§3.2) |
| `Booking` (`bookings/admin.py:4`) | Leer clientes y servicios de Indep; pasarle una cita | `BookingAdmin`: `get_queryset` con `del_local()`; `formfield_for_foreignkey('barber')` con `locales()` |
| `UserProfile` (`users/admin.py:5`) | Cambiar el rol de Indep o de soporte | `get_queryset` excluye esas cuentas |
| Modelos de `apps/independientes` | Leerlo todo | Se registran con `has_module_permission` y `has_view_permission` = `es_soporte`; escribir y borrar en `False`, salvo P-3 |
| `Group` | Sin efecto: ninguna regla usa grupos [código] | Sin cambio |
| `Service`, `Barbershop` | Sin datos privados | Sin cambio |
| `Partner`, `MonthlyROISnapshot` | Sin datos de Indep (I-1) | Sin cambio |
| Historial del admin (`LogEntry`) | No está registrado; "Acciones recientes" muestra solo lo propio | Sin cambio |

**Otros cambios:**

- **El panel también se cuida.** El serializer del modal rechaza los nombres de `SOPORTE_USERNAMES` y no lista a Indep (fila 14). Es el único lugar del panel que cambia usuarios o claves (§2.5).
- **Lo que ya no se hace.** `seed.py:678-679` y `merge_user_accounts.py:101-103` no cambian. Se **descarta** quitar `is_superuser` a los socios.
- **Modelos registrados en el futuro.** Si alguien registra en `/django-admin/` un modelo con citas o clientes, la prueba de fugas lo detecta: recorre la lista de cambios de **todo** `admin.site._registry` como Camilo.
- **Quién puede volverse soporte igual** (P-6):
  - quien tenga Railway: variables `SOPORTE_PASSWORD` y `SEED_SOPORTE_PASSWORD`, consola o BD;
  - quien tenga `INIT_SOPORTE_TOKEN`: `/init-soporte/` corre `createsoporte`, que pone la clave de `SOPORTE_PASSWORD` si viene.
- **Cuenta compartida (RESPONDIDA, P-1).** Juan y Felipe comparten `soporte`. `EventoIndependiente` registra "soporte" sin distinguir a cuál de los dos. Si algún día quieren saberlo, se crea una cuenta por persona y se agrega a `SOPORTE_USERNAMES`.
- **Insignia:** `admin_role_badge` pasa a usar `es_soporte` cuando se commitee.

### 3.7 Agenda compartida

**Decidido (P-D4a, Juan 11-dic-2026: "no aparece"): el perfil independiente no aparece en el panel del local.**

- **Selectores:** el de Mi agenda, el del walk-in, el del calendario y el del inicio usan `locales()`. `?barber=<indep>` responde 404.
- **Citas:** calendario, Mi agenda, inicio y kanban usan `del_local()`. No hay bloque "Ocupado", ni endpoint `ocupados/`, ni `bloque_ocupado`.
- **Lo que pierde el local:** no sabe cuándo está ocupado Cristian independiente. Como nadie del local puede agendarle (RF-8), el impacto es bajo: a quien pregunte por él se le manda a la web o a Cristian.
- **Lo que no cambia:** la disponibilidad pública, el chequeo de silla (I-6) y las citas viejas de CristianLocal, que siguen visibles como datos del local.

**El resto de la agenda:**

- **Quién maneja sus citas (RF-8):** `puede_manejar_cita` en las filas 2, 3, 5, 12 y 13. El cliente cancela por "Tu reserva" (fila 27). La web solo crea; no hay reagendar público.
- **"El primero libre"** (RESPONDIDA P-D4c: no entra):
  - en el servidor, `bookings/views.py:167` usa `Barber.objects.locales().filter(is_available=True)`;
  - en `reserva.js:205-235` e `inicio.js:140` se ignoran los barberos con `independiente: true`.
- **Servicios exclusivos (CA-18):**
  - Color ya no se agenda por web ni walk-in (`bookings/views.py:140-148`) y solo entra por servicio manual, que Indep no usa (fila 15);
  - un exclusivo de otro barbero ya se rechaza (`:191-192`);
  - Keratina, cuando exista (spec 002), no lo habilita salvo que Juan diga otra cosa;
  - el modal de Servicios no permite poner a Indep como `exclusive_barber`.
- **Cierres del local** (`BlockedDate`). Le aplican, porque `booking_window` recorta con la franja del local (P-D5c).
- **Correos.** Indep **no tiene correo** (P-5: "ninguno"). El código ya omite el aviso al barbero cuando no hay correo (`apps/bookings/emails.py:79,134`): no hay que tocar nada ahí, y él ve sus citas en su agenda. El cliente sí recibe confirmación y recordatorio. Al buzón del local no llega nada de Indep. Ojo con `seed.py`: no debe ponerle el correo de `cristian.admin` por buscar "cristian" en el nombre (CA-29).

### 3.8 Catálogo, pago al local, sellos, encuestas, inventario

- **Catálogo (RESPONDIDA D5a).**
  - Los servicios del local, con su precio vigente y un descuento opcional en su cobro (§3.4).
  - No hay servicios propios, así que `seed.py:172` (desactiva todo `Service` fuera de los 9 canónicos) no le afecta.
- **Pago al local (RESPONDIDA D5b).** No paga nada. No hace falta ningún tipo de ingreso nuevo en el local ni la categoría `pago_local`.
- **Sellos.** Fuera por construcción (fila 30). Si P-D6a dijera que sí, haría falta otra fuente de sellos.
- **Encuestas y reseñas.** Fuera mientras P-D6b no diga otra cosa (filas 28-29).
- **Inventario.** Base de P-D6c: si usa productos del local, Frank los registra como venta de inventario normal. El consumo por cita queda bloqueado en sus citas (fila 16).

### 3.9 Seed y comandos (D7)

- **No tocar a Indep.**
  - No entra en `users_to_create` (`seed.py:658-685`), y ningún bloque lo crea, lo desactiva ni lo modifica.
  - El borrado de barberos de prueba por nombre (`seed.py:190-191`) no puede alcanzarlo.
- **No reactivar a CristianLocal.** Hoy el seed no reactiva barberos (§2.2). Una prueba lo fija.
- **Correo de `cristian.admin`.** Se fija por `username`, no por `display_name__icontains='cristian'` (`seed.py:776-785`). Con dos "Cristian" para siempre, es **obligatorio** (R-8).
- **Horario dominical** (`seed.py:612-627`). Recorre `Barber.objects.locales()` (base de P-D5c).
- **Superusuarios.** `seed.py:678-679` sin cambios (D9).
- **Respaldos de esquema.** `add_field` para `es_independiente` y `misma_persona`; `create_model` para las 3 tablas nuevas.
- **`merge_user_accounts`** se niega con independientes (CA-30).

---

## 4. Permisos

✅ = sí · 👁 = solo lectura · ❌ = no

| Acción | Indep | Soporte | Camilo y `cristian.admin` | Frank | Admin | Barbero del local | Cliente |
|---|---|---|---|---|---|---|---|
| Ver sus citas con detalle | ✅ | ✅ | ❌ | ❌ | ❌ | ❌ | La suya, por su enlace |
| Crear citas de Indep | ✅ (walk-in) | ✅ | ❌ | ❌ | ❌ | ❌ | ✅ (web) |
| Reagendar o cancelar citas de Indep | ✅ | ✅ | ❌ | ❌ | ❌ | ❌ | Cancelar, por "Tu reserva" |
| Sus franjas, modo y bloqueos | ✅ | ✅ | ❌ | ❌ | ❌ | ❌ | — |
| Cobrar sus citas, anular, gastos | ✅ | 👁 (P-3) | ❌ | ❌ | ❌ | ❌ | — |
| Resumen, exportación, bitácora | ✅ | 👁 | ❌ | ❌ | ❌ | ❌ | — |
| Cobrar sus citas en la caja del local | ❌ | ❌ | ❌ | ❌ | ❌ | ❌ | — |
| Citas nuevas para CristianLocal | ❌ | ❌ | ❌ | ❌ | ❌ | ❌ | ❌ |
| Cobrar en caja citas viejas de CristianLocal | — | Como hoy | ✅ | ✅ | Como hoy | ❌ | — |
| Usuario, contraseña o ficha de Indep | Su contraseña | ✅ (consola o `/django-admin/`) | ❌ | ❌ | ❌ | ❌ | — |
| `/django-admin/` | ❌ | ✅ completo | ✅ sin Indep ni soporte | ❌ | ❌ | ❌ | — |

Soporte sigue siendo `superadmin` en el panel, así que ve todo lo del local como hoy.

## 5. Invariantes y cómo se garantizan

| Invariante | Cómo | Prueba |
|---|---|---|
| I-1: nada de Indep en tablas del local | Guardia en `process_checkout` + 400; la app no importa `apps.cashflow` | `test_process_checkout_rechaza_indep`, `test_cobro_indep_no_crea_tablas_del_local` |
| I-2: conciliación de caja | Consecuencia de I-1 | `test_caja_identica_con_y_sin_indep` |
| I-3: una sola agenda | Managers por defecto sin cambios; `del_local()` solo en visibilidad | `test_disponibilidad_ve_citas_indep` |
| I-4: no se borra historial | `PROTECT` (cobros, cita del cobro, `misma_persona`), anulación, el modal no ve a Indep | `test_no_se_puede_borrar_barbero_indep`, `test_no_se_puede_borrar_cristian_local_enlazado` |
| I-5: un solo lugar decide | `acceso.py` + querysets; ningún `role ==` nuevo | Prueba de fugas |
| I-6: una persona, una silla | `silla_ids()` en los 4 chequeos + bloqueo de todas las filas | `MismaSillaTests` |

## 6. Plan de pruebas

Todas con `python manage.py test apps.<app>`, nunca sin etiqueta.

**Fixture común:** el mixin `EscenarioIndependiente`, en `apps/independientes/tests.py`. Crea:

- `camilorf`: superadmin, `Partner` e **`is_superuser=True`**;
- `cristian.admin`: ídem, más CristianLocal con ventas, comisiones y **citas futuras**;
- `frank`: operativo con `Barber`;
- `santiago`: barbero;
- `soporte`: en `SOPORTE_USERNAMES`;
- `soporte_tecnico`: superusuario, **fuera** de la lista (P-1b);
- Indep: enlazado a CristianLocal;
- servicios, incluido uno "a consulta" y uno exclusivo de Frank, y citas, cobros y gastos de Indep con marcadores (`ZZ_PRIV_CLIENTE`, `3009990001`, `ZZ_PRIV_NOTA`, `987654`).

| Archivo | Clase | Casos |
|---|---|---|
| `apps/independientes/tests.py` | `ContabilidadIndependienteTests` | Cobro con precio vigente, que no se puede editar; descuento de 0 al precio (fuera de rango → 400); `precio_reserva` informativo; sin tablas del local (CA-12). Un cobro vivo por cita; sin cita → 400. Anular (CA-14). Gastos sin `pago_local` (CA-15). `resumen` cuadra (CA-16). CSV propio (CA-17). Servicio "a consulta" o exclusivo de Frank → 400 (CA-18) |
| `apps/independientes/tests.py` | `AccesoIndependienteTests` | Matriz de §3.4 por cuenta. Objeto ajeno → 404. `es_soporte`: `soporte` sí; `soporte_tecnico`, superusuarios, superadmins y grupos no (CA-26). Soporte solo lectura en cobros (P-3) |
| `apps/independientes/tests.py` | `FugasIndependienteTests` (CA-27) | Como Camilo, `cristian.admin`, Frank y admin: todos los `GET` de `/admin-panel/…` y `/api/admin/…` (`get_resolver()`, con ids y `?barber=` de Indep) y la lista de cambios de todo `admin.site._registry`. Ningún marcador. Además, `mail.outbox` y `AuditLog` sin marcadores (CA-21, CA-22) |
| `apps/independientes/tests.py` | `DjangoAdminIndependienteTests` (CA-23) | Como Camilo, superusuario: cambiar contraseña o renombrar `soporte` o Indep → 404 o 403; renombrarse `soporte` → error de formulario; editar el `Barber` de Indep → 404; `es_independiente`, `user` y `misma_persona` de solo lectura; pasarle una cita a Indep → opción ausente |
| `apps/independientes/tests.py` | `CrearPerfilIndependienteTests` (CA-28) | Crea, enlaza, oculta CristianLocal y copia la ficha; no copia franjas, bloqueos ni citas; idempotente; `--mover-portafolio` |
| `apps/bookings/tests.py` | `MismaSillaTests` (CA-07, CA-08, CA-09) | Con una cita futura de CristianLocal: la disponibilidad de Indep no ofrece esa hora; reserva web, walk-in del dueño y walk-in de soporte para Indep encima → rechazados, con un mensaje sin cliente; reagendar la cita de CristianLocal sobre una de Indep → rechazado. CristianLocal: web, "cualquiera", walk-in de `cristian.admin`, servicio manual y cambio de barbero desde el detalle → rechazados. Cobro en caja de su cita vieja → `Sale` + `Commission` con su %. La concurrencia real no se prueba en SQLite; se revisa en el código que se bloqueen todas las filas |
| `apps/bookings/tests.py` | `AgendaIndependienteTests` | Reserva web con Indep (CA-03): correo al cliente; ninguno a Indep (no tiene correo, P-5) ni al buzón del local. "Cualquiera" nunca asigna a Indep (CA-04). Local → 404 en walk-in, detalle y reagendar; dueño y soporte → OK (CA-10). Cancelación por "Tu reserva" → evento privado. `ocupados/` solo horas (CA-19). La encuesta excluye a Indep |
| `apps/cashflow/tests.py` | `IndependienteNoTocaCajaTests` (CA-11, CA-13) | Cifras de caja iguales con y sin Indep + invariante; checkout de Indep → 400; `process_checkout` directo → error; `get_unclosed_bookings` sin Indep |
| `apps/roi/tests.py` | `IndependienteNoTocaROITests` | Snapshot y tablero iguales |
| `apps/analytics/tests.py` | `IndependienteFueraDeEstadisticasTests` | Reporte, gráficas y `compute_barber_stats` del local iguales; `?barber=<indep>` → 404 |
| `apps/barbers/tests.py` | `BarberoIndependienteTests` | El dueño maneja franjas, modo y bloqueos; el local recibe 404 (CA-05). El modal no lista a Indep y rechaza nombres de soporte (CA-24). Reglas de `Barber.clean`. API pública con `independiente` |
| `apps/users/tests.py` | `PerfilIndependienteTests` | Login y menú (CA-02); redirecciones; `cristian.admin` intacto (CA-31); `merge_user_accounts` se niega (CA-30); `InsigniaDePerfilTests` en verde |
| `apps/users/tests.py` | `SeedNoPisaIndependienteTests` (CA-29) | Bloques del seed sobre el escenario: Indep sin cambios; CristianLocal sigue `is_available=False`; correo por usuario; socios **siguen** con `is_superuser=True` |

**JS de la web:** se verifica a mano en `/reservar/` (`tasks.md`, fase 6).

**Regresión:** `python manage.py test apps` en verde, con:

- `ConciliacionCajaTests`, `PrimeroLibreTests`, `CuentasDeBarberoTests`;
- `TarjetaDeSellosTests`, `VideoPorPartesNoCierraLaConexionTests`.

## 7. Riesgos

| # | Riesgo | Mitigación |
|---|---|---|
| 1 | Se olvida un sitio de visibilidad o aparece uno nuevo | La prueba de fugas recorre todas las URLs y todo `admin.site._registry`. CLAUDE.md documenta la regla |
| 2 | Se olvida el chequeo de silla en un camino nuevo de creación de citas y se le dobla la agenda a Cristian | `silla_ids()` en los 4 chequeos de siempre; `MismaSillaTests` cubre cada camino actual; la regla queda en CLAUDE.md |
| 3 | La restricción única de la BD no ve el cruce entre los dos `Barber` | Bloqueo de todas las filas de la silla, en orden. Es el mismo nivel de protección que hoy tienen los cruces que no son a la misma hora de inicio |
| 4 | Los socios siguen siendo superusuarios de Django: cualquier modelo que se registre mañana sin filtro filtra datos | La prueba de fugas recorre el registro completo; `UserAdmin` y `BarberAdmin` impiden apoderarse de soporte o de Indep |
| 5 | Faltan columnas o tablas en producción | Respaldos del seed y prueba de `/api/barbers/` |
| 6 | Soporte o quien tenga Railway puede leerlo todo; `soporte` es una cuenta compartida | Inevitable sin cifrado (P-6). Las consultas de soporte quedan en la bitácora privada; Juan y Felipe eligieron compartir la cuenta (P-1), así que la bitácora dice "soporte" sin distinguirlos |
| 7 | Confusión de precios: la caja del local cobra `booking.price` y el independiente el precio vigente | La pantalla muestra los dos cuando difieren; queda en CLAUDE.md |
| 8 | Cristian confunde las dos cuentas | La caja del local rechaza sus citas, el panel de Indep no muestra nada del local, CristianLocal no acepta citas nuevas y la insignia "Independiente" las distingue |
| 9 | Choques con los specs 002 y 006 en paralelo (mismos archivos: `bookings/views.py`, `seed.py`, `base_admin.html`, servicios) | Coordinar el orden de merge. La regla de Keratina (CA-18) depende de cómo cierre el 002 |
| 10 | El aviso al local se manda en otro hilo (`bookings/views.py:243-262`) | La decisión de no enviar se toma antes de lanzar el hilo |
| 11 | ~~"Ocupado" deja deducir algo~~ | Ya no aplica: Juan eligió que Indep no aparezca en el panel del local (P-D4a) |

---

## 8. Riesgos actuales de la cuenta `cristian.admin`

Valen hoy, con o sin perfil independiente. La decisión es de los dueños (P-9, P-10). El perfil independiente **no** los resuelve: la cuenta principal sigue siendo superadmin y conserva su `Barber` del local con historial.

| # | Riesgo | Evidencia | Recomendación |
|---|---|---|---|
| R-1 | **El cobro de una cita de un superadmin se aprueba solo.** Su venta queda `approved` con `confirmed_by=cristian.admin`; la de Santiago queda `pending` [verificado]. Igual pasa con Frank (operativo con agenda) y con cualquier `admin`. Aplica a las citas viejas de CristianLocal | `apps/cashflow/services.py:1276-1280` | Regla "nadie aprueba su propia venta": si `booking.barber.user == request.user`, queda `pending` |
| R-2 | **Descuento que asume la empresa con la comisión completa.** Con base $40.000, descuento $10.000 y propina $5.000 le quedan comisión $20.000 + propina = $25.000 [verificado] | `Commission.save` (`apps/cashflow/models.py`); `cashflow/views.py:83-85` | Entra en la regla de R-1 |
| R-3 | **Se da vales y se liquida.** Vale → 201; liquidación → 200, con un neto de $15.000 [verificado]. Anular su vale o borrar su liquidación [código] | `cashflow/views.py:1751-1824`, `:1855-1960`, `:1827`, `:1964` | Exigir que lo haga otra persona |
| R-4 | **Se cambia el % (50 → 90) sin auditoría** [verificado]. "Recalcular pendientes" sí se audita | `apps/barbers/serializers.py:157-159`; `cashflow/views.py:2180-2229`; no hay `log_audit` en `apps/barbers` [código] | Auditar todo cambio de % y prohibir cambiarse el propio |
| R-5 | **Aportes propios en el ROI** (302, `PartnerInvestment` creado) [verificado] | `apps/roi/views.py:199-232`, `:287-345` | Confirmación del otro socio o auditoría |
| R-6 | **Renombrar `cristian.admin` o cambiarle la clave.** Desde el modal de Barberos, Camilo lo dejó como `'cristian'` con clave nueva (200) [verificado]. Como siguen siendo superusuarios de Django (D9), también se puede desde `/django-admin/` [código]. En el siguiente arranque, `seed.py:669` crea otro `cristian.admin`, `:732` desactiva el `Partner` real y `:746-749` crea uno **sin aportes** | `apps/barbers/serializers.py:134-155`; `UserAdmin` por defecto | El modal no cambia usuario ni clave de cuentas `is_staff` o con `Partner`. El `UserAdmin` propio de §3.6 puede proteger también las cuentas canónicas (P-10) |
| R-7 | **Borrar su `Barber` arrastra el historial.** `Commission`, `BarberAdvance` y `BarberPayment` se borran en cascada; las `Sale` quedan sin barbero. Prueba: comisiones 1 → 0 (204) [verificado] | `barbers/views.py:266-274`; `cashflow/models.py:52-53`, `:141-142`, `:203-204`, `:270-271` | Prohibir borrar un `Barber` con historial (P-10). Para CristianLocal, el `PROTECT` de `misma_persona` ya lo impide |
| R-8 | **Correo por nombre en el seed:** `display_name__icontains='cristian'` sin orden. Con el perfil independiente habrá **dos** "Cristian" para siempre | `seed.py:776-785` (dos fuentes: `:662`, `:782`) | Por usuario (§3.9). **Obligatorio antes de crear el perfil** |
| R-9 | **`admin`/`admin123`.** `seed_services` lo crea si falta y le fuerza `superadmin`; corre desde `/init-soporte/` | `seed_services.py:126-147` | Quitarlo o exigir una variable de entorno |
| R-10 | **El rol `admin` edita el barbero:** %, disponibilidad, nombre | `apps/users/permissions.py:39-52` | Entra en R-4 y R-8. Para CristianLocal, ponerle `is_available=True` de nuevo lo devolvería a la web (§3.2): se recomienda que solo soporte pueda |
| R-11 | **La insignia está sin commitear.** En producción se ve solo "Socio" | `context_processors.py`, `_role_chip.html`, `base_admin.html:183-191` | Commitear antes. Este diseño agrega "Independiente" y `es_soporte` |
