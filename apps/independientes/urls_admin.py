"""`/api/admin/independiente/…` (spec 005)."""
from django.urls import path

from . import views

urlpatterns = [
    path('reservas/', views.reservas_view, name='indep_reservas'),   # spec 010
    path('servicios/', views.servicios_view, name='indep_servicios'),
    path('citas-por-cobrar/', views.citas_por_cobrar_view, name='indep_citas_por_cobrar'),
    path('cobros/', views.cobros_view, name='indep_cobros'),
    path('cobros/<int:cobro_id>/anular/', views.anular_cobro_view, name='indep_anular_cobro'),
    path('gastos/', views.gastos_view, name='indep_gastos'),
    path('gastos/<int:gasto_id>/anular/', views.anular_gasto_view, name='indep_anular_gasto'),
    path('resumen/', views.resumen_view, name='indep_resumen'),
    path('exportar.csv', views.exportar_csv_view, name='indep_exportar_csv'),
    path('bitacora/', views.bitacora_view, name='indep_bitacora'),
]
