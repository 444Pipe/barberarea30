# 005 — Perfil independiente de Cristian

- **Estado:** Borrador
- **Fecha:** 2026-12-11
- **Origen:** corrección de Juan (11-dic-2026) al pedido "el plan para el perfil de Cristian". **Reemplaza por completo** la versión anterior de este spec, que proponía quitarle la contabilidad a `cristian.admin`. Palabras de Juan, resumidas: *"La idea con Cristian es crear OTRO perfil, aparte del que ya tiene, como trabajador independiente. Va a trabajar en Área 30 y recibirá agenda, pero trabaja como independiente. Tendrá su contabilidad individual con respecto a lo que maneja: sus cortes, sus trabajos. No tendrá relación con la contabilidad general de la barbería, y nadie más que él y las personas de soporte podrán ver esos datos."*

---

## 1. Contexto

Verificado en el código, salvo donde se indique otra cosa:

- **La cuenta de hoy.** Cristian tiene una sola cuenta, `cristian.admin`, con tres papeles:
  - Superadmin: `UserProfile.role` (`apps/users/models.py:44`).
  - Socio al 50 % con el puesto y los aportes heredados de Juan David (`seed.py:704-750`).
  - Barbero con agenda en "horario a elección" (`barbers/0016`).
  - Su historial de barbero es del **local**: según el docstring de `merge_user_accounts`, 317 comisiones y unas 300 ventas, más bloqueos.
- **Por qué hoy se unieron dos cuentas.** En oct-2026 se unió su vieja cuenta de barbero `cristiang` a `cristian.admin` con `merge_user_accounts` (`apps/users/management/commands/merge_user_accounts.py:1-25`). Tener dos cuentas daba problemas: historial partido entre dos logins y búsquedas por nombre que agarraban la equivocada.
- **No hay un nivel de privacidad entre el personal.** Superadmin ve todo el panel, y `camilorf` y `cristian.admin` además son **superusuarios de Django**: `seed.py:678-679` les fuerza `is_superuser=True` en cada arranque. En `/django-admin/` pueden ver todas las `Booking` (`apps/bookings/admin.py:4`) y cambiar la contraseña de cualquier usuario.
- **"Soporte" hoy se deduce por nombre de usuario.** `SUPPORT_USERNAMES = {'soporte', 'soporte_tecnico'}` (`apps/users/context_processors.py:6`, trabajo sin commitear). Es solo para la insignia: no da ningún permiso distinto al de un socio.
- **La contabilidad del local tiene un solo punto de entrada.** El único lugar que crea `Sale` y `Commission` es `process_checkout` (`apps/cashflow/services.py:1287,1306`). La caja solo cuenta ventas aprobadas (`services.py:516`).

## 2. Objetivo

Crear un **perfil nuevo de Cristian como barbero independiente** dentro de Área 30:

- **Agenda:** recibe citas por todas las vías del local (web, walk-in, horario, disponibilidad, sin doble reserva, recordatorios).
- **Plata:** **nada** de su trabajo entra a la contabilidad del local.
- **Contabilidad propia:** lleva la suya, individual.
- **Privacidad:** esos datos los ven **solo él y soporte**.

La cuenta `cristian.admin` sigue siendo socio y superadmin, con su ROI y su historial intactos.

## 3. Glosario

- **Cuenta principal:** `cristian.admin`, que sigue como socio y superadmin.
- **Perfil independiente:** la cuenta y el `Barber` nuevos de Cristian como trabajador independiente (§5, decisión D1).
- **Barbero independiente:** un `Barber` con `es_independiente=True`.
- **Datos privados:** todo lo que sale del perfil independiente: los cobros (precio, descuento, propina, método), sus gastos, sus resúmenes, y el detalle de sus citas (cliente, teléfono, servicio, notas).
- **Soporte:** cuenta de soporte técnico, identificada como en el diseño §3.6. **No** equivale a superadmin.
- **El local:** Área 30 y su personal (Camilo, Frank, admins, barberos).

