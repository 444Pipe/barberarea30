# 003 · "El panel no deja borrar las fotos de Trabajos" — Requisitos (reporte de bug)

- **Estado:** Implementada en la rama `fix/galeria-borrar` (11-dic-2026, falta merge). Fases 1–5 hechas (la 4 tras la respuesta de Juan a P-5), incluida la T5.3 (Configuración sin cursor).
- **Fecha:** 2026-12-11
- **Origen:** WhatsApp del 11-dic-2026. Cristian (socio, superadmin) mandó una captura del inicio público en celular: sección "04 | NUESTROS TRABAJOS — Ve la excelencia. Cada corte cuenta una historia…", con los botones "VER REELS" y "VER GALERÍA" y, debajo, una fila horizontal de fotos (dos retratos verticales de hombres jóvenes con camiseta negra sobre fondo oscuro cálido, uno con una máquina dorada, y una tercera en blanco y negro asomando). Quieren **borrar esas fotos** y dicen que el panel "no deja". Juan todavía no había revisado esta parte.

## Qué se encontró (resumen; el detalle está en `design.md`)

- Esas fotos salen **solo** de la Galería del panel (`GalleryImage` → `/api/gallery/` → `#in-film`). **[CONFIRMADO]**
- El servidor **sí borra**: un superadmin con sesión y token CSRF recibe 204 y la foto desaparece del inicio. **[CONFIRMADO, reproducido]**
- El problema está en la página del panel: el botón "Eliminar" **solo se ve al pasar el cursor por encima** y, si el borrado falla, **la página no dice nada**. **[CONFIRMADO por lectura]**
- Que eso sea exactamente lo que le pasó a Cristian (probablemente desde el celular) es la **hipótesis principal**, pero no está confirmada con él.

## Objetivo

Que cualquier persona con permiso (admin, operativo o socio) pueda borrar una foto de la galería **desde el celular o desde el computador** sin adivinar dónde está el botón, que vea un mensaje claro si algo falla, y que la foto desaparezca del inicio y de `/gallery/`.

## Historias de usuario

- **HU-1:** como socio quiero ver en cada foto de Galería un botón "Eliminar" sin tener que pasar el cursor, para poder borrarla desde el celular.
- **HU-2:** como socio quiero que, si el borrado no funciona, la página me diga por qué, para no quedarme pensando que "no deja".
- **HU-3:** como socio quiero saber que las fotos de Galería son las mismas de "Nuestros trabajos" en el inicio, para encontrarlas.
- **HU-4:** como socio quiero lo mismo en Reels (el otro botón de la misma sección).

## Criterios de aceptación

1. CUANDO un admin, operativo o socio abre `/admin-panel/gallery/` en una pantalla táctil (sin cursor) ENTONCES cada foto muestra un botón "Eliminar" visible desde el primer momento, con área táctil de al menos 44 px.
2. CUANDO abre la misma página en un computador ENTONCES el botón también es visible o aparece al pasar el cursor, y se puede usar con el teclado (Tab + Enter).
3. CUANDO toca "Eliminar" ENTONCES se abre la confirmación ("¿Eliminar esta foto?"). CUANDO confirma ENTONCES el servidor responde 204, la foto sale de la lista del panel y deja de aparecer en `/api/gallery/`, en la fila de "Nuestros trabajos" del inicio y en `/gallery/` al recargar.
4. CUANDO el borrado falla (403, 404, 500 o sin conexión) ENTONCES la confirmación muestra un mensaje en español ("No se pudo eliminar la foto: …", con el detalle del servidor si llega), el botón vuelve a quedar disponible y nada se cierra en silencio.
5. CUANDO el borrado está en curso ENTONCES el botón "Eliminar" de la confirmación queda desactivado y dice "Eliminando…" (para que un doble toque no mande dos solicitudes).
6. CUANDO alguien sin permiso (un barbero que entra por URL) abre la página ENTONCES ve "No tienes permiso para administrar la galería", **no** "No hay fotos en la galería".
7. CUANDO el título de una foto o el nombre del barbero tiene caracteres especiales ENTONCES se muestran como texto (escapados), sin ejecutar HTML.
8. CUANDO se abre `/admin-panel/reels/` en una pantalla táctil ENTONCES los botones de ocultar, editar y eliminar de cada reel son visibles sin cursor. CUANDO el borrado de un reel falla ENTONCES se muestra el error.
9. CUANDO se abre Galería ENTONCES el encabezado aclara: "Estas fotos salen en el inicio (Nuestros trabajos) y en /gallery/".
10. *(P-5 = sí)* CUANDO se borra una foto ENTONCES también se borra su archivo del almacenamiento (Cloudinary en producción, `media/` en local). CUANDO el almacenamiento falla ENTONCES la fila igual se borra y el error queda en el log.
11. Hay prueba de regresión automatizada (ver `design.md` §4).

## Fuera de alcance

- Rediseñar Galería o Reels más allá de hacer visibles los controles y mostrar los errores.
- "Ocultar del inicio sin borrar" o elegir qué fotos salen en el inicio (ver P-4).
- Los demás controles que solo aparecen con el cursor en Configuración (editar o borrar servicios, quitar fechas bloqueadas): tienen el mismo patrón y conviene arreglarlos, pero van aparte (`design.md` §3.6). **Hecho después en la T5.3** (`tasks.md`).
- Borrar archivos viejos que ya quedaron sueltos en Cloudinary.

## Preguntas abiertas para Cristian / Juan

- **P-1 · ¿Desde dónde lo intentó?** ¿Celular (iPhone o Android) o computador? Es lo que confirma o descarta la hipótesis principal.
- **P-2 · ¿Qué vio?** ¿Entró a "Galería" en el menú? ¿Vio las fotos ahí? ¿Vio algún botón "Eliminar"? Si lo tocó, ¿qué pasó: nada, se oscureció la foto, salió la ventana de confirmación?
- **P-3 · ¿Buscó en otro lado?** El primer botón de la sección es "Ver reels": ¿buscó las fotos en "Reels" o en "Configuración"?
- **P-4 · ¿Borrar o solo quitarlas del inicio?** Hoy borrar quita la foto del inicio **y** de `/gallery/`. ¿Quieren eso o una opción "no mostrar en el inicio"?
- **P-5 · ¿Borrar también el archivo en Cloudinary?** Hoy el registro se borra pero el archivo se queda guardado allá (ocupa espacio, nadie lo ve).
- **P-6 · ¿Quién debe poder borrar?** Hoy pueden admin, operativo (Frank) y socios. ¿Se mantiene así?

### Respuestas (Juan, 11-dic-2026)

- **P-1:** "Creo que es desde el celular, por eso el error. Implementa algo que lo solucione." Es la hipótesis principal y la cubren las fases 2–3: el botón "Eliminar" se ve siempre, sin cursor, y mide 44 px de alto.
- **P-5:** sí, borrar también el archivo en Cloudinary → fase 4.
- **P-2, P-3:** sin confirmar con Cristian. No cambian el arreglo.
- **P-4, P-6:** sin respuesta explícita. Se mantiene lo de hoy: borrar quita la foto del inicio y de `/gallery/`, y pueden borrar admin, operativo y socios.
