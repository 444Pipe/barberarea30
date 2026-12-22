# Tailwind ya armado de las páginas públicas

Desde dic-2026 las páginas públicas que incluyen `templates/public/_head.html`
(inicio, servicios, galería, profesionales, calificar y detalle de la reserva)
no cargan el Tailwind del CDN (400 KB de JavaScript que armaba los estilos en
cada celular). Usan `static/css/tailwind-publico.css`, generado con Tailwind
3.4.17 (la misma versión del CDN) y el mismo tema.

**Cuándo regenerarlo:** si se agrega en esas plantillas o en
`static/js/{inicio,paginas,sitio,animations}.js` una clase de Tailwind que
antes no se usaba (por ejemplo `mt-7` o `md:flex`). Si no se regenera, esa
clase simplemente no tiene estilo.

Desde la raíz del repo:

```bash
npx tailwindcss@3.4.17 -c tools/tailwind/tailwind.publico.config.js -i tools/tailwind/entrada.css -o static/css/tailwind-publico.css --minify
```

La reserva (`/reservar/`) usa su propio archivo, `static/css/reserva-base.css`.
El panel sigue con el Tailwind del CDN.
