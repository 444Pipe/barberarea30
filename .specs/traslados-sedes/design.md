# Traslados de barberos entre sedes: diseño

Requisitos: [requirements.md](requirements.md). Tareas: [tasks.md](tasks.md).

## 1. Modelo de datos

### Sede = `Barbershop` (apps/users/models.py)

No se crea un modelo nuevo. `Barbershop` ya existe, su docstring ya dice
"escalable para soportar múltiples locales" y `Barber.barbershop` ya es la FK
obligatoria del barbero. Esa FK pasa a ser su **sede base**.

| Cambio | Detalle |
| --- | --- |
| `city = CharField(max_length=60, default='')` | Nombre corto de la sede ("Restrepo", "Cumaral"). Es lo que se muestra. |
| `label` (property) | `city or name` |
| `Barbershop.main()` | Sede principal: la activa con menor `id` (Restrepo, la que crea `seed.py` con `id=1`). Reemplaza a `Barbershop.objects.first()`, que en Postgres sin `order_by` no garantiza orden. |
| `Barbershop.resolve(value)` | `id` → sede activa. Vacío o inválido → `main()`. La usan la API pública y la de disponibilidad. |

### `BarberTransfer` (apps/barbers/models.py), tabla nueva

```
barber        FK Barber, CASCADE, related_name='transfers'
barbershop    FK Barbershop, PROTECT, related_name='incoming_transfers'   ← sede destino
date_from     DateField
date_to       DateField
weekdays      JSON list[int]  0=lunes … 6=domingo · vacío = todos
every_weeks   PositiveSmallInteger, default 1   (1 = todas las semanas, 2 = una sí y otra no)
reason        CharField(255, blank)
created_by    FK User, SET_NULL, null
created_at    auto_now_add
```

`applies_to(fecha)`: dentro del rango, el día de la semana está en `weekdays`
(o vacío) y, si `every_weeks > 1`, `semanas_entre(lunes(date_from), lunes(fecha)) % every_weeks == 0`.

Copia la forma de `BarberWorkHours` (rango + días + "el más reciente gana") para
que quien ya conoce los horarios de trabajo lo entienda igual.

### Métodos en `Barber`

```python
def transfer_on(self, fecha, transfers=None) -> BarberTransfer | None
    # el traslado que aplica ese día; si hay varios, gana (created_at, pk) más alto
def sede_on(self, fecha, transfers=None) -> Barbershop
    # transfer.barbershop si hay traslado; si no, self.barbershop
```

`transfers` permite pasar una lista ya cargada (agenda de 6 semanas, listado
de barberos) para no consultar la BD día por día, igual que `work_hours_for`.

## 2. Regla de resolución

```
sede_del_barbero(día) = traslado más reciente que aplica ese día → su sede
                        si no hay → sede base

¿Se le puede reservar en la sede S ese día?
    sede_del_barbero(día) == S   y   lo de siempre (horario, bloqueos, cruces)
```

El traslado **no cambia el horario**: el barbero atiende su horario semanal (y
sus horarios de trabajo y bloqueos) en la sede donde esté.

## 3. Dónde se conecta

| Archivo | Cambio |
| --- | --- |
| `apps/barbers/views.py` · `barber_availability_view` | Lee `?sede=` (por defecto la principal). Si el barbero está en otra sede ese día → `day_off: true, away: true, away_sede: "Cumaral"`. |
| `apps/bookings/views.py` · `_slot_problem` | Nuevo parámetro `sede=None`. Si viene y el barbero está en otra sede → `('schedule', 'Ese día X atiende en la sede Cumaral…')`. Primer chequeo, antes de horario y bloqueos. |
| `apps/bookings/views.py` · `_create_booking` | Público: `sede = Barbershop.resolve(data['sede_id'])` y se pasa a todos los `_slot_problem` (incluye "El primero libre"). Walk-in: `sede=None`. |
| `apps/barbers/views.py` · `obtener_barberos_nativos` | Base en la sede **o** traslado a ella con `date_to >= hoy`. Acepta `?sede=`. |
| `apps/barbers/views.py` · `BarberPublicListView` y `apps/bookings/views.py` · `HomeView` | Solo barberos con base en la sede principal. |
| `apps/bookings/views.py` · `admin_my_agenda_view` | Cada día trae `sede: {id, label, transfer}`. |
| `apps/barbers/serializers.py` · `BarberAdminSerializer` | `sede` (base) y `sede_today` de solo lectura. `create()` usa `Barbershop.main()`. |
| `apps/services/management/commands/seed_services.py` | Usa `Barbershop.main()` si ya hay una; deja de crear la duplicada "Área 30 Barber Club". |

