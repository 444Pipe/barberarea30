"""Sedes de Área 30 (nov-2026: Restrepo + Cumaral).

La sede vive en el barbero (`Barber.sede`); una reserva es de la sede de su
barbero. Esta es la ÚNICA lista: para abrir otra sede se agrega aquí y se
genera la migración de `Barber.sede` (cambian las opciones).

`caja` dice si la sede lleva contabilidad en este sistema. Hoy solo Restrepo:
las reservas de una sede sin caja son SOLO agenda — nunca generan venta,
comisión, sello, alerta de "servicio sin cerrar" ni entran al ROI. El candado
está en `cashflow.services.process_checkout`.
"""

SEDE_RESTREPO = 'restrepo'
SEDE_CUMARAL = 'cumaral'

# Sede por defecto: la de todo lo que existía antes de que hubiera sedes, y la
# que se usa cuando una reserva llega sin decir la sede.
SEDE_PRINCIPAL = SEDE_RESTREPO

SEDES = {
    SEDE_RESTREPO: {
        'nombre': 'Restrepo',
        'direccion': 'C.C. Sunrise, Local 114 · Piso 1, Restrepo',
        'caja': True,
    },
    SEDE_CUMARAL: {
        'nombre': 'Cumaral',
        # Pendiente: dirección del local. Mientras esté vacía, los correos y la
        # página de reserva dicen solo "Sede Cumaral".
        'direccion': '',
        'caja': False,
    },
}

SEDE_CHOICES = [(slug, info['nombre']) for slug, info in SEDES.items()]

# Sedes cuyas reservas entran a caja / comisiones / ROI.
SEDES_CON_CAJA = [slug for slug, info in SEDES.items() if info['caja']]

# Tope de barberos por sede (antes era un tope global de 8).
MAX_BARBEROS_POR_SEDE = 8


def sede_valida(value):
    """Devuelve el slug normalizado si es una sede conocida, o None."""
    slug = str(value or '').strip().lower()
    return slug if slug in SEDES else None


def sede_nombre(slug):
    return SEDES.get(slug, SEDES[SEDE_PRINCIPAL])['nombre']


def sede_usa_caja(slug):
    return SEDES.get(slug, SEDES[SEDE_PRINCIPAL])['caja']


def sedes_json(slugs=None):
    """Lista de sedes para el front, en el orden de SEDES."""
    return [
        {'slug': slug, 'nombre': info['nombre'], 'direccion': info['direccion'],
         'caja': info['caja']}
        for slug, info in SEDES.items()
        if slugs is None or slug in slugs
    ]
