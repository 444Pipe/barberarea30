# 005 — Perfil independiente de Cristian: tareas

- **Estado:** Implementada en la rama `feat/perfil-independiente` (13-dic-2026, falta merge; incluye 002, 006 y 003). P-9 se deja como está y "Resumen" pasa a ser **Mis cortes** (Juan, 13-dic-2026). P-10 (propuesta base) va en `feat/p10-cuentas-y-borrado`, encima de esta rama.
- **Fecha:** 2026-12-11
- **Actualización 2 (11-dic-2026, noche):** Juan respondió lo que bloqueaba el despliegue: usuario y nombre público `cristian.barber` (P-D1b/c), **sin correo** (P-5), **no aparece** en el panel del local (P-D4a), **no entra** en "El primero libre" (P-D4c) y Juan y Felipe **comparten** la cuenta `soporte` (P-1). `soporte_tecnico` sigue sin respuesta: mientras tanto **no** cuenta como soporte (P-1b). Lo que sigue abierto tiene propuesta base y no bloquea.
- **Origen:** `requirements.md` y `design.md` de esta carpeta, según la corrección de Juan del 11-dic-2026 (perfil independiente). **Reemplaza por completo** la lista anterior.
- **Actualización 11-dic-2026:** se incorporaron las respuestas de Juan. Cambios en la lista:
  - ya no se mueven citas y se eliminó el comando `pasar_a_independiente`;
  - nueva fase 2, "misma silla";
  - ya no se degrada a los socios de superusuarios de Django (se borró la vieja T5.1);
  - `/django-admin/` se filtra modelo por modelo;
  - precios del catálogo con descuento;
  - sin pago al local.

**Cómo leer esta lista:**

- Las tareas marcadas **[si P…]** dependen de una pregunta que sigue abierta en `requirements.md` §10.
- Las pruebas se corren con etiqueta: `python manage.py test apps.<app>`, y al final `python manage.py test apps`. Nunca `manage.py test` a secas.
- Las fases 1 a 3 no cambian nada visible: el chequeo de silla no hace nada mientras no exista el enlace.

---

## Fase 0 — Decisiones y preparación

- [x] **T0.1** Llevar a Juan y Cristian las preguntas que siguen abiertas en `requirements.md` §10 y anotar las respuestas.
  - **Hecho (11-dic, noche):** P-D1b/c, P-5, P-D4a, P-D4c y P-1 respondidas. Nada bloquea empezar.
  - Las que siguen abiertas (P-D2e, P-D5c, P-D6, P-1b, P-3, P-6 a P-9; P-10 va con su propuesta base desde el 13-dic) tienen propuesta base: se implementa con la base y se ajusta si Juan dice otra cosa.
- [x] **T0.2** Commitear, o confirmar con Juan, el trabajo sin commitear de la insignia:
  - `apps/users/context_processors.py`, `templates/admin/_role_chip.html`, `base_admin.html`;
  - `config/settings/base.py`, `static/css/admin.css`;
  - `InsigniaDePerfilTests`.
  - **Verificación:** `python manage.py test apps.users` en verde.
  - **Hecho (11-dic):** ya está commiteado en la rama `feat/panel-responsivo-insignia`, unida a `feat/perfil-independiente`. `apps.users` en verde (118 en total al empezar).
- [x] **T0.3** Acordar el orden de merge con los specs 002 (Keratina: de su resultado depende CA-18) y 006. Tocan los mismos archivos: `bookings/views.py`, `seed.py`, `base_admin.html` y servicios.
  - **Hecho (11-dic):** orden decidido: 006 → 002 → 005 (esta, la última). 002 y 006 se programan en paralelo en otras ramas; aquí los cambios en los archivos compartidos (`cashflow/services.py`, `cashflow/views.py`, `seed.py`, `barbers/models.py`, `barbers/serializers.py`, `bookings/views.py`, `bookings/validators.py`, `bookings.html`, `barbers.html`, `reserva.js`) son guardias cortas, sin reordenar código ajeno. La migración de barberos va como `0022_barber_independiente`: al unir, se re-apunta su dependencia a la última de 006.
- [x] **T0.4** **(R-8, desplegable solo)** Fijar el correo de `cristian.admin` por `username` en `seed.py:776-785`, no por `display_name__icontains='cristian'`. Dejar una sola fuente del dato (hoy son dos: `:662` y `:782`).
  - **Verificación:** `SeedNoPisaIndependienteTests.test_correo_por_usuario`: con dos `Barber` "Cristian", el correo cae en `cristian.admin`.
  - **Hecho (11-dic):** una sola fuente, `CRISTIAN_ADMIN_EMAIL` en `seed.py`, usada al crear la cuenta y al fijar el correo por `username`. La prueba corre `seed.py` completo con `runpy` (`correr_seed()` en `apps/users/tests.py`).

## Fase 1 — Base: modelo y acceso, sin cambio visible

