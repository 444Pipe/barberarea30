from django.urls import path
from . import views

urlpatterns = [
    path('barbers/', views.BarberPublicListView.as_view(), name='barber_list'),
    path('barbers/<int:barber_id>/availability/',
         views.barber_availability_view, name='barber_availability'),
    path('barberos-nativos/', views.obtener_barberos_nativos, name='barberos_nativos'),
    # Spec 007: barberos de /reservar/ en el orden de la web.
    path('reserva/barberos/', views.reserva_barberos_view, name='reserva_barberos'),
    path('gallery/', views.GalleryPublicListView.as_view(), name='gallery_list'),
    path('reels/', views.ReelPublicListView.as_view(), name='reel_list'),
]
