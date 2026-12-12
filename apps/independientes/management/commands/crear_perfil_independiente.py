"""Crea (o vuelve a dejar en su sitio) un perfil de barbero independiente
enlazado a su barbero del local (spec 005, design §3.2). Idempotente.

    python manage.py crear_perfil_independiente --username cristian.barber \
        --nombre-publico "cristian.barber" --misma-persona-que cristian.admin \
        [--email correo@ejemplo.com] [--mover-portafolio]

1. Crea la cuenta (solo barbero, sin staff ni superusuario), su perfil y el
   `Barber` independiente enlazado (`misma_persona`) al barbero del local.
2. Copia del barbero del local solo la ficha pública: foto, especialidades,
   bio, color, orden, horario semanal, y lo deja en "horario a elección"
   (`only_custom_hours=True`): no tiene horas libres hasta que abra franjas.
3. NO copia franjas, bloqueos ni citas: empieza de cero.
4. Oculta al barbero del local (`is_available=False`: sin citas nuevas) y deja
   visible al independiente.
5. Con `--mover-portafolio`, pasa la galería y los reels al independiente.
6. Imprime una contraseña aleatoria (solo al crear la cuenta) y deja un
   evento `creacion` en su bitácora privada. Al AuditLog del local va solo un
   aviso genérico.

Correrlo otra vez no copia nada de nuevo (respeta lo que él haya cambiado):
solo revisa el enlace y vuelve a ocultar al del local / mostrar al independiente.
Para deshacer: soporte pone al independiente en `is_available=False` y al del
local en `True` (consola o /django-admin/).
"""
import copy
import secrets

from django.conf import settings
from django.contrib.auth.models import User
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.barbers.models import Barber, GalleryImage, Reel, problemas_de_independiente
from apps.users.models import UserProfile


class Command(BaseCommand):
    help = 'Crea el perfil de barbero independiente enlazado a su barbero del local (idempotente).'

    def add_arguments(self, parser):
        parser.add_argument('--username', required=True, help='Usuario del perfil independiente')
        parser.add_argument('--nombre-publico', required=True, dest='nombre_publico',
                            help='Nombre que se ve en la web')
        parser.add_argument('--email', default=None,
                            help='Correo (opcional; sin él no recibe avisos por correo)')
        parser.add_argument('--misma-persona-que', required=True, dest='misma_persona_que',
                            help='Usuario de la cuenta dueña del barbero del local (ej. cristian.admin)')
        parser.add_argument('--mover-portafolio', action='store_true', dest='mover_portafolio',
                            help='Pasar la galería y los reels del barbero del local al independiente')

    def handle(self, *args, **o):
        username = o['username'].strip()
        nombre = o['nombre_publico'].strip()
        if not username or not nombre:
            raise CommandError('--username y --nombre-publico no pueden ir vacíos.')
        if username.lower() in {u.lower() for u in getattr(settings, 'SOPORTE_USERNAMES', ())}:
            raise CommandError('Ese nombre de usuario está reservado para soporte.')

        dueno_local = User.objects.filter(username=o['misma_persona_que']).first()
        local = getattr(dueno_local, 'barber_profile', None) if dueno_local else None
        if local is None:
            raise CommandError(f'{o["misma_persona_que"]} no tiene un barbero del local.')
        if local.es_independiente:
            raise CommandError('--misma-persona-que debe ser la cuenta de un barbero del local.')
        if dueno_local.username == username:
            raise CommandError('El perfil independiente necesita una cuenta distinta a la del local.')

        with transaction.atomic():
            resultado = self._crear(username, nombre, o['email'], local, o['mover_portafolio'])

        indep, creado, clave, movidos = resultado
        self.stdout.write(self.style.SUCCESS(
            f'{"Perfil independiente creado" if creado else "Perfil independiente ya existía (revisado)"}: '
            f'{indep.display_name} (usuario {username}, barbero #{indep.pk}), '
            f'misma persona que {local.display_name} (#{local.pk}).'))
        self.stdout.write(f'- {local.display_name} del local: oculto (sin citas nuevas). '
                          f'Sus citas viejas se siguen cobrando en la caja del local.')
        self.stdout.write('- Horario a elección: no tiene horas libres hasta que abra sus franjas en "Mi horario".')
        if movidos is not None:
            self.stdout.write(f'- Portafolio movido: {movidos[0]} foto(s) y {movidos[1]} reel(s).')
        if clave:
            self.stdout.write(self.style.WARNING(
                f'Contraseña temporal: {clave}  — entrégala EN PRIVADO; que la cambie al entrar.'))

    def _crear(self, username, nombre, email, local, mover):
        user = User.objects.filter(username=username).first()
        clave = None
        if user is None:
            clave = secrets.token_urlsafe(12)
            user = User.objects.create_user(username=username, password=clave, email=email or '')
        else:
            if user.is_staff or user.is_superuser:
                raise CommandError(f'{username} es una cuenta de staff o superusuario: '
                                   'un perfil independiente es una cuenta solo de barbero.')
            if email is not None and user.email != email:
                user.email = email
                user.save(update_fields=['email'])
        if not user.is_active:
            user.is_active = True
            user.save(update_fields=['is_active'])

        profile, _ = UserProfile.objects.get_or_create(
            user=user, defaults={'role': 'barber', 'barbershop': local.barbershop})
        if profile.role != 'barber':
            raise CommandError(f'{username} tiene el rol "{profile.get_role_display()}": '
                               'un perfil independiente es solo de barbero.')

        indep = Barber.objects.filter(user=user).first()
        otro = Barber.objects.filter(misma_persona=local).exclude(user=user).first()
        if otro is not None:
            raise CommandError(f'{local.display_name} ya está enlazado a otro perfil independiente '
                               f'(barbero #{otro.pk}).')
        creado = indep is None
        if creado:
            indep = Barber(
                user=user, barbershop=local.barbershop, display_name=nombre,
                avatar=local.avatar.name if local.avatar else None, bio=local.bio,
                color_tag=local.color_tag, display_order=local.display_order,
                schedule=copy.deepcopy(local.schedule or {}), only_custom_hours=True,
                commission_percentage=0, es_independiente=True, misma_persona=local,
                is_available=True,
            )
        else:
            if not indep.es_independiente:
                raise CommandError(f'{username} ya tiene un barbero del local (#{indep.pk}); '
                                   'no se convierte en independiente.')
            if indep.misma_persona_id not in (None, local.pk):
                raise CommandError(f'{username} está enlazado a otro barbero del local.')
            indep.misma_persona = local
            indep.is_available = True
        problemas = problemas_de_independiente(indep)
        if problemas:
            raise CommandError(' '.join(problemas))
        indep.save()
        if creado:
            indep.specialties.set(local.specialties.all())

        if local.is_available:
            local.is_available = False
            local.save(update_fields=['is_available'])

        movidos = None
        if mover:
            movidos = (GalleryImage.objects.filter(barber=local).update(barber=indep),
                       Reel.objects.filter(barber=local).update(barber=indep))

        if creado:
            from apps.analytics.models import AuditLog
            from apps.independientes.services import registrar_evento
            registrar_evento(indep, None, 'creacion', None, enlazado_a=local.pk,
                             portafolio_movido=bool(mover))
            AuditLog.objects.create(
                user=None, action='update', model_name='Barber', object_id=local.pk,
                object_repr=str(local.display_name)[:300],
                changes={'is_available': [True, False]},
                extra_data={'msg': f'Se creó un perfil independiente enlazado a {local.display_name}; '
                                   f'{local.display_name} del local ya no recibe citas nuevas.'},
            )
        return indep, creado, clave, movidos
