# 005 — Perfil independiente de Cristian

- **Estado:** Implementada en la rama `feat/perfil-independiente` (13-dic-2026, falta merge; incluye 002, 006 y 003). P-9 se deja como está y "Resumen" pasa a ser **Mis cortes** (Juan, 13-dic-2026). P-10 (los dos candados, confirmados por Juan el 13-dic) va en `feat/p10-cuentas-y-borrado`, encima de esta rama.
- **Fecha:** 2026-12-11
- **Actualización 2 (11-dic-2026, noche):** Juan respondió lo que bloqueaba el despliegue: usuario y nombre público `cristian.barber` (P-D1b/c), **sin correo** (P-5), **no aparece** en el panel del local (P-D4a), **no entra** en "El primero libre" (P-D4c) y Juan y Felipe **comparten** la cuenta `soporte` (P-1). `soporte_tecnico` sigue sin respuesta: mientras tanto **no** cuenta como soporte (P-1b). Lo que sigue abierto tiene propuesta base y no bloquea.
- **Origen:** corrección de Juan (11-dic-2026) al pedido "el plan para el perfil de Cristian". **Reemplaza por completo** la versión anterior de este spec, que proponía quitarle la contabilidad a `cristian.admin`. Palabras de Juan, resumidas: *"La idea con Cristian es crear OTRO perfil, aparte del que ya tiene, como trabajador independiente. Va a trabajar en Área 30 y recibirá agenda, pero trabaja como independiente. Tendrá su contabilidad individual con respecto a lo que maneja: sus cortes, sus trabajos. No tendrá relación con la contabilidad general de la barbería, y nadie más que él y las personas de soporte podrán ver esos datos."*
- **Actualización 11-dic-2026:** se incorporaron las respuestas de Juan a las preguntas del spec. Lo respondido está marcado **RESPONDIDA (Juan, 11-dic-2026)** en §5 y §10. En §10 quedan abiertas solo las preguntas que siguen sin decidir.

---

## 1. Contexto

Verificado en el código, salvo donde se indique otra cosa:

- **La cuenta de hoy.** Cristian tiene una sola cuenta, `cristian.admin`, con tres papeles:
  - superadmin, por `UserProfile.role` (`apps/users/models.py:44`);
  - socio al 50 %, con el puesto y los aportes heredados de Juan David (`seed.py:704-750`);
  - barbero con agenda en "horario a elección" (`barbers/0016`).

  Su historial de barbero es del **local**: según el docstring de `merge_user_accounts`, 317 comisiones y unas 300 ventas, más bloqueos.
- **Por qué hoy hay una sola cuenta.** En oct-2026 se unió su vieja cuenta de barbero `cristiang` a `cristian.admin` con `merge_user_accounts` (`apps/users/management/commands/merge_user_accounts.py:1-25`). Tener dos logins del mismo papel partía el historial, y las búsquedas por nombre agarraban la cuenta equivocada.
- **No hay un nivel de privacidad entre el personal.** El superadmin ve todo el panel. Además, `camilorf` y `cristian.admin` son **superusuarios de Django**: `seed.py:678-679` se lo fuerza en cada arranque. Juan decidió que **lo sigan siendo** (§5, D9).
- **Hay dos cuentas de soporte en el código:**
  - `soporte`, que crean `createsoporte` (`apps/users/management/commands/createsoporte.py:12`) y `/init-soporte/` (`config/urls.py:10-27`);
  - `soporte_tecnico`, que crea `seed.py:663` en cada arranque.

  CLAUDE.md dice que `createsoporte` asegura `soporte_tecnico`, pero el código crea `soporte`. Hoy las dos son `superadmin`, igual que los socios. La insignia que las distingue (`SUPPORT_USERNAMES`) es trabajo sin commitear y no da permisos.
- **La plata del local tiene una sola puerta.** El único lugar que crea `Sale` y `Commission` es `process_checkout` (`apps/cashflow/services.py:1287,1306`). La caja solo cuenta ventas aprobadas (`services.py:516`).
- **Quitar barberos de las reservas nuevas ya existe.** `Barber.is_available=False` saca al barbero de la web, de "El primero libre" y del walk-in, porque todos pasan por `bookings/views.py:167,189`. El cobro en caja **no** mira esa bandera (no aparece en `apps/cashflow`).

