# 002 · Servicio de keratina (a consulta, solo Frank, bloquea 4 horas) — Requisitos

- **Estado:** Implementada en la rama `feat/keratina` (11-dic-2026, falta merge). Con el cambio de diseño P-5 (Juan, 11-dic-2026): Keratina es **a consulta, como Color**, y ya no se reserva en línea.
- **Fecha:** 2026-12-11
- **Origen:** WhatsApp del 11-dic-2026 entre Cristian (socio del local, también barbero) y Juan (desarrollador).
- **Preguntas respondidas:** todas. P-1 y P-2 (Cristian, 11-dic-2026, 8:15 p. m.; confirmado por Juan). P-7 en la spec 006. P-2b, P-3, P-4, P-5, P-6 y P-8 a P-11 (Juan, 11-dic-2026). Ver "Preguntas abiertas" al final.

> **Cómo leer este archivo después del cambio P-5.** El texto ~~tachado~~ es lo que pedía la versión anterior (keratina reservable en línea con "precio a definir"). Se deja para que se vea la historia. Lo que vale es el texto sin tachar.

## Contexto

Cristian escribió:

> "Vamos a poner un servicio de keratina en los servicios de Área 30 y el precio se le va a poner indefinido porque depende del estudio, parecido a un color. Y las horas son 4. O sea que ese servicio abarca 4 horas: que la persona que agende keratina, la página directamente lo bloquea a uno 4 horas."

Juan le mostró la lista actual de servicios y preguntó "¿Ese que dice color lo dejaría?". Esa noche (8:15 p. m.) Cristian escribió:

> "Solo en Color y en Keratina a Franco el 60 % para él. Y lo demás, planchado y corte, sí el 50 %. ¿Se puede hacer eso en el perfil de Franco? Él es el único que está haciendo color y keratina de los muchachos."

Juan lo confirmó: "la keratina va a ser para Frank, el 60 % para él, solamente para él". De ahí salen tres respuestas: **solo Frank hace keratina**, **Color se queda** y **también es solo de Frank**. El porcentaje del 60 % se diseña aparte, en la spec `006-comision-por-servicio`.

Hallazgo que condicionaba el diseño (verificado en el código, ver `design.md` §1):
**hoy "a consulta" quiere decir "no se reserva en línea"**. Color se guarda con `price=0` y `requires_consultation=True`. La página abre WhatsApp en vez de reservar, y el servidor rechaza la reserva con un 400. ~~Cristian pide para keratina lo contrario: que se agende en la página y que esta le bloquee 4 horas al barbero. Por eso keratina no puede copiar a Color. Hace falta un tipo de servicio que hoy no existe: reservable en línea, con precio a definir en el local.~~

**Decisión P-5 (Juan, 11-dic-2026):** keratina **sí copia a Color**. En la web abre WhatsApp. Frank o el operativo la agendan después en el panel desde "Servicio manual", con día, hora y precio (mano de obra + materiales), y esa cita le bloquea 4 horas a Frank. No hace falta un tipo de servicio nuevo.

## Objetivo

~~Que el cliente pueda reservar keratina en `/reservar/` como cualquier otro servicio, sin ver un precio inventado ni "$0". […] El precio se escribe al cobrar […].~~

Que keratina aparezca en la web como servicio **a consulta** (WhatsApp, nunca "$0"). Que solo Frank la pueda tener y que se agende desde "Servicio manual" con su precio. Que la cita ocupe 4 horas reales de Frank en todos los caminos (agenda, cruces, reagendar, editar la cita) y termine antes del cierre. La comisión, la tarjeta de sellos y las estadísticas tienen que salir bien, y el servicio no puede desaparecer en el siguiente despliegue.

## Historias de usuario

- **HU-1 (cliente):** ~~como cliente quiero ver "Keratina" en `/reservar/` y en `/services/` con "4 h" y "Precio según valoración", y reservarla en línea, para no tener que escribir por WhatsApp.~~ Como cliente quiero ver "Keratina" en `/reservar/` y en `/services/` y, al tocarla, escribirle al local por WhatsApp con un mensaje que ya diga "Keratina", para coordinar precio y fecha.
- **HU-2 (Frank):** como el único barbero que hace keratina quiero que, cuando se agende una, se me bloqueen las 4 horas completas y mi agenda muestre un bloque de 4 horas, para que nadie me agende encima.
- **HU-3 (caja):** ~~como quien cobra quiero escribir el precio acordado al cobrar la keratina […].~~ Como Frank o el operativo quiero escribir el precio de la keratina (mano de obra + materiales) al agendarla en "Servicio manual", como hoy con Color, para que la venta, la comisión y los sellos salgan con el valor real.
- **HU-4 (socios):** como socio quiero que keratina siga activa después de cada despliegue y que keratina y Color **solo se le asignen a Frank**, por cualquier camino.
- **HU-5 (personal):** ~~como personal del panel quiero registrar una keratina presencial (walk-in) o desde "Servicio manual" con la misma duración de 4 horas […].~~ Como personal del panel quiero agendar una keratina desde "Servicio manual" con 4 horas fijas, que el walk-in me indique que se agenda por ahí, y que el sistema no me deje ponérsela a otro barbero por error.

