# 005 — Perfil independiente de Cristian: tareas

- **Estado:** Borrador
- **Fecha:** 2026-12-11
- **Origen:** `requirements.md` y `design.md` de esta carpeta, según la corrección de Juan del 11-dic-2026 (perfil independiente). **Reemplaza por completo** la lista anterior.

**Cómo leer esta lista:**

- Las tareas marcadas **[si P…]** dependen de una respuesta de Juan y Cristian.
- Las pruebas se corren siempre con etiqueta: `python manage.py test apps.<app>`, y al final `python manage.py test apps`. Nunca `manage.py test` a secas.
- Cada fase deja el sistema desplegable: las fases 1 y 2 no cambian nada visible.

---

## Fase 0 — Decisiones y preparación

- [ ] **T0.1** Llevar a Juan y Cristian las preguntas de `requirements.md` §10, empezando por P-D1 a P-D7. Anotar las respuestas en ese archivo.
  - Si alguna cambia una recomendación (por ejemplo, P-D2c = "sigue con comisión en el local"), ajustar `design.md` antes de seguir.
- [ ] **T0.2** Commitear, o confirmar con Juan, el trabajo sin commitear de la insignia:
  - `apps/users/context_processors.py`, `templates/admin/_role_chip.html`, `templates/admin/base_admin.html`;
  - `config/settings/base.py`, `static/css/admin.css`;
  - `InsigniaDePerfilTests`.

  La fase 5 se monta encima de eso.
  - **Verificación:** `python manage.py test apps.users` en verde (hoy, 7 pruebas).
- [ ] **T0.3** Revisar qué tocan los specs `002`–`004` en `apps/bookings/views.py`, `apps/barbers/views.py`, `seed.py` y `templates/admin/base_admin.html`, y acordar el orden de merge (`design.md` §7, riesgo 8).
- [ ] **T0.4** **(R-8, desplegable solo)** En `seed.py:776-785`, fijar el correo de `cristian.admin` buscando por `username`, no por `display_name__icontains='cristian'`. Dejar una sola fuente del dato (hoy están `:662` y `:782`).
  - **Verificación:** prueba en `apps/users/tests.py` (`SeedNoPisaIndependienteTests.test_correo_por_usuario`): con dos `Barber` llamados "Cristian", el correo cae en `cristian.admin`.

## Fase 1 — Base: modelo y acceso, sin cambio visible

- [ ] **T1.1** Agregar `Barber.es_independiente = BooleanField(default=False, db_index=True)` en `apps/barbers/models.py`, con su migración nueva en `apps/barbers/migrations/`.
  - Agregar el respaldo en `seed.py`: `schema_editor().add_field` si la columna falta, con el patrón de `seed.py:243-258`.
  - **Verificación:** `python manage.py makemigrations --check` limpio tras crearla; `python manage.py test apps.barbers`.
- [ ] **T1.2** Crear los querysets con `QuerySet.as_manager()`, sin cambiar lo que devuelve `.all()`:
  - en `apps/barbers/models.py`, `Barber.objects.locales()`;
  - en `apps/bookings/models.py`, `Booking.objects.del_local()` = `exclude(barber__es_independiente=True)`.
  - **Verificación:** prueba de que `del_local()` conserva las citas con `barber=None` y de que `Booking.objects.count()` no cambia.
- [ ] **T1.3** Crear `apps/independientes/` (`apps.py`, `__init__.py`, `models.py` vacío) y registrarla en `INSTALLED_APPS` (`config/settings/base.py`).
  - Agregar `SOPORTE_USERNAMES = {'soporte', 'soporte_tecnico'}` en `config/settings/base.py`.
  - Crear `apps/independientes/acceso.py` con `es_soporte`, `es_dueno`, `puede_ver_privado`, `citas_visibles` y `bloque_ocupado` (`design.md` §3.5 y §3.6).
  - **Verificación:** pruebas unitarias de `es_soporte` en sus cuatro combinaciones (superusuario sí/no × en la lista sí/no) y de `puede_ver_privado` (dueño, soporte, socio, Frank, barbero del local, barbero del local con `es_independiente=False`).