## 2. Objetivo

Crear un **perfil nuevo de Cristian como barbero independiente** dentro de Área 30, que cumpla cuatro cosas:

- **Agenda:** recibe citas por las vías del local (web, walk-in propio, horario, disponibilidad, sin doble reserva, recordatorios).
- **Plata:** nada de su trabajo entra a la contabilidad del local. La barbería no recibe comisión ni arriendo.
- **Contabilidad propia:** lleva la suya, individual.
- **Privacidad:** esos datos los ven **solo él y soporte**.

La cuenta `cristian.admin` sigue como socio y superadmin, con su ROI y su historial intactos. Su barbero del local termina las citas que ya tenía y no recibe nuevas.

## 3. Glosario

- **Cuenta principal:** `cristian.admin`, que sigue como socio y superadmin.
- **Perfil independiente / Indep:** la cuenta y el `Barber` nuevos de Cristian, con `es_independiente=True`.
- **Barber local de Cristian:** el `Barber` que hoy cuelga de `cristian.admin`. Desde el despliegue queda `is_available=False`: termina sus citas ya agendadas y conserva su historial.
- **Misma silla:** los dos `Barber` de Cristian son una sola persona. Mientras el local tenga citas pendientes, ninguna cita de uno puede cruzarse con una del otro.
- **Datos privados:** todo lo que sale del perfil independiente:
  - sus cobros (precio, descuento, propina, método);
  - sus gastos y sus resúmenes;
  - el detalle de sus citas (cliente, teléfono, servicio, notas).
- **Soporte:** las cuentas de `settings.SOPORTE_USERNAMES`. Hoy es `soporte` (AF Web Estudio: Juan o Felipe). **No** equivale a superadmin (diseño §3.6).
- **El local:** Área 30 y su personal: Camilo, Frank, admins, barberos y `cristian.admin`.

## 4. Requisitos firmes

- **RF-1.** Un perfil **nuevo** de Cristian como barbero independiente, separado de `cristian.admin`. Esa cuenta sigue siendo socio y superadmin con su ROI intacto.
- **RF-2.** El perfil independiente recibe agenda como cualquier barbero: `/reservar/`, walk-in a su nombre, horario, disponibilidad, sin doble reserva y recordatorios.
- **RF-3.** Sus cortes y trabajos **no** entran a la contabilidad del local, y la barbería no recibe comisión, arriendo ni porcentaje (Juan, 11-dic-2026). Quedan fuera:
  - caja, cierre diario, comisiones, vales y liquidaciones;
  - `compute_outflows` y `compute_cash_box`;
  - ROI, reportes y estadísticas del local.

  El invariante `Σ compute_outflows(source=X) == compute_cash_box()[X_out]` se sigue cumpliendo.
- **RF-4.** Tiene su **propia** contabilidad individual:
  - cobro por cita, con el precio del catálogo del local, un descuento opcional, propina y método de pago;
  - gastos;
  - resúmenes por día y por mes;
  - exportación.
- **RF-5.** Privacidad: los datos privados los ven **solo** Cristian, desde su perfil independiente, y soporte. No los ve nadie más por ningún camino: panel, `/api/admin/…`, estadísticas, exportaciones, bitácora, correos ni `/django-admin/`.
  - "Nadie más" incluye a Camilo y a `cristian.admin`, aunque sigan siendo superusuarios de Django.
  - "Camilo verá todo, menos el perfil independiente de Cristian y sus ingresos como barbero independiente" (Juan).
- **RF-6.** *(Juan, 11-dic-2026)* **Empieza desde ya**, en cuanto se despliegue, y **de cero**:
  - las citas ya agendadas se quedan en el `Barber` local de Cristian;
  - el `Barber` local deja de recibir reservas nuevas por cualquier vía;
  - sus citas ya agendadas se siguen cobrando en la caja del local, con comisión normal.
