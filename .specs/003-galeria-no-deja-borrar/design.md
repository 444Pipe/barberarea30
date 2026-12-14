# 003 · "El panel no deja borrar las fotos de Trabajos" — Diseño

- **Estado:** Implementada en la rama `fix/galeria-borrar` (11-dic-2026, falta merge). Fases 1–5 hechas (la 4 tras la respuesta de Juan a P-5), incluida la T5.3 (Configuración sin cursor).
- **Fecha:** 2026-12-11
- **Origen:** WhatsApp 11-dic-2026 (captura de Cristian del inicio en celular). Requisitos en `requirements.md`.

Convención: **[CONFIRMADO]** = reproducido o leído sin ambigüedad. **[HIPÓTESIS]** = probable, pero falta confirmarlo con Cristian.
Producción corre `HEAD` de `main`. `templates/admin/gallery.html` y `reels.html` tienen cambios sin commitear, pero son **solo de maquetación** (`flex-wrap`, columnas de la rejilla). La lógica de borrado es idéntica en `HEAD` y en la copia de trabajo; las líneas citadas son de `git show HEAD:<ruta>`.

---

## 1. Recorrido de punta a punta (verificado)

### 1.1 De dónde salen las fotos del inicio

| Paso | Dónde | Qué hace |
| --- | --- | --- |
| Marcado | [templates/public/index.html:237-257](../../templates/public/index.html) | Sección "Nuestros trabajos" con "Ver reels" y "Ver galería", más `<div class="in-film" id="in-film" hidden>` vacío. |
| Relleno | [static/js/inicio.js:187-195](../../static/js/inicio.js) | `getJSON('/api/gallery/')` → las primeras 10 fotos dentro de `#in-film`. Si no hay fotos, la fila queda oculta. |
| API pública | [apps/barbers/urls.py:9](../../apps/barbers/urls.py) → `GalleryPublicListView` ([apps/barbers/views.py:814-819](../../apps/barbers/views.py)) | `GalleryImage.objects.all()`, sin paginar, en orden `-created_at` ([apps/barbers/models.py:364-381](../../apps/barbers/models.py)). |

**[CONFIRMADO]** La fila de fotos de la captura solo puede venir de `GalleryImage`. `HomeView` ([apps/bookings/views.py:33-40](../../apps/bookings/views.py)) solo pasa `barbers` (la sección Equipo). `index.html` e `inicio.js` no tienen cambios sin commitear: producción ve el mismo código. Ninguna migración ni `seed.py` crea filas de `GalleryImage` (`grep`), así que una foto borrada no vuelve sola.

### 1.2 Camino de Cristian (superadmin) para borrarlas

| Paso | Dónde | Estado |
| --- | --- | --- |
| Menú "Galería" | [templates/admin/base_admin.html@HEAD:162-166](../../templates/admin/base_admin.html) | Visible para `admin`, `operational_admin` y `superadmin`. Cristian lo ve. |
| Página | `/admin-panel/gallery/` → `admin_gallery_view` ([apps/users/views.py:298-305](../../apps/users/views.py)), `@staff_required` | Entra cualquier rol del personal (también un barbero, si pone la URL a mano). |
| Lista | `loadGallery()` ([templates/admin/gallery.html@HEAD:81-106](../../templates/admin/gallery.html)) → `GET /api/admin/gallery/` (`GalleryAdminListCreateView`, `IsAdminOrAbove`, [apps/barbers/views.py:822-838](../../apps/barbers/views.py)) | Mismo queryset que el público. |
| **Botón** | [gallery.html@HEAD:90-101](../../templates/admin/gallery.html) | El botón "Eliminar" vive dentro de una capa `absolute inset-0 bg-black/60 opacity-0 group-hover:opacity-100`. **Solo se ve con el cursor encima.** El panel usa Tailwind v3 por CDN (`cdn.tailwindcss.com`, [base_admin.html@HEAD:17-34](../../templates/admin/base_admin.html)), sin `hoverOnlyWhenSupported`. En pantallas táctiles nadie aplica `:hover` de forma fiable: el botón es invisible (opacidad 0, aunque sigue recibiendo toques). |
| Confirmación | `confirmDeleteImage(id)` → `#delete-gallery-modal` ([gallery.html@HEAD:60-73, 205-214](../../templates/admin/gallery.html)) | Funciona. |
| Borrado | `deleteGalleryImage()` ([gallery.html@HEAD:216-224](../../templates/admin/gallery.html)) | `fetch(DELETE /api/admin/gallery/<id>/, X-CSRFToken: getCSRF())` y luego `if (r.ok) {…}`. **No hay rama de error, ni `.catch`, ni mensaje**: si falla, la ventana se queda abierta y no pasa nada. |
| Endpoint | `GalleryAdminDetailView` ([apps/barbers/views.py:841-848](../../apps/barbers/views.py)), `IsAdminOrAbove` ([apps/users/permissions.py:64-70](../../apps/users/permissions.py)) | `is_admin` es verdadero para superadmin. |
| Sesión y CSRF | DRF con `SessionAuthentication` ([config/settings/base.py:113-117](../../config/settings/base.py)) → exige CSRF. `getCSRF()` lee la cookie `csrftoken` (no es HttpOnly). | La cookie se crea en el login (formulario con token) y Django la rota al iniciar sesión. |
| Almacenamiento | `MediaCloudinaryStorage` en producción ([config/settings/production.py:87-95](../../config/settings/production.py)); disco (`media/`) en local | `destroy` de DRF solo borra la fila. Django no borra el archivo (no hay señales `post_delete`; verificado con `grep`), así que el archivo queda en Cloudinary. Eso no causa error. |
| Relaciones | `GalleryImage.barber` es `SET_NULL`; ningún modelo apunta a `GalleryImage` | Borrar no falla por FK. |

