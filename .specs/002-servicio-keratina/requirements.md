# 002 · Servicio de keratina (precio a definir, bloquea 4 horas) — Requisitos

- **Estado:** Borrador
- **Fecha:** 2026-12-11
- **Origen:** WhatsApp del 11-dic-2026 entre Cristian (socio del local, también barbero) y Juan (desarrollador).

## Contexto

Cristian escribió:

> "Vamos a poner un servicio de keratina en los servicios de Área 30 y el precio se le va a poner indefinido porque depende del estudio, parecido a un color. Y las horas son 4. O sea que ese servicio abarca 4 horas: que la persona que agende keratina, la página directamente lo bloquea a uno 4 horas."

Juan le mostró la lista actual de servicios y preguntó "¿Ese que dice color lo dejaría?". **Cristian no respondió** (queda en preguntas abiertas).

Hallazgo que condiciona todo el diseño (verificado en el código, ver `design.md` §1):
**hoy "a consulta" quiere decir "no se reserva en línea"**. Color se guarda con `price=0` y `requires_consultation=True`. La página abre WhatsApp en vez de reservar, y el servidor rechaza la reserva con un 400. Cristian pide para keratina lo contrario: que **se agende en la página** y que esta **le bloquee 4 horas** al barbero. Por eso keratina no puede copiar a Color. Hace falta un tipo de servicio que hoy no existe: **reservable en línea, con precio a definir en el local**.

## Objetivo

Que el cliente pueda reservar keratina en `/reservar/` como cualquier otro servicio, sin ver un precio inventado ni "$0". La cita tiene que ocupar 4 horas reales del barbero en todos los caminos: web, walk-in, reagendar, agenda y "El primero libre". El precio se escribe al cobrar, y la comisión, la tarjeta de sellos y las estadísticas salen bien. Además, el servicio no puede desaparecer en el siguiente despliegue.

## Historias de usuario

- **HU-1 (cliente):** como cliente quiero ver "Keratina" en `/reservar/` y en `/services/` con "4 h" y "Precio según valoración", y reservarla en línea, para no tener que escribir por WhatsApp.
- **HU-2 (barbero):** como barbero que hace keratina quiero que, cuando alguien la reserve, la página me bloquee las 4 horas completas y mi agenda muestre un bloque de 4 horas, para que nadie me agende encima.
- **HU-3 (caja):** como quien cobra (el barbero, el operativo o un socio) quiero escribir el precio acordado al cobrar la keratina, para que la venta, la comisión y los sellos salgan con el valor real.
- **HU-4 (socios):** como socio quiero que keratina siga activa después de cada despliegue y que solo la reciban los barberos que la hacen.
- **HU-5 (personal):** como personal del panel quiero registrar una keratina presencial (walk-in) o desde "Servicio manual" con la misma duración de 4 horas.

## Criterios de aceptación

Catálogo
1. CUANDO la aplicación arranca (`seed.py`) ENTONCES existe un servicio activo "Keratina" (slug `keratina`) con `duration_minutes=240`, `requires_consultation=False` y la marca nueva de precio a definir activa. CUANDO la aplicación arranca otra vez ENTONCES sigue activo y conserva el precio que tenga guardado.
2. CUANDO alguien crea un servicio desde Configuración (`/admin-panel/settings/`) ENTONCES el panel le advierte que solo se conservan los servicios de la lista oficial (o el servicio se conserva, si se decide cambiar esa regla; ver P-11).
3. CUANDO se consulta `/api/servicios-nativos/` o `/api/services/` ENTONCES cada servicio trae la marca de precio a definir (`price_to_define`) y, si aplica, quién lo puede hacer.

Sitio público
4. CUANDO el cliente ve la lista de servicios en `/reservar/` ENTONCES keratina muestra "Según valoración" (nunca "$0") y "4 h". CUANDO la elige ENTONCES **no** se abre WhatsApp y la página avanza a día y hora.
5. CUANDO el cliente reserva keratina ENTONCES el resumen y la pantalla de "¡Listo!" muestran el precio como "Se define en el local", y "Agregar a mi calendario" crea un evento de 4 horas con la duración que devuelve el servidor.
6. CUANDO el cliente ve `/services/` ENTONCES la tarjeta de keratina dice "Según valoración" y su botón lleva a `/reservar/?servicio=<id>`, no a WhatsApp.
7. CUANDO el cliente abre "Tu reserva" (`/reserva/<token>/`) de una keratina aún sin cobrar ENTONCES "Valor" dice "Se define en el local", no "$0".

Horario y cruces
8. CUANDO se pide la disponibilidad de keratina para un barbero un día de lunes a sábado ENTONCES solo se ofrecen inicios en los que caben 240 minutos libres antes del cierre. Ejemplo con el horario por defecto: martes de 10:00 a 20:00 → último inicio a las 16:00; sábado de 9:00 a 21:00 → último inicio a las 17:00.
9. CUANDO es domingo o festivo (cierre 7:00 p.m., "última cita" 6:30 p.m.) ENTONCES keratina se trata según la decisión P-3. Propuesta: debe terminar antes del cierre, así que el último inicio es a las 3:00 p.m. Los demás servicios siguen con la regla de las 6:30 p.m.
10. CUANDO un barbero tiene una keratina de 11:00 a 15:00 ENTONCES ninguna otra cita activa suya, por ningún camino (web, walk-in, reagendar, servicio manual, editar la cita), puede cruzarse con esa franja.
11. CUANDO la keratina la hace Frank ENTONCES ocupa 240 minutos, no 120. Sus demás servicios siguen ocupando 2 horas.
12. CUANDO el cliente elige "El primero libre" para keratina ENTONCES el servidor solo asigna entre los barberos habilitados para keratina (P-1) que estén libres las 4 horas. Si ninguno lo está, responde "No hay barberos disponibles…".
13. CUANDO se intenta reservar keratina con un barbero no habilitado ENTONCES el servidor responde 400 con un mensaje claro, y la página ni siquiera lo ofrece.

