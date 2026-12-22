"""Catálogo oficial de servicios: la única lista (spec 002, dic-2026).

Antes vivía copiada a mano en `seed.py` y en el comando `seed_services`
("tiene que estar sincronizado"), y `seed_services` además pisaba los precios.
Ahora los dos llaman a `sync_canonical_services()`.

Reglas (las mismas que `seed.py` aplicaba en cada arranque):
- Lo que no está en la lista queda **inactivo** (no se borra: sus citas y
  ventas siguen). Incluye los servicios creados desde Configuración (P-11:
  se mantiene "solo la lista oficial"; el panel lo advierte).
- Lo que está en la lista queda activo y con los datos de aquí (nombre,
  duración, descripción, banderas…), **menos el precio**: el precio de un
  servicio que ya existe lo manejan los socios desde el panel
  (`can_modify_prices`). El precio de aquí solo se usa al crearlo.
- `exclusive_to_frank`: se le asigna Frank como barbero exclusivo **solo si
  el campo está vacío**. Nunca cambia un exclusivo que ya tenga otro valor y,
  si no encuentra a Frank, no falla. La clave no se copia al modelo.
"""
from django.db import transaction


# Orden = `display_order`. Color va en la posición 4 para que no quede
# enterrado al fondo de la grilla; Keratina va justo después.
CANONICAL_SERVICES = [
    {'name': 'Diseño de cejas', 'slug': 'diseno-de-cejas', 'price': 5000,
     'duration_minutes': 15,
     'description': 'Asesoría de forma según rostro, A navaja, Perfilado milimétrico',
     'features': [
         'Asesoría de forma según rostro',
         'A navaja',
         'Perfilado milimétrico',
     ]},
    {'name': 'Diseño de barba', 'slug': 'diseno-de-barba', 'price': 15000,
     'duration_minutes': 20,
     'description': 'Asesoría de forma, Toalla caliente preparatoria, Perfilado con navaja, Diseño milimétrico, Aceite o bálsamo hidratante',
     'features': [
         'Asesoría de forma',
         'Toalla caliente preparatoria',
         'Perfilado con navaja',
         'Diseño milimétrico',
         'Aceite o bálsamo hidratante',
     ]},
    {'name': 'Silver Premium', 'slug': 'silver-premium', 'price': 30000,
     'duration_minutes': 60, 'features': ['Corte', 'Lavado con shampoo específico', 'Masaje capilar', 'Estilismo', 'Bebidas ilimitadas']},
    {'name': 'Servicio Silver Dama', 'slug': 'servicio-silver-dama', 'price': 35000,
     'duration_minutes': 60,
     # description es lo que la web parte en viñetas (por coma o " y ").
     # features se queda como referencia interna; el endpoint público usa description.
     'description': 'Corte sencillo, Despunte recto en U o V, Lavado con shampoo específico, Masaje capilar, Estilismo, Bebidas ilimitadas',
     'features': [
         'Corte sencillo (despunte recto, en forma de U o V)',
         'Lavado con shampoo específico',
         'Masaje capilar',
         'Estilismo y peinado final',
         'Bebidas ilimitadas',
     ]},
    # ─── Color a consulta — hombres y mujeres ──────────────────────
    # No se reserva en línea: la web abre WhatsApp y se agenda desde
    # "Servicio manual". Solo lo hace Frank (Cristian, 11-dic-2026).
    {'name': 'Color', 'slug': 'color-cabello',
     'category': 'vip', 'price': 0, 'duration_minutes': 120,
     'description': 'Coloración profesional para hombres y mujeres: tinte completo, retoque de raíz, mechas, reflejos o balayage. El precio y la duración dependen del largo del cabello y de la técnica elegida. Coordinamos cada detalle por WhatsApp para garantizarte un resultado a tu medida.',
     'features': ['Diagnóstico capilar', 'Color profesional', 'Producto premium'],
     'requires_consultation': True,
     'exclusive_to_frank': True},
    # ─── Keratina a consulta (spec 002, Juan 11-dic-2026) ───────────
    # Igual que Color: la web abre WhatsApp y Frank (o el operativo) la agenda
    # desde "Servicio manual" con el precio acordado. Ocupa 4 horas fijas y
    # tiene que terminar antes del cierre (domingo: último inicio 3:00 p. m.).
    {'name': 'Keratina', 'slug': 'keratina',
     'category': 'vip', 'price': 0, 'duration_minutes': 240,
     'description': 'Alisado con keratina para hombres y mujeres. El precio depende del largo y del estado del cabello, y el servicio toma unas 4 horas. Coordinamos el valor y la fecha contigo por WhatsApp.',
     'features': ['Valoración del cabello', 'Keratina profesional', 'Sellado y peinado'],
     'requires_consultation': True,
     'ends_before_close': True,
     'exclusive_to_frank': True},
    # ─── Hidratación y Peinado para eventos a consulta (spec 007) ──────
    # Cristian, 18-dic-2026: sacarlos de la presentación de Franko y volverlos
    # servicios. Igual que Color y Keratina: "Consulta" → WhatsApp, y se
    # agendan desde "Servicio manual" con el precio acordado. Solo Frank.
    {'name': 'Hidratación', 'slug': 'hidratacion',
     'category': 'vip', 'price': 0, 'duration_minutes': 90,
     'description': 'Hidratación profunda para cabello de hombre o mujer, según el diagnóstico capilar. El precio depende del largo y del estado del cabello: lo coordinamos contigo por WhatsApp.',
     'features': ['Diagnóstico capilar', 'Hidratación profesional', 'Secado y estilismo'],
     'requires_consultation': True,
     'exclusive_to_frank': True},
    {'name': 'Peinado para eventos', 'slug': 'peinado-para-eventos',
     'category': 'vip', 'price': 0, 'duration_minutes': 120,
     'description': 'Peinados estructurados para grados, matrimonios y eventos. El precio depende del estilo y del largo del cabello: lo coordinamos contigo por WhatsApp.',
     'features': ['Asesoría de estilo', 'Peinado estructurado', 'Fijación de larga duración'],
     'requires_consultation': True,
     'exclusive_to_frank': True},
    {'name': 'Silver premium + Barba', 'slug': 'silver-premium-barba', 'price': 40000,
     'duration_minutes': 80,
     # Silver Premium (5 ítems) + ritual de barba (4 ítems) = 9 viñetas.
     # Las frases se escriben sin " y " para que la web no las parta.
     'description': 'Corte, Lavado con shampoo específico, Masaje capilar, Estilismo, Bebidas ilimitadas, Toalla caliente para preparar la piel, Diseño de barba ritual, Aceite o bálsamo hidratante, Cera fortalecedora',
     'features': [
         'Corte',
         'Lavado con shampoo específico',
         'Masaje capilar',
         'Estilismo',
         'Bebidas ilimitadas',
         'Toalla caliente para preparar la piel',
         'Diseño de barba ritual',
         'Aceite o bálsamo hidratante',
         'Cera fortalecedora',
     ]},
    {'name': 'Servicio Gold Dama', 'slug': 'servicio-gold-dama', 'price': 50000,
     'duration_minutes': 90,
     'description': 'Corte sencillo, Despunte recto en U o V, Lavado con shampoo específico, Tratamiento capilar nutritivo, Masaje capilar, Masaje cervical, Estilismo',
     'features': [
         'Corte sencillo (despunte recto, en forma de U o V)',
         'Lavado con shampoo específico',
         'Tratamiento capilar nutritivo',
         'Masaje capilar',
         'Masaje cervical',
         'Estilismo y peinado final',
     ]},
    {'name': 'Gold Exclusive', 'slug': 'gold-exclusive', 'price': 65000,
     'duration_minutes': 90, 'features': ['Corte', 'Lavado con shampoo específico', 'Masaje capilar', 'Masaje cervical', 'Estilismo', 'Arreglo de barba o diseño de cejas', 'Una (1) bebida nacional']},
    {'name': 'Servicio Diamond VIP Dama', 'slug': 'servicio-diamond-vip-dama', 'price': 70000,
     'duration_minutes': 120,
     # Espejado del Diamond VIP de hombres: "arreglo de barba" se reemplaza
     # por "hidratación profunda" (equivalente premium para cabello dama).
     'description': 'Corte sencillo, Despunte recto en U o V, Lavado con shampoo específico, Tratamiento capilar, Masaje ocular, Masaje capilar, Masaje cervical, Hidratación profunda, Estilismo, Servicio de definición opcional (valor agregado a consultar con el estilista)',
     'features': [
         'Corte sencillo (despunte recto, en U o V)',
         'Lavado con shampoo específico',
         'Tratamiento capilar',
         'Masaje ocular',
         'Masaje capilar',
         'Masaje cervical',
         'Hidratación profunda (en vez de arreglo de barba)',
         'Estilismo',
         'Servicio de definición opcional (valor agregado a consultar con el estilista)',
     ]},
    {'name': 'Diamond VIP', 'slug': 'diamond-vip', 'price': 115000,
     'duration_minutes': 120, 'features': ['Gold Exclusive', 'Beneficios Diamond']},
]