## Criterios de aceptación

Catálogo
1. CUANDO la aplicación arranca (`seed.py`) ENTONCES existe un servicio activo "Keratina" (slug `keratina`) con `duration_minutes=240`, `requires_consultation=True`, `price=0` y `ends_before_close=True`. CUANDO la aplicación arranca otra vez ENTONCES sigue activo y conserva el precio que tenga guardado. ~~(Antes: `requires_consultation=False` y la marca nueva de precio a definir activa.)~~
2. CUANDO alguien crea un servicio desde Configuración (`/admin-panel/settings/`) ENTONCES el panel le advierte que solo se conservan los servicios de la lista oficial (P-11: se mantiene la regla).
3. CUANDO se consulta `/api/servicios-nativos/` ENTONCES Keratina trae `requires_consultation: true`, `duration_minutes: 240` y `exclusive_barber_id` igual al id de Frank (también Color). `/api/services/` trae `is_official` para que Configuración marque lo que se desactiva en el próximo despliegue. ~~(Antes: cada servicio traía `price_to_define`.)~~
3a. CUANDO la aplicación arranca y Keratina o Color no tienen barbero exclusivo ENTONCES el sistema les asigna a Frank. CUANDO ya tienen uno ENTONCES no lo cambia. CUANDO no encuentra a Frank ENTONCES no falla y deja el campo como está.
3b. *(nuevo)* CUANDO se despliega ENTONCES Frank tiene su excepción de comisión del 60 % en Keratina (spec 006), creada **una sola vez** por la migración `services 0010`. CUANDO un socio la cambia o la quita ENTONCES ningún arranque la vuelve a crear ni la pisa.

Sitio público
4. CUANDO el cliente ve la lista de servicios en `/reservar/` ENTONCES keratina sale como servicio a consulta ("A consulta / WhatsApp", nunca "$0"), en crema neutro (P-9). CUANDO la elige ENTONCES se abre WhatsApp con un mensaje que nombra "Keratina". ~~(Antes: "Según valoración" y "4 h", sin WhatsApp; la página avanzaba a día y hora.)~~
5. ~~CUANDO el cliente reserva keratina ENTONCES el resumen y "¡Listo!" muestran "Se define en el local" y el calendario crea un evento de 4 horas.~~ **No aplica (P-5):** keratina no se reserva en línea.
6. CUANDO el cliente ve `/services/` ENTONCES la tarjeta de keratina dice "A consulta" y "Según el trabajo", va en crema neutro y su botón abre WhatsApp con un mensaje que nombra "Keratina". ~~(Antes: "Según valoración" y botón a `/reservar/?servicio=<id>`.)~~
7. ~~CUANDO el cliente abre "Tu reserva" de una keratina aún sin cobrar ENTONCES "Valor" dice "Se define en el local".~~ **No aplica (P-5):** la cita se crea desde "Servicio manual" ya con su precio.

