from rest_framework import serializers
from .models import Barber, BarberServiceCommission, GalleryImage, Reel
from . import images
from apps.services.serializers import ServiceSerializer


class BarberServiceCommissionSerializer(serializers.ModelSerializer):
    """Excepción de comisión por servicio (spec 006), solo lectura. Se cambia
    por `commission-rules/` (solo socios), nunca desde la ficha del barbero."""
    service_id = serializers.IntegerField(read_only=True)
    service_name = serializers.CharField(source='service.name', read_only=True)
    updated_by = serializers.SerializerMethodField()

    class Meta:
        model = BarberServiceCommission
        fields = ['id', 'service_id', 'service_name', 'percentage', 'updated_by', 'updated_at']
        read_only_fields = fields

    def get_updated_by(self, obj):
        user = obj.updated_by or obj.created_by
        return (user.get_full_name() or user.username) if user else None


class BarberListSerializer(serializers.ModelSerializer):
    """Serializer público para lista de barberos activos."""
    specialties = ServiceSerializer(many=True, read_only=True)
    # Spec 005: la web lo usa para no contar al independiente en "El primero libre".
    independiente = serializers.BooleanField(source='es_independiente', read_only=True)
    # Fotos livianas (dic-2026): `avatar` sigue siendo el original.
    avatar_src = serializers.SerializerMethodField()
    avatar_srcset = serializers.SerializerMethodField()

    class Meta:
        model = Barber
        fields = ['id', 'display_name', 'avatar', 'avatar_src', 'avatar_srcset', 'bio', 'specialties',
                  'is_available', 'color_tag', 'total_cuts', 'rating', 'independiente']

    def get_avatar_src(self, obj):
        return images.foto(images.url_de(obj.avatar))

    def get_avatar_srcset(self, obj):
        return images.foto_srcset(images.url_de(obj.avatar))


def es_huerfano_reemplazable(user):
    """La cuenta actual del barbero se puede cambiar por otra solo si es una
    cuenta de barbero (nunca la de un socio o admin con perfil de barbero)."""
    from .accounts import es_login_de_barbero
    return es_login_de_barbero(user)


