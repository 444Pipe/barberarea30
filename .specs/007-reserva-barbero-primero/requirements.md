# 007 · Reserva con el barbero primero, servicios por barbero y "Consulta" por WhatsApp — Requisitos

- **Estado:** **Desplegada** (21-dic-2026), después de que Juan la revisó en local y en su celular. Incluye la optimización móvil (fotos en miniatura, sin Tailwind del CDN: 15,4 MB → 0,3 MB). 387 pruebas en verde (`test apps`). Datos de producción revisados antes de subir: ningún barbero tenía "servicios que presta"; la presentación "Freestyle" de Saban se reemplaza por su texto. Pendiente de Cristian: abrir horarios en su agenda (si no, sale de último con "Sin horarios esta semana") y su presentación (P-5).
- **Fecha:** 2026-12-21
- **Origen:** audios y mensajes de Cristian (socio) del 18-dic-2026, resumidos por Gemini y revisados por Juan el 20-dic-2026. Decisiones de Juan del 21-dic-2026: el problema de Cristian "pasa por el algoritmo a la hora de mostrar"; barberos primero, luego servicios; todos los barberos visibles, ordenados por agenda libre más próxima y menos citas; **cejas y barba para todos**; Hidratación y Peinado de Franko como servicios con **"Consulta" que lleva a WhatsApp**.
- **Código de referencia:** `HEAD` `d0c5380` (= `origin/main`, lo que corre en producción el 21-dic-2026).

## Contexto

Cristian, 18-dic-2026:

> "Me parece muy raro que después de que me dejaras la agenda así en otro lado nadie se ha agendado y ya hace más de 3 días [...] sí aparezco, pero aparezco de últimas y supongo que el cliente no corre la pantalla y por eso no me ven. De primerazo se ve Franco y Santiago. Y pues por eso también es la idea de que aparezca primero los barberos, presentación de cada barbero y después el servicio de cada barbero."

> "Que cada barbero, como somos cinco, aparezcamos los cinco en 'Reserva tu cita' apenas pase de esa página a la otra. Y debajo de cada barbero poner la presentación [...] a Santiago y a Sebastián [...] 'Barbero profesional, me especializo en cortes básicos'."

> "A Santiago y a Sebastián le pones en los servicios los mismos que están ya ahí para todos en general, solo que [...] no le pones keratina, ni le pones color [...] lo que es corte, walk-in, los de 30.000, los de 40, 45, los de 60, 75, pero lo de hombre nomás. Lo de Franco sí le pones lo demás, lo de mujer, cabello de dama y todo eso."

> Sobre Franko: "sacar lo de ahí [de su presentación] y ponerlo como servicios y manejar precios".

Diagnóstico del 20-dic-2026 (detalle en `design.md` §1). Nadie reserva con Cristian por **tres causas que se suman**:

1. **"El primero libre" viene marcado por defecto** (`static/js/reserva.js:50`, `S.barber = 'any'`) y **nunca asigna al perfil independiente** de Cristian (spec 005, P-D4c): `apps/bookings/views.py:199` usa `Barber.objects.locales()`. El cliente que no toca nada nunca cae con él.
2. **Su tarjeta queda de última en una fila que se desliza de lado** en el celular (`templates/public/reservar.html:90-93`, `static/css/reserva.css:137`), en el orden fijo `display_order, id` (`apps/barbers/views.py:450`). Además el barbero se elige en el paso 2, después del servicio, y está marcado "Opcional".
3. **Su perfil independiente está en "horario a elección"** (`only_custom_hours=True`, `apps/independientes/management/commands/crear_perfil_independiente.py:120`): si él no abre franjas, `Barber.day_window` devuelve `None` todos los días (`apps/barbers/models.py:205-207`) y la web no le ofrece ninguna hora.

## Objetivo