- [ ] **T1.4** Agregar en `Barber.clean()` y en el serializer del modal (`apps/barbers/serializers.py`) las reglas de `design.md` §3.1, punto 3. Un `Barber` independiente:
  - pertenece a una cuenta `role='barber'`;
  - sin `is_staff` ni `is_superuser`;
  - sin `Partner`;
  - y el `Barber` no tiene `Sale` ni `Commission` previas.
  - **Verificación:** `BarberoIndependienteTests.test_clean_*` en `apps/barbers/tests.py`.

## Fase 2 — La plata del local, blindada

- [ ] **T2.1** Agregar la guardia en `process_checkout` (`apps/cashflow/services.py`, antes de `:1287`): si `booking.barber.es_independiente`, lanza `ValidationError`.
  - En `apps/cashflow/views.py:54-85`, responder 400 "Esta cita es de agenda independiente".
  - **Verificación:** `IndependienteNoTocaCajaTests.test_checkout_*` en `apps/cashflow/tests.py`.
- [ ] **T2.2** Bloquear otras dos puertas:
  - consumibles de una cita de Indep → 400 (`apps/inventory/views.py:294-320`);
  - servicio manual (`apps/users/views.py:642-783`): selector con `Barber.objects.locales()` (`:776`) y rechazo en el servidor si llega un Indep.
  - **Verificación:** pruebas en `apps/cashflow/tests.py` y `apps/users/tests.py`.
- [ ] **T2.3** Usar `del_local()` en `get_unclosed_bookings` (`apps/cashflow/alerts.py:57`). Eso cubre el correo y la campana (`apps/cashflow/views.py:1145-1190`).
  - **Verificación:** prueba de que una cita vencida de Indep no aparece en `unclosed`.
- [ ] **T2.4** Agregar las pruebas de invariantes:
  - `IndependienteNoTocaCajaTests` (`apps/cashflow/tests.py`): `compute_cash_box`, `compute_outflows`, `compute_cash_box_detail` y `close_blockers` idénticos con y sin datos de Indep, más `Σ compute_outflows(source=X) == compute_cash_box()[X_out]`.
  - `IndependienteNoTocaROITests` (`apps/roi/tests.py`).
  - Usar `del_local()` en `apps/roi/services.py:183`.
  - **Verificación:** `python manage.py test apps.cashflow apps.roi`, con `ConciliacionCajaTests` en verde.

## Fase 3 — Contabilidad independiente

- [ ] **T3.1** Crear en `apps/independientes/models.py` los modelos `CobroIndependiente`, `GastoIndependiente` y `EventoIndependiente` (`design.md` §3.4), más la migración `0001`.
  - `CobroIndependiente.save()` calcula `total`; restricción única de cobro vivo por cita; `PROTECT` hacia `Barber`.
  - Agregar en `seed.py` el respaldo `create_model` para las 3 tablas.
  - **Verificación:** `python manage.py test apps.independientes`.
- [ ] **T3.2** Escribir `apps/independientes/services.py`:
  - `cobrar(booking, user, datos)` y `anular_cobro(cobro, user, motivo)`, con la regla de que la cita vuelve a `confirmed` o se queda `completed` y avisa;
  - `registrar_gasto` y `anular_gasto`;
  - `resumen(barber, desde, hasta, agrupar)`;
  - `exportar_csv(barber, desde, hasta)`.

  Todas escriben su `EventoIndependiente`.
  - **Verificación:** `ContabilidadIndependienteTests` (CA-09, CA-11, CA-12, CA-13, CA-14).
- [ ] **T3.3** Crear los endpoints en `apps/independientes/views.py` y `urls_admin.py`, montados en `/api/admin/independiente/` desde `config/urls.py`. Usar la clase de permiso `EsDuenoIndependienteOSoporte`; un objeto ajeno responde 404.
  - **Verificación:** `AccesoIndependienteTests`, con la matriz completa de `design.md` §3.4 por cuenta.
