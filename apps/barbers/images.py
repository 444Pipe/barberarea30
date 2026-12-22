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