- **RF-7.** **Misma silla.** Mientras convivan los dos `Barber` de Cristian, la disponibilidad y la validación de cruces de cada uno consideran las citas activas del otro. A Cristian no se le puede doblar la agenda.
- **RF-8.** *(Juan, 11-dic-2026)* Solo pueden crear, reagendar o cancelar citas del perfil independiente:
  - él mismo;
  - soporte;
  - el cliente, por la web y por su enlace "Tu reserva".

  Frank, Camilo, `cristian.admin`, los admins y los demás barberos **no**.

## 5. Decisiones

| # | Decisión | Estado | Qué se hace |
|---|---|---|---|
| D1 | Cuenta aparte o segundo perfil en el mismo login | **RESPONDIDA (Juan, 11-dic-2026)**, deducida de la respuesta 7: "se entra con el login independiente" | **Cuenta aparte** con su propio `Barber` independiente. Usuario y nombre público: `cristian.barber` (P-D1b/c). Sin correo (P-5) |
| D2 | Desde cuándo; qué pasa con su `Barber` actual y sus citas | **RESPONDIDA (Juan, 11-dic-2026):** "desde ya"; "déjalas donde están, que empiece de 0" | Ver RF-6 y RF-7. El `Barber` local nunca se borra. **No** se mueve ninguna cita. Se elimina el comando de transición (diseño §3.2) |
| D3 | App propia o bandera en `Sale` | Decisión técnica, coherente con la respuesta 3 | **App propia `apps/independientes`**: sus cobros nunca son `Sale` ni `Commission` (diseño §3.3) |
| D4a | Qué ve el local de su agenda | **RESPONDIDA (Juan, 11-dic-2026):** "no aparece" | Indep **no aparece** en el panel del local: ni calendario, ni Mi agenda, ni inicio, ni selectores, ni lista de reservas. No hay bloque "Ocupado". En la web pública sus horas ocupadas no salen libres (diseño §3.7) |
| D4b | Quién maneja sus citas | **RESPONDIDA (Juan, 11-dic-2026)** | RF-8 |
| D4c | ¿Entra en "El primero libre"? | **RESPONDIDA (Juan, 11-dic-2026):** "no entra" | **No**; solo se le reserva por nombre |
| D5a | Precios | **RESPONDIDA (Juan, 11-dic-2026):** "con los precios del local, aunque dejemos el espacio por si quiere hacer algún descuento" | Catálogo del local con el precio vigente del `Service` (lo cambian los socios). En su cobro puede poner un descuento |
| D5b | ¿Le paga algo al local? | **RESPONDIDA (Juan, 11-dic-2026):** "la barbería no recibe comisión" | No paga arriendo ni porcentaje. No hace falta ningún ingreso nuevo en el local |
| D5c | ¿Su horario está limitado al del local? | **ABIERTA** (P-D5c) | Base: los cierres del local (`BlockedDate`) le aplican; el domingo forzado por el seed, no |
| D5d | Servicios exclusivos | **RESPONDIDA (Juan, 11-dic-2026)**, junto con D5a, salvo que diga otra cosa | Los servicios exclusivos de Frank (Color, Keratina) **no** le aplican (CA-18) |
| D6 | Sellos, encuestas, productos | **ABIERTA** (P-D6) | Base: los tres fuera. Si usa productos del local, los compra como una venta normal |
| D7 | `seed.py` | Decisión técnica | No crea, no desactiva y no pisa el perfil independiente. No vuelve a activar el `Barber` local de Cristian. Busca por usuario, nunca por nombre |
| D8 | Quién es soporte | **RESPONDIDA (Juan, 11-dic-2026):** "la cuenta que se llama soporte, que es AF Web Estudio, en este caso Juan o Felipe" | `settings.SOPORTE_USERNAMES = {'soporte'}`: lista explícita, no rol. Juan y Felipe **comparten** esa cuenta. `soporte_tecnico` sin respuesta: por defecto **no** cuenta (P-1b) |
| D9 | Camilo y `/django-admin/` | **RESPONDIDA (Juan, 11-dic-2026):** "Camilo verá todo, menos el perfil independiente de Cristian y sus ingresos" | Camilo y `cristian.admin` **siguen** siendo superusuarios de Django; se **descarta** degradarlos. En `/django-admin/` se filtra todo lo del perfil independiente para quien no sea soporte (diseño §3.6) |

