# Dominio: sitio público

Todo en español, server-rendered con JS vanilla. Decisiones de diseño del dueño (estilo sobrio sin 3D, mármol esmeralda, tipografía fija, colores por nivel) documentadas en `CLAUDE.md` ("Inicio del sitio público", "Páginas interiores", "Reserva pública"). Este documento verifica dónde vive cada cosa.

## Páginas (`apps/bookings/urls_pages.py`)

| Ruta | Plantilla | Datos |
| --- | --- | --- |
| `/` | `templates/public/index.html` (`HomeView`, `apps/bookings/views.py:33-41`) | `barbers` activos por `display_order`; servicios, reseñas y próxima hora libre por API |
| `/services/` | `public/services.html` | `/api/services/`; filtro por nivel (`/services/#gold`) |
| `/profesionales/` | `public/profesionales.html` | `/api/barbers/`; tarjeta → `/reservar/?barbero=<id>` |
| `/gallery/` | `public/gallery.html` | `/api/gallery/`; visor con flechas, teclado y deslizar |
| `/reels/` | `public/reels.html` | `/api/reels/`; visor propio (no usa `_nav`/`_pie`) |
| `/reservar/` | `public/reservar.html` + `static/js/reserva.js` + `static/css/reserva.css` | ver abajo |
| `/booking/`, `/booking`, `/booking.html`, `/reservar` | — | redirigen a `/reservar/` conservando parámetros (`apps/bookings/views.py:43-52`) |
| `/reserva/<token>/` | `public/booking_detail.html` (`client_booking_detail_view`, `apps/bookings/views.py:1087-1181`) | "Tu reserva": tiquete, calendario, cómo llegar, WhatsApp, cancelar con `<dialog>` |
| `/rate/<token>/` | `public/rate.html` | estrellas → `POST /api/bookings/<token>/review/` |
| `/politica-datos/` | `public/politica_datos.html` | Habeas Data |

Parciales comunes: `_head.html`, `_nav.html` (`{% include … with activo="…" %}`), `_pie.html` (pie, barra "Reservar" del celular, botón de redes), `_credito_af.html`. El menú y el pie se cambian en un solo sitio.

Estilos: `inicio.css` (`in-*`, base mobile first), `paginas.css` (`pg-*`), `reserva.css` (`rsv-*`), `letrero.css` (acabados y efectos, cargada al final del `<head>`). JS: `sitio.js` (menú, scroll, `[data-reveal]`, buzón), `inicio.js`, `paginas.js`, `reserva.js`.

## Reserva `/reservar/`

- Una pantalla en tres pasos que se abren solos: servicio → día y hora (barbero opcional) → datos (`setStep`, `static/js/reserva.js:516`). Prefetch de 10 días para marcar "Lleno" (`prefetchDays`, `:537`).
- Enlace directo: `/reservar/?servicio=<id|slug>&barbero=<id>`; el `#slug` viejo también elige servicio.
- Barbero por defecto `any` = "El primero libre" (`:50, 410`); servicios con `exclusive_barber_id` solo muestran ese barbero (`:192-193`).
- Datos: nombre y WhatsApp; correo y nota opcionales; tocar Reservar = aceptar datos (`privacy_accepted=true`); promociones aparte (`marketing_opt_in`).
- "¿Lo de siempre?": el cliente se recuerda **solo en su navegador** (`localStorage` `a30.cliente`, `:27, 165-167`), nunca en el servidor.
- Usa `POST /api/bookings/` y las mismas APIs públicas; la respuesta trae `duration_minutes` real para "Agregar a mi calendario" (`apps/bookings/views.py:266-272`).
- No dar formato al teléfono mientras se escribe (cambiaría cómo se guarda).

## Inicio

- Orden: hero con barra de datos → banda → El Club (video en marco de iPhone) → Servicios → Equipo → Trabajos → Reseñas → Visítanos → llamada final → pie.
- La barra del hero muestra la **próxima hora libre real** consultando la disponibilidad del primer servicio destacado; si falla, "Reserva en línea" (`static/js/inicio.js:12, 140-166`).
- El horario se escribe una sola vez en `#in-hours` (`templates/public/index.html:292-296`) e `inicio.js` marca el día de hoy (`:81`). **El domingo dice 10:00 a. m. – 3:00 p. m.**, pero el sistema agenda los domingos de 2:00 a 6:30 p. m. (`apps/barbers/models.py:22`) (`P-M4`).
- Reseñas públicas: `GET /api/reviews/` (solo `is_public` con barbero ≥ 4).

## Color por nivel del servicio

`tierClass` (`static/js/reserva.js:78`), `tierOf` (`static/js/inicio.js:90`), `tierOf` (`static/js/paginas.js:61`) deciden por el **nombre** (Silver/Gold/Diamond, a consulta, sin nivel). Deben ir a la par con sus CSS.

## Código heredado

`templates/index.html`, `templates/booking.html`, `templates/services.html`, `templates/gallery.html` (raíz, no `public/`) y `static/js/booking.js`, `booking-modal.js`, `config.js`, `main.js`, `static/css/modal.css` no los sirve ninguna vista (`P-B9`).

## Endpoints públicos que usa

`/api/services/`, `/api/servicios-nativos/`, `/api/barbers/`, `/api/barberos-nativos/`, `/api/barbers/<id>/availability/`, `/api/blocked-dates/`, `/api/gallery/`, `/api/reels/`, `/api/reviews/`, `/api/suggestions/`, `POST /api/bookings/`, `POST /api/bookings/<token>/cancel|review/`.

## Pruebas

- `AgendaCortaTests` (`apps/bookings/tests.py:341`): página `/reservar/` y redirecciones de enlaces viejos.
- `VideoPorPartesNoCierraLaConexionTests` (`apps/analytics/tests.py:128`): el video del inicio servido por partes (206) no cierra conexiones de otras peticiones (WhiteNoise ≥ 6.8).

## Huecos de prueba

- Ninguna prueba renderiza el inicio, `/services/`, `/profesionales/`, `/gallery/`, "Tu reserva" ni `/rate/`.
- El JS no tiene pruebas automatizadas.