## 4. Requisitos firmes (de Juan)

- **RF-1.** Un perfil **nuevo** de Cristian como barbero independiente, separado de `cristian.admin`. Esa cuenta sigue siendo socio y superadmin con su ROI intacto.
- **RF-2.** El perfil independiente recibe agenda como cualquier barbero: `/reservar/`, walk-in, horario, disponibilidad, sin doble reserva, recordatorios.
- **RF-3.** Sus cortes y trabajos **no** entran a la contabilidad del local. Eso excluye:
  - caja, cierre diario, comisiones, vales y liquidaciones;
  - `compute_outflows` y `compute_cash_box`;
  - ROI, reportes y estadísticas del local.

  El invariante `Σ compute_outflows(source=X) == compute_cash_box()[X_out]` se sigue cumpliendo para el local.
- **RF-4.** Tiene su **propia** contabilidad individual:
  - lo que cobra por cada corte o trabajo, con propina y método de pago;
  - sus gastos;
  - resúmenes por día y por mes;
  - exportación (justificado en el diseño §3.4).
- **RF-5.** Privacidad: los datos privados los ven **solo** Cristian, desde su perfil independiente, y soporte. **No** los ven Camilo, Frank, otros superadmins ni admins, por ningún camino: panel, `/api/admin/…`, estadísticas, exportaciones, bitácora, correos ni `/django-admin/`.

## 5. Decisiones: lo que se recomienda

Cada decisión queda abierta en §10. El detalle y la evidencia están en `design.md`.

| # | Decisión | Recomendación |
|---|---|---|
| D1 | ¿Cuenta aparte o un segundo perfil dentro del mismo login? | **Cuenta aparte** (por ejemplo `cristian.independiente`) con su propio `Barber` marcado como independiente. Los datos de las dos cuentas no se mezclan nunca, así que no hay nada que "unir" después (§3.1 del diseño) |
| D2 | ¿Qué pasa con su `Barber` actual y su historial? | **No se borra nunca.** Desde una fecha de corte F deja de recibir citas nuevas y su historial sigue en el local. Las citas futuras sin cobrar (fecha ≥ F) se pasan al perfil independiente con un comando que primero simula, junto con sus franjas y bloqueos futuros |
| D3 | ¿Modelo propio o bandera en `Sale`? | **App propia `apps/independientes`.** Sus cobros nunca son `Sale` ni `Commission`. Una bandera en `Sale` obligaría a filtrar unas 53 consultas directas más los lookups relacionados, y un olvido mete su plata en la caja del local |
| D4 | ¿Qué ve el local de su agenda? ¿Entra en "El primero libre"? | El local ve **solo "Ocupado"** con la hora de inicio y fin, sin cliente, servicio ni precio. **No entra** en "El primero libre": solo se le reserva por nombre |
| D5 | ¿Usa el catálogo del local o sus propios servicios? ¿Le paga algo al local? | **Fase 1:** usa el catálogo del local para la reserva (duración y precio publicado), y en su cobro anota lo que cobró de verdad. Precios propios en la web son fase 2. Si le paga al local, el local lo registra con un tipo de ingreso propio (spec aparte), sin ver su contabilidad |
| D6 | ¿Sellos, encuestas e inventario? | **Fuera** en la fase 1. Si usa productos del local, los compra como una venta normal de inventario |
| D7 | `seed.py` | No lo crea, no lo desactiva y no lo pisa. Todo lo que hoy busca a Cristian por `display_name` pasa a buscar por usuario |

## 6. Historias de usuario

### Cristian independiente

- **H-I1.** Quiero entrar con mi perfil independiente y ver solo mi agenda y mi caja.
- **H-I2.** Quiero que los clientes me reserven por la web y que el local me registre walk-ins solo si yo lo permito (D4), sin que nadie me cruce citas.
- **H-I3.** Quiero abrir y cerrar mis franjas y mis bloqueos yo mismo.
- **H-I4.** Quiero registrar el cobro de cada cita (precio, descuento, propina, método, nota) y anularlo si me equivoco.
- **H-I5.** Quiero anotar mis gastos (productos, pago al local, otros) y ver mi neto por día y por mes.
- **H-I6.** Quiero exportar mis cobros y gastos a CSV.
- **H-I7.** Quiero que nadie del local, ni mi socio, vea mis clientes ni mis cobros.

