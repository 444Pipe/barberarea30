from django.urls import path
from . import views

urlpatterns = [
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
    path('barbers/<int:barber_id>/commission-rules/', views.barber_commission_rules, name='admin_barber_commission_rules'),
    path('barbers/<int:barber_id>/servicios/', views.barber_servicios_view, name='admin_barber_servicios'),
    path('barbers/<int:barber_id>/commission-rules/<int:rule_id>/', views.barber_commission_rule_delete, name='admin_barber_commission_rule_delete'),
    path('gallery/', views.GalleryAdminListCreateView.as_view(), name='admin_gallery_list'),
    path('gallery/<int:pk>/', views.GalleryAdminDetailView.as_view(), name='admin_gallery_detail'),
    path('reels/', views.ReelAdminListCreateView.as_view(), name='admin_reel_list'),
    path('reels/<int:pk>/', views.ReelAdminDetailView.as_view(), name='admin_reel_detail'),
]