Que en `/reservar/` el cliente **vea primero a los cinco barberos**, con foto, nombre, presentación y su próxima hora libre, en un orden que reparta las reservas. Después, que vea **solo los servicios de ese barbero** y al final el día, la hora y sus datos. Que cada barbero tenga configurada desde el panel la lista de servicios que presta, y que esa lista se respete en todos los caminos que crean citas. Que Hidratación y Peinado para eventos existan como servicios de Franko a consulta por WhatsApp.

## Actores y roles

| Rol | Qué hace en esta spec |
| --- | --- |
| Cliente (web pública) | Elige barbero → servicio → día y hora → datos. Ve "Consulta" en los servicios a consulta y lo lleva a WhatsApp |
| Socio (`superadmin`) y admin | Marcan en Barberos → modal la sección "Servicios que presta" y editan la presentación (bio) |
| Operativo (Frank) | Ve la lista; no la cambia (igual que el resto de la ficha) |
| Barbero | Ve en "Mi agenda" el aviso si no tiene horas libres en 7 días |
| Cristian independiente / soporte | Abren franjas o pasan su perfil a horario fijo (tarea operativa); soporte también ve el aviso en Barberos |

## Historias de usuario

- **HU-1 (cliente):** como cliente quiero ver de una vez a todos los barberos con su presentación, para elegir con quién me corto.
- **HU-2 (cliente):** como cliente quiero ver cuándo es la próxima hora libre de cada barbero, para no perder tiempo con quien no tiene cupo.
- **HU-3 (Cristian):** como barbero con poca agenda quiero no quedar siempre de último, para que me reserven.
- **HU-4 (cliente):** como cliente quiero ver solo los servicios que hace el barbero que elegí.
- **HU-5 (socio):** como socio quiero marcar qué servicios presta cada barbero desde su ficha, sin tocar código.
- **HU-6 (cliente):** como cliente quiero consultar Hidratación o Peinado para eventos por WhatsApp, con el mensaje ya escrito.
- **HU-7 (barbero):** como barbero quiero que el panel me avise si los clientes no me pueden reservar en la próxima semana.

## Criterios de aceptación

Flujo y orden de los pasos
1. CUANDO un cliente abre `/reservar/` ENTONCES el primer paso es **"Barbero"** y los siguientes son "Servicio", "Día y hora" y "Tus datos", en ese orden. El indicador de avance (`#rsv-prog`) muestra los cuatro.
2. CUANDO carga el paso "Barbero" ENTONCES aparecen **todos** los barberos con `is_available=True`, incluido el perfil independiente de Cristian. Ninguno queda oculto por el orden, por no tener horas ni por estar en "horario a elección".
3. CUANDO se ve la página en un celular (320–480 px) ENTONCES las tarjetas van **una debajo de otra**, con scroll vertical normal, sin fila deslizable de lado ni aviso "Desliza". De 640 px en adelante van en rejilla de 2 columnas, y de 1024 px en adelante en 3.
4. CUANDO se pinta una tarjeta ENTONCES muestra foto (o inicial), nombre, la presentación (`Barber.bio`) y la próxima hora libre ("Hoy 3:00 p. m.", "Mañana 10:00 a. m.", "Mié 24 dic · 10:00 a. m."). Una presentación de más de 3 líneas se recorta con "Ver más", que la despliega sin romper la alineación de las demás tarjetas. Toda la tarjeta es un botón de al menos 44 px de alto.
5. CUANDO un barbero no tiene ninguna hora libre en los próximos 14 días ENTONCES su tarjeta va al final, se ve apagada pero **sigue visible y se puede elegir**, y dice "Sin horarios esta semana".
6. CUANDO el cliente elige un barbero ENTONCES el paso "Barbero" se pliega en un resumen ("Franko · Cambiar"), se abre "Servicio" y la página baja hasta él.
7. CUANDO llega `?barbero=<id|nombre>` ENTONCES ese barbero viene elegido y se abre el paso "Servicio". CUANDO llega `?servicio=<id|slug>` (o el `#slug` viejo) ENTONCES el servicio queda preseleccionado y el paso "Barbero" muestra **solo** a los barberos que lo prestan, más "El primero libre". Con los dos parámetros se abre directo "Día y hora". Los enlaces que hoy funcionan siguen funcionando.
8. CUANDO el cliente toca "¿Lo de siempre?" ENTONCES se restauran el barbero y el servicio guardados, si ese barbero todavía presta ese servicio. Si no, solo el barbero.