- [x] **T1.1** Agregar en `apps/barbers/models.py`:
  - `Barber.es_independiente`;
  - `Barber.misma_persona` (`OneToOne` a sí mismo, `PROTECT`);
  - el método `silla_ids()`.

  Crear la migración nueva y el respaldo `add_field` en `seed.py` para las dos columnas, con el patrón de `seed.py:243-258` (`design.md` §3.2).
  - **Verificación:** `makemigrations --check` limpio; `python manage.py test apps.barbers`; prueba de `silla_ids()` con enlace en los dos sentidos y sin enlace.
  - **Hecho (11-dic):** migración `barbers 0022_barber_independiente` (depende de `0019`; al unir con 006 se re-apunta a su última). Además de `silla_ids()` está `silla()` (`{id: Barber}`, cacheado) y `occupied_minutes_in_silla()`. Respaldo en `seed.py` **antes de cualquier consulta a `Barber`** (si faltara la columna, el ORM rompería el resto del seed); verificado en una copia de `bookings.db` sin las dos columnas: el seed las crea. Pruebas: `BarberoIndependienteTests.test_silla_ids_*`.
- [x] **T1.2** Crear `Barber.objects.locales()` y `Booking.objects.del_local()` con `QuerySet.as_manager()`, sin cambiar `.all()`.
  - **Verificación:** `del_local()` conserva las citas sin barbero.
  - **Hecho (11-dic):** `BarberQuerySet.locales()` y `BookingQuerySet.del_local()`. Prueba: `AccesoIndependienteTests.test_citas_y_barberos_visibles`.
- [x] **T1.3** Crear la app `apps/independientes/` y registrarla en `INSTALLED_APPS`.
  - Agregar `SOPORTE_USERNAMES = {'soporte'}` en `config/settings/base.py`. `soporte_tecnico` queda fuera (P-1b).
  - En `apps/independientes/acceso.py`, crear `es_soporte`, `es_dueno`, `puede_ver_privado`, `puede_manejar_cita` y `citas_visibles` (`design.md` §3.5 y §3.6).
  - **Verificación:** `AccesoIndependienteTests.test_es_soporte_*`. `soporte` sí; un superusuario de Django, un superadmin o un miembro de un grupo, no.
  - **Hecho (11-dic):** `SOPORTE_USERNAMES = frozenset({'soporte'})`. `acceso.py` suma `perfil_independiente(user)` y `barberos_visibles(user, qs)` (selectores y modal). El escenario común de las pruebas vive en `apps/independientes/escenario_pruebas.py` (no es un módulo de pruebas: lo importan las de varias apps).
- [x] **T1.4** Agregar las reglas de `design.md` §3.1 (punto 3) en `Barber.clean()` y en `apps/barbers/serializers.py`.
  - **Verificación:** `BarberoIndependienteTests.test_clean_*`.
  - **Hecho (11-dic):** las reglas viven en `problemas_de_independiente()` (`apps/barbers/models.py`), que usan `Barber.clean()`, el serializer y el comando. El modal además no cambia usuario ni clave de un independiente (eso lo hace soporte por consola o `/django-admin/`), rechaza los nombres de `SOPORTE_USERNAMES` (adelanta parte de T5.3) y no vuelve a mostrar a CristianLocal salvo soporte (adelanta T2.4).

## Fase 2 — Misma silla y fin de CristianLocal (RF-6, RF-7)

- [x] **T2.1** Cambiar `filter(barber=X)` por `filter(barber_id__in=X.silla_ids())` en los cuatro chequeos de cruces:
  - `apps/bookings/models.py:80-84`;
  - `apps/bookings/validators.py:176-179`;
  - `apps/barbers/views.py:134-137`;
  - `apps/bookings/views.py:944-947`.

  Usar `occupied_minutes` del barbero de cada cita. El mensaje de error no lleva datos del cliente.
  - **Verificación:** `MismaSillaTests.test_cruce_*` (CA-07).
  - Hecho (11-dic): `silla_ids()` + `occupied_minutes_in_silla()` en los cuatro; el mensaje solo dice el nombre del barbero.
- [x] **T2.2** Bloquear todas las filas de la silla, en orden de id, en `apps/bookings/views.py:200` y `:942`.
  - **Verificación:** revisión de código. SQLite no permite probar la concurrencia real.
  - Hecho (11-dic): `_bloquear_silla()` en `bookings/views.py` (crear y reagendar), filas en orden de id.
- [x] **T2.3** Agregar dos guardias de "sin citas nuevas para CristianLocal" (CA-08):
  - en `apps/bookings/views.py:765-766`, el cambio de barbero desde el detalle solo va hacia `is_available=True` y `es_independiente=False`;
  - en `apps/users/views.py:672-688`, el servidor del servicio manual rechaza no disponibles e independientes.
  - **Verificación:** `MismaSillaTests.test_cristian_local_no_recibe_*`, cubriendo web, "cualquiera", walk-in de `cristian.admin`, servicio manual y detalle.
  - Hecho (11-dic): detalle → 400 "Ese barbero no recibe citas nuevas"; servicio manual → 400 y su lista usa `locales()`.