### Cristian socio (cuenta principal)

- **H-S1.** Quiero seguir entrando con `cristian.admin` como socio, con el ROI, los reportes y mi historial de barbero del local intactos.
- **H-S2.** No quiero que, por ser superadmin, mi cuenta principal vea los datos privados del perfil independiente. Es la regla igual para todos, y solo los ve el perfil dueño.

### El local (Camilo, Frank, admins, barberos)

- **H-L1.** Como Frank, quiero ver en la agenda que Cristian está ocupado a cierta hora, para no ofrecerle ese hueco a nadie.
- **H-L2.** Como Camilo, quiero que la caja, el cierre, el ROI y los reportes no cambien en nada por el trabajo independiente de Cristian.
- **H-L3.** Como Frank, no quiero alertas de "servicio sin cerrar" por citas que no son del local.

### Soporte

- **H-SP1.** Como soporte, quiero ver los datos del perfil independiente para resolver problemas.
- **H-SP2.** Como soporte, quiero que mi identificación no dependa de un nombre de usuario que cualquiera pueda cambiar.

### Cliente

- **H-C1.** Como cliente, quiero reservar con Cristian en `/reservar/` y recibir confirmación y recordatorio como con cualquier barbero.

## 7. Criterios de aceptación

"Indep" es la cuenta del perfil independiente, con `Barber(es_independiente=True)`. "Local" es cualquiera de Camilo (superadmin), Frank (operativo), un admin o un barbero normal, y también `cristian.admin`. "Soporte" se identifica como en el diseño §3.6.

### Perfil y agenda

- **CA-01.** CUANDO se crea el perfil independiente ENTONCES el sistema tiene un `User` y un `Barber` nuevos. `cristian.admin`, su `Partner` y su `Barber` local no cambian, y tampoco sus comisiones, ventas ni aportes.
- **CA-02.** CUANDO Indep inicia sesión ENTONCES llega a su agenda. El menú muestra solo lo suyo (Mi agenda, Mi horario, Mi caja, Mis gastos, Resumen) y **ninguna** pantalla del local: caja, salidas, reportes, ROI, clientes, barberos ni gráficas.
- **CA-03.** CUANDO un cliente reserva con Indep en `/reservar/` ENTONCES la cita se crea con las mismas validaciones (horario, franjas, bloqueos, cruces, restricción única) y llegan la confirmación y el recordatorio de siempre al cliente y el aviso al correo de Indep.
- **CA-04.** CUANDO un cliente elige "El primero libre" ENTONCES el sistema nunca asigna a Indep, y la web no ofrece como libre una hora que solo Indep tiene libre (D4).
- **CA-05.** CUANDO Indep abre o cierra una franja, cambia su modo "horario a elección" o crea o borra un bloqueo propio ENTONCES el sistema lo permite y la disponibilidad pública lo refleja.
- **CA-06.** CUANDO se intenta agendar a Indep encima de otra cita suya ENTONCES el sistema lo rechaza como a cualquier barbero.
- **CA-07.** CUANDO alguien del local intenta registrar un walk-in, reagendar, cancelar, editar o borrar una cita de Indep ENTONCES el sistema responde 403. Esto queda sujeto a P-D4b.

### Contabilidad separada