## 6. Historias de usuario

### Cristian independiente

- **H-I1.** Quiero entrar con mi perfil independiente y ver solo mi agenda y mi caja.
- **H-I2.** Quiero que los clientes me reserven por la web y registrar yo mismo mis walk-ins, sin que nadie me cruce citas, ni siquiera mis citas viejas del local.
- **H-I3.** Quiero abrir y cerrar mis franjas y mis bloqueos yo mismo.
- **H-I4.** Quiero cobrar cada cita con el precio del local, poner un descuento si quiero, anotar propina, método y nota, y anular el cobro si me equivoco.
- **H-I5.** Quiero anotar mis gastos y ver mi neto por día y por mes.
- **H-I6.** Quiero exportar mis cobros y gastos a CSV.
- **H-I7.** Quiero que nadie del local, ni mi socio, vea mis clientes ni mis cobros.

### Cristian socio (cuenta principal)

- **H-S1.** Quiero seguir entrando con `cristian.admin` como socio, con el ROI, los reportes y mi historial de barbero del local intactos.
- **H-S2.** Quiero que mis citas del local ya agendadas se atiendan y se cobren en caja como siempre, con mi comisión normal.
- **H-S3.** Desde la cuenta principal no veo los datos del perfil independiente. Para eso entro con el otro login.

### El local (Camilo, Frank, admins, barberos)

- **H-L1.** ~~Como Frank, quiero ver que Cristian independiente está ocupado a cierta hora.~~ **Descartada:** Juan decidió que el perfil independiente no aparezca en el panel del local (P-D4a).
- **H-L2.** Como Camilo, quiero que la caja, el cierre, el ROI y los reportes no cambien en nada por el trabajo independiente de Cristian.
- **H-L3.** Como Frank, no quiero alertas de "servicio sin cerrar" por citas que no son del local.
- **H-L4.** Como Frank, quiero cobrar en caja las citas que Cristian ya tenía agendadas en el local.

### Soporte

- **H-SP1.** Como soporte, quiero ver la contabilidad del perfil independiente y manejar su agenda (crear, reagendar, cancelar) para resolver problemas.
- **H-SP2.** Como soporte, quiero que mi identificación no dependa de algo que un superusuario pueda cambiarse a sí mismo.

### Cliente

- **H-C1.** Como cliente, quiero reservar con Cristian en `/reservar/` y recibir confirmación y recordatorio como con cualquier barbero, y poder cancelar desde "Tu reserva".

## 7. Criterios de aceptación

**Convenciones:**

- **Indep:** la cuenta del perfil independiente.
- **CristianLocal:** el `Barber` local de Cristian.
- **Local:** cualquiera de Camilo (superadmin y superusuario de Django), `cristian.admin` (ídem), Frank (operativo), un admin o un barbero normal.
- **Soporte:** como en §3.

### Perfil y agenda

- **CA-01.** CUANDO se crea el perfil independiente ENTONCES el sistema:
  - crea un `User` y un `Barber` nuevos, enlazados a CristianLocal como "misma persona";
  - pone CristianLocal en `is_available=False`.

  Las citas, comisiones, ventas y aportes de `cristian.admin`, su `Partner` y CristianLocal no cambian. **Ninguna** cita se mueve.
- **CA-02.** CUANDO Indep inicia sesión ENTONCES llega a su agenda. El menú muestra solo lo suyo (Mi agenda con Mi horario, Mi caja, Mis gastos, Mis cortes; antes "Resumen", Juan 13-dic-2026) y **ninguna** pantalla del local: caja, salidas, reportes, ROI, clientes, barberos ni gráficas.
- **CA-03.** CUANDO un cliente reserva con Indep en `/reservar/` ENTONCES:
  - la cita se crea con las mismas validaciones (horario, franjas, bloqueos, cruces, restricción única);
  - llegan la confirmación y el recordatorio al cliente. Indep **no** recibe correo porque no tiene (P-5): ve la cita en su agenda. El código ya omite ese aviso cuando el barbero no tiene correo (`apps/bookings/emails.py:79,134`).