- [x] **T2.4** El modal de Barberos no deja poner `is_available=True` a un `Barber` enlazado como `misma_persona` (`apps/barbers/serializers.py`).
  - **Verificación:** `BarberoIndependienteTests.test_modal_no_reactiva_cristian_local`.
  - Hecho (11-dic): `_validar_perfil_independiente` en el serializer; solo soporte lo vuelve a mostrar.
- [x] **T2.5** Prueba de que las citas viejas de CristianLocal se siguen cobrando en caja con su comisión y se pueden reagendar y cancelar (CA-09).
  - **Verificación:** `MismaSillaTests.test_cobro_cita_vieja_con_comision`; `ConciliacionCajaTests` en verde.
  - Hecho (11-dic): `test_cobro_cita_vieja_con_comision` y `test_cita_vieja_se_reagenda_y_se_cancela`.

## Fase 3 — La plata del local, blindada

- [x] **T3.1** Agregar la guardia en `process_checkout` (`apps/cashflow/services.py`, antes de `:1287`) y el 400 en `apps/cashflow/views.py:54-85` (CA-11).
  - Hecho (11-dic): `process_checkout` lanza `ValueError`; la vista responde 404 al local (no revela la cita, CA-10) y 400 "Esta cita es de agenda independiente" al dueño y a soporte. Los cuatro endpoints de liquidación/vales usan `Barber.objects.locales()` (404).
- [x] **T3.2** Consumibles de una cita de Indep → 400 (`apps/inventory/views.py:294-320`).
  - Hecho (11-dic): mismo criterio (404 local, 400 dueño/soporte).
- [x] **T3.3** Usar `del_local()` en `apps/cashflow/alerts.py:57` (correo y campana) y en `apps/roi/services.py:183`.
  - Hecho (11-dic).
- [x] **T3.4** Agregar las pruebas `IndependienteNoTocaCajaTests` (`apps/cashflow/tests.py`) y `IndependienteNoTocaROITests` (`apps/roi/tests.py`) (CA-13).
  - **Verificación:** `python manage.py test apps.cashflow apps.roi`.
  - Hecho (11-dic): las cifras se comparan antes/después de `armar_contabilidad()`; desde la fase 4 incluyen cobro y gasto privados.

## Fase 4 — Contabilidad independiente

- [x] **T4.1** Crear en `apps/independientes/models.py` los modelos `CobroIndependiente`, `GastoIndependiente` y `EventoIndependiente` (`design.md` §3.4), más la migración `0001` y el respaldo `create_model` en `seed.py`.
  - `CobroIndependiente` lleva `booking` **obligatorio** (`PROTECT`), `precio` y `precio_reserva`, `descuento` de 0 al precio, y `total` calculado.
  - Los gastos van sin categoría `pago_local`.
  - Hecho (11-dic): `booking` es FK `PROTECT` + `UniqueConstraint(booking)` con `anulado=False` (un OneToOne no dejaría volver a cobrar tras anular). Migración `independientes 0001`; respaldo `create_model` en `seed.py` verificado en una copia de `bookings.db` (se borraron las 3 tablas y el seed las recreó).
- [x] **T4.2** Escribir `apps/independientes/services.py`:
  - `servicios_para(barber)` (CA-18);
  - `cobrar`, que toma el precio vigente del `Service` y no lo deja editar;
  - `anular_cobro`, `registrar_gasto` y `anular_gasto`;
  - `resumen` y `exportar_csv`.

  Todas escriben su `EventoIndependiente`.
  - **Verificación:** `ContabilidadIndependienteTests` (CA-12, CA-14 a CA-18).
  - Hecho (11-dic): además `citas_por_cobrar()` y `registrar_evento()`. Métodos efectivo/transferencia/otro y "efectivo en mano" según el diseño (P-7 sigue abierta). Al anular, si la hora ya la ocupa otra cita de la silla, la cita queda `completed` y se avisa.
- [x] **T4.3** Crear los endpoints `/api/admin/independiente/…` con la clase de permiso `EsDuenoIndependienteOSoporte`. Soporte solo hace `GET` **[salvo P-3]**.
  - **Verificación:** `AccesoIndependienteTests`.
  - Hecho (11-dic): también `GET servicios/` (catálogo de `servicios_para`). Soporte: solo `GET`, elige perfil con `?barber=`; sus consultas quedan como `consulta_soporte`. Local → 403; objeto ajeno → 404.
