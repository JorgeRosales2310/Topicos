"""Serializers de validación de entrada para los endpoints del agente."""
from rest_framework import serializers


class ConsultaAgenteSerializer(serializers.Serializer):
    mensaje = serializers.CharField(
        min_length=3,
        max_length=2000,
        trim_whitespace=True,
        error_messages={
            'blank': 'Escribe una solicitud para el agente.',
            'min_length': 'La solicitud debe tener al menos 3 caracteres.',
            'max_length': 'La solicitud no puede superar los 2000 caracteres.',
        },
    )


class AprobacionHumanaSerializer(serializers.Serializer):
    checkpoint_id = serializers.CharField(max_length=100, trim_whitespace=True)
    decision = serializers.ChoiceField(choices=['aprobar', 'editar', 'rechazar'])
    motivo = serializers.CharField(max_length=500, required=False, allow_blank=True, default='')
    argumentos_editados = serializers.DictField(required=False, allow_null=True, default=None)
