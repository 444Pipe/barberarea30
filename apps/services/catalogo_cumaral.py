"""Carta de la sede Cumaral (nov-2026). Precios dados por el dueño.

La usan seed.py y el comando seed_services: los dos desactivan en cada
arranque todo servicio que no esté en su lista oficial, así que un servicio
de Cumaral que no figure aquí desaparece en el siguiente deploy.

Las duraciones NO las dio el dueño: copian las del servicio equivalente de
Restrepo (corte 60 min, corte con barba 80, cejas 15). Se pueden ajustar aquí.
"""

SERVICIOS_CUMARAL = [
    {'name': 'Cejas', 'slug': 'cumaral-cejas', 'sede': 'cumaral', 'price': 4000,
     'duration_minutes': 15, 'features': ['Diseño de cejas']},
    {'name': 'Corte base', 'slug': 'cumaral-corte-base', 'sede': 'cumaral', 'price': 25000,
     'duration_minutes': 60, 'features': ['Corte']},
    {'name': 'Corte solo tijera', 'slug': 'cumaral-corte-solo-tijera', 'sede': 'cumaral', 'price': 30000,
     'duration_minutes': 60, 'features': ['Corte a tijera']},
    {'name': 'Corte + barba', 'slug': 'cumaral-corte-barba', 'sede': 'cumaral', 'price': 32000,
     'duration_minutes': 80, 'features': ['Corte', 'Barba']},
]