# Claves del diccionario que no son campos del modelo.
_META_KEYS = ('exclusive_to_frank',)

CANONICAL_SLUGS = frozenset(s['slug'] for s in CANONICAL_SERVICES)


def is_official(service):
    """¿Es un servicio de la lista oficial? (los demás se desactivan al arrancar)."""
    return getattr(service, 'slug', None) in CANONICAL_SLUGS


def sync_canonical_services(log=None):
    """Deja el catálogo como la lista oficial. Idempotente.

    `log`: función que recibe un texto (ej. `print` o `self.stdout.write`).
    Devuelve `{'created': [...slugs], 'updated': [...slugs],
    'deactivated': n, 'frank_assigned': [...slugs]}`.
    """
    from apps.cashflow.services import get_frank_barber
    from apps.services.models import Service

    def say(msg):
        if log is not None:
            log(msg)

    result = {'created': [], 'updated': [], 'deactivated': 0, 'frank_assigned': []}
    frank = None
    frank_looked_up = False

    with transaction.atomic():
        result['deactivated'] = (
            Service.objects.filter(is_active=True)
            .exclude(slug__in=CANONICAL_SLUGS)
            .update(is_active=False)
        )
        for order, entry in enumerate(CANONICAL_SERVICES):
            fields = {k: v for k, v in entry.items() if k not in _META_KEYS}
            slug = fields.pop('slug')
            fields.update(display_order=order, is_active=True)
            service = Service.objects.filter(slug=slug).first()
            if service is None:
                service = Service.objects.create(slug=slug, **fields)
                result['created'].append(slug)
            else:
                # El precio de un servicio que ya existe no se toca.
                fields.pop('price', None)
                for key, value in fields.items():
                    setattr(service, key, value)
                service.save()
                result['updated'].append(slug)

            if entry.get('exclusive_to_frank') and service.exclusive_barber_id is None:
                if not frank_looked_up:
                    frank = get_frank_barber()
                    frank_looked_up = True
                if frank is not None:
                    Service.objects.filter(pk=service.pk).update(exclusive_barber=frank)
                    result['frank_assigned'].append(slug)

    say(f"OK {len(CANONICAL_SERVICES)} servicios oficiales activos "
        f"({len(result['created'])} creados); {result['deactivated']} desactivados.")
    if result['frank_assigned']:
        say('Barbero exclusivo Frank asignado a: ' + ', '.join(result['frank_assigned']))
    return result
