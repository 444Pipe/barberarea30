# 003 · "El panel no deja borrar las fotos de Trabajos" — Tareas

- **Estado:** Implementada en la rama `fix/galeria-borrar` (11-dic-2026, falta merge). Fases 1–5 hechas (la 4 tras la respuesta de Juan a P-5), incluida la T5.3 (Configuración sin cursor).
- **Fecha:** 2026-12-11
- **Origen:** WhatsApp 11-dic-2026 (captura de Cristian). Ver `requirements.md` y `design.md`.

> `gallery.html`, `reels.html`, `admin.css` y `base_admin.html` tienen cambios sin commitear de otro trabajo (panel responsivo e insignia). Hay que trabajar **sobre** ese estado, no revertirlo.
> Pruebas: `python manage.py test apps.barbers` (nunca `manage.py test` sin etiqueta).

## Fase 0 · Confirmar con Cristian (en paralelo, no bloquea)
- [x] **T0.1** Preguntarle P-1…P-3 (dispositivo, qué vio, dónde buscó) y P-4…P-6 (borrar o solo ocultar, Cloudinary, quién borra).
  - **Respondido por Juan** (11-dic-2026, anotado en `requirements.md`): P-1 celular, P-5 sí. P-2/P-3 sin confirmar con Cristian (no bloquean); P-4/P-6 se quedan como hoy.
  - Verificación: las respuestas quedan anotadas en `requirements.md`. Si dice "desde el computador y sí vi el botón", revisar la hipótesis secundaria (falla silenciosa) con la pestaña de red de su navegador antes de cerrar el caso.

## Fase 1 · Prueba que falla primero
- [x] **T1.1** Escribir `GaleriaBorrarTests` en `apps/barbers/tests.py` con los casos 1–6 de `design.md` §5. Los casos 5 y 6 deben **fallar** con el código actual.
  - Archivos: `apps/barbers/tests.py`.
  - Verificación: `python manage.py test apps.barbers.tests.GaleriaBorrarTests` → 1–4 en verde, 5–6 en rojo.
  - **Hecho.** Con el código anterior: 1–4 en verde, 5–6 en rojo (y `test_pagina_reels_controles_sin_hover` en rojo). Las pruebas fuerzan el almacenamiento en disco en una carpeta temporal: el `.env` local trae Cloudinary y no se debe subir nada.

## Fase 2 · Galería
- [x] **T2.1** Tarjeta con barra de acciones siempre visible ("Eliminar" de al menos 44 px), eventos por delegación y textos escapados con `window.esc`.
  - Archivos: `templates/admin/gallery.html` (función `loadGallery`, rejilla).
  - Verificación: casos 5 en verde; revisión manual en celular.
- [x] **T2.2** `deleteGalleryImage()` con botón desactivado durante la solicitud, mensajes por estado (403, 404 y otros), `.catch` y `<p id="delete-gallery-error">` dentro de la confirmación.
  - Archivos: `templates/admin/gallery.html` (confirmación y JS).
  - Verificación: caso 6 en verde. A mano: borrar con la sesión cerrada en otra pestaña tiene que mostrar "No tienes permiso o tu sesión venció…".
- [x] **T2.3** `loadGallery()` distingue 403 ("No tienes permiso para administrar la galería") de "no hay fotos".
  - Archivos: `templates/admin/gallery.html`.
  - Verificación: entrar como barbero por URL y ver el mensaje correcto.
- [x] **T2.4** Nota en el encabezado: "Estas fotos salen en el inicio (Nuestros trabajos) y en /gallery/".
  - Archivos: `templates/admin/gallery.html`.
  - Verificación manual.

## Fase 3 · Reels (mismo patrón)
- [x] **T3.1** Controles de cada reel visibles en pantallas táctiles y `deleteReel` con mensaje de error.
  - Archivos: `templates/admin/reels.html`.
  - Verificación: pruebas `test_pagina_reels_controles_sin_hover` y `test_reel_se_borra…`, más revisión manual en celular.
  - **Hecho** con una barra fija debajo de cada video (ocultar/mostrar, editar, eliminar; 44 px de alto). El error sale en el aviso del panel (`window.showToast`). Pruebas: `ReelsBorrarTests` (`test_reel_se_borra_con_sesion_y_csrf`, `test_reel_barbero_no_borra`, `test_pagina_reels_controles_sin_hover`). También `loadReels()` distingue el 403.

## Fase 4 · Archivo en Cloudinary (solo si P-5 = sí)
- [x] **T4.1** `perform_destroy` en `GalleryAdminDetailView` y `ReelAdminDetailView`: borra la fila y, con `transaction.on_commit`, el archivo; si falla, lo registra en el log sin romper la respuesta.
  - Archivos: `apps/barbers/views.py:841-848, 885-890`.
  - Verificación: caso 7 de `design.md` §5 (archivo borrado de `MEDIA_ROOT` temporal; con el almacenamiento simulado fallando, la respuesta sigue siendo 204).
  - **Hecho** (P-5 = sí). Pruebas: `test_borrar_quita_el_archivo`, `test_si_el_almacenamiento_falla_igual_borra_la_fila`, `test_no_borra_un_archivo_que_otra_foto_sigue_usando` y `ReelsBorrarTests.test_borrar_un_reel_quita_video_y_miniatura` (el almacenamiento se simula: nunca se llama a Cloudinary). Sin el cambio, las tres primeras de archivo fallan.