- [ ] **T3.4** Crear las páginas:
  - vistas `independiente_caja`, `independiente_gastos` e `independiente_resumen` en `apps/users/views.py`, con el decorador `independiente_required` en `apps/users/decorators.py`;
  - plantillas `templates/admin/independiente_caja.html`, `independiente_gastos.html` e `independiente_resumen.html`;
  - en el context processor, la variable `es_independiente`;
  - en `base_admin.html`, el menú de Indep: Mi agenda, Mi caja, Mis gastos y Resumen, sin Calendario, Reservas ni Mis estadísticas;
  - `/admin-panel/` y `/admin-panel/mis-estadisticas/` redirigen a Indep.
  - **Verificación:** `PerfilIndependienteTests` (CA-02). A mano, de 320 a 1920 px y con el celular acostado (regla del panel responsivo).
- [ ] **T3.5** Ajustar Mi agenda (`apps/bookings/views.py:457-635`):
  - `can_edit_hours = is_admin or es_dueno(...)` (`:631`);
  - para Indep, "Ganas" sale de `CobroIndependiente.total` si ya cobró, y si no, del precio publicado (`:510-517`).

  Dar permiso al dueño en los endpoints de horario y de bloqueos (`apps/barbers/views.py:340-660` y `:709-809`), y negar al local las escrituras sobre Indep.
  - **Verificación:** `BarberoIndependienteTests.test_dueno_maneja_horario` (CA-05) y `test_local_no_escribe_horario_indep`.

## Fase 4 — Privacidad en el panel, la API, la bitácora y el correo

Se sigue la tabla de `design.md` §3.5, una fila por casilla.

- [ ] **T4.1** Reservas (filas 1-5), en `apps/bookings/views.py`:
  - lista con `citas_visibles` (`:644`);
  - detalle → 404 para el local (`:706`);
  - reagendar → 404 (`:851`);
  - exportación con `del_local()` (`:996`);
  - walk-in del local a Indep → 403 (`:288-321`), y el modal sin Indep (`apps/users/views.py:169-183`).
  - **Verificación:** `AgendaIndependienteTests.test_local_*` (CA-07, CA-16).
- [ ] **T4.2** Agregar el endpoint `GET /api/admin/agenda/ocupados/` en `apps/bookings/urls_admin_api.py`, que devuelve solo `bloque_ocupado`. Usarlo en tres lugares:
  - calendario (`templates/admin/calendar.html:150`), donde los bloques "Ocupado" no se abren;
  - Mi agenda con `?barber=<indep>` para el local (fila 6);
  - inicio del panel (`apps/users/views.py:66`) y estadísticas del inicio (`apps/analytics/views.py:151`), con las cifras con `del_local()` (filas 7-8).
  - **Verificación:** `AgendaIndependienteTests.test_ocupados_solo_horas` (CA-15). A mano en el calendario como Frank.
- [ ] **T4.3** Barberos (filas 11-14), en `apps/barbers/views.py`:
  - estadísticas por barbero → 403 (`:277-315`);
  - conflictos de bloqueos → 403 y lista sin motivo (`:340-660`);
  - modal: 403 en credenciales, % y borrar para Indep (`:232-274`, `serializers.py:124-164`);
  - `is_available` solo **[si P-D2d]**.
  - **Verificación:** `BarberoIndependienteTests.test_modal_*` (CA-20).
- [ ] **T4.4** Estadísticas y datos del local (filas 19-23):
  - `apps/clients/views.py:15,44,57,89` con `del_local()`;
  - `apps/analytics/views.py:58-63`, `:76-82`, `:105-109` y `:347-363`/`:444` con `del_local()` o `locales()`;
  - `/api/admin/stats/barber/?barber=<indep>` → 403 (`:233`).
  - **Verificación:** `IndependienteFueraDeEstadisticasTests` en `apps/analytics/tests.py`.