- [x] **T4.4** Crear las páginas `/admin-panel/independiente/caja/`, `gastos/` y `resumen/` (decorador `independiente_required`, plantillas en `templates/admin/`).
  - Menú de Indep en `base_admin.html`, y redirecciones de `/admin-panel/` y `mis-estadisticas`.
  - La caja muestra "Reservó a $X; precio actual $Y" cuando difieren.
  - **Verificación:** `PerfilIndependienteTests` (CA-02). A mano, de 320 a 1920 px y con el celular acostado.
  - Hecho (11-dic): plantillas `indep_caja.html`, `indep_gastos.html`, `indep_resumen.html` + `_independiente_js.html` (JS en línea: un `.js` nuevo no estaría en el manifiesto de `staticfiles` de las pruebas). "Mi horario" reutiliza `barbers.html` en modo solo horario. Medición responsive: ver Fase 10.
- [x] **T4.5** Ajustar Mi agenda (`apps/bookings/views.py:457-635`):
  - `can_edit_hours` para el dueño (`:631`);
  - "Ganas" desde `CobroIndependiente`, o desde el precio vigente si no ha cobrado (`:510-517`).

  Dar permiso a dueño y soporte en los endpoints de horario y bloqueos (`apps/barbers/views.py:340-660`, `:709-809`); el local recibe 404.
  - **Verificación:** `BarberoIndependienteTests` (CA-05).
  - Hecho (11-dic): permiso `HorarioDelBarbero` (`apps/independientes/permissions.py`) en los 8 endpoints de horario/bloqueos. En la ficha de la cita, "Ir a Mi caja" en vez de "Ir a Reservas".

## Fase 5 — Privacidad en el panel, la API, la bitácora y el correo

Se sigue la tabla de `design.md` §3.5.

- [x] **T5.1** Reservas (filas 1-5), usando `puede_manejar_cita` (RF-8):
  - lista y exportación sin Indep;
  - detalle, reagendar y walk-in: local → 404, dueño y soporte → OK;
  - el modal de walk-in no lista a Indep para el local.
  - **Verificación:** `AgendaIndependienteTests.test_quien_maneja_*` (CA-10, CA-20).
  - Hecho (11-dic): lista y exportación con `citas_visibles` (soporte ve todo, el dueño lo suyo); detalle, PATCH, reagendar y walk-in → 404 para el local; el dueño edita solo notas, datos del cliente, día/hora y cancela (cobrar, precio, servicio, barbero y borrar → 400/403). En Mi agenda, la ficha de la cita trae "Mover cita" y "Cancelar cita" (dos toques) para el dueño y soporte.
- [x] **T5.2** Indep no aparece en el panel del local (P-D4a, Juan: "no aparece"):
  - selectores de Mi agenda, walk-in, calendario e inicio con `Barber.objects.locales()`;
  - citas del calendario (`calendar.html:150`), Mi agenda, inicio (`users/views.py:66`) y kanban (`analytics/views.py:151`) con `del_local()`;
  - `?barber=<indep>` → 404;
  - **no** se crea `ocupados/` ni `bloque_ocupado` (`design.md` §3.7).
  - **Verificación:** `AgendaIndependienteTests.test_indep_no_aparece` (CA-19).
  - Hecho (11-dic): selectores con `/api/barbers/?panel=1` (filtra con `barberos_visibles`), `resolve_target_barber` → 404 con `?barber=<indep>`; inicio, kanban, clientes, reseñas y reels con `del_local()`/`locales()`; Reservas, Calendario y Mis reservas mandan al independiente a su agenda. No se creó `ocupados/`.
- [x] **T5.3** Barberos (filas 11-14), en `apps/barbers/views.py` y `serializers.py`:
  - estadísticas, bloqueos y horario de Indep → 404 para el local;
  - el modal no lista a Indep y rechaza los nombres de `SOPORTE_USERNAMES` (CA-24).
  - Hecho (11-dic): lista/detalle/estadísticas de Barberos con `barberos_visibles` (404); horario y bloqueos ya en la fase 4 (`HorarioDelBarbero`); `SOPORTE_USERNAMES` rechazado en el serializer desde la fase 1. Borrar un barbero con historial protegido → 400 en vez de 500.
- [x] **T5.4** Estadísticas y datos del local (filas 19-23):
  - `clients/views.py` con `del_local()`;
  - `analytics/views.py` con `del_local()` y `locales()`;
  - `?barber=<indep>` → 404.
  - **Verificación:** `IndependienteFueraDeEstadisticasTests`.
  - Hecho (11-dic): `IndependienteFueraDeEstadisticasTests` (`apps/analytics/tests.py`, 3 pruebas); `/stats/revenue/?barber=<indep>` → 404.
- [x] **T5.5** Bitácora y correo (filas 24-27):
  - en `bookings/views.py:823`, `:977` y `:1114`, `EventoIndependiente` en vez de `AuditLog`;
  - sin aviso al buzón del local en `:249` ni en `:1135-1150`. Se decide **antes** del hilo.
  - **Verificación:** `AgendaIndependienteTests.test_correos_*` (CA-21, CA-22).
  - Hecho (11-dic): `_evento_cita()` en walk-in, web, PATCH, reagendar y cancelación del cliente (soporte → `cita_creada_por_soporte`); `aviso_al_local` se decide antes del hilo. Verificación: `AgendaIndependienteTests` (`apps/bookings/tests.py`, 10 pruebas: `test_correos_*`, `test_quien_maneja_*`, `test_indep_no_aparece_en_el_panel_del_local`, encuesta).