### 1.3 Reproducción (cliente de pruebas de Django, base en memoria, `MEDIA_ROOT` temporal; no tocó `bookings.db` ni `media/`)

Script temporal en el scratchpad, ejecutado con `python manage.py test <carpeta temporal>`. Resultado:

```
[pagina] cookie csrftoken presente tras login: True
[subir] status 201
[publico] fotos antes 1
[borrar sin CSRF] status 403 {"detail":"CSRF Failed: CSRF token missing."}
[borrar con CSRF] status 204
[publico] fotos despues 0
[operational_admin] DELETE -> 204
[admin] DELETE -> 204
[barbero] pagina galeria status 200
[barbero] GET /api/admin/gallery/ -> 403
[barbero] DELETE -> 403
```

---

## 2. Causa raíz

### 2.1 Lo que NO es (descartado)

- **Permisos del superadmin:** descartado. DELETE da 204 [CONFIRMADO].
- **CSRF o sesión en el flujo normal:** descartado. La cookie existe después del login y la subida y el borrado usan el mismo `getCSRF()`. Si alguien pudo subir esas fotos desde el panel, el borrado también pasa el CSRF [CONFIRMADO para el flujo normal].
- **Que las fotos vengan de otro lado o se recreen solas:** descartado (§1.1) [CONFIRMADO].
- **Cloudinary o FK que impidan borrar:** descartado (§1.2) [CONFIRMADO].

### 2.2 Lo que SÍ está mal en la página

1. **El botón "Eliminar" solo aparece con el cursor** (`opacity-0 group-hover:opacity-100`). **[CONFIRMADO por lectura]**
2. **El borrado falla en silencio**: sin rama de error, sin `.catch`, sin mensaje. Cualquier falla (sesión vencida, token CSRF viejo en otra pestaña, red) se ve como "no deja". **[CONFIRMADO por lectura]**
3. Con 403, `loadGallery()` muestra "No hay fotos en la galería. ¡Sube la primera!" (la respuesta es `{detail: …}`, `images.length` es `undefined`). Para un barbero que entra por URL, eso es engañoso. **[CONFIRMADO, reproducido: 403]**
4. Título y nombre del barbero se insertan sin escapar (`${img.title}`). No causa este bug, pero se arregla de paso. **[CONFIRMADO por lectura]**

### 2.3 Qué le pasó a Cristian