- [ ] **T4.5** Bitácora y correo (filas 24-27):
  - en `apps/bookings/views.py:823`, `:977` y `:1114`, si la cita es de Indep se escribe `EventoIndependiente` y no `AuditLog`;
  - en `:249`, no se envía `send_admin_new_booking_notification`;
  - en `:1135-1150`, no se envía el correo al buzón del local.

  La decisión se toma **antes** de lanzar el hilo.
  - **Verificación:** `AgendaIndependienteTests.test_correos_*` y `test_cancelacion_cliente_evento_privado` (CA-17, CA-18).
- [ ] **T4.6** Encuesta y reseñas (filas 28-29):
  - excluir a Indep en `apps/bookings/management/commands/send_post_sale_surveys.py:17` **[si P-D6b = no]**;
  - agregar el filtro defensivo en `apps/users/views.py:618-640` y `apps/bookings/views.py:429`.
  - **Verificación:** prueba de que una cita `completed` de Indep con correo no recibe encuesta.
- [ ] **T4.7** Escribir la prueba de fugas `FugasIndependienteTests` en `apps/independientes/tests.py` (`design.md` §6). Recorre `get_resolver()` como Camilo, `cristian.admin`, Frank y admin: todos los `GET` de `/admin-panel/…` y `/api/admin/…`, con ids y `?barber=` de Indep, exportaciones y `/django-admin/`. Revisa además `mail.outbox` y `AuditLog`.
  - **Verificación:** ningún marcador en ninguna respuesta (CA-23). Correrla también **antes** de T4.1 para ver que detecta las fugas de hoy: debe fallar.

## Fase 5 — Soporte y `/django-admin/`

- [ ] **T5.1 [si P-2 = sí]** Quitar a los socios de superusuarios de Django:
  - en `seed.py:678-679`, `is_superuser=False` para `camilorf` y `cristian.admin` (siguen `is_staff=True` y `superadmin` en el panel), y `True` solo para `soporte_tecnico`;
  - en `apps/users/management/commands/merge_user_accounts.py:101-103`, no dar `is_superuser`.
  - **Verificación:** `SeedNoPisaIndependienteTests.test_socios_sin_superusuario`. Revisar que ninguna prueba del panel dependa de `is_superuser`; hoy nada lo lee (`design.md` §3.6).
- [ ] **T5.2** Proteger `/django-admin/`:
  - en `apps/bookings/admin.py`, un `BookingAdmin` con `get_queryset` que excluye a Indep si el usuario no es `es_soporte`;
  - en `apps/independientes/admin.py`, los modelos con `has_module_permission = es_soporte`, en solo lectura **[si P-3 = solo ver]**;
  - un `UserAdmin` que impida a quien no sea soporte editar a Indep o a soporte.
  - **Verificación:** `FugasIndependienteTests.test_django_admin_*` (CA-19).
- [ ] **T5.3** Página de soporte en solo lectura: `/admin-panel/soporte/independientes/`, con el decorador `soporte_required`. Cada consulta escribe un `EventoIndependiente(accion='consulta_soporte')`.
  - **Verificación:** `AccesoIndependienteTests.test_soporte_solo_lectura` (CA-21).
- [ ] **T5.4** Insignia:
  - "Independiente" en `admin_role_badge` y `_role_chip.html`, con un color nuevo de la paleta;
  - `SUPPORT_USERNAMES` del context processor pasa a usar `es_soporte`.
  - **Verificación:** `InsigniaDePerfilTests` ampliada.

## Fase 6 — Agenda pública

- [ ] **T6.1** En `apps/bookings/views.py:167`, "El primero libre" pasa a `Barber.objects.locales().filter(is_available=True)`.
  - **Verificación:** `AgendaIndependienteTests.test_cualquiera_nunca_indep` (CA-04) y `PrimeroLibreTests` en verde.
- [ ] **T6.2** Agregar `independiente: true|false` en `/api/barbers/` (`BarberListSerializer`) y `/api/barberos-nativos/` (`apps/barbers/views.py:320-337`).
  - **Verificación:** `BarberoIndependienteTests.test_api_publica_trae_bandera`.