- [x] **T5.6** Encuesta (`send_post_sale_surveys.py:17`) sin Indep **[si P-D6b = no]**, y filtro defensivo en las reseñas.
  - Hecho (11-dic, P-D6b propuesta base: sin encuesta): `send_post_sale_surveys` con `del_local()`; reseñas públicas y del panel sin las del independiente.
- [x] **T5.7** Escribir `FugasIndependienteTests`: recorre todas las URLs y todo `admin.site._registry` como Camilo, `cristian.admin`, Frank y admin, y revisa `mail.outbox` y `AuditLog` (CA-27).
  - Correrla primero sin la fase 5 para ver que detecta las fugas de hoy.
  - Hecho (11-dic): `FugasIndependienteTests` (3 pruebas) recorre todas las rutas GET (con `?barber=`) y todo `admin.site._registry`; antes de los cambios detectó fugas en reservas, exportación, Mi agenda, estadísticas, clientes y el changelist de citas de `/django-admin/`. Para que la fase quede en verde se adelantó el `BookingAdmin` con `del_local()` de T6.3.

## Fase 6 — Soporte y `/django-admin/` (D8, D9)

- [x] **T6.1** Crear un `UserAdmin` propio en `apps/users/admin.py` (`unregister` del de Django + `register`). Para quien no sea soporte:
  - sin Indep ni cuentas de soporte en el queryset;
  - sin cambiar ni borrar esas cuentas;
  - el formulario rechaza los nombres de `SOPORTE_USERNAMES`.
  - Hecho (11-dic): `UsuarioAdmin` en `apps/users/admin.py` (con `cuentas_protegidas_q()` de `acceso.py`): sin esas cuentas en la lista; cambiar, ver, cambiar clave y borrar → 403/404; `UsuarioCreationForm`/`UsuarioChangeForm` rechazan los nombres de `SOPORTE_USERNAMES`.
- [x] **T6.2** `BarberAdmin` (`apps/barbers/admin.py`):
  - queryset sin independientes;
  - `user`, `es_independiente` y `misma_persona` de solo lectura;
  - `is_available` de solo lectura en CristianLocal.
  - Hecho (11-dic): `BarberAdmin` con `locales()` para el local; soporte lo ve y edita todo (así se deshace el perfil).
- [x] **T6.3** `BookingAdmin` (`apps/bookings/admin.py`): queryset con `del_local()` y el campo `barber` con `locales()`. `UserProfileAdmin` (`apps/users/admin.py`): queryset sin Indep ni soporte.
  - Hecho (11-dic): `BookingAdmin` (adelantado en la fase 5) y `UserProfileAdmin` (también su campo `user` sin las cuentas protegidas).
- [x] **T6.4** Modelos de `apps/independientes` en `admin.py` con `has_module_permission` y `has_view_permission` = `es_soporte`; escribir y borrar solo **[si P-3]**.
  - **Verificación (T6.1-T6.4):** `DjangoAdminIndependienteTests` (CA-23), con Camilo como superusuario de Django.
  - Hecho (11-dic, P-3 propuesta base: soporte solo lee): `apps/independientes/admin.py`, sin agregar, cambiar ni borrar para nadie. Verificación: `DjangoAdminIndependienteTests` (6 pruebas).
- [x] **T6.5** Página de soporte `/admin-panel/soporte/independientes/` (decorador `soporte_required`) con evento `consulta_soporte` (CA-25).
  - Hecho (11-dic): página en servidor (una sola consulta = un solo evento `consulta_soporte`, vista `pagina_soporte`): datos del perfil, rango, KPIs, cobros, gastos y bitácora, con enlaces a su agenda y al CSV; enlace en el menú solo con `es_soporte`. Verificación: `SoporteIndependientesPaginaTests` (3 pruebas).
- [x] **T6.6** Insignia "Independiente"; `admin_role_badge` pasa a usar `es_soporte`.
  - **Verificación:** `InsigniaDePerfilTests` ampliada.
  - Hecho (11-dic): insignia amatista "Independiente" (`role-independiente` en `admin.css`, ícono en `_role_chip.html`); `admin_role_badge` usa `es_soporte()` y además conserva `SUPPORT_USERNAMES` solo para pintar: `soporte_tecnico` se sigue viendo "Soporte" pero no ve lo privado (P-1b). Devuelve también `es_soporte`. 2 pruebas nuevas en `InsigniaDePerfilTests`.

`seed.py:678-679` y `merge_user_accounts.py:101-103` **no** se tocan: se descartó degradar a los socios (D9).

## Fase 7 — Agenda pública

