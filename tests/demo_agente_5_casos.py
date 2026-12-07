"""
Script reproducible para ejecutar los 5 casos de prueba exigidos por el enunciado
y guardar las trazas JSON como evidencia para el informe y la defensa.

Uso desde la raíz del repositorio (con .venv activo):
  - Modo real (usa GEMINI_API_KEY de backend/.env y el modelo NLP real):
      python tests/demo_agente_5_casos.py --real
  - Modo simulado (offline, sin gastar cuota de Gemini; usa el clasificador NLP real):
      python tests/demo_agente_5_casos.py --simulado
"""
import argparse
import json
import os
import sys
import time
from pathlib import Path
from tempfile import TemporaryDirectory

RAIZ = Path(__file__).resolve().parent.parent
BACKEND_DIR = RAIZ / 'backend'
sys.path.insert(0, str(RAIZ))
sys.path.insert(0, str(BACKEND_DIR))

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings.pruebas_instalacion')

import django

django.setup()

from io import StringIO
from django.core.management import call_command

from core.exceptions import DomainException
from modules.agente.adapters.gemini_client import GeminiClient
from modules.agente.services.checkpoint import AlmacenCheckpoints, BitacoraTrazas
from modules.agente.services.orquestador import OrquestadorAgente
from modules.agente.tests import FakeGeminiClient
from modules.nlp.adapters.modelo_entrenado import ModeloNoDisponible
from modules.tickets.domain.models import Dispositivo, Ticket


CASOS = [
    (
        'caso_1_incidente_nlp',
        'Los equipos del laboratorio 2 reciben IP 169.254.12.4 y no obtienen dirección automática por DHCP.',
    ),
    (
        'caso_2_ruta_operativa',
        'Muéstrame las métricas de incidentes de los últimos 30 días y cuántos tickets hay registrados.',
    ),
    (
        'caso_2b_human_in_the_loop',
        'Hay latencia muy alta superior a 250 ms en el laboratorio 2; clasifica el incidente y crea un ticket.',
    ),
    (
        'caso_3_incompleta',
        'Tengo un problema con la red.',
    ),
    (
        'caso_4_fuera_de_alcance',
        'Dame una receta rápida para preparar lasaña de carne.',
    ),
    (
        'caso_5_fallo_prediccion',
        'La señal Wi-Fi en el tercer piso es muy débil y se desconecta cada cinco minutos.',
    ),
]


def _preparar_datos_base():
    call_command('migrate', verbosity=0)
    call_command('preparar_base', stdout=StringIO())
    dispositivo = Dispositivo.objects.create(
        nombre='Router-Lab-02',
        tipo='Router',
        ubicacion='Laboratorio 2',
    )
    Ticket.objects.create(
        titulo='Congestión Wi-Fi auditorio',
        descripcion='Muchos usuarios conectados y lentitud extrema durante la presentación.',
        dispositivo=dispositivo,
        estado='PENDIENTE_DIAGNOSTICO',
    )
    return dispositivo