Orden de los barberos
9. CUANDO se calcula el orden ENTONCES se aplica, en este orden:
   1. **día de la próxima hora libre**, el más pronto primero;
   2. **menos citas activas** (`pending` o `confirmed`) entre hoy y los próximos 6 días;
   3. **hora de la próxima hora libre**, la más temprana primero;
   4. **rotación diaria**: un desempate que cambia cada día y es igual para todos los clientes ese día.

   Los barberos sin hora libre en 14 días van al final, entre ellos por la rotación diaria.
10. CUANDO dos barberos empatan en todo menos la rotación ENTONCES el orden entre ellos cambia de un día a otro. Ningún barbero queda siempre de último por su nombre, su `id` o su `display_order`.
11. CUANDO se piden dos veces el mismo minuto los barberos para la reserva ENTONCES la respuesta es la misma (determinista). La caché, si se usa, no dura más de 60 segundos.
12. CUANDO responde el endpoint público del orden ENTONCES **no** expone cuántas citas tiene cada barbero: solo el orden, la próxima hora libre y los servicios que presta.

"El primero libre"
13. CUANDO carga la página ENTONCES "El primero libre" **no viene preseleccionado**. Aparece como una opción pequeña debajo de las tarjetas ("¿Te da igual? El primero libre").
14. CUANDO el cliente elige "El primero libre" ENTONCES el paso "Servicio" muestra los servicios que presta al menos un barbero del local, y el servidor asigna como hoy: el barbero libre con menos citas ese día (`apps/bookings/views.py:204-218`), ahora además **solo entre los que prestan ese servicio**. El perfil independiente sigue sin entrar (spec 005, P-D4c), salvo que Juan responda otra cosa en P-3.

Servicios por barbero
15. CUANDO un socio o un admin edita a un barbero ENTONCES ve la sección **"Servicios que presta"** con una casilla por cada servicio activo, agrupados en "Hombre", "Dama" y "A consulta", y el texto "Si no marcas ninguno, presta todos los servicios". Al guardar, la lista queda en `Barber.specialties` y la bitácora registra quién la cambió y qué servicios entraron y salieron.
16. CUANDO un barbero **no tiene ningún servicio marcado** ENTONCES presta todos los servicios activos, menos los exclusivos de otro barbero.
17. CUANDO un barbero tiene servicios marcados ENTONCES la web pública, el endpoint del orden, "El primero libre", el walk-in, el "Servicio manual" y la edición de la cita (`PATCH`) solo le dejan **los servicios marcados**. Un intento por fuera responde 400 con "El servicio X no lo presta Y.". La regla vive en **una sola función** (`design.md` §2.C).
18. CUANDO un servicio tiene `exclusive_barber` ENTONCES esa regla sigue mandando (spec 002): nadie más lo presta aunque lo tenga marcado.
19. CUANDO se guarda la ficha del barbero desde el modal **sin tocar** "Servicios que presta" ENTONCES su lista no cambia. Hoy un `PUT` multipart sin `specialty_ids` **borra** la lista (`design.md` §1.5, hallazgo H-1).
20. CUANDO se despliega este cambio ENTONCES quedan configurados, sin borrar nada más:
    - **Franko:** sin lista, o sea todos los servicios: hombre, dama, Color, Keratina, Hidratación y Peinado para eventos.
    - **Saban (P-4), Santiago, Sebastián y Cristian** (sus dos perfiles): solo los de hombre (Diseño de cejas, Diseño de barba, Silver Premium, Silver premium + Barba, Gold Exclusive y Diamond VIP), **cejas y barba incluidas** (decisión de Juan, 21-dic-2026).

