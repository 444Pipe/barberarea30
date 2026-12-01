from django.urls import path
from . import views, views_sedes

urlpatterns = [
    # Sedes y traslados (.specs/traslados-sedes/)
    path('sedes/', views_sedes.sedes_list, name='admin_sedes'),
    path('sedes/<int:pk>/', views_sedes.sedes_detail, name='admin_sede_detail'),
    path('barbers/<int:barber_id>/transfers/', views_sedes.barber_transfers, name='admin_barber_transfers'),
    path('barbers/<int:barber_id>/transfers/home/', views_sedes.barber_home_sede, name='admin_barber_home_sede'),
    path('barbers/<int:barber_id>/transfers/<int:transfer_id>/', views_sedes.barber_transfer_delete, name='admin_barber_transfer_delete'),
    path('barbers/', views.BarberAdminListCreateView.as_view(), name='admin_barber_list'),
    path('barbers/<int:pk>/', views.BarberAdminDetailView.as_view(), name='admin_barber_detail'),
    path('barbers/<int:barber_id>/stats/', views.barber_stats_view, name='admin_barber_stats'),
    path('barbers/<int:barber_id>/unavailability/', views.barber_unavailability_list, name='admin_barber_unavailability_list'),
    path('barbers/<int:barber_id>/unavailability/bulk/', views.barber_unavailability_bulk_create, name='admin_barber_unavailability_bulk'),
    path('barbers/<int:barber_id>/unavailability/bulk-delete/', views.barber_unavailability_bulk_delete, name='admin_barber_unavailability_bulk_delete'),
    path('barbers/<int:barber_id>/unavailability/conflicts/', views.barber_unavailability_conflicts, name='admin_barber_unavailability_conflicts'),
    path('barbers/<int:barber_id>/unavailability/<int:unavail_id>/', views.barber_unavailability_delete, name='admin_barber_unavailability_delete'),
    path('barbers/<int:barber_id>/work-hours/', views.barber_work_hours_list, name='admin_barber_work_hours'),
    path('barbers/<int:barber_id>/work-hours/mode/', views.barber_work_hours_mode, name='admin_barber_work_hours_mode'),
    path('barbers/<int:barber_id>/work-hours/<int:wh_id>/', views.barber_work_hours_delete, name='admin_barber_work_hours_delete'),
    path('gallery/', views.GalleryAdminListCreateView.as_view(), name='admin_gallery_list'),
    path('gallery/<int:pk>/', views.GalleryAdminDetailView.as_view(), name='admin_gallery_detail'),
    path('reels/', views.ReelAdminListCreateView.as_view(), name='admin_reel_list'),
    path('reels/<int:pk>/', views.ReelAdminDetailView.as_view(), name='admin_reel_detail'),
]