- **CA-04.** CUANDO un cliente elige "El primero libre" ENTONCES el sistema nunca asigna a Indep, y la web no ofrece como libre una hora que solo Indep tiene libre.
- **CA-05.** CUANDO Indep abre o cierra una franja, cambia su modo "horario a elección" o crea o borra un bloqueo propio ENTONCES el sistema lo permite y la disponibilidad pública lo refleja.
- **CA-06.** CUANDO se intenta agendar a Indep encima de otra cita suya ENTONCES el sistema lo rechaza como a cualquier barbero.

### Misma silla y fin del barbero local

- **CA-07.** CUANDO se intenta poner una cita a Indep o a CristianLocal que se cruza con una cita activa (`pending` o `confirmed`) del otro ENTONCES el sistema la rechaza, con un mensaje sin datos del cliente de la otra cita. Aplica a reserva web, walk-in, reagendar, editar desde el detalle y servicio manual.

  Además, la disponibilidad pública de Indep no ofrece las horas ocupadas por citas de CristianLocal.
- **CA-08.** CUANDO alguien intenta dar una cita **nueva** a CristianLocal ENTONCES el sistema la rechaza. Aplica a:
  - la web por nombre y "El primero libre";
  - el walk-in, incluido el que registra `cristian.admin` a su nombre;
  - el servicio manual;
  - cambiar el barbero de una cita existente desde el detalle.

  El modal de Barberos tampoco deja volver a mostrarlo (`is_available=True`). Solo soporte puede.
- **CA-09.** CUANDO Frank cobra en caja una cita que CristianLocal ya tenía ENTONCES el sistema crea la `Sale` y la `Commission` como siempre, con el % de CristianLocal, y la cuenta en la contabilidad del local. Esas citas se pueden seguir reagendando (con CA-07) y cancelando como hoy.
- **CA-10.** CUANDO Indep, soporte o el cliente (por la web o por "Tu reserva") crean, reagendan o cancelan una cita de Indep ENTONCES el sistema lo permite. CUANDO lo intenta alguien del Local, en panel o API, ENTONCES responde 404 sin revelar la cita: walk-in, detalle, edición, cambio de estado o reagendamiento.

### Contabilidad separada

- **CA-11.** CUANDO alguien intenta cobrar una cita de Indep por la caja del local (`/api/admin/checkout/<id>/`) ENTONCES el sistema responde 400 "Esta cita es de agenda independiente". Además `process_checkout` se niega a crear la `Sale` aunque la llamen por otro camino.
- **CA-12.** CUANDO Indep cobra una cita suya ENTONCES el sistema crea un `CobroIndependiente` con:
  - el precio vigente del `Service` en el catálogo, que él no puede editar;
  - el descuento que ponga (de 0 al precio);
  - propina, total, método, referencia y nota.

  La cita queda atendida. **No** se crea `Sale`, `Commission`, `Expense`, `BarberAdvance`, `BarberPayment` ni `CashMovement`. Si el precio vigente difiere del que vio el cliente al reservar (`booking.price`), la pantalla muestra los dos.
- **CA-13.** CUANDO existe cualquier cantidad de cobros y gastos de Indep ENTONCES estas cifras dan lo mismo que sin ellos:
  - `compute_cash_box()`, `compute_outflows()` y `compute_cash_box_detail()`;
  - `close_blockers()`;
  - el ROI (`generate_monthly_snapshot`, `get_dashboard_context`);
  - el reporte mensual;
  - `compute_barber_stats` de cualquier barbero del local;
  - el inicio del local.

  Y `Σ compute_outflows(source=X) == compute_cash_box()[X_out]` para efectivo y transferencia.
- **CA-14.** CUANDO Indep anula un cobro ENTONCES el cobro queda marcado como anulado (no se borra), la cita vuelve a pendiente de cobro y la anulación queda en su bitácora privada.
- **CA-15.** CUANDO Indep registra un gasto (productos, herramientas u otros) ENTONCES el sistema lo guarda en su contabilidad y no crea ningún `Expense` del local.
- **CA-16.** CUANDO Indep abre su resumen ENTONCES ve, por día y por mes:
  - servicios cobrados, ingresos y descuentos;
  - propinas;
  - desglose por método;
  - gastos y neto.

  Las cifras coinciden con la suma de sus cobros y gastos no anulados.