Horario y cruces
8. CUANDO se agenda o se mueve una keratina un día de lunes a sábado (Servicio manual, reagendar, editar la cita) ENTONCES tiene que terminar antes del cierre de ese día. Ejemplo con el horario por defecto: martes de 10:00 a 20:00 → último inicio a las 16:00; sábado de 9:00 a 21:00 → último inicio a las 17:00. Si no, el servidor responde 409 con "Keratina dura 4 h y tiene que terminar antes del cierre (… p. m. el dd/mm/aaaa). La última hora de inicio ese día es … p. m." (La disponibilidad pública también lo respeta, aunque la web ya no ofrece horas de keratina.)
9. CUANDO es domingo o festivo (cierre 7:00 p. m.) ENTONCES keratina tiene que terminar a las 7:00 p. m.: el último inicio es a las **3:00 p. m.** (P-3). Los demás servicios siguen con la "última cita" de las 6:30 p. m.
10. CUANDO un barbero tiene una keratina de 11:00 a 15:00 ENTONCES ninguna otra cita activa suya, por ningún camino (web, walk-in, reagendar, servicio manual, editar la cita), puede cruzarse con esa franja.
11. CUANDO Frank tiene una keratina ENTONCES ocupa 240 minutos, no 120, en la disponibilidad, en los cruces y en la agenda. Sus demás servicios siguen ocupando 2 horas (`max(120, …)`). `seed.py` solo sube a 120 las citas de Frank más cortas: no recorta una keratina.
12. ~~CUANDO el cliente elige "El primero libre" para keratina ENTONCES el servidor solo considera a Frank […].~~ **No aplica a keratina (P-5):** la web y el walk-in rechazan los servicios a consulta antes de elegir barbero. "El primero libre" sigue considerando solo al exclusivo en los servicios exclusivos que sí se reservan en línea (Dama).
13. CUANDO se intenta agendar keratina o Color con otro barbero, por cualquier camino, ENTONCES el servidor responde 400 con "El servicio Keratina solo lo hace Franko." (el nombre sale de `display_name`). ~~(Antes: "Keratina solo la hace Franko", y `/reservar/` mostraba solo a Frank al elegir keratina.)~~ En la web, keratina responde antes con el 400 de "a consulta".
13a. CUANDO se abre el walk-in ENTONCES la lista no muestra los servicios exclusivos de otro barbero que el elegido (o que el propio, si entra un barbero). Keratina y Color salen desactivadas como "a consulta (Servicio manual)", con un aviso que dice que se agendan desde "Servicio manual" (el enlace sale para el operativo y los socios). Si igual llega la petición, el servidor responde 400.
13b. CUANDO alguien registra un "Servicio manual" llamado Keratina o Color para otro barbero ENTONCES el servidor responde 400 con el mismo mensaje, y el formulario lo avisa en rojo antes de guardar.
13c. CUANDO un operativo o socio edita una cita (`PATCH`) y le cambia el barbero a una keratina o una cita de Color, o le cambia el servicio a keratina o Color con un barbero que no es Frank, ENTONCES el servidor responde 400 y no guarda el cambio.
13d. *(nuevo, P-4)* CUANDO se agenda una keratina en "Servicio manual" ENTONCES la cita dura 240 minutos aunque el formulario diga otra cosa. El formulario fija la duración en 240 (Color en 120) y no deja cambiarla mientras el servicio sea ese.
13e. *(nuevo, T4.6)* CUANDO en "Servicio manual" se escribe "Keratina" y existe además una "Keratina" vieja inactiva ENTONCES se usa la oficial activa.

Panel
14. CUANDO la agenda del barbero muestra una keratina ENTONCES la pinta como un bloque de 4 horas. ~~En vez de "Ganas ~$0" dice "Precio por definir".~~ **El texto no aplica (P-5):** la cita ya trae su precio desde "Servicio manual".
15. ~~CUANDO se registra una keratina presencial (walk-in) ENTONCES la lista dice "Keratina — precio a definir" y la cita queda de 240 minutos.~~ **No aplica (P-5):** reemplazado por el criterio 13a.
16. ~~CUANDO se cobra una keratina con precio 0 ENTONCES el modal de cobro pide "Precio acordado" […].~~ **No aplica (P-5):** el precio se escribe en "Servicio manual" (mano de obra + materiales), como Color.
17. ~~CUANDO cobra un barbero sin rol de admin ENTONCES puede escribir el precio acordado y la venta queda pendiente de aprobación.~~ **No aplica (P-5).**
18. ~~CUANDO se cobra un servicio de precio fijo ENTONCES el campo "Precio acordado" no aparece […].~~ **No aplica (P-5):** el cobro no cambia.
19. CUANDO una keratina se cobra por un valor de al menos `min_service_price` y la venta queda aprobada ENTONCES suma sello en la tarjeta de sellos (P-8: regla actual).

Avisos automáticos
20. CUANDO faltan unas 2 horas para una keratina ENTONCES sale el recordatorio de siempre. CUANDO la keratina no se cierra ENTONCES la alerta "servicio sin cerrar" se cuenta desde la hora real de fin (inicio + 4 h) más el margen. (Sin cambios de código: los dos usan la duración guardada.)

Sin regresiones
21. CUANDO se reserva un servicio de precio fijo ENTONCES todo funciona igual que hoy (precio, duración, regla de las 6:30 p. m. en domingo, 2 h de Frank).
22. Color se queda como está (a consulta por WhatsApp, sin reserva en línea, 120 minutos, en verde). Lo único que cambia es que queda exclusivo de Frank (criterios 3a, 13a, 13b y 13c). P-2b respondida: sigue a consulta.

## Fuera de alcance