class BarberAdminSerializer(serializers.ModelSerializer):
    """Serializer completo para administración."""
    specialties = ServiceSerializer(many=True, read_only=True)
    specialty_ids = serializers.PrimaryKeyRelatedField(
        many=True, write_only=True, source='specialties',
        queryset=__import__('apps.services.models', fromlist=['Service']).Service.objects.all(),
        required=False
    )
    username = serializers.CharField(source='user.username', read_only=True)
    email = serializers.CharField(source='user.email', read_only=True)
    # Write-only: credenciales personalizadas al crear
    new_username = serializers.CharField(write_only=True, required=False, allow_blank=True)
    new_password = serializers.CharField(write_only=True, required=False, allow_blank=True)
    # Excepciones de comisión por servicio (spec 006): solo lectura, para la
    # insignia de la tarjeta y la sección del modal.
    service_commissions = BarberServiceCommissionSerializer(many=True, read_only=True)
    # Spec 005 (P-10): cuenta de un socio o del personal del panel. El modal
    # deshabilita usuario y clave, y el servidor rechaza cambiarlos.
    cuenta_protegida = serializers.SerializerMethodField()
    # Spec 007: "Presta todos los servicios" (0) o "N servicios" en la tarjeta.
    servicios_count = serializers.SerializerMethodField()
    # Spec 007 (CA-26): sin ninguna hora libre en 7 días. Solo en la LISTA de
    # Barberos (la vista lo pide por contexto); en el detalle va None.
    sin_horas_7d = serializers.SerializerMethodField()
    # Fotos livianas (dic-2026): miniatura para la lista y el modal.
    avatar_mini = serializers.SerializerMethodField()
    # Ficha vieja del local de quien hoy atiende con su perfil independiente
    # (Cristian): la tarjeta no debe decir "Inactivo" (22-dic-2026).
    atiende_independiente = serializers.SerializerMethodField()
    # Spec 010: estado de la agenda del perfil independiente ("Activo" si tiene
    # horas libres). También sale en la ficha vieja del local de esa persona.
    # Es disponibilidad, que ya es pública: nada de su plata ni de sus citas.
    agenda_independiente = serializers.SerializerMethodField()

    class Meta:
        model = Barber
        fields = ['id', 'display_name', 'username', 'email', 'avatar', 'avatar_mini', 'phone',
                  'bio', 'specialties', 'specialty_ids', 'is_available',
                  'schedule', 'color_tag', 'total_cuts', 'rating', 'commission_percentage', 'created_at',
                  'only_custom_hours',
                  'service_commissions',
                  'cuenta_protegida',
                  'servicios_count', 'sin_horas_7d', 'atiende_independiente',
                  'agenda_independiente',
                  'new_username', 'new_password']
        # Se cambia desde el modal de horario (/work-hours/mode/), no desde la ficha.
        read_only_fields = ['only_custom_hours']

    def get_avatar_mini(self, obj):
        return images.avatar_thumb(obj, px=240)

    def validate_avatar(self, value):
        return images.reducir_subida(value)

    def get_atiende_independiente(self, obj):
        if obj.is_available:
            return False
        # OneToOne inverso: sin enlace, getattr devuelve None.
        perfil = getattr(obj, 'misma_persona_de', None)
        return bool(perfil and perfil.is_available)

    def get_cuenta_protegida(self, obj):
        from .accounts import es_cuenta_protegida
        return es_cuenta_protegida(obj.user if obj.user_id else None)

    def get_servicios_count(self, obj):
        from apps.bookings.validators import offered_service_ids
        return len(offered_service_ids(obj))

    def get_sin_horas_7d(self, obj):
        if not self.context.get('con_sin_horas'):
            return None
        return self._estado_agenda(obj)['estado'] == 'sin_agenda'

    def _estado_agenda(self, barber):
        """Una sola vez por barbero: lo usan dos campos de la lista."""
        if not hasattr(barber, '_estado_agenda'):
            from .availability import estado_agenda
            barber._estado_agenda = estado_agenda(barber, shop_days=self.context.get('shop_days'))
        return barber._estado_agenda

    def get_agenda_independiente(self, obj):
        if not self.context.get('con_sin_horas'):
            return None
        if obj.es_independiente:
            return self._estado_agenda(obj)
        # Ficha oculta del local: también en pausa ("Inactivo · Reservas en pausa").
        perfil = getattr(obj, 'misma_persona_de', None)
        if perfil and not obj.is_available:
            return self._estado_agenda(perfil)
        return None

    def validate(self, attrs):
        from django.contrib.auth.models import User

        self._validar_perfil_independiente(attrs)
        self._validar_cuenta_protegida(attrs)

        # Solo los socios cambian el % base del perfil (spec 006, tarea 6.3;
        # Juan, 11-dic-2026). Si escribe otro rol del panel, el valor se
        # ignora y el resto de la ficha se guarda igual: el modal siempre
        # manda el campo, aunque el admin no lo pueda tocar.
        request = self.context.get('request')
        user = getattr(request, 'user', None)
        if 'commission_percentage' in attrs and user is not None and user.is_authenticated:
            profile = getattr(user, 'profile', None)
            if not (profile and profile.is_superadmin):
                attrs.pop('commission_percentage')

        # Sin tope de barberos (dueño, 1-dic-2026).
        if self.instance is None:
            # Validate custom username uniqueness
            # (una cuenta huérfana de un barbero eliminado sí se puede reutilizar)
            from .accounts import es_huerfano
            new_username = attrs.get('new_username', '').strip()
            existente = User.objects.filter(username=new_username).first() if new_username else None
            if existente is not None and not es_huerfano(existente):
                raise serializers.ValidationError({"new_username": "Ese nombre de usuario ya está en uso."})
        return super().validate(attrs)

    def _validar_perfil_independiente(self, attrs):
        """Guardias del perfil independiente (spec 005) en el modal de Barberos.

        - Nadie crea ni renombra una cuenta con un usuario de soporte
          (`SOPORTE_USERNAMES`): sería volverse soporte.
        - La cuenta (usuario/clave) de un independiente no se cambia desde aquí:
          la maneja soporte por consola o `/django-admin/`.
        - El barbero del local enlazado como "misma persona" (Cristian) no se
          vuelve a mostrar en la web: solo soporte puede.
        """
        from django.conf import settings
        from apps.independientes.acceso import es_soporte
        from .models import problemas_de_independiente

        request = self.context.get('request')
        user = getattr(request, 'user', None)
        new_username = (attrs.get('new_username') or '').strip()
        if new_username and new_username.lower() in {u.lower() for u in settings.SOPORTE_USERNAMES}:
            raise serializers.ValidationError({'new_username': 'Ese nombre de usuario está reservado.'})

        instance = self.instance
        if instance is None:
            return
        if instance.es_independiente:
            if new_username or (attrs.get('new_password') or '').strip():
                raise serializers.ValidationError({
                    'new_username': 'La cuenta del perfil independiente la cambia soporte '
                                    '(consola o /django-admin/), no este formulario.'})
            problemas = problemas_de_independiente(instance)
            if problemas:
                raise serializers.ValidationError({'non_field_errors': problemas})
        enlazado = instance.pk and type(instance).objects.filter(misma_persona_id=instance.pk).exists()
        if enlazado and attrs.get('is_available') and not instance.is_available and not es_soporte(user):
            raise serializers.ValidationError({
                'is_available': f'{instance.display_name} ya no recibe citas nuevas: ahora tiene su '
                                'perfil independiente. Solo soporte puede volver a mostrarlo.'})

    def _validar_cuenta_protegida(self, attrs):
        """Spec 005 (P-10, R-6): el modal no renombra ni le cambia la clave a la
        cuenta de un socio o del personal del panel. Pasó en una prueba: Camilo
        dejó `cristian.admin` como `cristian`, y en el siguiente arranque el seed
        creó otro `cristian.admin` y desactivó su `Partner` real.

        El modal siempre manda el usuario actual: igual o vacío no es un cambio.
        Solo cuenta lo que pide un socio (a los demás roles `update` les ignora
        las credenciales, como siempre). Crear un barbero no pasa por aquí.
        """
        from .accounts import MENSAJE_CUENTA_PROTEGIDA, es_cuenta_protegida

        instance = self.instance
        if instance is None or not instance.user_id or not self._lo_pide_un_socio():
            return
        new_username = (attrs.get('new_username') or '').strip()
        new_password = (attrs.get('new_password') or '').strip()
        cambia_usuario = bool(new_username) and new_username != instance.user.username
        if not (cambia_usuario or new_password):
            return
        if es_cuenta_protegida(instance.user):
            campo = 'new_username' if cambia_usuario else 'new_password'
            raise serializers.ValidationError({campo: MENSAJE_CUENTA_PROTEGIDA})

    def _lo_pide_un_socio(self):
        request = self.context.get('request')
        profile = getattr(getattr(request, 'user', None), 'profile', None)
        return bool(profile and profile.role == 'superadmin')

    def create(self, validated_data):
        from django.contrib.auth.models import User
        from apps.users.models import Barbershop, UserProfile

        # 1. Determinar username y password
        display_name = validated_data.get('display_name', 'Barbero')
        custom_username = validated_data.pop('new_username', '').strip()
        custom_password = validated_data.pop('new_password', '').strip()

        if custom_username:
            username = custom_username
        else:
            # Auto-generar desde el nombre
            username = display_name.lower().replace(' ', '_')
            base_username = username
            counter = 1
            while User.objects.filter(username=username).exists():
                username = f"{base_username}_{counter}"
                counter += 1

        password = custom_password if custom_password else 'area30barber'

        # Si ese usuario es la cuenta que dejó un barbero eliminado, se reutiliza
        # (con la contraseña nueva) en vez de crear otra.
        user = User.objects.filter(username=username).first() if custom_username else None
        if user is not None:
            user.set_password(password)
            user.is_active = True
            user.save()
        else:
            user = User.objects.create_user(
                username=username,
                password=password
            )

        # Guardar credenciales en el objeto para retornarlas en la view
        user._plain_password = password

        # 2. Assign default Barbershop
        barbershop = Barbershop.objects.first()
        if not barbershop:
            barbershop = Barbershop.objects.create(name="Área 30 Barber Club")

        # 3. Save Barber
        specialties = validated_data.pop('specialties', [])
        barber = Barber.objects.create(
            user=user,
            barbershop=barbershop,
            **validated_data
        )

        if specialties:
            barber.specialties.set(specialties)

        # 4. Create UserProfile con rol barbero
        UserProfile.objects.get_or_create(user=user, defaults={'role': 'barber'})

        # Adjuntar credenciales al barber para que la view las retorne
        barber._created_username = username
        barber._created_password = password

        return barber

    def update(self, instance, validated_data):
        specialties = validated_data.pop('specialties', None)
        new_username = validated_data.pop('new_username', '').strip()
        new_password = validated_data.pop('new_password', '').strip()

        # Update User credentials if provided (only for superadmins).
        # La cuenta de un socio o del personal ya se rechazó en validate (P-10).
        is_superadmin = self._lo_pide_un_socio()

        user_modified = False
        if is_superadmin:
            if new_username and new_username != instance.user.username:
                from django.contrib.auth.models import User
                from .accounts import enlazar_login, es_huerfano
                otro = User.objects.exclude(pk=instance.user.pk).filter(username=new_username).first()
                if otro is not None and es_huerfano(otro) and es_huerfano_reemplazable(instance.user):
                    # Es la cuenta que quedó de un perfil eliminado (el barbero sigue
                    # entrando con ella): se le enlaza y la actual se da de baja.
                    enlazar_login(instance, otro, password=new_password or None)
                    new_password = ''
                elif otro is not None:
                    raise serializers.ValidationError({"new_username": "Ese nombre de usuario ya está en uso."})
                else:
                    instance.user.username = new_username
                    user_modified = True

            if new_password:
                instance.user.set_password(new_password)
                # Un barbero dado de baja (spec 005, P-10) vuelve a entrar si un
                # socio le pone clave nueva desde aquí.
                if not instance.user.is_active:
                    instance.user.is_active = True
                user_modified = True

            if user_modified:
                instance.user.save()

        for attr, value in validated_data.items():
            setattr(instance, attr, value)
        instance.save()

        # H-1 (spec 007): en un PUT multipart sin `specialty_ids`, DRF entrega
        # una lista vacía y cada "Guardar" del modal dejaba al barbero sin
        # "Servicios que presta". Solo se cambia si el campo vino de verdad; el
        # modal la guarda aparte con /api/admin/barbers/<id>/servicios/.
        initial = getattr(self, 'initial_data', None) or {}
        if specialties is not None and 'specialty_ids' in initial:
            instance.specialties.set(specialties)

        return instance