- **CA-17.** CUANDO Indep exporta ENTONCES recibe un CSV solo con sus cobros y gastos del rango elegido.

### Servicios

- **CA-18.** CUANDO se agenda o se cobra una cita de Indep ENTONCES el servicio es del catálogo activo del local, nunca uno "a consulta" (Color) ni uno exclusivo de otro barbero. Keratina no le aplica, salvo que Juan diga otra cosa (spec 002).

### Privacidad

- **CA-19.** *(P-D4a, Juan: "no aparece")* CUANDO alguien del Local mira el calendario, Mi agenda, el inicio, el kanban, la lista de reservas, su búsqueda, la exportación o cualquier selector de barberos del panel ENTONCES el perfil independiente y sus citas **no aparecen**. `?barber=<indep>` responde 404. No existe bloque "Ocupado".
- **CA-20.** CUANDO alguien del Local llama cualquier endpoint de la lista del diseño §3.5 ENTONCES no recibe datos privados. Incluye:
  - `/api/admin/bookings/` y su exportación;
  - `/api/admin/my-agenda/?barber=<indep>` y `/api/admin/stats/barber/?barber=<indep>`;
  - `/api/admin/barbers/<indep>/stats/` y los conflictos de bloqueos;
  - `/api/admin/clients/`;
  - `/api/admin/stats/*` y `/api/admin/reports/monthly/`;
  - `/api/admin/audit/logs/` y `/api/admin/notifications/`.
- **CA-21.** CUANDO se envía cualquier correo a socios, a Frank o al buzón del local ENTONCES no incluye citas ni datos de Indep. Aplica al aviso de reserva nueva, al aviso de cancelación, a la alerta de servicios sin cerrar y al recordatorio de cierre.
- **CA-22.** CUANDO pasa cualquier evento del perfil independiente (cobro, anulación, gasto, cancelación o reagendamiento) ENTONCES **no** se escribe en el `AuditLog` del local. Queda en la bitácora privada de Indep.
- **CA-23.** CUANDO Camilo o `cristian.admin`, que siguen siendo superusuarios de Django, entran a `/django-admin/` ENTONCES:
  - no ven citas de Indep;
  - no ven el `Barber`, el `User` ni el `UserProfile` de Indep, ni los de soporte;
  - no ven modelos de `apps/independientes`;
  - no pueden cambiar `es_independiente` ni el enlace "misma persona" de ningún `Barber`;
  - no pueden asignar una cita a Indep.
- **CA-24.** CUANDO alguien del Local abre el modal de Barberos ENTONCES Indep no aparece. El modal rechaza los nombres de usuario de `SOPORTE_USERNAMES`.
- **CA-25.** CUANDO soporte entra ENTONCES:
  - ve la caja, los gastos, el resumen y la bitácora de Indep;
  - maneja su agenda (RF-8);
  - corrige cobros o gastos solo si P-3 lo aprueba.
- **CA-26.** CUANDO alguien que no está en `SOPORTE_USERNAMES` es superusuario de Django, superadmin o miembro de un grupo, o intenta renombrarse a un usuario de soporte, ENTONCES no obtiene acceso a los datos privados.
- **CA-27.** CUANDO se corre la prueba automática de fugas (diseño §6) ENTONCES ninguna respuesta vista por una cuenta del Local contiene los marcadores puestos en los datos de Indep. Cubre panel, API, exportación, `/django-admin/`, correo y bitácora.

### Creación y seed

- **CA-28.** CUANDO soporte corre `crear_perfil_independiente` ENTONCES el sistema:
  - crea la cuenta y el `Barber` independiente, copiando la ficha pública de CristianLocal;
  - los enlaza como misma persona;
  - oculta a CristianLocal (`is_available=False`);
  - imprime una contraseña aleatoria.

  Correrlo dos veces no duplica nada. No mueve citas, franjas ni bloqueos.
