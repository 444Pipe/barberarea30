# 008 · Interruptor "Administrador / Barbero" — Diseño

- **Estado:** **Implementada** (22-dic-2026) en `feat/cambio-de-panel`; falta el visto bueno de Juan para desplegar. 7 pruebas nuevas (`CambioDePanelTests`) y revisión en navegador (computador y celular).
- **Código de referencia:** `origin/main` `c0ec833` (producción el 22-dic-2026).

## 1. Estado actual [VERIFICADO]

- **Login del panel:** `admin_login_view` (`apps/users/views.py:11`) usa `authenticate` + `login`. No hay otros backends (`AUTHENTICATION_BACKENDS` por defecto: `ModelBackend`).
- **Perfil independiente:** `perfil_independiente(user)` (`apps/independientes/acceso.py:54`) devuelve el `Barber` con `es_independiente=True` de la cuenta. Todo el acceso a lo privado pasa por `acceso.py` (I-5): solo el **dueño** (la cuenta del `Barber` independiente) y **soporte**. Los socios, `cristian.admin` incluido, son "el local".
- **Enlace entre las dos cuentas:** `Barber.misma_persona` (OneToOne) va del `Barber` independiente al `Barber` del local (`apps/barbers/models.py:97`). Es el único enlace que existe y solo lo tiene Cristian (lo crea `crear_perfil_independiente`).
- **Tarjeta del usuario y menú:** `templates/admin/base_admin.html:52-236`. `es_independiente` elige el menú del independiente; `user.barber_profile` agrega "Mi Agenda" y "Mis Estadísticas" al menú del local.

## 2. Diseño

### A. Cambio de sesión entre cuentas enlazadas: `apps/independientes/cambio_panel.py` (nuevo)

El interruptor **no** le da a `cristian.admin` acceso a lo privado: **cambia la sesión** a la cuenta `cristian.barber` (y de vuelta). Así `acceso.py` y todas las vistas del independiente quedan intactas: quien ve la plata sigue siendo la cuenta dueña.

- `cuenta_barbero_de(user)`: la cuenta del `Barber` independiente activo cuyo `misma_persona` es el `Barber` del local de `user`, o `None`.
- `cuenta_admin_de(user)`: si `user` es un independiente, la cuenta activa de su `misma_persona`, o `None`.
- `interruptor(request)`: `{'actual': 'administrador'}` si `cuenta_barbero_de(request.user)`; `{'actual': 'barbero'}` si `cuenta_admin_de(request.user)` **y** la sesión nació como administrador (`request.session['panel_origen'] == admin.pk`); si no, `None`.
- `cambiar_panel(request)`:
  - De administrador a barbero: `login(request, cuenta_barbero)` y **después** `request.session['panel_origen'] = admin.pk` (`login()` vacía la sesión al cambiar de usuario). Evento `cambio_de_panel` con `a='barbero'`. Destino: `admin_barber_agenda` (Mi agenda).
  - De barbero a administrador: solo si `panel_origen` coincide con la cuenta de administrador enlazada. Evento con `a='administrador'` y `login(request, cuenta_admin)`. Destino: `admin_dashboard`.
  - Cualquier otro caso devuelve `None` → la vista responde 403.

### B. Vista y ruta

- `POST /admin-panel/cambiar-panel/` → `cambiar_panel_view` (`apps/users/views.py`), con `require_POST` y `login_required`. CSRF de Django (CA-7).

### C. Contexto y plantilla

- `admin_role_badge` (`apps/users/context_processors.py`) agrega `panel_switch = interruptor(request)`.
- `base_admin.html`:
  - Con `panel_switch`, la tarjeta del usuario muestra un formulario con dos botones (`name="a"`), **Administrador** y **Barbero**. El actual queda marcado (`aria-pressed="true"`) y deshabilitado.
  - "Mi Agenda" y "Mis Estadísticas" del local solo se muestran si **no** hay `panel_switch` (CA-5).
- Estilos `.panel-switch` en `static/css/admin.css`: segmentado con los colores de rol (socio = oro, independiente = amatista). Botones de 44 px de alto.

### D. Bitácora

- `EventoIndependiente.ACCIONES` suma `('cambio_de_panel', 'Cambio de panel (Administrador / Barbero)')`. Migración `independientes 0003` (solo opciones).

## 3. Riesgos y por qué este diseño

| Riesgo | Mitigación |
|---|---|
| La cuenta de barbero (no superusuario) serviría para entrar al superadmin sin clave | El paso barbero → administrador solo vale en una sesión que **empezó** como administrador (`panel_origen`). Entrando directo con `cristian.barber` no hay botón y el POST da 403 (CA-4). |
| Otra cuenta fuerza el cambio | Solo hay cambio si existe el enlace `misma_persona` activo; si no, 403 (CA-6). |
| Romper la privacidad de 005 | No se toca `acceso.py`: en modo Administrador la sesión es `cristian.admin`, que sigue siendo "el local" (CA-9). |
| Sesión vieja con `panel_origen` de otra cuenta | Se compara con la cuenta de administrador enlazada **ahora**; si no coincide, 403. |
| Peticiones de cambio desde otra página (CSRF) | Solo POST con token (CA-7). |

## 4. Pruebas (`apps/independientes/tests.py`, `CambioDePanelTests`)

1. Desde `cristian.admin`: POST → la sesión es `cristian.barber`, redirige a Mi agenda y queda el evento.
2. En esa sesión: POST → vuelve a `cristian.admin` y redirige al dashboard.
3. Entrando directo como `cristian.barber`: sin interruptor en el contexto; POST → 403 y la sesión sigue igual.
4. Camilo, Franko, admin1, santiago, soporte: sin interruptor; POST → 403.
5. GET → 405.
6. Independiente inactivo: sin interruptor y 403.
7. Plantilla: con `cristian.admin` sale el interruptor y no salen "Mi Agenda" ni "Mis Estadísticas"; con Franko siguen como hoy.
8. Privacidad: en modo Administrador `cristian.admin` sigue recibiendo 403 en la caja del independiente.