- **[HIPÓTESIS principal, probabilidad alta]** Lo intentó desde el **celular**, donde el botón "Eliminar" no se ve. Según el navegador, tocar la foto no hace nada, o el primer toque solo oscurece la foto y hay que volver a tocar justo en el centro, en un botón que hasta ese momento era invisible. Apoyos: mandó una captura desde el celular, y el panel se usa en celulares (CLAUDE.md, "Panel admin: estructura responsiva").
- **[HIPÓTESIS secundaria]** Buscó en "Reels" (es el primer botón de la sección) o en "Configuración", y no en "Galería".
- **[HIPÓTESIS secundaria]** Tocó "Eliminar", el DELETE falló (por ejemplo, sesión vencida) y la página no lo dijo (punto 2.2-2).
- Para confirmar: preguntas P-1…P-3 de `requirements.md`. **La corrección propuesta cubre las tres hipótesis.**

### 2.4 Mismo patrón en otras pantallas (no es este bug, pero conviene saberlo)

`opacity-0 group-hover:opacity-100` en controles que hacen algo: [reels.html@HEAD:124](../../templates/admin/reels.html) (ocultar, editar, eliminar reel; `deleteReel` también falla en silencio, líneas 222-227) y [settings.html:249, 252, 279](../../templates/admin/settings.html) (editar y borrar servicio, quitar fecha bloqueada). En `barbers.html:39` se usa sobre la foto del barbero (cambiar foto).

---

## 3. Corrección propuesta

### 3.1 `templates/admin/gallery.html`

- **Tarjeta con barra de acciones siempre visible** debajo de la imagen (o un botón fijo en una esquina), sin depender de `:hover`:
  ```html
  <div class="rounded-lg overflow-hidden bg-jet border border-white/5">
    <img … class="w-full aspect-square object-cover">
    <div class="flex items-center justify-between gap-2 p-2">
      <div class="min-w-0"><p class="text-xs truncate">${esc(title)}</p><p class="text-[0.6rem] text-gold truncate">${esc(barber)}</p></div>
      <button type="button" data-act="eliminar-foto" data-id="${id}"
        class="shrink-0 min-h-[44px] px-3 rounded-md bg-red-600/80 hover:bg-red-600 text-white text-[0.6rem] uppercase font-bold">Eliminar</button>
    </div>
  </div>
  ```
  Eventos por delegación en `#gallery-grid` (sin `onclick` armado con interpolación) y textos con `window.esc` (ya existe en `base_admin.html`, [@HEAD:288](../../templates/admin/base_admin.html)).
- **`deleteGalleryImage()`** con manejo de errores:
  ```js
  btn.disabled = true; btn.textContent = 'Eliminando…'; hideErr();
  fetch(url, {method:'DELETE', headers:{'X-CSRFToken': getCSRF()}})
    .then(async r => {
      if (r.ok || r.status === 204) { closeDeleteGalleryModal(); loadGallery(); return; }
      let msg = r.status === 403 ? 'No tienes permiso o tu sesión venció. Vuelve a iniciar sesión.' :
                r.status === 404 ? 'Esa foto ya no existe. Recarga la página.' : 'No se pudo eliminar la foto.';
      try { const d = await r.json(); if (d.detail) msg += ' (' + d.detail + ')'; } catch (_) {}
      showErr(msg);
    })
    .catch(() => showErr('Sin conexión. Revisa tu internet e intenta de nuevo.'))
    .finally(() => { btn.disabled = false; btn.textContent = 'Eliminar'; });
  ```
  con un `<p id="delete-gallery-error" class="hidden text-red-400 text-xs">` dentro de la confirmación.
- **`loadGallery()`**: si `!r.ok`, mostrar el mensaje según el estado (403 → "No tienes permiso para administrar la galería") y no "No hay fotos".
- **Encabezado**: "Estas fotos salen en el inicio (Nuestros trabajos) y en /gallery/".

### 3.2 `templates/admin/reels.html`

Los mismos dos arreglos: controles visibles en pantallas táctiles (la barra de acciones debajo del video o la capa siempre visible con `@media (hover: none)`) y `deleteReel` con mensaje de error.

### 3.3 Servidor (P-5 = sí, hecho)

Implementado como un mixin `_BorraArchivosAlEliminar` en `apps/barbers/views.py`, que usan `GalleryAdminDetailView` (`image`) y `ReelAdminDetailView` (`video`, `thumbnail`). Además de lo de abajo, no borra un archivo que otra fila siga usando. Las fotos que ya quedaron sueltas en Cloudinary antes de esto siguen allá (fuera de alcance).