- **CA-29.** CUANDO corre `seed.py` ENTONCES:
  - no crea, desactiva ni modifica la cuenta, el perfil ni el `Barber` independiente;
  - no vuelve a activar a CristianLocal;
  - fija el correo de `cristian.admin` por usuario, no por nombre;
  - el horario dominical forzado no pisa el horario de Indep (P-D5c).
- **CA-30.** CUANDO alguien intenta `merge_user_accounts` con la cuenta independiente ENTONCES el comando se niega con un mensaje claro.

### Regresión

- **CA-31.** CUANDO Camilo, Frank, los admins, los barberos normales o `cristian.admin` usan el panel ENTONCES todo lo del local funciona igual que antes. Las citas viejas de CristianLocal se ven y se cobran como siempre.

## 8. Invariantes (no negociables)

- **I-1.** Ningún dato del perfil independiente crea ni modifica `Sale`, `Commission`, `Expense`, `BarberAdvance`, `BarberPayment`, `CashMovement`, `DailyClose`, `CashCut` ni `PartnerInvestment`.
- **I-2.** `Σ compute_outflows(source=X) == compute_cash_box()[f'{X}_out']`. Se cumple sin tocar `compute_outflows` ni `compute_cash_box`, porque se cumple I-1.
- **I-3.** La agenda es una sola: el motor de disponibilidad y las validaciones ven las citas de Indep.
- **I-4.** Nunca se borra historial: ni CristianLocal, ni sus comisiones, ni su `Partner`, ni los cobros independientes (se anulan, no se borran).
- **I-5.** El acceso a datos privados se decide en **un solo lugar**: `puede_ver_privado(user, barber)`.
- **I-6.** **Una persona, una silla:** dos `Barber` enlazados como misma persona nunca tienen citas activas que se crucen.

## 9. Fuera de alcance

- Precios o servicios propios de Indep: usa los del local (D5a).
- Arriendo, porcentaje o cualquier ingreso del local por el trabajo de Indep: no aplica (D5b).
- Degradar a Camilo o a `cristian.admin` de superusuarios de Django: descartado (D9).
- Mover citas ya agendadas entre los dos perfiles: descartado (D2).
- Sellos, encuestas y reseñas para clientes de Indep, mientras P-D6 no diga otra cosa.
- Facturación electrónica o reportes tributarios.
- Privacidad a nivel de base de datos: quien tenga acceso a Railway, a la consola o a los respaldos puede leerlo todo (P-6).
- Varios barberos independientes con flujos distintos. El diseño sirve para cualquier `Barber` independiente, pero solo se prueba con Cristian.
- Rehacer el modelo de roles.

---

## 10. Preguntas para Juan y Cristian

### Respondidas (Juan, 11-dic-2026)

- **P-D1a. Cuenta aparte:** sí. Se deduce de "se entra con el login independiente".
- **P-D2a. Fecha:** "desde ya", en cuanto se despliegue.
- **P-D2b. Citas ya agendadas:** "déjalas donde están, que empiece de 0". No se mueven.
- **P-D2c. Barber local:** deja de recibir reservas nuevas desde ya, y sus citas ya agendadas se cobran en caja con comisión normal.
- **P-D2d. ¿Los socios pueden ocultar su ficha pública?** No. Se deduce de "Camilo verá todo, menos el perfil independiente": la manejan él y soporte. Si Juan quiere otra cosa, se reabre.
- **P-D3. App propia:** sin objeción. "Nada de lo del perfil independiente entra a la contabilidad del local."
- **P-D4b. ¿Frank le maneja citas?** No. Solo él, soporte y el cliente (RF-8).
- **P-D5a. Precios:** los del local, con espacio para un descuento.
- **P-D5b. ¿Paga algo al local?** No: "la barbería no recibe comisión".
- **P-1 (parcial). Soporte:** la cuenta `soporte` (AF Web Estudio: Juan o Felipe).
- **P-2. ¿Degradar a los socios de superusuarios de Django?** No, se descarta. Camilo ve todo menos el perfil independiente.
- **P-4. ¿"Cambiar de perfil" desde la cuenta principal?** No: se entra con el login independiente.

### Respondidas (Juan, 11-dic-2026, noche)