`booking_window`, `day_window` y `window_violation` **no cambian**. La sede es
un filtro aparte para que los mensajes digan "está en Cumaral" y no "no atiende".

## 4. API

Todas bajo `/api/admin/` (sesión + CSRF, igual que el resto del panel).

| Método y ruta | Permiso | Qué hace |
| --- | --- | --- |
| `GET sedes/` | `IsBarberOrAbove` | Sedes activas: `id, name, city, label, address, whatsapp, is_main, barbers_count`. |
| `POST sedes/` | `IsSuperAdmin` | Crea sede. `city` obligatoria; `name` por defecto "Área 30 {city}". |
| `PATCH sedes/<id>/` | `IsSuperAdmin` | Edita `city, name, address, whatsapp, is_active`. No deja desactivar la principal ni una con barberos o traslados futuros (400). |
| `GET barbers/<id>/transfers/` | `IsAdminOrAbove` | `{home, sedes, items}`: sede base, sedes para elegir, traslados con `date_to >= hoy`. |
| `POST barbers/<id>/transfers/` | `IsAdminOrAbove` | `{barbershop_id, date_from, date_to, weekdays?, every_weeks?, reason?}`. 201 con el traslado + `conflicts: [citas activas en días que aplica]`. |
| `DELETE barbers/<id>/transfers/<tid>/` | `IsAdminOrAbove` | 204. |
| `POST barbers/<id>/transfers/home/` | `IsAdminOrAbove` | `{barbershop_id}` → cambia la sede base. |

Público: `GET /api/barbers/<id>/availability/?sede=`,
`GET /api/barberos-nativos/?sede=`, `POST /api/bookings/ {sede_id?}`.
Sin `sede` se usa la principal, así que la web actual sigue igual.

## 5. Pantallas