- **CA-08.** CUANDO alguien intenta cobrar una cita de Indep por la caja del local (`/api/admin/checkout/<id>/`) ENTONCES el sistema responde 400 "Esta cita es de agenda independiente". Además `process_checkout` se niega a crear la `Sale`, aunque la llamen por otro camino.
- **CA-09.** CUANDO Indep registra el cobro de una cita suya ENTONCES el sistema crea un `CobroIndependiente` (precio, descuento, propina, total, método, referencia, nota) y deja la cita como atendida. **No** crea `Sale`, `Commission`, `Expense`, `BarberAdvance`, `BarberPayment` ni `CashMovement`.
- **CA-10.** CUANDO existe cualquier cantidad de cobros y gastos de Indep ENTONCES dan exactamente lo mismo que si no existieran:
  - `compute_cash_box()`, `compute_outflows()`, `compute_cash_box_detail()`;
  - `close_blockers()`;
  - el ROI (`generate_monthly_snapshot` y `get_dashboard_context`);
  - el reporte mensual;
  - `compute_barber_stats` de cualquier barbero del local;
  - el inicio del local.

  Además `Σ compute_outflows(source=X) == compute_cash_box()[X_out]` para efectivo y transferencia.
- **CA-11.** CUANDO Indep anula un cobro ENTONCES el cobro queda marcado como anulado (no se borra), la cita vuelve a pendiente de cobro y la anulación queda en su bitácora privada.
- **CA-12.** CUANDO Indep registra un gasto ENTONCES el sistema lo guarda en su contabilidad y no crea ningún `Expense` del local.
- **CA-13.** CUANDO Indep abre su resumen ENTONCES ve por día y por mes: servicios cobrados, ingresos, propinas, desglose por método, gastos y neto. Las cifras coinciden con la suma de sus cobros y gastos no anulados.
- **CA-14.** CUANDO Indep exporta ENTONCES recibe un CSV solo con sus cobros y gastos del rango elegido.

### Privacidad

- **CA-15.** CUANDO alguien del local mira el calendario, la agenda de un barbero o el inicio ENTONCES las citas de Indep aparecen solo como "Ocupado" con su hora de inicio y fin, sin cliente, teléfono, servicio, precio, notas ni id útil. En la lista de reservas, su búsqueda y la exportación **no aparecen** (diseño §3.5).
- **CA-16.** CUANDO alguien del local llama cualquier endpoint de la lista del diseño §3.5 ENTONCES no recibe datos privados. Los endpoints son:
  - `/api/admin/bookings/` y su exportación;
  - `/api/admin/my-agenda/?barber=<indep>` y `/api/admin/stats/barber/?barber=<indep>`;
  - `/api/admin/barbers/<indep>/stats/` y los conflictos de bloqueos;
  - `/api/admin/clients/`;
  - `/api/admin/stats/*` y `/api/admin/reports/monthly/`;
  - `/api/admin/audit/logs/` y `/api/admin/notifications/`.
- **CA-17.** CUANDO se envía cualquier correo a socios, a Frank o al buzón del local (aviso de reserva nueva, aviso de cancelación, alerta de servicios sin cerrar, recordatorio de cierre) ENTONCES no incluye citas ni datos de Indep.
- **CA-18.** CUANDO pasa cualquier evento del perfil independiente (cobro, anulación, gasto, cancelación de un cliente) ENTONCES **no** se escribe en el `AuditLog` del local. Queda en la bitácora privada de Indep.
- **CA-19.** CUANDO Camilo, `cristian.admin` u otro superadmin entran a `/django-admin/` ENTONCES no pueden ver citas de Indep, ni modelos de `apps/independientes`, ni cambiar la contraseña o los grupos de Indep o de soporte (diseño §3.6).
- **CA-20.** CUANDO alguien del local abre el modal de Barberos sobre el barbero de Indep ENTONCES no puede cambiar usuario, contraseña ni % de comisión, ni borrarlo. Solo puede ocultar o mostrar su ficha pública si P-D2c lo aprueba.
- **CA-21.** CUANDO soporte entra ENTONCES puede ver la caja, los gastos, el resumen y la bitácora de Indep, en una vista de solo lectura.
- **CA-22.** CUANDO alguien que no es soporte se renombra `soporte` o se agrega a un grupo ENTONCES no obtiene acceso a los datos privados.
- **CA-23.** CUANDO se corre la prueba automática de fugas (diseño §6) ENTONCES ninguna respuesta del panel, de la API, de la exportación, del correo ni de la bitácora vista por una cuenta del local contiene los marcadores puestos en los datos de Indep.