- **P-D1b/c. Usuario y nombre público:** `cristian.barber` ("ponlo que diga cristian.barber"). El nombre público es `Barber.name`: si después prefieren otro (por ejemplo "Cristian"), lo cambia soporte sin tocar código.
- **P-D4a. Panel del local:** "no aparece". Se descarta el bloque "Ocupado" (diseño §3.7).
- **P-D4c. "El primero libre":** "no entra".
- **P-5. Correo:** "ninguno". La cuenta va sin correo y Cristian ve sus citas en su agenda.
- **P-1 (resto). Cuenta de soporte:** Juan y Felipe **comparten** `soporte` (Juan: "compartimos la misma cuenta"). La bitácora privada registra "soporte" sin distinguir a cuál de los dos.

### Siguen abiertas

Ninguna bloquea empezar: cada una tiene una propuesta base, y se implementa con ella hasta que Juan diga otra cosa.

**P-D2e. Portafolio.** Sus fotos de la galería y sus reels, ¿pasan al perfil independiente (propuesta: sí, son su portafolio público) o se quedan con CristianLocal?

**P-D5c. Horario.** ¿Su horario está limitado al de apertura del local, por ejemplo el domingo de 2 a 7 p.m.?

- Los cierres del local (`BlockedDate`) sí le aplican, porque trabaja en el mismo sitio.
- El domingo que fuerza el seed, en la base, no.

**P-D6. Lo demás.**

- a. ¿Sus clientes acumulan sellos de la tarjeta del local? Propuesta: no.
- b. ¿Se les manda la encuesta de calificación? Propuesta: no.
- c. Si usa productos del local, ¿los compra como una venta normal? Es la propuesta.

**P-1b. `soporte_tecnico`.** Juan no lo respondió. Mientras tanto **no** cuenta como soporte (es lo seguro). Si dice que sí, se agrega a `SOPORTE_USERNAMES` y nada más cambia. No bloquea.

**P-3.** Soporte ya maneja su agenda (RF-8). Con sus cobros y gastos, ¿solo los **ve** (propuesta), o también puede corregirlos?

**P-6.** ¿Quién tiene acceso a Railway (base de datos, consola, respaldos)? Esa gente puede leer todo, incluidos los datos privados.

**P-7.** ¿Qué métodos de pago usa: efectivo, transferencia u otro? ¿Necesita llevar el "efectivo en mano" o le basta el total por método?

**P-8.** Además de cobros, gastos, resúmenes y exportación, ¿necesita algo más? Por ejemplo, metas o comparación con el mes anterior.

### Riesgos actuales de `cristian.admin` (independientes de lo anterior; ver `design.md` §8)

**P-9.** Hoy el cobro de una cita de un superadmin se aprueba solo. Además, un superadmin puede darse vales, liquidarse, cambiarse el % y registrarse aportes. ¿Quieren una regla de "nadie maneja su propia plata"?
**RESPONDIDA (Juan, 13-dic-2026): se deja como está.** Lo que pidió para el perfil independiente: que tenga sus reservas y una pantalla **"Mis cortes"** con todo lo que ha hecho (cortes del día, de la semana, del mes y del año, y entre dos fechas), y **sin ROI**: él no registra inversiones; el ROI general de la barbería sigue, pero no lo ve desde el rol de barbero independiente. "Mis cortes" reemplaza a "Resumen" (CA-02).

**P-10. RESPONDIDA (Juan, 13-dic-2026): "sí, déjalo así con los dos candados".** Primero no entendió la pregunta; se aplicó la propuesta base, se le explicó en palabras simples y la confirmó. ¿Bloqueamos que el modal de Barberos cambie el usuario o la contraseña de cuentas de socios, y que borre barberos con historial? Es lo recomendado.

- Hecho en `feat/p10-cuentas-y-borrado`: el modal no cambia usuario ni clave de la cuenta de un socio o del personal del panel (staff, superusuario, rol distinto de barbero o con `Partner`): lo hace soporte. Un barbero con ventas, comisiones, vales o pagos no se borra: queda inactivo, su cuenta (si es solo de barbero) se da de baja y su historial se conserva. Ver T9.1 y T9.2 en `tasks.md`.
