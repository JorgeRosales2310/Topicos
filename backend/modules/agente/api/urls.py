from django.urls import path

from modules.agente.api.views import (
    AprobarAccionAgenteView,
    ConsultarAgenteView,
    EstadoAgenteView,
    HistorialAgenteView,
)

urlpatterns = [
    path('estado/', EstadoAgenteView.as_view(), name='agente-estado'),
    path('consultar/', ConsultarAgenteView.as_view(), name='agente-consultar'),
    path('aprobar/', AprobarAccionAgenteView.as_view(), name='agente-aprobar'),
    path('historial/', HistorialAgenteView.as_view(), name='agente-historial'),
]