### Transición y seed

- **CA-24.** CUANDO se corre el comando de paso con `--desde F` sin `--apply` ENTONCES lista las citas futuras pendientes de cobro del `Barber` local de Cristian que pasarían al perfil independiente, sin cambiar nada.
- **CA-25.** CUANDO se corre con `--apply` ENTONCES:
  - mueve esas citas, y las franjas y bloqueos con fecha ≥ F, al `Barber` independiente;
  - pone `is_available=False` al `Barber` local;
  - no toca citas cobradas ni el historial anterior.
- **CA-26.** CUANDO corre `seed.py` ENTONCES no crea, desactiva ni modifica la cuenta, el perfil ni el `Barber` independiente. El correo de `cristian.admin` se fija por usuario y no por nombre. El horario dominical forzado no pisa el horario del independiente (P-D7).
- **CA-27.** CUANDO alguien intenta `merge_user_accounts` con la cuenta independiente ENTONCES el comando se niega con un mensaje claro.

### Regresión

- **CA-28.** CUANDO Camilo, Frank, los admins, los barberos normales o `cristian.admin` usan el panel ENTONCES todo lo del local funciona igual que antes.

## 8. Invariantes (no negociables)

- **I-1.** Ningún dato del perfil independiente crea ni modifica `Sale`, `Commission`, `Expense`, `BarberAdvance`, `BarberPayment`, `CashMovement`, `DailyClose`, `CashCut` ni `PartnerInvestment`.
- **I-2.** `Σ compute_outflows(source=X) == compute_cash_box()[f'{X}_out']`. Como I-1 se cumple, esto se cumple sin tocar `compute_outflows` ni `compute_cash_box`.
- **I-3.** La agenda es una sola: el motor de disponibilidad y la restricción única de `Booking` ven las citas de Indep. Por eso nadie puede quedar con dos citas a la misma hora.
- **I-4.** Nunca se borra el historial: ni el `Barber` local de Cristian, ni sus comisiones, ni su `Partner`, ni los cobros independientes (se anulan, no se borran).
- **I-5.** El acceso a datos privados se decide en **un solo lugar**: `puede_ver_privado(user, barber)`.

## 9. Fuera de alcance

- Precios y servicios propios de Indep en la web pública (fase 2, sujeta a P-D5).
- El ingreso del local por arriendo o porcentaje de Indep (spec aparte, si P-D5b dice que sí).
- Sellos, encuestas y reseñas para clientes de Indep (P-D6).
- Facturación electrónica o reportes tributarios.
- Privacidad a nivel de base de datos. Quien tenga acceso a Railway, a la consola o a los respaldos puede leerlo todo. Se pregunta en P-6.
- Varios barberos independientes con flujos distintos. El diseño sirve para cualquier `Barber` independiente, pero solo se prueba con Cristian.
- Rehacer el modelo de roles.

---

## 10. Preguntas para Juan y Cristian

### Primero, las decisiones

**P-D1. Cuenta aparte o perfil dentro del mismo login.**

- a. ¿Les sirve una **cuenta aparte**, con otro usuario y otra contraseña, para el perfil independiente?
- b. ¿Qué nombre de usuario quieren? Proponemos `cristian.independiente`.
- c. ¿Qué nombre se muestra al público? ¿"Cristian" o algo que lo distinga del local?

**P-D2. Transición.**

- a. ¿Desde qué **fecha F** sus citas nuevas son independientes?
- b. ¿Las citas ya agendadas con fecha ≥ F pasan al perfil independiente (propuesta) o se atienden y cobran por el local?
- c. ¿Su perfil de barbero del local queda **inactivo** desde F (propuesta), o va a seguir haciendo también trabajos del local con comisión? En ese caso habría que impedir que se le crucen citas entre los dos perfiles.
- d. ¿Los socios pueden ocultar su ficha pública, por ejemplo si deja de trabajar en el local, sin ver nada más?
- e. Sus fotos de la galería y sus reels, ¿pasan al perfil independiente (propuesta: sí, son su portafolio público) o se quedan con el perfil del local?