Panel
14. CUANDO la agenda del barbero muestra una keratina ENTONCES la pinta como un bloque de 4 horas. En vez de "Ganas ~$0" dice "Precio por definir".
15. CUANDO se registra una keratina presencial (walk-in) ENTONCES la lista dice "Keratina — precio a definir" y la cita queda de 240 minutos.
16. CUANDO se cobra una keratina con precio 0 ENTONCES el modal de cobro pide "Precio acordado" como campo obligatorio (> 0). El servidor guarda ese valor como `Sale.base_price`, la comisión se calcula sobre él y `Booking.price` queda igual al precio final. Si el campo falta, el servidor responde 400 con "Escribe el precio acordado de la keratina".
17. CUANDO cobra un barbero sin rol de admin ENTONCES puede escribir el precio acordado y la venta queda **pendiente de aprobación**, como hoy.
18. CUANDO se cobra un servicio de precio fijo ENTONCES el campo "Precio acordado" no aparece y el servidor ignora cualquier `service_price` que llegue: el precio de lista no se cambia desde el cobro.
19. CUANDO una keratina se cobra por un valor de al menos `min_service_price` y la venta queda aprobada ENTONCES suma sello en la tarjeta de sellos (salvo que P-8 diga lo contrario).

Avisos automáticos
20. CUANDO faltan unas 2 horas para una keratina ENTONCES sale el recordatorio de siempre. CUANDO la keratina no se cierra ENTONCES la alerta "servicio sin cerrar" se cuenta desde la hora real de fin (inicio + 4 h) más el margen.

Sin regresiones
21. CUANDO se reserva un servicio de precio fijo ENTONCES todo funciona igual que hoy (precio, duración, regla de las 6:30 p.m. en domingo, 2 h de Frank).
22. Color no cambia mientras no haya respuesta a P-2.

## Fuera de alcance

- Precio "desde $X" o rangos de precio (salvo que P-5 lo pida).
- Anticipo o depósito para reservar keratina.
- Descontar del inventario el producto de keratina (`ServiceInventoryItem`): se puede configurar después con lo que ya existe.
- Cambiar el paso de 30 minutos de las horas ofrecidas.
- Poner keratina en las tarjetas destacadas del inicio (hoy salen solo Silver, Gold y Diamond).
- Reglas especiales de cancelación o confirmación por WhatsApp (ver P-10).
- Abrir otra sede.

## Preguntas abiertas para Cristian / Juan

- **P-1 · ¿Quién hace keratina?** ¿Todos los barberos, solo Cristian, solo Frank o varios? Si es uno solo, basta con el "barbero exclusivo" que ya existe. Si son varios, hay que habilitarlos uno por uno (ver `design.md` §D). Sin esta respuesta, "El primero libre" le puede asignar una keratina a alguien que no la hace.
- **P-2 · ¿Se deja Color?** (la pregunta de Juan quedó sin respuesta). Opciones: (a) se queda como está, a consulta por WhatsApp y sin reserva en línea; (b) pasa a funcionar como keratina, reservable con precio a definir (¿y con qué duración?); (c) se quita.
- **P-3 · Domingos y festivos:** hoy la última cita es a las 6:30 p.m. y el servicio puede terminar después del cierre. ¿Una keratina puede empezar a las 6:30 p.m. y terminar a las 10:30 p.m.? Propuesta: no, tiene que terminar a las 7:00 p.m., así que el último inicio es a las 3:00 p.m.
- **P-4 · ¿Las 4 horas son fijas** para todos, Frank incluido, o cambian según el largo del cabello?
- **P-5 · ¿Qué ve el cliente como precio?** Solo "Según valoración" o un "Desde $X".
- **P-6 · ¿Cuándo se hace el estudio (la valoración)?** ¿Al llegar, dentro de las 4 horas, o en una cita previa o por WhatsApp antes de reservar?
- **P-7 · Comisión:** ¿se calcula sobre todo lo cobrado o primero se descuenta el producto, como ya se hace con Frank (materiales + mano de obra)? Hoy esa opción del cobro solo aparece para Frank.
- **P-8 · ¿La keratina suma sello** en la tarjeta de sellos? Con la regla actual sí suma, si se cobra desde $30.000.
- **P-9 · Nombre, descripción y color en la web.** ¿Se llama "Keratina" o de otra forma? ¿Qué texto lleva? ¿Va en el color neutro (como cejas y barba) o en verde (como los servicios a consulta)?
- **P-10 · No-shows:** una keratina reservada a la que nadie llega le cuesta 4 horas al barbero. ¿Hay que confirmarla por WhatsApp antes o basta con la reserva?
- **P-11 · Servicios creados desde el panel:** hoy cualquier servicio que se cree en Configuración se desactiva en el siguiente despliegue (verificado). ¿Se mantiene la regla "solo la lista oficial" o se permite que los socios agreguen servicios desde el panel?