- **Panel → Barberos → reloj (modal "Bloqueos y horario")**: cuarta pestaña
  **Sede**:
  - Sede base (select) con botón Guardar.
  - Formulario de traslado: sede destino, desde, hasta, días (L–D, por defecto
    S y D), "Repetir: todas las semanas / una sí y otra no", motivo. Vista
    previa en texto ("Del 6 dic al 28 feb, sábados y domingos, una semana sí y
    otra no, Juan atiende en Cumaral").
  - Lista de traslados vigentes con botón quitar.
  - Al guardar con citas en esos días: alerta con la lista (fecha, hora,
    cliente, teléfono).
  - Socios: bloque "Sedes" para crear una sede (ciudad) y ver las existentes.
- **Tarjetas de barberos**: chip con la sede base si hay más de una sede, y
  "Hoy en Cumaral" si está trasladado hoy.
- **Agenda del barbero**: chip "En Cumaral" en el día y en la vista semanal.
- **Web `/reservar/`**: el barbero que ese día está en otra sede sale como
  "En Cumaral este día" (en vez de "Sin horas este día"). No hay selector de
  sede todavía (Fase 2).

## 6. Datos, migraciones y arranque

- `users/0003_barbershop_city.py`: agrega `city`.
- `barbers/0017_barbertransfer.py`: crea la tabla.
- `seed.py`, **antes** del `get_or_create(id=1)`:
  1. Autocuración de `users_barbershop.city` (si falta la columna, la crea). Va
     antes porque el `get_or_create` lee todas las columnas y un fallo ahí
     tumba el arranque (`&&` en el Procfile).
  2. Autocuración de la tabla `barbers_barbertransfer`.
- `seed.py`, **después** del `get_or_create(id=1)`, consolidación idempotente:
  - Principal: si `city` está vacía → `'Restrepo'`.
  - Otras filas con `city` vacía (las de antes de este cambio, que eran todas
    Restrepo): sus `Barber` y `UserProfile` pasan a la principal; quedan
    `is_active=False`, `city='Restrepo (duplicada)'`. **No se borran**
    (`Barber.barbershop` es CASCADE).
  - Corre una sola vez en la práctica: después ninguna queda con `city` vacía y
    toda sede nueva exige ciudad.

## 7. Decisiones

| # | Decisión | Por qué | Costo |
| --- | --- | --- | --- |
| D1 | Fase 1: la sede de una cita **se deriva** (barbero + fecha), no se guarda en `Booking`. **Fase 2 la reemplaza por D7.** | Un barbero está en una sola sede por día. Cero migraciones sobre `Booking`, que es la tabla más delicada. | Si se borra un traslado pasado, el histórico "cambia" de sede. |
| D2 | Reusar `Barbershop` en vez de un modelo `Sede`. | Ya es la FK del barbero y del perfil. | Hay que limpiar la fila duplicada de Restrepo (sección 6). |
| D3 | Una fila de traslado con `every_weeks`, no una fila por fin de semana. | "Un finde sí, otro no" de diciembre a marzo es un solo registro fácil de quitar. Para una excepción se crea otro traslado encima (gana el más reciente). | La regla de semanas alternas se cuenta desde la semana de `date_from`. |
| D4 | El traslado no toca el horario. | Lo pedido es "dónde", no "cuándo". Para recortar horas ya existe el horario de trabajo. | Ninguno. |
| D5 | Walk-in sin chequeo de sede. | Registra algo que ya está pasando en el local; el personal sabe dónde está. | Ninguno. |
| D6 | Crear el traslado no cancela citas, las lista. | Igual que bloqueos y horarios de trabajo: alguien llama al cliente. | Depende de que se haga la llamada. |

### Decisiones de la Fase 2 (tras las respuestas del 1-dic-2026)

| # | Decisión | Por qué |
| --- | --- | --- |
| D7 | `Booking.sede` (FK a `Barbershop`, null) **guardada**. Web: la sede pedida. Walk-in y panel: `barber.sede_on(fecha)`. Reagendar en el panel la recalcula. Backfill de las existentes: la principal (hasta hoy todas eran de Restrepo). | Con Cumaral reservando y sin caja, Caja y las alertas tienen que excluir esas citas con una consulta (`exclude(sede=…)`), no recorriendo traslados en Python. Además el cliente reservó en una sede concreta. |
| D8 | "Lleva caja" = **es la sede principal**. Sin columna nueva. | El dueño dijo que Cumaral es solo reservas. Si algún día otra sede lleva caja, ahí se agrega un campo. |
| D9 | Selector de sede en `/reservar/` **solo si hay 2 o más sedes activas**, como primer paso. `?sede=` acepta id o ciudad (`cumaral`). | Con una sola sede la página queda igual que hoy. |
| D10 | Dirección y WhatsApp salen de la fila de la sede (`address`, `whatsapp`). Si están vacíos se usa el WhatsApp fijo de Restrepo. | Ya existen esos campos; solo falta poder editarlos desde el panel. |

## 8. Riesgos

- **Fila duplicada de Restrepo en producción.** La consolidación la resuelve
  sin borrar. Si alguien creó a mano una tercera barbería real, también quedaría
  desactivada: revisar el log del arranque ("Sede principal: …").
- **Página de reservas en caché** sin el chequeo: el servidor vuelve a validar
  en el POST (criterio 4.3).
- **Postgres y `.first()` sin orden**: todos los usos nuevos pasan por
  `Barbershop.main()`.

## 9. Pruebas

`apps/barbers/tests.py` → `TrasladosSedeTests`, una o más por criterio:
`applies_to` con días y semanas alternas (3.1, 3.2), el más reciente gana (3.3),
disponibilidad con barbero fuera y barbero visitante (4.1, 4.2), POST rechazado
(4.3), "El primero libre" (4.4), walk-in (4.5), listados públicos (4.6, 4.7),
API de traslados con conflictos y permisos (3.4–3.7), sedes y permisos
(1.2–1.4), agenda con chip (5.1). La consolidación de `seed.py` se prueba
extrayéndola a `apps/users/sedes.py::consolidate_legacy_sedes()` (1.1).