- [ ] **T6.3** En `static/js/reserva.js:205-235` y `static/js/inicio.js:140`, ignorar a los barberos con `independiente` al unir horas para "El primero libre". Elegido por nombre, sus horas salen normales.
  - **Verificación a mano:** en `/reservar/`, una hora que solo Indep tiene libre no aparece con "El primero libre" y sí aparece eligiéndolo a él. La barra del hero del inicio no ofrece esa hora.
- [ ] **T6.4** En el modal de Servicios, no permitir un `exclusive_barber` independiente (`design.md` §3.7).
  - **Verificación:** prueba en `apps/services` o `apps/barbers`.

## Fase 7 — Seed y comandos

- [ ] **T7.1** Proteger a Indep en `seed.py`:
  - el horario dominical forzado (`:612-627`) recorre `Barber.objects.locales()` **[si P-D7 / P-D5c no dicen lo contrario]**;
  - revisar que el borrado de barberos de prueba (`:190-191`) y `users_to_create` (`:658-685`) no puedan alcanzar a Indep.
  - **Verificación:** `SeedNoPisaIndependienteTests.test_seed_no_toca_indep` (CA-26).
- [ ] **T7.2** Crear el comando `crear_perfil_independiente` (`apps/independientes/management/commands/`):
  - argumentos `--username`, `--nombre-publico`, `--email` y `--copiar-de`;
  - idempotente, crea el `Barber` oculto e imprime una contraseña aleatoria.
  - **Verificación:** prueba de idempotencia y de que la ficha se copia.
- [ ] **T7.3** Crear el comando `pasar_a_independiente --de --a --desde [--apply] [--revertir]` (`design.md` §3.2):
  - simula por defecto;
  - transacción única y no toca citas con `Sale`;
  - parte las franjas que cruzan F;
  - galería y reels solo **[si P-D2e = sí]**;
  - `--revertir` devuelve las citas sin cobro al `Barber` local.
  - **Verificación:** `TransicionIndependienteTests` (CA-24, CA-25).
- [ ] **T7.4** `merge_user_accounts` se niega si alguna cuenta tiene un `Barber` independiente, con un mensaje claro.
  - **Verificación:** `PerfilIndependienteTests.test_merge_rechaza_indep` (CA-27).

## Fase 8 — Riesgos actuales de `cristian.admin` (`design.md` §8)

Independientes del perfil nuevo. R-6, R-7 y R-8 se recomiendan en la misma entrega, porque con dos "Cristian" el riesgo de confusión sube.

- [ ] **T8.1 (R-6) [si P-10 = sí]** El modal de Barberos no cambia usuario ni contraseña de cuentas `is_staff` o con `Partner` (`apps/barbers/serializers.py:134-155`).
  - **Verificación:** prueba de que Camilo recibe 403 al renombrar a `cristian.admin`.
- [ ] **T8.2 (R-7) [si P-10 = sí]** No se puede borrar un `Barber` con `Sale`, `Commission`, `BarberAdvance` o `BarberPayment`: el modal ofrece "ocultar" (`apps/barbers/views.py:266-274`).
  - **Verificación:** prueba de que se responde 400 y las comisiones siguen. `CuentasDeBarberoTests` en verde.
- [ ] **T8.3 (R-4)** Auditar todo cambio de `commission_percentage` con `log_audit` (`apps/barbers/serializers.py:157-159`).
  - **Verificación:** prueba de que el cambio queda en `AuditLog` con valor anterior y nuevo.
- [ ] **T8.4 (R-1, R-2, R-3, R-5) [si P-9 = sí]** Regla "nadie maneja su propia plata":
  - la venta de una cita propia queda `pending` (`apps/cashflow/services.py:1276-1280`);
  - vale, liquidación y aporte propios → 403 o confirmación del otro socio (`apps/cashflow/views.py:1751-1824`, `:1855-1960`; `apps/roi/views.py:199-232`).
  - **Verificación:** pruebas en `apps/cashflow/tests.py` y `apps/roi/tests.py`.
- [ ] **T8.5 (R-9)** `seed_services` deja de crear `admin`/`admin123` o exige una variable de entorno (`apps/services/management/commands/seed_services.py:126-147`).
  - **Verificación:** prueba de que sin la variable no se crea el usuario.

