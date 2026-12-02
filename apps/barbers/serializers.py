from rest_framework import serializers
from .models import Barber, GalleryImage, Reel
from apps.services.serializers import ServiceSerializer


class BarberListSerializer(serializers.ModelSerializer):
    """Serializer público para lista de barberos activos."""
    specialties = ServiceSerializer(many=True, read_only=True)

    class Meta:
        model = Barber
        fields = ['id', 'display_name', 'avatar', 'bio', 'specialties',
                  'is_available', 'color_tag', 'total_cuts', 'rating',
                  'sede', 'sede_label', 'uses_cashflow', 'sede_today', 'sede_today_label']
        read_only_fields = ['sede', 'sede_label', 'uses_cashflow', 'sede_today', 'sede_today_label']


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
    sedes_vigentes = serializers.SerializerMethodField()
    citas_fuera_de_sede = serializers.SerializerMethodField()

    class Meta:
        model = Barber
        fields = ['id', 'display_name', 'username', 'email', 'avatar', 'phone',
                  'bio', 'specialties', 'specialty_ids', 'is_available',
                  'schedule', 'color_tag', 'total_cuts', 'rating', 'commission_percentage', 'created_at',
                  'only_custom_hours', 'sede', 'sede_label', 'uses_cashflow',
                  'sede_today', 'sede_today_label', 'sedes_vigentes', 'citas_fuera_de_sede',
                  'new_username', 'new_password']
        # Se cambia desde el modal de horario (/work-hours/mode/), no desde la ficha.
        read_only_fields = ['only_custom_hours', 'sede_label', 'uses_cashflow',
                            'sede_today', 'sede_today_label']

    def get_sedes_vigentes(self, obj):
        return obj.sedes_vigentes()

    def get_citas_fuera_de_sede(self, obj):
        # Citas activas que quedaron en una sede donde el barbero ya no atiende
        # ese día (traslado o cambio de sede base): alguien debe llamar al cliente.
        from .views_sedes import citas_fuera_de_sede
        return len(citas_fuera_de_sede(obj))

    def validate(self, attrs):
        from django.contrib.auth.models import User

        # La sede BASE se puede cambiar libremente (dic-2026): cada cita guarda su
        # propia sede, así que mover al barbero no reescribe su historia ni saca
        # ventas de la caja. Tampoco hay tope de barberos (dueño, 1-dic-2026).
        # Para ir unos días a otra sede sin cambiar la base están los traslados.
        if self.instance is None:
            # Validate custom username uniqueness
            # (una cuenta huérfana de un barbero eliminado sí se puede reutilizar)
            from .accounts import es_huerfano
            new_username = attrs.get('new_username', '').strip()
            existente = User.objects.filter(username=new_username).first() if new_username else None
            if existente is not None and not es_huerfano(existente):
                raise serializers.ValidationError({"new_username": "Ese nombre de usuario ya está en uso."})
        return super().validate(attrs)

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

        # Update User credentials if provided (only for superadmins)
        request = self.context.get('request')
        is_superadmin = request and hasattr(request.user, 'profile') and request.user.profile.role == 'superadmin'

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
                user_modified = True
                
            if user_modified:
                instance.user.save()

        for attr, value in validated_data.items():
            setattr(instance, attr, value)
        instance.save()
        
        if specialties is not None:
            instance.specialties.set(specialties)
            
        return instance


class GalleryImageSerializer(serializers.ModelSerializer):
    barber_name = serializers.CharField(source='barber.display_name', read_only=True, default=None)

    class Meta:
        model = GalleryImage
        fields = ['id', 'image', 'title', 'barber', 'barber_name', 'display_order', 'created_at']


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
            'id', 'video', 'thumbnail', 'title', 'description',
            'barber', 'barber_name', 'display_order', 'is_active', 'created_at'
        ]