`GalleryAdminDetailView.perform_destroy` (y el de `ReelAdminDetailView`):
```python
def perform_destroy(self, instance):
    archivo = instance.image          # en Reel: video y thumbnail
    instance.delete()
    def _borrar_archivo():
        try:
            archivo.delete(save=False)
        except Exception:
            logger.exception('No se pudo borrar el archivo de la galería')
    transaction.on_commit(_borrar_archivo)
```
La fila se borra siempre. Si Cloudinary falla, solo queda en el log.

### 3.4 Permisos (sin cambios)

| Acción | Roles | Regla actual |
| --- | --- | --- |
| Ver la página de Galería | `@staff_required` (todo el personal) | sin cambios |
| Listar, subir y borrar (API) | admin, operativo y socios (`IsAdminOrAbove`) | sin cambios (P-6 puede cambiarlo) |
| Menú "Galería" | admin, operativo y socios | sin cambios |

### 3.5 Lo que no cambia

El sitio público (`inicio.js`, `/gallery/`), los modelos y las URLs. No hay migraciones ni hay que tocar `seed.py`.

### 3.6 Fuera de esta corrección (recomendado aparte)

**Hecho en la T5.3** (`tasks.md`): barra de botones siempre visible, sin regla global en `admin.css`. Texto original: arreglar los controles que solo aparecen con el cursor en `settings.html` (servicios y fechas bloqueadas) con el mismo criterio. Se puede evaluar una regla global en `admin.css`, `@media (hover: none) { .group .group-hover\:opacity-100 { opacity: 1 } }`, pero **no** como arreglo de Galería: dejaría oscurecidas para siempre las capas `bg-black/60` en el celular. `admin.css` también tiene cambios sin commitear de otro trabajo.

---

## 4. Riesgos y compatibilidad

- No hay cambios de base de datos y `seed.py` no interviene. El despliegue solo trae plantillas (y, opcionalmente, una vista).
- **Cambios sin commitear** en `gallery.html`, `reels.html`, `admin.css` y `base_admin.html` (panel responsivo e insignia de perfil, de otro trabajo): implementar **encima** de ese trabajo cuando entre. No revertirlo ni mezclarlo en el mismo commit sin coordinar.
- Borrar en Cloudinary (§3.3) no se puede deshacer. Por eso queda condicionado a P-5. Sin eso, el comportamiento sigue siendo el de hoy (el archivo queda guardado).
- Regla del panel responsivo estricto: revisar de 320 a 1920 px y con el celular acostado antes de dar el arreglo por terminado.

## 5. Prueba de regresión

`apps/barbers/tests.py` → clase nueva `GaleriaBorrarTests` (con `override_settings(MEDIA_ROOT=<carpeta temporal>)` y una imagen PNG generada con Pillow, para no escribir en `media/`):

1. `test_superadmin_borra_con_sesion_y_csrf`: `Client(enforce_csrf_checks=True)`, login por `/admin-panel/login/`, subida (201), `DELETE` con `X-CSRFToken` → 204, la foto ya no está en `/api/gallery/`.
2. `test_operativo_y_admin_tambien_borran` → 204.
3. `test_barbero_no_lista_ni_borra` → 403 en el GET y en el DELETE.
4. `test_sin_csrf_responde_403`: documenta por qué la página tiene que mandar el token.
5. `test_la_pagina_muestra_eliminar_sin_hover`: el HTML de `/admin-panel/gallery/` contiene `data-act="eliminar-foto"` y el botón **no** está dentro de un contenedor `opacity-0`. Es una prueba sencilla de cadena sobre la plantilla.
6. `test_la_pagina_maneja_errores_al_borrar`: el HTML contiene `delete-gallery-error` y el texto "No se pudo eliminar la foto".
7. *(Si P-5)* `test_borrar_quita_el_archivo` (el archivo desaparece de `MEDIA_ROOT`) y `test_si_el_almacenamiento_falla_igual_borra_la_fila` (con `mock.patch` de `FieldFile.delete` que lanza una excepción → 204 y la fila no existe).

Lo mismo para Reels (`test_reel_se_borra…`, `test_pagina_reels_controles_sin_hover`).
Revisión manual: borrar una foto de prueba desde un iPhone y desde un Android reales (o el modo táctil de las herramientas de desarrollo), y comprobar que desaparece del inicio.