- [x] **T7.1** "El primero libre" con `Barber.objects.locales()` (`bookings/views.py:167`) (P-D4c: no entra).
  - **Verificación:** `AgendaIndependienteTests.test_cualquiera_nunca_indep` y `PrimeroLibreTests` en verde.
  - Hecho (11-dic): candidatos con `Barber.objects.locales()`. `test_cualquiera_nunca_indep` y `PrimeroLibreTests` en verde.
- [x] **T7.2** Agregar `independiente` en `/api/barbers/` y `/api/barberos-nativos/` (`barbers/views.py:56-62`, `:320-337`).
  - Hecho (11-dic): `independiente` en `BarberListSerializer` (`/api/barbers/`) y en `/api/barberos-nativos/`. Prueba: `test_la_web_sabe_quien_es_independiente`.
- [x] **T7.3** `reserva.js:205-235` e `inicio.js:140` ignoran a los independientes en "El primero libre".
  - **Verificación a mano:** en `/reservar/`, una hora libre solo para Indep no sale con "El primero libre" y sí eligiéndolo a él. Una hora ocupada por una cita vieja de CristianLocal no sale libre para Indep.
  - Hecho (11-dic): `slotFree()` de `reserva.js` no cuenta las horas del independiente con "El primero libre"; `inicio.js` lo saca de la próxima hora libre del hero.
- [x] **T7.4** El modal de Servicios no permite a Indep como `exclusive_barber`. Keratina sigue la regla de CA-18 según cierre el spec 002.
  - Hecho (11-dic, solo el lado 005): en este código el modal de Servicios no edita `exclusive_barber`; el único sitio es `/django-admin/`, y `ServiceAdmin` ofrece solo `Barber.objects.locales()`. El walk-in/caja del independiente ya rechaza servicios exclusivos de otro (fase 4). La regla de Keratina (CA-18) se resuelve al mergear el spec 002; si 002 agrega `exclusive_barber` al serializer de Servicios, hay que validar ahí que no sea independiente.

## Fase 8 — Seed y comando

- [x] **T8.1** En `seed.py`:
  - el horario dominical (`:612-627`) recorre `locales()` **[base de P-D5c]**;
  - revisar `:190-191` y `:658-685`;
  - no reactivar a CristianLocal.
  - **Verificación:** `SeedNoPisaIndependienteTests` (CA-29). Los socios siguen con `is_superuser=True`.
  - Hecho (12-dic): el horario dominical recorre `locales()` (P-D5c, propuesta base). Revisados la limpieza de barberos de prueba (solo borra 'Barbero Prueba'/'Juan Pérez'/'Carlos Estilista') y el bloque de superusuarios (no toca a `cristian.barber`; los socios siguen superusuarios): sin cambios. El seed no reactiva a CristianLocal (no toca `is_available`). Verificación: `SeedNoPisaIndependienteTests` (2 pruebas) y seed sobre una copia migrada de `bookings.db` sin las tablas nuevas: las recrea y termina con código 0.
- [x] **T8.2** Crear el comando `crear_perfil_independiente --username --nombre-publico [--email] --misma-persona-que [--mover-portafolio]` (`design.md` §3.2):
  - `--email` es opcional: `cristian.barber` va **sin correo** (P-5), y `seed.py` no debe ponerle el de `cristian.admin`;
  - idempotente;
  - copia solo la ficha pública, el horario semanal y `only_custom_hours`;
  - no copia franjas, bloqueos ni citas;
  - oculta a CristianLocal;
  - `--mover-portafolio` solo **[si P-D2e = sí]**.
  - **Verificación:** `CrearPerfilIndependienteTests` (CA-28).
  - Hecho (12-dic): `apps/independientes/management/commands/crear_perfil_independiente.py`. Al re-correrlo no vuelve a copiar la ficha (respeta lo que él cambió) ni imprime clave; solo revisa el enlace, oculta al del local y muestra al independiente. Rechaza nombres de soporte, cuentas staff/superusuario, otro rol, un barbero del local con historial y un segundo perfil para el mismo barbero del local. `--mover-portafolio` aplicado como propuesta base de P-D2e (es opcional en el comando). Verificación: `CrearPerfilIndependienteTests` (5 pruebas).
- [x] **T8.3** `merge_user_accounts` se niega con independientes.
  - **Verificación:** `PerfilIndependienteTests.test_merge_rechaza_indep` (CA-30).
  - Hecho (12-dic): `merge_user_accounts` aborta si cualquiera de las dos cuentas es de un independiente. Prueba: `PerfilIndependienteTests.test_merge_rechaza_indep`.

## Fase 9 — Riesgos actuales de `cristian.admin` (`design.md` §8)