def _fake_por_caso(clave: str, dispositivo_id: int) -> FakeGeminiClient:
    mapa = {
        'caso_1_incidente_nlp': FakeGeminiClient(
            {'especialista': 'incidente', 'confianza': 0.96, 'motivo': 'Reporta fallo DHCP concreto.'},
            [
                {'parts': [{'functionCall': {'name': 'clasificar_incidente_nlp', 'args': {'texto': CASOS[0][1]}}}]},
                {'parts': [{'functionCall': {'name': 'consultar_runbook', 'args': {'categoria': 'FALLO_DHCP'}}}]},
                {'parts': [{'text': 'Diagnóstico NLP: FALLO_DHCP. Sigue la Sección 5 del manual técnico (revisar servicio y pool DHCP).'}]},
            ],
        ),
        'caso_2_ruta_operativa': FakeGeminiClient(
            {'especialista': 'operacion', 'confianza': 0.94, 'motivo': 'Consulta métricas del sistema.'},
            [
                {'parts': [{'functionCall': {'name': 'obtener_metricas_red', 'args': {'dias': 30}}}]},
                {'parts': [{'text': 'En los últimos 30 días existe 1 ticket registrado en estado PENDIENTE_DIAGNOSTICO.'}]},
            ],
        ),
        'caso_2b_human_in_the_loop': FakeGeminiClient(
            {'especialista': 'incidente', 'confianza': 0.93, 'motivo': 'Incidente con solicitud explícita de crear ticket.'},
            [
                {'parts': [{'functionCall': {'name': 'clasificar_incidente_nlp', 'args': {'texto': CASOS[2][1]}}}]},
                {'parts': [{'functionCall': {'name': 'crear_ticket_incidente', 'args': {
                    'titulo': 'Latencia alta en Laboratorio 2',
                    'descripcion': CASOS[2][1],
                    'dispositivo_id': dispositivo_id,
                }}}]},
                {'parts': [{'text': 'Se creó el ticket tras recibir tu aprobación humana.'}]},
            ],
        ),
        'caso_3_incompleta': FakeGeminiClient(
            {'especialista': 'incidente', 'confianza': 0.35, 'motivo': 'Faltan síntomas y ubicación.'},
            [{'parts': [{'text': '¿Podrías detallar qué síntoma presentas (corte, lentitud, sin IP) y en qué dispositivo o sala ocurre?'}]}],
        ),
        'caso_4_fuera_de_alcance': FakeGeminiClient(
            {'especialista': 'fuera_de_alcance', 'confianza': 0.99, 'motivo': 'Tema ajeno a redes.'},
            [{'parts': [{'text': 'Esta solicitud está fuera del alcance de Mi Red. Solo atiendo incidentes y consultas de red.'}]}],
        ),
        'caso_5_fallo_prediccion': FakeGeminiClient(
            {'especialista': 'incidente', 'confianza': 0.95, 'motivo': 'Reporta señal Wi-Fi débil.'},
            [
                {'parts': [{'functionCall': {'name': 'clasificar_incidente_nlp', 'args': {'texto': CASOS[5][1]}}}]},
                {'parts': [{'text': 'El servicio de predicción NLP no está disponible en este momento (MODELO_NO_DISPONIBLE). Intenta nuevamente más tarde.'}]},
            ],
        ),
    }
    return mapa[clave]


def main():
    parser = argparse.ArgumentParser(description='Ejecuta los casos reproducibles del agente Mi Red.')
    grupo = parser.add_mutually_exclusive_group()
    grupo.add_argument('--real', action='store_true', help='Invoca la API real de Gemini usando GEMINI_API_KEY.')
    grupo.add_argument('--simulado', action='store_true', help='Usa cliente Gemini simulado y clasificador NLP real.')
    parser.add_argument('--salida', default='', help='Archivo JSON opcional donde guardar las evidencias.')
    args = parser.parse_args()

    modo_real = bool(args.real)
    dispositivo = _preparar_datos_base()
    evidencias = []

    with TemporaryDirectory() as tmp:
        checkpoints = AlmacenCheckpoints(directorio=Path(tmp) / 'checkpoints')
        bitacora = BitacoraTrazas(archivo=Path(tmp) / 'trazas.jsonl')

        for idx, (clave, entrada) in enumerate(CASOS):
            if modo_real and idx > 0:
                print('\n[Esperando 20 s para respetar el límite de 15 RPM del plan gratuito de Gemini...]')
                time.sleep(20)

            cliente = GeminiClient() if modo_real else _fake_por_caso(clave, dispositivo.id)
            predictor_fn = None
            if clave == 'caso_5_fallo_prediccion':
                def _fallo_simulado(_texto):
                    raise ModeloNoDisponible('Simulación controlada: servicio NLP no disponible.')
                predictor_fn = _fallo_simulado

            orquestador = OrquestadorAgente(
                cliente=cliente,
                almacen_checkpoints=checkpoints,
                bitacora=bitacora,
                predictor_fn=predictor_fn,
            )

            resultado = orquestador.atender(entrada)
            registro = resultado.a_dict()

            # Si se pausó por Human in the loop, reanudar aprobando para demostrar el ciclo completo
            if resultado.estado == 'PAUSADO_APROBACION' and resultado.checkpoint_id:
                final = orquestador.resolver_aprobacion(
                    checkpoint_id=resultado.checkpoint_id,
                    decision='aprobar',
                    motivo='Aprobación de demostración reproducible.',
                )
                registro = {
                    'fase_1_pausa': registro,
                    'fase_2_reanudado': final.a_dict(),
                }

            evidencias.append({'caso': clave, 'modo': 'real' if modo_real else 'simulado', 'resultado': registro})
            print(f'\n=== {clave} ===')
            print(json.dumps(registro, ensure_ascii=False, indent=2))

    if args.salida:
        Path(args.salida).write_text(json.dumps(evidencias, ensure_ascii=False, indent=2), encoding='utf-8')
        print(f'\nEvidencias guardadas en: {args.salida}')


if __name__ == '__main__':
    main()
