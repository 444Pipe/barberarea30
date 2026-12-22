"""Servicios que presta cada barbero y sus presentaciones (spec 007, §2.F).

Cristian, 18-dic-2026, y Juan, 21-dic-2026:
- Franko presta todo (hombre, dama, Color, Keratina, Hidratación, Peinado):
  se le deja la lista VACÍA, que quiere decir "presta todos los servicios".
- Saban ("Samir" en los audios), Santiago, Sebastián y Cristian (sus dos
  perfiles: el del local y el independiente): solo los 6 de hombre, cejas y
  barba incluidas.
- Presentaciones: se ponen las de Saban, Franko, Santiago y Sebastián (lo
  pidió Cristian). La de Cristian solo si está vacía (Juan está buscando la
  suya, P-5).

Reglas: idempotente, no borra nada y no falla si falta un barbero o un
servicio. Si no están activos los 6 servicios de hombre no asigna ninguna
lista (una lista a medias sería peor que "presta todo"). Si un nombre
coincide con más de un barbero disponible (que no sea Cristian) no toca a
ninguno. Imprime lo que hizo: queda en los logs del arranque de Railway.

Va en una migración y no en `seed.py` porque `seed.py` corre en cada
arranque y pisaría lo que un socio cambie desde Barberos → modal.
"""
import unicodedata

from django.db import migrations

HOMBRE = ['diseno-de-cejas', 'diseno-de-barba', 'silver-premium',
          'silver-premium-barba', 'gold-exclusive', 'diamond-vip']

BIO_SABAN = (
    'Soy barbero profesional, apasionado por el arte de la barbería y el cuidado de la '
    'imagen masculina. Me especializo en cortes modernos, degradados (fades), diseños y '
    'perfilamiento y pigmentación de barba. Mi objetivo es ofrecer un servicio de calidad, '
    'prestando atención a cada detalle para que cada cliente se sienta cómodo, seguro y '
    'satisfecho con su estilo. ¡Tu imagen, mi compromiso!'
)
BIO_FRANKO = (
    'Química cosmética capilar (colorismo e hidrataciones) • Maestría en corte • '
    'Peinados estructurados para eventos'
)
BIO_BASICOS = 'Barbero profesional, especialista en cortes básicos.'
BIO_CRISTIAN_TEMPORAL = 'Barbero profesional, especialista en cortes clásicos y modernos.'

# (claves a buscar en el nombre o el usuario, presentación, ¿lista de hombre?)
PERSONAS = [
    ('Franko', ('frank',), BIO_FRANKO, False),
    ('Saban', ('saban', 'samir'), BIO_SABAN, True),
    ('Santiago', ('santiago',), BIO_BASICOS, True),
    ('Sebastián', ('sebastian',), BIO_BASICOS, True),
]


def _norm(text):
    text = unicodedata.normalize('NFKD', text or '')
    return ''.join(c for c in text if not unicodedata.combining(c)).lower()


def _coincide(barber, claves):
    nombre = _norm(barber.display_name)
    usuario = _norm(barber.user.username) if barber.user_id else ''
    return any(c in nombre or c in usuario for c in claves)


def _say(msg):
    """print que nunca tumba la migración (consolas de Windows sin UTF-8)."""
    try:
        print(msg)
    except UnicodeEncodeError:
        print(msg.encode('ascii', 'replace').decode('ascii'))


def forwards(apps, schema_editor, log=_say):
    Barber = apps.get_model('barbers', 'Barber')
    Service = apps.get_model('services', 'Service')

    hombre = list(Service.objects.filter(slug__in=HOMBRE, is_active=True))
    listas_ok = len(hombre) == len(HOMBRE)
    if not listas_ok:
        log('⚠ 007: faltan servicios de hombre activos; asigne las listas desde Barberos.')

    todos = list(Barber.objects.select_related('user').all())

    for nombre, claves, bio, lista_hombre in PERSONAS:
        candidatos = [b for b in todos if b.is_available and _coincide(b, claves)]
        if not candidatos:
            log(f'007: {nombre}: no se encontró; no se tocó nada.')
            continue
        if len(candidatos) > 1:
            log(f'⚠ 007: {nombre}: coincide con {len(candidatos)} barberos '
                f'({", ".join(b.display_name for b in candidatos)}); no se tocó ninguno.')
            continue
        b = candidatos[0]
        hecho = []
        if lista_hombre:
            if listas_ok:
                b.specialties.set(hombre)
                hecho.append('6 servicios de hombre')
        else:
            b.specialties.clear()
            hecho.append('presta todos los servicios')
        if b.bio != bio:
            b.bio = bio
            b.save(update_fields=['bio'])
            hecho.append('presentación')
        log(f'007: {b.display_name} (id {b.pk}): {", ".join(hecho) or "sin cambios"}.')

    # Cristian: todos sus perfiles (el del local y el independiente).
    cristianes = [b for b in todos if _coincide(b, ('cristian',))]
    if not cristianes:
        log('007: Cristian: no se encontró; no se tocó nada.')
    for b in cristianes:
        hecho = []
        if listas_ok:
            b.specialties.set(hombre)
            hecho.append('6 servicios de hombre')
        if not (b.bio or '').strip():
            b.bio = BIO_CRISTIAN_TEMPORAL
            b.save(update_fields=['bio'])
            hecho.append('presentación temporal (falta la suya, P-5)')
        log(f'007: {b.display_name} (id {b.pk}): {", ".join(hecho) or "sin cambios"}.')


class Migration(migrations.Migration):

    dependencies = [
        ('barbers', '0022_barber_independiente'),
        ('services', '0011_hidratacion_y_peinado'),
    ]

    operations = [
        migrations.RunPython(forwards, migrations.RunPython.noop),
    ]
