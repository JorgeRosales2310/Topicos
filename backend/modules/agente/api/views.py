"""Vistas DRF del Agente de Mesa de Ayuda Mi Red."""
import os

from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from core.exceptions import DomainException
from modules.agente.adapters.gemini_client import DEFAULT_GEMINI_MODEL
from modules.agente.api.serializers import AprobacionHumanaSerializer, ConsultaAgenteSerializer
from modules.agente.services.checkpoint import BitacoraTrazas
from modules.agente.services.orquestador import (
    MAX_LLAMADAS_HERRAMIENTAS,
    MAX_PASOS_BUCLE,
    OrquestadorAgente,
)
from modules.nlp.services.consulta_modelo import consultar_estado


class EstadoAgenteView(APIView):
    """GET /api/v1/agente/estado/ - Verifica disponibilidad de Gemini y del modelo NLP."""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        estado_nlp = consultar_estado()
        gemini_configurado = bool(os.environ.get('GEMINI_API_KEY', '').strip())
        return Response({
            'success': True,
            'data': {
                'gemini_configurado': gemini_configurado,
                'modelo_gemini': os.environ.get('GEMINI_MODEL', DEFAULT_GEMINI_MODEL),
                'modelo_enrutador': os.environ.get('GEMINI_ROUTER_MODEL', os.environ.get('GEMINI_MODEL', DEFAULT_GEMINI_MODEL)),
                'nlp_disponible': estado_nlp.get('pipeline_disponible', False),
                'patrones': [
                    'Router y especialistas',
                    'Tool use',
                    'Human in the loop',
                ],
                'limites': {
                    'max_pasos': MAX_PASOS_BUCLE,
                    'max_llamadas_herramientas': MAX_LLAMADAS_HERRAMIENTAS,
                    'umbral_confianza_enrutador': 0.6,
                },
            },
        })


class ConsultarAgenteView(APIView):
    """POST /api/v1/agente/consultar/ - Ejecuta el agente sobre una solicitud en lenguaje natural."""
    permission_classes = [IsAuthenticated]

    def post(self, request):
        serializer = ConsultaAgenteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        orquestador = OrquestadorAgente()
        try:
            resultado = orquestador.atender(
                mensaje=serializer.validated_data['mensaje'],
                request=request,
            )
        except DomainException as exc:
            return Response(
                {'success': False, 'error': {'code': exc.code, 'message': exc.message}},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )
        return Response({'success': True, 'data': resultado.a_dict()}, status=status.HTTP_200_OK)


class AprobarAccionAgenteView(APIView):
    """POST /api/v1/agente/aprobar/ - Reanuda un checkpoint pausado por Human in the loop."""
    permission_classes = [IsAuthenticated]

    def post(self, request):
        serializer = AprobacionHumanaSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        orquestador = OrquestadorAgente()
        try:
            resultado = orquestador.resolver_aprobacion(
                checkpoint_id=serializer.validated_data['checkpoint_id'],
                decision=serializer.validated_data['decision'],
                motivo=serializer.validated_data['motivo'],
                argumentos_editados=serializer.validated_data['argumentos_editados'],
                request=request,
            )
        except KeyError as exc:
            return Response(
                {'success': False, 'error': {'code': 'CHECKPOINT_NO_ENCONTRADO', 'message': str(exc).strip("'")}},
                status=status.HTTP_404_NOT_FOUND,
            )
        except ValueError as exc:
            return Response(
                {'success': False, 'error': {'code': 'CHECKPOINT_INVALIDO', 'message': str(exc)}},
                status=status.HTTP_400_BAD_REQUEST,
            )
        except DomainException as exc:
            return Response(
                {'success': False, 'error': {'code': exc.code, 'message': exc.message}},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )
        return Response({'success': True, 'data': resultado.a_dict()}, status=status.HTTP_200_OK)


class HistorialAgenteView(APIView):
    """GET /api/v1/agente/historial/ - Devuelve las trazas recientes registradas en JSONL."""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        try:
            limite = max(1, min(int(request.query_params.get('limite', 10)), 50))
        except (ValueError, TypeError):
            limite = 10
        registros = BitacoraTrazas().listar_recientes(limite=limite)
        return Response({'success': True, 'data': {'total': len(registros), 'registros': registros}})
