# 008 · Interruptor "Administrador / Barbero" en el panel de Cristian — Requisitos

- **Estado:** **Implementada** (22-dic-2026) en `feat/cambio-de-panel`; falta el visto bueno de Juan para desplegar. 7 pruebas nuevas (`CambioDePanelTests`) y revisión en navegador (computador y celular).
- **Fecha:** 2026-12-22
- **Origen:** Juan, 22-dic-2026: *"abajo dice administrador y barbero, que cuando le dé ahí cambie como de panel, dentro del mismo perfil, y que no quede el panel lleno"*. Decisiones de Juan en la misma conversación (ver §Decisiones).
- **Relación:** cambia la experiencia de la spec **005** (perfil independiente). No cambia quién puede ver la plata del independiente (invariante I-5 de 005): sigue siendo solo la cuenta `cristian.barber` y soporte.

## Contexto

- Cristian tiene **dos usuarios** desde la spec 005 (decisión D1 de Juan, 11-dic-2026): `cristian.admin` (socio y superadmin: caja, ROI, barberos…) y `cristian.barber` (su perfil de barbero independiente: Mi agenda, Mi horario, Mi caja, Mis gastos, Mis cortes). Los dos `Barber` están enlazados con `misma_persona` (`apps/barbers/models.py:97`).
- Para pasar de uno a otro hoy hay que **cerrar sesión y entrar con el otro usuario**.
- En el panel de `cristian.admin`, abajo en la tarjeta del usuario, salen dos insignias: su rol ("Socio") y "Barbero" (`templates/admin/base_admin.html:213-221`, `also_barber` en `apps/users/context_processors.py:48`). No hacen nada al tocarlas.
- El menú de `cristian.admin` mezcla lo del local con "Mi Agenda" y "Mis Estadísticas" de su ficha de barbero del local, que está **inactiva** desde la spec 005.

## Objetivo

Que Cristian cambie entre su panel de **Administrador** y su panel de **Barbero** con un toque, sin cerrar sesión, y que cada panel muestre solo lo suyo.

## Decisiones (Juan, 22-dic-2026)

| # | Pregunta | Respuesta |
|---|---|---|
| D1 | ¿Qué abre "Barbero"? | **Su perfil independiente** (`cristian.barber`). |
| D2 | ¿Pide clave al cambiar? | **No: un solo toque.** |
| D3 | ¿Para quién? | **Solo Cristian.** Técnicamente: solo quien tiene un perfil independiente enlazado con `misma_persona`, que hoy es únicamente Cristian. Franko y los demás no ven el interruptor. |

## Historias de usuario

- **HU-1:** como Cristian quiero tocar "Barbero" y ver de inmediato mi agenda y mi plata de independiente, sin volver a escribir usuario y clave.
- **HU-2:** como Cristian quiero tocar "Administrador" y volver al panel del local.
- **HU-3:** como Cristian quiero que en modo Administrador el menú no tenga cosas de barbero, para que no quede lleno.
- **HU-4:** como socio (Camilo) quiero que la plata del independiente siga siendo privada.

## Criterios de aceptación

- **CA-1.** CUANDO `cristian.admin` abre el panel ENTONCES abajo ve un interruptor de dos botones, **Administrador** (marcado) y **Barbero**, en lugar de las insignias.
- **CA-2.** CUANDO toca **Barbero** ENTONCES la sesión pasa a `cristian.barber` sin pedir clave y llega a **Mi agenda** con el menú del independiente. El interruptor ahora marca **Barbero**.
- **CA-3.** CUANDO, en esa misma sesión, toca **Administrador** ENTONCES vuelve a `cristian.admin` y llega al **Dashboard** del local.
- **CA-4.** CUANDO alguien entra **directamente** con usuario y clave de `cristian.barber` ENTONCES **no** ve el botón Administrador ni puede pasar a `cristian.admin`: para eso tiene que entrar con `cristian.admin`. Así la cuenta de barbero, que no es superusuario, no sirve de puerta trasera al superadmin (ver design §3).
- **CA-5.** CUANDO `cristian.admin` está en modo Administrador ENTONCES el menú **no** muestra "Mi Agenda" ni "Mis Estadísticas" de su ficha del local. Sus citas del local siguen en Reservas y Calendario.
- **CA-6.** CUANDO cualquier otra cuenta (Camilo, Franko, un admin, un barbero, soporte) abre el panel ENTONCES no ve el interruptor y todo queda como hoy. Si envía la petición de cambio a mano, recibe **403** y su sesión no cambia.
- **CA-7.** El cambio solo se hace con **POST** y token CSRF. Un enlace o una imagen en otra página no pueden cambiarle el panel a Cristian.
- **CA-8.** Cada cambio queda en la **bitácora privada** del independiente (`EventoIndependiente`, acción `cambio_de_panel`), que solo ven él y soporte.
- **CA-9.** La regla de privacidad de 005 no cambia: `cristian.admin` sigue sin poder abrir las páginas ni la API del independiente **mientras está en modo Administrador** (403, como hoy).
- **CA-10.** Si el perfil independiente o la cuenta de administrador están desactivados, no hay interruptor y el cambio da 403.

## Fuera de alcance

- Unir los dos usuarios en uno solo (se descartó: rompería la separación de contabilidades de 005).
- Interruptor para Franko u otros admin-barberos (D3).
- Cambiar el inicio de sesión: los dos usuarios siguen entrando con su clave como hoy.

## Preguntas abiertas (con recomendación; no bloquean)

- **P-1 · "Mi Agenda" y "Mis Estadísticas" del local en modo Administrador.** *Aplicado:* se ocultan (CA-5), porque su ficha del local está inactiva y Juan pidió que el menú no quede lleno. Si Cristian necesita ver sus estadísticas viejas del local, se vuelven a mostrar quitando la condición en `base_admin.html`.
- **P-2 · Entrar directo con `cristian.barber`.** *Aplicado:* sin botón Administrador (CA-4). Alternativa si Cristian lo pide: que el botón pida la clave de `cristian.admin`.