- Precio "desde $X" o rangos de precio: P-5 los descarta (keratina es a consulta).
- Anticipo o depósito para reservar keratina.
- Descontar del inventario el producto de keratina (`ServiceInventoryItem`): se puede configurar después con lo que ya existe.
- Cambiar el paso de 30 minutos de las horas ofrecidas.
- Poner keratina en las tarjetas destacadas del inicio (hoy salen solo Silver, Gold y Diamond).
- Reglas especiales de cancelación o confirmación por WhatsApp (P-10: sin cambios).
- Abrir otra sede.
- El porcentaje de comisión de Frank en Keratina y Color (60 %): va en la spec `006-comision-por-servicio`. Aquí solo se crea, una vez, la excepción de Keratina que la migración de 006 no alcanzaba a crear (criterio 3b).
- Una pantalla para elegir el barbero exclusivo de un servicio: lo fija el código (criterio 3a).

## Preguntas abiertas para Cristian / Juan

- ~~**P-1 · ¿Quién hace keratina?**~~ **RESPONDIDA** (Cristian, 11-dic-2026, confirmado por Juan): **solo Frank.** Basta con el "barbero exclusivo" que ya existe, más cerrar los caminos que hoy no lo revisan (`design.md` §D).
- ~~**P-2 · ¿Se deja Color?**~~ **RESPONDIDA** (Cristian, 11-dic-2026, confirmado por Juan): **Color se queda y también es solo de Frank.**
- ~~**P-2b · ¿Color pasa a reservarse en línea como keratina?**~~ **RESPONDIDA** (Juan, 11-dic-2026): **no.** Color sigue a consulta (WhatsApp), 120 minutos. Lo único que cambia es que es exclusivo de Frank.
- ~~**P-3 · Domingos y festivos.**~~ **RESPONDIDA** (Juan, 11-dic-2026): keratina tiene que **terminar antes del cierre**. Domingo y festivo (cierre 7:00 p. m.) → último inicio 3:00 p. m. Entre semana tampoco puede terminar después del cierre de ese día. Los demás servicios siguen con la regla de las 6:30 p. m. Se guarda como `Service.ends_before_close`.
- ~~**P-4 · ¿Las 4 horas son fijas?**~~ **RESPONDIDA** (Juan, 11-dic-2026): **fijas.** En "Servicio manual" el servidor usa 240 minutos para keratina sin importar el formulario, y el formulario fija 240 (Color 120).
- ~~**P-5 · ¿Qué ve el cliente como precio?**~~ **RESPONDIDA, cambia el diseño** (Juan, 11-dic-2026): **keratina funciona como Color.** En la web abre WhatsApp (`requires_consultation=True`, `price=0`, 240 minutos, slug `keratina`). Frank o el operativo la agendan en "Servicio manual" con día, hora y precio (mano de obra + materiales); bloquea 4 horas de Frank y nadie más la puede tener. Se descartan el campo `price_to_define` y todo lo que colgaba de él (reserva en línea de keratina, textos "Según valoración" / "Se define en el local", "Precio acordado" en el cobro, `CobroPrecioADefinirTests`).
- ~~**P-6 · ¿Cuándo se hace el estudio (la valoración)?**~~ **RESPONDIDA** (Juan, 11-dic-2026): **sin cambio en el sistema.** Se coordina por WhatsApp antes de agendar.
- ~~**P-7 · Comisión**~~ **RESPONDIDA en la spec 006** (Juan, 11-dic-2026): en Color y Keratina, Frank cobra el 60 % **sobre todo lo cobrado**; los materiales no bajan su base. Ver `.specs/006-comision-por-servicio/`.
- ~~**P-8 · ¿La keratina suma sello?**~~ **RESPONDIDA** (Juan, 11-dic-2026): **regla actual.** Suma sello si la venta aprobada es de al menos el mínimo ($30.000 por defecto).
- ~~**P-9 · Nombre, descripción y color en la web.**~~ **RESPONDIDA** (Juan, 11-dic-2026): se llama **"Keratina"** y va en **crema neutro**, como cejas y barba, aunque sea a consulta. Color sigue en verde. La descripción la propuso el desarrollador y se puede cambiar en `apps/services/catalog.py`.
- ~~**P-10 · No-shows.**~~ **RESPONDIDA** (Juan, 11-dic-2026): **sin cambio en el sistema.** Como keratina se agenda desde el panel después de hablar con el cliente, no hay reservas en línea sin confirmar.
- ~~**P-11 · Servicios creados desde el panel.**~~ **RESPONDIDA** (Juan, 11-dic-2026): **se mantiene "solo la lista oficial"** en cada despliegue, con un aviso en Configuración.
