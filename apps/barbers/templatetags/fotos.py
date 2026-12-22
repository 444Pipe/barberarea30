"""Filtros de plantilla para fotos livianas de Cloudinary (dic-2026).

    {% load fotos %}
    <img src="{{ b.avatar.url|foto }}" srcset="{{ b.avatar.url|foto_srcset }}" ...>
"""
from django import template

from apps.barbers import images

register = template.Library()


@register.filter
def foto(url, ancho=images.ANCHO_TARJETA):
    return images.foto(url, ancho)


@register.filter
def foto_srcset(url):
    return images.foto_srcset(url)