Servicios a consulta por WhatsApp
21. CUANDO se despliega ENTONCES existen los servicios **"Hidratación"** y **"Peinado para eventos"**, activos, a consulta (`requires_consultation=True`), exclusivos de Franko y en el catálogo oficial, así que `seed.py` no los desactiva en los arranques siguientes.
22. CUANDO un servicio es a consulta ENTONCES en la web muestra **"Consulta"** en el lugar del precio y "Por WhatsApp" debajo del nombre.
23. CUANDO el cliente toca un servicio a consulta ENTONCES se abre WhatsApp de la barbería (`573112651032`) con el mensaje "Hola Área 30 👋 Quiero consultar por *Hidratación* con Franko. ¿Me cuentan precio y disponibilidad?", con el servicio y el barbero que eligió. Si eligió "El primero libre", sin "con …". No se crea cita.
24. CUANDO alguien manda por `POST /api/bookings/` un servicio a consulta ENTONCES sigue respondiendo 400 con `requires_consultation: true` (`apps/bookings/views.py:170-178`). No pasa por la caja ni genera comisión. Se puede agendar después desde "Servicio manual" con el precio acordado, como Color y Keratina.

Presentaciones
25. CUANDO se despliega ENTONCES las presentaciones quedan así:
    - **Saban** (P-4 resuelta: "Samir" es Saban): "Soy barbero profesional, apasionado por el arte de la barbería y el cuidado de la imagen masculina. Me especializo en cortes modernos, degradados (fades), diseños y perfilamiento y pigmentación de barba. Mi objetivo es ofrecer un servicio de calidad, prestando atención a cada detalle para que cada cliente se sienta cómodo, seguro y satisfecho con su estilo. ¡Tu imagen, mi compromiso!"
    - **Franko:** "Química cosmética capilar (colorismo e hidrataciones) • Maestría en corte • Peinados estructurados para eventos"
    - **Santiago y Sebastián:** "Barbero profesional, especialista en cortes básicos."
    - **Cristian:** si está vacía, el texto temporal "Barbero profesional, especialista en cortes clásicos y modernos." (**pendiente**: Juan está buscando el texto que mandó Cristian, P-5).

    Todas se siguen editando en Barberos → modal → "Presentación".

Horario a elección y avisos
26. CUANDO un barbero disponible no tiene ninguna hora libre en los próximos 7 días ENTONCES:
    - en Barberos su tarjeta muestra la insignia "Sin horas libres en 7 días", visible para quien ya ve esa tarjeta: el local para los suyos, soporte para el independiente;
    - en su "Mi agenda" aparece el aviso "Los clientes no te pueden reservar en los próximos 7 días. Abre franjas en Mi horario."
27. CUANDO se cierra esta spec ENTONCES Cristian ya abrió franjas en su perfil independiente, o soporte lo pasó a horario fijo (tarea operativa, `tasks.md` §Despliegue).

No se rompe nada
28. CUANDO se reserva por cualquier camino ENTONCES se conservan los invariantes I-1 a I-6 de `001-proyecto/invariantes.md`: no doble reserva, precio del servidor, ventana del barbero, bloqueos y los 120 minutos de Frank.
29. CUANDO se llama a `GET /api/barbers/<id>/availability/` ENTONCES responde exactamente lo mismo que antes para las mismas entradas (la lógica se mueve a una función reutilizable, sin cambiarla).
30. CUANDO corre `python manage.py test apps` ENTONCES todo está en verde, con las pruebas nuevas de `design.md` §4.

## Fuera de alcance

