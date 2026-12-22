"""Fotos de los barberos en tamaño de tarjeta (dic-2026, optimización móvil).

Las fotos se suben tal cual salen del celular: en producción pesan de 130 KB a
6 MB cada una (14,6 MB las cinco) y la reserva las muestra de 56 px. En
Cloudinary se pide la versión chica con una transformación en la URL; fuera de
Cloudinary (desarrollo local) la URL queda igual.
"""

CLOUDINARY_UPLOAD = '/image/upload/'


def avatar_thumb(barber, px=168):
    """URL de la foto de `barber` recortada en un cuadrado de `px` píxeles.

    168 = 3 × los 56 px de la tarjeta (pantallas de alta densidad). c_fill con
    g_face deja la cara al centro; f_auto y q_auto dan WebP/AVIF a la calidad
    justa. Sin foto devuelve None.
    """
    if not barber.avatar:
        return None
    url = barber.avatar.url
    if 'res.cloudinary.com' in url and CLOUDINARY_UPLOAD in url:
        url = url.replace(
            CLOUDINARY_UPLOAD,
            f'{CLOUDINARY_UPLOAD}c_fill,g_face,w_{px},h_{px},f_auto,q_auto/',
            1,
        )
    return url


# ─── Fotos livianas en toda la web (dic-2026) ───────────────────────────
# El inicio bajaba 27 MB de fotos en el celular: los originales del celular
# (hasta 3.500 × 4.500 px) se mostraban de 170 a 280 px. Cloudinary entrega
# la versión del tamaño pedido sin volver a subir nada; el original queda
# intacto. c_limit achica sin recortar ni agrandar (el CSS sigue recortando
# como antes, así que la página se ve igual).

ANCHOS = (400, 700, 1000)   # srcset: el navegador escoge según pantalla y densidad
ANCHO_TARJETA = 700         # src por defecto (navegadores sin srcset)
LADO_GRANDE = 1600          # foto abierta en pantalla completa


def es_cloudinary(url):
    return bool(url) and 'res.cloudinary.com' in url and CLOUDINARY_UPLOAD in url


def cloudinary(url, transformacion):
    """`url` con la transformación de Cloudinary; fuera de Cloudinary, igual."""
    if not es_cloudinary(url):
        return url
    return url.replace(CLOUDINARY_UPLOAD, f'{CLOUDINARY_UPLOAD}{transformacion}/', 1)


def foto(url, ancho=ANCHO_TARJETA):
    """Versión de hasta `ancho` px, en WebP/AVIF a la calidad justa."""
    return cloudinary(url, f'c_limit,w_{int(ancho)},f_auto,q_auto')


def foto_srcset(url, anchos=ANCHOS):
    """Valor del atributo srcset, o '' si la foto no está en Cloudinary."""
    if not es_cloudinary(url):
        return ''
    return ', '.join(f'{foto(url, w)} {w}w' for w in anchos)


def foto_grande(url):
    """Para verla en pantalla completa: hasta 1600 px de lado (no el original)."""
    return cloudinary(url, f'c_limit,w_{LADO_GRANDE},h_{LADO_GRANDE},f_auto,q_auto')


def url_de(campo):
    """URL de un ImageField, o None si está vacío o no tiene archivo."""
    if not campo:
        return None
    try:
        return campo.url
    except ValueError:
        return None


# ─── Reducir al subir ───────────────────────────────────────────────────
# Para que no se sigan acumulando originales de 6 MB: al subir una foto desde
# el panel se guarda de hasta 2000 px de lado. Si algo falla (formato raro,
# archivo dañado) se guarda el archivo tal cual: subir nunca falla por esto.

LADO_MAXIMO_SUBIDA = 2000
_SIN_TOCAR_BYTES = 600 * 1024   # chica y liviana: se deja como vino


def reducir_subida(archivo, lado_max=LADO_MAXIMO_SUBIDA, calidad=85):
    if archivo is None or not hasattr(archivo, 'read'):
        return archivo
    import io
    import os
    from django.core.files.uploadedfile import SimpleUploadedFile
    from PIL import Image, ImageOps

    try:
        archivo.seek(0)
        im = Image.open(archivo)
        formato = (im.format or '').upper()
        if formato not in ('JPEG', 'PNG', 'WEBP'):
            raise ValueError(formato)
        tamano = getattr(archivo, 'size', None) or 0
        if max(im.size) <= lado_max and tamano <= _SIN_TOCAR_BYTES:
            archivo.seek(0)
            return archivo
        if formato == 'JPEG':
            im.draft('RGB', (lado_max, lado_max))   # decodifica ya reducida: menos memoria
        im = ImageOps.exif_transpose(im)             # respeta la rotación del celular
        im.thumbnail((lado_max, lado_max), Image.LANCZOS)

        con_transparencia = im.mode in ('RGBA', 'LA') or (im.mode == 'P' and 'transparency' in im.info)
        base = os.path.splitext(os.path.basename(getattr(archivo, 'name', '') or 'foto'))[0] or 'foto'
        salida = io.BytesIO()
        if con_transparencia and formato == 'PNG':
            ext, tipo = 'png', 'image/png'
            im.save(salida, 'PNG', optimize=True)
        elif con_transparencia and formato == 'WEBP':
            ext, tipo = 'webp', 'image/webp'
            im.save(salida, 'WEBP', quality=calidad)
        else:
            ext, tipo = 'jpg', 'image/jpeg'
            im.convert('RGB').save(salida, 'JPEG', quality=calidad, optimize=True, progressive=True)
        datos = salida.getvalue()
        if tamano and len(datos) >= tamano:     # no mejoró: se queda el original
            archivo.seek(0)
            return archivo
        return SimpleUploadedFile(f'{base}.{ext}', datos, content_type=tipo)
    except Exception:
        try:
            archivo.seek(0)
        except Exception:
            pass
        return archivo