## Fase 9 — Cierre

- [ ] **T9.1** Agregar en `CLAUDE.md` una sección "Barbero independiente" con estas reglas:
  - qué es;
  - que toda lista de citas para el local pasa por `citas_visibles`/`del_local()`;
  - que nada de `apps/independientes` toca `apps/cashflow`;
  - cómo se identifica a soporte;
  - los dos comandos;
  - la prueba de fugas.

  Agregar también los comandos nuevos a "Common commands".
- [ ] **T9.2** `python manage.py test apps` completo en verde, en especial:
  - `ConciliacionCajaTests`, `PrimeroLibreTests`, `CuentasDeBarberoTests`;
  - `TarjetaDeSellosTests`, `InsigniaDePerfilTests`;
  - `VideoPorPartesNoCierraLaConexionTests`.
- [ ] **T9.3** No commitear `bookings.db` (regla de CLAUDE.md).

---

## Checklist de despliegue (Railway)

**Antes**

- [ ] Respuestas a P-D1–P-D7 y P-1–P-5 anotadas en `requirements.md`. Fecha F acordada con Cristian.
- [ ] Camilo y Cristian saben que **pierden `/django-admin/`** (P-2) y lo aceptaron. Si no lo aceptaron, T5.1 no va y queda escrito que la privacidad frente a ellos en `/django-admin/` no está garantizada.
- [ ] Frank sabe que verá a Cristian como "Ocupado", que no puede cobrar, agendar ni cancelar sus citas, y que las alertas de "sin cerrar" ya no lo incluyen.
- [ ] `python manage.py test apps` en verde en local.
- [ ] Respaldo de la BD de producción tomado por quien tenga acceso a Railway.
- [ ] Anotar el saldo de caja de antes con `python manage.py audit_cash_box` (solo lectura), corrido por quien tenga acceso.

**Despliegue**

- [ ] Orden sugerido de entregas:
  1. T0.4 (correo por usuario);
  2. fases 1-2 (no cambian nada visible);
  3. fases 3-7;
  4. fase 8 según P-9/P-10.
- [ ] En los logs del arranque:
  - las migraciones de `barbers` y `independientes` aplicadas;
  - ningún aviso "⚠" de los respaldos del seed;
  - si un respaldo actuó, revisar por qué falló la migración.
- [ ] `/`, `/reservar/` y `/api/barbers/` responden (la columna nueva se carga en cada petición pública).

**Puesta en marcha**

- [ ] Soporte corre `python manage.py crear_perfil_independiente --username cristian.independiente --nombre-publico "<P-D1c>" --email <P-5> --copiar-de cristian.admin` y le entrega la contraseña a Cristian **en privado**. Cristian la cambia al entrar.
- [ ] `python manage.py pasar_a_independiente --de cristian.admin --a cristian.independiente --desde F` **sin `--apply`**. Revisar la lista con Cristian.
- [ ] Mismo comando con `--apply`.

**Verificación en producción**

- [ ] **Como Indep:** entra a su agenda, ve las citas movidas y el menú solo con lo suyo, y registra y anula un cobro.
- [ ] **Como Camilo o Frank:**
  - el calendario muestra "Ocupado" en esas horas;
  - la lista de reservas y la búsqueda no lo muestran;
  - `/admin-panel/clients/` no trae a sus clientes.
- [ ] `audit_cash_box` da el mismo resultado que antes, salvo los movimientos reales del local en ese lapso.
- [ ] Una reserva web de prueba con Cristian **no** llega al buzón del local y sí a él. Se cancela después.
- [ ] En `/reservar/` con "El primero libre" nunca sale asignado Cristian.
- [ ] `/django-admin/` con la cuenta de Camilo ya no entra (si T5.1 va).

**Si algo sale mal**

- [ ] `pasar_a_independiente --revertir`: devuelve al `Barber` local las citas sin cobro, lo vuelve a mostrar y oculta al independiente. Los cobros independientes **no** se borran (I-4).
- [ ] Si la web pública se cae por la columna nueva: revisar el respaldo del seed antes de revertir el commit.
