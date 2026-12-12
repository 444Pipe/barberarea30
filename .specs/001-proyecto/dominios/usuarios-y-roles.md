# Dominio: usuarios y roles

Matriz de permisos completa en [../producto.md](../producto.md#roles-y-permisos).

## Modelos

- `django.contrib.auth.User`: la cuenta. `is_staff`/`is_superuser` solo importan para `/django-admin/` y para `es_login_de_barbero` (`apps/barbers/accounts.py:19-24`).
- `UserProfile` (`apps/users/models.py:28-133`): `user` (1:1, CASCADE), `role` (4 valores, default `barber`), `barbershop`, `phone`, `avatar`, `bio`, `is_active` (**nadie lo consulta**), propiedades `is_*` y `can_*`.
- `Barbershop` (`apps/users/models.py:5-25`): datos del local. Sus horarios (`opening_time`, `sunday_opening`…) **no se usan** para agendar; el horario real vive en `Barber.schedule` (ver [barberos-y-horarios.md](barberos-y-horarios.md)).
- `Barber.user` (1:1, CASCADE, `related_name='barber_profile'`): un usuario con perfil de barbero tiene agenda. Un socio puede tenerlo (Cristian).

## Flujos

### Login y logout

`/admin-panel/login/` (`apps/users/views.py:11-33`): baja el usuario a minúsculas, `authenticate`, `login`. Barbero puro → su agenda; el resto → dashboard. No hay límite de intentos. JWT disponible en `/admin-panel/api/token/` y `/token/refresh/` (`apps/users/urls.py:12-13`).

### Cuentas canónicas (las asegura `seed.py` en cada arranque)

| Usuario | Rol | Notas |
| --- | --- | --- |
| `camilorf` | superadmin | socio, `seed.py:659` |
| `cristian.admin` | superadmin | socio y barbero (cuenta única desde oct-2026, `merge_user_accounts`), `seed.py:662` |
| `soporte_tecnico` | superadmin | `seed.py:663`; la insignia lo muestra como "Soporte" (**en curso, sin commitear**) |
| `frank` | operational_admin | `seed.py:753-764`; clave fija solo al crearlo |
| `juandavid.castro` | (inactivo) | ex socio, nunca se borra (`seed.py:689-702`) |

Contraseñas de superusuarios: de `SEED_CAMILO_PASSWORD`, `SEED_CRISTIAN_PASSWORD`, `SEED_SOPORTE_PASSWORD`; si no hay variable, aleatoria impresa al log solo al crear (`seed.py:665-684`). Nunca se reimponen en cada arranque.

Además, `python manage.py createsoporte` crea/actualiza **`soporte`** (no `soporte_tecnico`) como superadmin (`apps/users/management/commands/createsoporte.py:12-41`), y `seed_services` crea `admin`/`admin123` con perfil superadmin si no existe (`apps/services/management/commands/seed_services.py:126-147`). Ver `P-A3`, `P-B7`.

### Cuentas de barbero (`apps/barbers/accounts.py`)

- Crear barbero (`BarberAdminSerializer.create`, `apps/barbers/serializers.py:61-122`): usuario personalizado o generado del nombre; contraseña personalizada o **`area30barber`** por defecto (`:83`); la contraseña se devuelve una sola vez (`apps/barbers/views.py:240-256`).
- Borrar barbero: borra el `Barber` y **da de baja** su cuenta (inactiva, sin clave, usuario renombrado `…__baja<pk>`), nunca la de un socio/admin (`apps/barbers/views.py:266-275`, `accounts.py:32-49`). El borrado del `Barber` arrastra en cascada comisiones, vales y pagos (`P-A1`).
- Crear o editar con el usuario de una cuenta huérfana la **reutiliza** (`accounts.py:52-63`; `serializers.py:52-58,135-146`).
- `reconectar_login` repara un caso puntual (Saban, `seed.py:788-799`).
- Solo un superadmin cambia usuario/contraseña de un barbero existente (`serializers.py:129-157`).

### Unir cuentas

`python manage.py merge_user_accounts --keep A --remove B [--apply]` (`apps/users/management/commands/merge_user_accounts.py`): pasa el historial de B a A sin perder el `Barber`. Regla: nunca borrar un usuario que tenga `Barber` (cascada de comisiones).

### Insignia de perfil (en curso, sin commitear)

Context processor `admin_role_badge` (`apps/users/context_processors.py`, registrado en `config/settings/base.py:69` sin commitear) → `panel_role`, pintado con `templates/admin/_role_chip.html`. `soporte`/`soporte_tecnico` se ven como "Soporte"; un socio con agenda muestra también "Barbero".

## Endpoints

| Ruta | Permiso | Qué hace |
| --- | --- | --- |
| `GET/POST /admin-panel/login/` | público | login de sesión |
| `/admin-panel/logout/`, `/barbero/salir/` | — | cerrar sesión |
| `POST /admin-panel/api/token/`, `…/refresh/` | credenciales | JWT |
| `GET/POST /api/admin/barbers/`, `GET/PUT/PATCH/DELETE /api/admin/barbers/<id>/` | lectura `is_admin`; escritura superadmin y admin | cuentas de barbero (ver arriba) |
| `/init-soporte/?token=…` | `INIT_SOPORTE_TOKEN` | `createsoporte` + `seed_services`; devuelve la salida en texto plano, incluida la contraseña si la generó |

## Invariantes

- Un usuario con `Barber` no se borra (cascada de comisiones): regla operativa, no la impone el código.
- Borrar un barbero nunca desactiva la cuenta de un socio, admin u operativo (`accounts.py:19-29`; `test_eliminar_el_perfil_de_un_socio_no_toca_su_cuenta`).
- Socios activos: exactamente Camilo y Cristian al 50 % tras cada arranque (`seed.py:719-751`).

## Pruebas

- `MergeUserAccountsTests` (`apps/users/tests.py:14`).
- `CuentasDeBarberoTests` (`apps/barbers/tests.py:132`): baja de cuenta al borrar, reutilización de huérfanas, reparación de Saban.
- `InsigniaDePerfilTests` (`apps/users/tests.py:51`, **sin commitear**).
- Walk-in por rol en `BookingBlockTests` (ver [reservas-y-disponibilidad.md](reservas-y-disponibilidad.md)).

## Huecos de prueba

- Ninguna prueba recorre la matriz de permisos por endpoint (p. ej. que `admin` no pueda aprobar ventas, que `operational_admin` no pueda escribir barberos).
- Login: normalización a minúsculas frente a usuarios creados con mayúsculas (`P-M8`).
- `/init-soporte/` y `seed_services` sin pruebas.