- [x] **T9.1 (R-6) [si P-10]** El modal no cambia usuario ni clave de cuentas `is_staff` o con `Partner` (`apps/barbers/serializers.py:134-155`). Opcional: el `UserAdmin` de T6.1 protege también las cuentas canónicas.
  - Hecho (13-dic-2026): P-10 con la propuesta base (Juan no entendió la pregunta; falta que la confirme). `es_cuenta_protegida()` en `apps/barbers/accounts.py` = staff, superusuario, rol distinto de barbero o fila `Partner`. Si un socio pide cambiar usuario o clave de esa cuenta desde el modal, `BarberAdminSerializer` responde 400 ("La cuenta de un socio o del personal del panel no se cambia desde aquí: pídeselo a soporte."); el usuario actual o vacío no cuenta como cambio. El API expone `cuenta_protegida` (solo lectura) y `barbers.html` deshabilita usuario, clave y "Generar" con esa nota. Para los barberos normales sigue igual; crear un barbero tampoco cambia (una cuenta huérfana de un socio ya no se reutiliza). La parte opcional (`UserAdmin` para las cuentas canónicas en `/django-admin/`) no se hizo. Pruebas: `CuentasProtegidasYBajaTests` (`apps/barbers/tests.py`).
- [x] **T9.2 (R-7) [si P-10]** No se puede borrar un `Barber` con historial; solo ocultarlo (`apps/barbers/views.py:266-274`).
  - Hecho (13-dic-2026): historial = alguna `Sale` (por sus citas o a su nombre), `Commission`, `BarberAdvance` o `BarberPayment` (`Barber.tiene_historial()`); las citas sin venta no cuentan. Con historial, DELETE responde 200 `{"ok": true, "dado_de_baja": true, "mensaje": …}`: `is_available=False`, cuenta dada de baja con `dar_de_baja_login()` si es solo de barbero (nunca la de un socio, admin u operativo) y línea en la bitácora. Sin historial borra como antes (204, con `retirar_login`). Los `PROTECT` de la spec 005 se revisan antes (con el `Collector` de Django, sin borrar nada): independiente y CristianLocal siguen en 400 aunque tengan ventas. El modal de eliminar explica los dos casos y muestra el mensaje del servidor. Un socio le devuelve el acceso poniéndole clave nueva desde el modal. Pruebas: `CuentasProtegidasYBajaTests` (`apps/barbers/tests.py`).
- [x] **T9.3 (R-4)** Auditar todo cambio de `commission_percentage` (`apps/barbers/serializers.py:157-159`).
  - Hecho (12-dic): `BarberAdminSerializer.update` deja un `AuditLog` (acción `commission`, antes/después) cuando cambia el %; no para el independiente (no tiene comisión). "Prohibir cambiarse el propio" (mitigación de R-4 en design §8) entra en P-9 y no se hizo. Prueba: `ComisionAuditadaTests` (`apps/barbers/tests.py`).
- [ ] **T9.4 (R-1, R-2, R-3, R-5) [si P-9]** **No aplica (P-9: Juan, 13-dic-2026, "déjalo así").** "Nadie maneja su propia plata": aprobación, vales, liquidación y aportes propios (`apps/cashflow/services.py:1276-1280`, `cashflow/views.py:1751-1824`, `:1855-1960`, `roi/views.py:199-232`).
  - No hecho (12-dic): P-9 sigue abierta y sin propuesta base.
- [x] **T9.5 (R-9)** `seed_services` deja de crear `admin`/`admin123` o exige una variable de entorno.
  - Hecho (12-dic): `seed_services` solo crea `admin` si viene `SEED_ADMIN_PASSWORD` (y con esa clave); si ya existe no le toca la clave. Pruebas: `SeedServicesSinClaveFijaTests` (`apps/services/tests.py`, nuevo).

## Fase 10 — Cierre

- [x] **T10.1** Actualizar `CLAUDE.md`:
  - sección "Barbero independiente": qué es, la misma silla, `citas_visibles`/`del_local()`, que nada toca `apps/cashflow`, la diferencia de precio con la caja del local, cómo se identifica a soporte, los filtros de `/django-admin/`, el comando y la prueba de fugas;
  - corregir que `createsoporte` crea `soporte` (hoy dice `soporte_tecnico`);
  - agregar el comando a "Common commands".
  - Hecho (13-dic-2026): sección "Perfil independiente" en `CLAUDE.md`, `createsoporte` → `soporte`, comando en "Common commands"; línea "Estado" en los tres archivos y fila 005 del README.
  - Revisión con Playwright (320, 375, 414, 768, 1024, 1280, 1440, 1920 y 667×375 con toque): Mis cortes, Mi caja (cobro, cliente sin cita, anular), Mis gastos (anular), Mi horario, Mi agenda (ficha con "Mover cita"/"Cancelar cita", se alcanza con scroll en pantallas bajas) y `/admin-panel/soporte/independientes/`: sin desborde, nada fuera de la pantalla, sin errores de JS.
  - **Arreglo encontrado en la revisión:** Mi caja, Mis gastos y Resumen tomaban `window.esc` al cargar, antes de que `base_admin.html` la definiera, y no pintaban nada en el navegador (las pruebas de Django no lo ven). Ahora la buscan al usarla.
  - T7.3 verificada a mano en `/reservar/`: con Frank bloqueado, "El primero libre" marca el día lleno; eligiendo a `cristian.barber` salen sus horas, sin las 10:00/10:30 de una cita vieja de CristianLocal (misma silla) ni las de su propia cita.