## Fase 5 · Cierre
- [x] **T5.1** `python manage.py test apps` completo, todo en verde. 131 pruebas (118 + 13 nuevas).
- [x] **T5.2** Revisión responsiva de Galería y Reels de 320 a 1920 px y con el celular acostado (regla del panel).
  - **Hecho** con Playwright (Chromium) en 320, 375, 414, 768, 1024, 1280, 1440, 1920 y 667×375 (táctil hasta 768): sin desborde horizontal, botones visibles sin cursor (`hover: none`) y de 44 px de alto, confirmación dentro de la pantalla y Esc la cierra. Además: 500, 403 y sin red muestran su mensaje; un doble toque manda una sola solicitud ("Eliminando…"); Enter con el teclado abre la confirmación; un título con `<b>` se ve como texto; el barbero ve "No tienes permiso…" en Galería y Reels; borrar de verdad quita la foto de `/api/gallery/`.
- [x] **T5.3** (Aparte, recomendado) Abrir una tarea para los controles que solo aparecen con el cursor en `settings.html`.
  - **Hecho** en esta rama, sin tarea aparte. En `templates/admin/settings.html`, Editar y Eliminar de cada servicio y Eliminar de cada fecha bloqueada ya no usan `opacity-0 group-hover:opacity-100`: siempre se ven y miden 44 px (íconos con `aria-label`; en pantallas `sm` en adelante también dicen "Editar" y "Eliminar"). Eventos por delegación (`data-act`), sin `onclick` armado con el servicio (un nombre con apóstrofo rompía el botón Editar). Nombre del servicio y motivo de la fecha escapados con `window.esc`. Las fallas al borrar o guardar avisan con `window.showToast` según el estado (403 "No tienes permiso o tu sesión venció…", 404, 400 con el detalle, otros "Error del servidor (N)…", sin red). El botón queda desactivado mientras tanto (un doble toque manda una sola solicitud). De paso: "+ Crear servicio" y "+ Bloquear fecha" y los botones de las tres ventanas miden 44 px, las ventanas se desplazan si no caben (con el celular acostado "Guardar" quedaba fuera) y Esc las cierra.
  - Resto del panel: `grep` de `opacity-0`, `group-hover:` e `invisible` en `templates/admin/*.html`. Solo queda el ícono de cámara sobre la foto en `barbers.html`, que no es un control: la foto entera se toca y debajo dice "Toca para subir foto". No se cambió.
  - Pruebas: `apps/users/tests.py` → `ConfiguracionSinCursorTests` (`test_controles_visibles_sin_cursor`, `test_errores_claros_al_fallar`, `test_respuestas_que_la_pagina_espera`, `test_ninguna_pagina_del_panel_esconde_controles_tras_el_cursor`). `python manage.py test apps`: 135 pruebas (131 + 4), todo en verde.
  - Revisión con Playwright (Chromium) en 320, 375, 414, 768, 1024, 1280, 1440, 1920 y 667×375 (táctil hasta 768): sin desborde horizontal, botones visibles sin cursor, de 44 px y dentro de la pantalla. Escapado, 500, 403, 404, sin red, doble toque, 400 al guardar, teclado (Enter abre Editar), edición y borrado reales, y el 403 real de un admin que intenta borrar un servicio.
  - **Solo socios (Juan, 11-dic-2026: "si hazlo"):** el admin entra a Configuración pero ya no ve "+ Crear servicio", Editar ni Eliminar en los servicios (la API ya se los negaba con 403); en su lugar dice "Solo los socios los cambian". Las fechas bloqueadas las sigue manejando. La vista pasa `puede_editar_servicios` (= `can_modify_prices`). Prueba: `test_el_admin_no_ve_botones_de_servicios` (136 en verde). Revisado como admin de 320 a 1920 px y acostado: sin desborde, sin botones de servicios, la nota dentro de la pantalla, sin errores de JavaScript.

## Lista de despliegue
- [x] No hay migraciones ni cambios en `seed.py`. El commit trae solo plantillas (y `views.py` si se hizo la Fase 4), **sin** `bookings.db`.
- [x] Coordinado con el trabajo pendiente del panel responsivo (mismos archivos): un solo commit limpio por tema. El panel va en su propio commit (`feat/panel-responsivo-insignia`) y esta rama lo trae con un merge.
- [ ] Después del despliegue, con Cristian en su celular: abrir Galería, ver el botón "Eliminar" en cada foto, borrar **las fotos que él indique** (las de la captura) y comprobar que la fila "Nuestros trabajos" del inicio se actualiza al recargar (si se borran todas, la fila desaparece y quedan solo los botones).
- [ ] Si la fila del inicio queda vacía y quieren otras fotos, que suban nuevas desde "+ Subir Foto".
- [ ] Después de borrar una foto en producción, revisar en Cloudinary (Media Library, carpeta `gallery/`) que el archivo ya no está, y en los logs de Railway que no aparece "No se pudo borrar el archivo".