- **Comisiones de Franko** (pagos del 18 y 19 de diciembre, descuentos en "No aplica", el 60 % que no aplicó en "10.22 Kuul" y "Diamond VIP Dama", días sin cierre). Quedan para otra spec (sugerida **008**), porque faltan decisiones de Cristian.
- Cambiar precios. Los manejan los socios desde el panel; esta spec no toca `Service.price`.
- Cambiar "Mi horario" o cómo se abren franjas. Solo se agrega el aviso.
- La página de inicio y `/profesionales/` siguen con su orden actual (`display_order`). Solo se ajusta el texto de `/profesionales/` para que no liste servicios como "rol" (`design.md` §2.G).
- Centralizar el número de WhatsApp. Hoy está repetido en `static/js/reserva.js:25`, `static/js/paginas.js:17` y algunas plantillas: se deja como está.
- El asistente viejo (`static/js/booking.js`, `static/js/booking-modal.js`): ya no se usa desde `/reservar/`.

## Preguntas abiertas para Juan / Cristian (todas con recomendación; ninguna bloquea)

- **P-1 · ¿"Menos servicios" quiere decir menos citas agendadas?** *Supuesto aplicado:* sí, citas `pending` o `confirmed` de hoy a 6 días adelante, contando los dos perfiles de la misma persona. La alternativa sería contar servicios cobrados en la semana, pero eso premia a quien no trabajó y la web no lo puede saber sin tocar la caja.
- **P-2 · ¿Se deja "El primero libre"?** *Recomendación:* sí, como opción pequeña debajo de las tarjetas y sin venir marcado. Si Juan prefiere quitarlo, se borra el botón y nada más (el servidor sigue aceptando `barber_id=any` para el walk-in).
- **P-3 · ¿"El primero libre" puede asignarle citas a Cristian independiente?** *Recomendación:* **no**, como decidió Juan en la spec 005 (P-D4c). Lo que cobra el independiente va a su contabilidad privada (`apps/independientes`), no a la caja del local: si "El primero libre" le asigna citas, el local deja de recibir esas ventas sin que nadie lo decida. Con el barbero primero y el orden nuevo, Cristian ya gana visibilidad. Si Juan dice que sí: quitar `.locales()` en `apps/bookings/views.py:199` y el filtro de `slotFree` (`static/js/reserva.js:250-253`), y avisar a los socios.
- **P-4 · ¿"Samir" es Saban?** ✅ **Resuelta (Juan, 21-dic-2026): sí, "Samir" es Saban.** Gemini transcribió "Samir"; en producción los barberos son Franko, Saban, Santiago, Sebastian y Cristian. La presentación larga es de **Saban**. La migración busca "saban" (y "samir" por si acaso).
- **P-5 · Presentación de Cristian.** Juan la está buscando. Mientras tanto va el texto temporal (CA-25), solo si la suya está vacía.
- **P-6 · Nombre público del perfil de Cristian.** Hoy es `cristian.barber` (spec 005, P-D1b/c) y así sale en la tarjeta. *Recomendación:* que soporte lo cambie a "Cristian" desde Barberos (sin código) antes de desplegar.
- **P-7 · Hidratación y Peinado para eventos.** *Supuesto:* exclusivos de Franko, a consulta, duración de referencia de 90 min (Hidratación) y 120 min (Peinado), usada solo por "Servicio manual". Descripciones propuestas en `design.md` §2.E, editables desde Configuración.
- **P-8 · ¿La lista de servicios también limita el walk-in y el "Servicio manual"?** *Recomendación:* sí, igual que `exclusive_barber` (CA-17). Si no, el panel podría registrarle a Santiago un servicio de dama. Si Juan prefiere que el personal pueda saltársela, se deja solo para la web y "El primero libre".
- **P-9 · Precios de Cristian ("30, 40, 45, 60, 75").** El catálogo oficial (`apps/services/catalog.py`) tiene 6 servicios de hombre. Sus precios los manejan los socios, así que en producción pueden ser otros. *Supuesto aplicado:* "lo de hombre" se toma por slug, sin importar el precio. Juan confirma con la consulta SQL de `design.md` §5.
- **P-10 · Horizonte.** *Supuesto:* se buscan horas libres en 14 días, igual que `DAYS_AHEAD` de `reserva.js:28`, y el aviso del panel mira 7 días.