- [x] **T10.2** `python manage.py test apps` completo en verde, con `ConciliacionCajaTests`, `PrimeroLibreTests`, `CuentasDeBarberoTests`, `TarjetaDeSellosTests`, `InsigniaDePerfilTests` y `VideoPorPartesNoCierraLaConexionTests`.
  - Hecho (13-dic-2026): `Ran 299 tests … OK` con 002, 006 y 003 ya mergeadas; `makemigrations --check` sin cambios.
- [x] **T10.3** No commitear `bookings.db`.
- [x] **T10.4** *(Juan, 13-dic-2026, al responder P-9)* **Mis cortes** reemplaza a "Resumen": botones Hoy, Semana (desde el lunes), Mes, Año y Entre fechas; cada corte con día y hora, totales, por día o por mes, métodos, gastos y exportar CSV. Sin ROI en el perfil independiente.
  - Archivos: `templates/admin/indep_cortes.html` (nuevo; se borra `indep_resumen.html`), `apps/users/views.py` y `urls.py` (`/admin-panel/independiente/cortes/`; la dirección vieja `/resumen/` redirige), `base_admin.html` (menú), `apps/independientes/views.py` (`hora` en cada cobro).
  - Pruebas: `PerfilIndependienteTests.test_mis_cortes_trae_cada_corte_con_su_hora`, `test_menu_propio_sin_nada_del_local` (sin ROI), `test_redirecciones` y `test_paginas_propias`.

---

## Checklist de despliegue (Railway)

Juan pidió **"desde ya"**: el perfil se crea justo después del despliegue.

**Antes**

- [x] Respuestas de P-D1b/c, P-5, P-D4a, P-D4c y P-1 anotadas en `requirements.md` (11-dic-2026).
- [ ] **Frank sabe que:**
  - Cristian del local ya no recibe citas nuevas;
  - las que ya tenía se atienden y se cobran en caja como siempre;
  - el perfil independiente de Cristian no aparece en el panel, y Frank no puede agendarle, cobrarle ni cancelarle.
- [ ] **Camilo sabe que** en el panel y en `/django-admin/` no verá el perfil independiente ni sus ingresos.
- [ ] **Cristian sabe que:**
  - entra al perfil independiente con otro usuario;
  - debe **abrir sus franjas** apenas se cree, porque empieza sin horas libres ("horario a elección");
  - no le llegan correos de sus citas (va sin correo): las ve en su agenda.
- [ ] `python manage.py test apps` en verde en local.
- [ ] Quien tenga Railway toma un respaldo de la BD y corre `python manage.py audit_cash_box` (solo lectura) para comparar después.

**Despliegue**

- [ ] **Orden:**
  1. T0.4;
  2. fases 1-3, sin cambio visible;
  3. fases 4-8;
  4. fase 9 según P-9/P-10.
- [ ] **Logs del arranque:**
  - migraciones de `barbers` e `independientes` aplicadas;
  - sin "⚠" de los respaldos del seed.
- [ ] `/`, `/reservar/` y `/api/barbers/` responden.

**Puesta en marcha (inmediata)**

- [ ] Soporte corre `python manage.py crear_perfil_independiente --username cristian.barber --nombre-publico "cristian.barber" --misma-persona-que cristian.admin` (con `--mover-portafolio` si P-D2e = sí).
- [ ] Soporte le entrega la contraseña a Cristian **en privado**, y él la cambia al entrar.
- [ ] Cristian abre sus franjas.

**Verificación en producción**

- [ ] En `/reservar/` aparece un solo Cristian (el independiente), con las horas de sus franjas, **menos** las que ocupan sus citas viejas del local.
- [ ] **Como Indep:** agenda y menú propios. Registra un walk-in de prueba y lo cancela.
- [ ] **Como Frank:**
  - las citas viejas de Cristian del local se ven y se cobran como siempre;
  - un walk-in nuevo para Cristian del local es rechazado;
  - el perfil independiente no sale en ningún lado del panel.
- [ ] **Como Camilo:** ni en el panel ni en `/django-admin/` aparece el perfil independiente.
- [ ] `audit_cash_box` cuadra como antes, salvo los movimientos reales del local.
- [ ] Una reserva web con Indep no llega al buzón del local, y él la ve en su agenda (no tiene correo).

**Si algo sale mal**

- [ ] Soporte pone Indep en `is_available=False` y CristianLocal en `True` (`/django-admin/` o consola). Los datos de Indep se quedan con Indep (I-4). Con eso vuelve todo como estaba.
- [ ] Si la web pública se cae por una columna nueva: revisar el respaldo del seed antes de revertir el commit.
