"""Seed services, barbershop, and default admin user."""
from django.core.management.base import BaseCommand
from django.contrib.auth.models import User

from apps.services.catalog import sync_canonical_services
from apps.users.models import Barbershop, UserProfile
from apps.barbers.models import Barber


class Command(BaseCommand):
    help = 'Seed initial data: services, barbershop, and default admin user'

    def handle(self, *args, **options):
        # ─── Services ──────────────────────────
        # La lista oficial vive en apps/services/catalog.py (la misma que usa
        # seed.py en cada arranque). Desde dic-2026 (spec 002) este comando ya
        # NO pisa los precios: los de un servicio que ya existe los manejan los
        # socios desde el panel. Lo usa también /init-soporte/.
        sync_canonical_services(log=lambda msg: self.stdout.write(self.style.SUCCESS(msg)))

        # ─── Barbershop ──────────────────────────
        shop, created = Barbershop.objects.get_or_create(
            name='Área 30 Barber Club',
            defaults={
                'address': 'C.C. Sunrise, Restrepo - Meta, Colombia',
                'phone': '+57 312 487 9250',
                'whatsapp': '573112651032',
                'instagram': '@area30barberclub',
                'tiktok': '@area30barberclub',
            }
        )
        action = 'creada' if created else 'ya existía'
        self.stdout.write(self.style.SUCCESS(f'OK Barbería "{shop.name}" {action}'))

        # ─── Admin User ──────────────────────────
        admin_user, created = User.objects.get_or_create(
            username='admin',
            defaults={
                'first_name': 'Admin',
                'last_name': 'Área 30',
                'email': 'admin@area30.co',
                'is_staff': True,
            }
        )
        if created:
            admin_user.set_password('admin123')
            admin_user.save()

        UserProfile.objects.update_or_create(
            user=admin_user,
            defaults={
                'role': 'superadmin',
                'barbershop': shop,
                'phone': '+57 312 487 9250',
            }
        )
        self.stdout.write(self.style.SUCCESS(
            f'OK Usuario admin {"creado (pass: admin123)" if created else "ya existía"}'
        ))

        self.stdout.write(self.style.SUCCESS('\nOK Seed completado exitosamente'))