class GalleryImageSerializer(serializers.ModelSerializer):
    barber_name = serializers.CharField(source='barber.display_name', read_only=True, default=None)

    class Meta:
        model = GalleryImage
        fields = ['id', 'image', 'image_src', 'image_srcset', 'image_grande',
                  'title', 'barber', 'barber_name', 'display_order', 'created_at']

    # Fotos livianas (dic-2026): `image` sigue siendo el original.
    image_src = serializers.SerializerMethodField()
    image_srcset = serializers.SerializerMethodField()
    image_grande = serializers.SerializerMethodField()

    def get_image_src(self, obj):
        return images.foto(images.url_de(obj.image))

    def get_image_srcset(self, obj):
        return images.foto_srcset(images.url_de(obj.image))

    def get_image_grande(self, obj):
        return images.foto_grande(images.url_de(obj.image))

    def validate_image(self, value):
        return images.reducir_subida(value)


class AvailabilitySlotSerializer(serializers.Serializer):
    """Representación de un slot de tiempo disponible."""
    time = serializers.TimeField()
    available = serializers.BooleanField()


class ReelSerializer(serializers.ModelSerializer):
    """Serializer para Reels — público y admin."""
    barber_name = serializers.CharField(source='barber.display_name', read_only=True, default=None)

    class Meta:
        model = Reel
        fields = [
            'id', 'video', 'thumbnail', 'thumbnail_src', 'title', 'description',
            'barber', 'barber_name', 'display_order', 'is_active', 'created_at'
        ]

    # Portada liviana (dic-2026): `thumbnail` sigue siendo el original.
    thumbnail_src = serializers.SerializerMethodField()

    def get_thumbnail_src(self, obj):
        return images.foto(images.url_de(obj.thumbnail))

    def validate_thumbnail(self, value):
        return images.reducir_subida(value)