**P-D3.** ¿Están de acuerdo con que su contabilidad viva aparte (app propia) y nunca como ventas del local? Es la recomendación técnica.

**P-D4. Agenda compartida.**

- a. ¿El local ve solo "Ocupado" en sus horas (propuesta), o también el nombre del cliente o el servicio?
- b. Si un cliente de Cristian llega al mostrador o llama al local, ¿Frank puede agendarle, cancelarle o reagendarle a Cristian? Propuesta: no; solo Cristian.
- c. ¿Entra en "El primero libre" de la web? Propuesta: no; si entrara, el local le estaría pasando clientes suyos.

**P-D5. Servicios y relación con el local.**

- a. ¿Cobra los servicios del catálogo del local o tiene sus propios servicios y precios? Si son propios, ¿deben salir en la web?
- b. ¿Le paga algo al local (arriendo de silla, porcentaje, otro)? ¿Cuánto y cada cuánto? Si sí, el local lo registra como ingreso propio y solo ve ese monto.
- c. ¿Su horario está limitado al horario de apertura del local, por ejemplo los domingos de 2 a 7 p.m.?

**P-D6. Lo demás.**

- a. ¿Sus clientes acumulan **sellos** de la tarjeta del local? Propuesta: no.
- b. ¿Se les manda la **encuesta** de calificación? Propuesta: no, por ahora.
- c. Si usa **productos** del local, ¿los compra como una venta normal (propuesta), se le descuentan de algún modo o no aplica?

**P-D7. Seed.** ¿Hay algo del local que sí deba aplicarse a su perfil? Por ejemplo, los cierres del local (`BlockedDate`) sí aplican porque trabaja en el mismo sitio, y el horario dominical forzado no.

### Privacidad y soporte

**P-1.** ¿Quiénes son "soporte" hoy? ¿Solo las cuentas técnicas `soporte` y `soporte_tecnico` (Juan)?

**P-2.** Para que la privacidad sea real, Camilo y `cristian.admin` **dejarían de ser superusuarios de Django**. Seguirían siendo superadmins del panel, sin cambios allí, pero no podrían entrar a `/django-admin/` a ver citas ni a cambiar contraseñas. ¿Lo aceptan? Si no, la privacidad frente a ellos no se puede garantizar.

**P-3.** ¿Soporte solo **ve** los datos privados (propuesta), o también puede corregirlos?

**P-4.** ¿Cristian quiere poder entrar a sus datos independientes también desde su cuenta principal, con un "cambiar de perfil"? Propuesta: no. La cuenta principal es superadmin y se usa en el local, y separarlas es lo que protege los datos.

**P-5.** ¿Qué correo usa el perfil independiente para sus avisos de citas? ¿El mismo `cristiangome930@gmail.com`?

**P-6.** ¿Quién tiene acceso a Railway (base de datos, consola, respaldos)? Esa gente puede leer todo, incluidos los datos privados.

### Contabilidad independiente

**P-7.** ¿Qué métodos de pago usa: efectivo, transferencia, otro? ¿Necesita llevar el "efectivo en mano" o le basta el total por método?

**P-8.** Además de cobros, gastos, resúmenes y exportación, ¿necesita algo más? Por ejemplo metas, comparación con el mes anterior o propinas aparte.

### Riesgos actuales de `cristian.admin` (independientes de lo anterior; ver `design.md` §8)

**P-9.** El cobro de una cita de un superadmin se aprueba solo, y un superadmin puede darse vales, liquidarse, cambiarse el % y registrarse aportes. ¿Quieren una regla de "nadie maneja su propia plata"?

**P-10.** ¿Bloqueamos que el modal de Barberos cambie usuario o contraseña de cuentas de socios, y que borre barberos con historial? Recomendado.
