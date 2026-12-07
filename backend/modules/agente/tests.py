"""
Pruebas automatizadas del Agente de Mesa de Ayuda "Mi Red".
Cubre los cinco escenarios exigidos por el proyecto final más límites, Human in the loop y endpoints API.

Ejecutar con base SQLite en memoria (sin conectar a Supabase):
    python backend/manage.py test modules.agente --settings=config.settings.pruebas_instalacion
"""
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.db import connection
from django.test import TransactionTestCase, override_settings
from rest_framework.test import APIClient

from modules.agente.domain.modelos import EstadoEjecucion
from modules.agente.services.checkpoint import AlmacenCheckpoints, BitacoraTrazas
from modules.agente.services.orquestador import OrquestadorAgente
from modules.autenticacion.domain.models import AuditLog, UserProfile
from modules.nlp.adapters.modelo_entrenado import ModeloNoDisponible
from modules.tickets.domain.models import Dispositivo, Ticket, Usuario


class FakeGeminiClient:
    """Cliente determinista que simula respuestas de Gemini (structured output + functionCall)."""

    def __init__(self, respuesta_ruta, turnos_especialista):
        self.api_key = 'fake-key'
        self.model = 'gemini-2.5-flash-test'
        self.router_model = 'gemini-2.5-flash-test'
        self._respuesta_ruta = respuesta_ruta
        self._turnos = list(turnos_especialista)
        self.historial_llamadas = []

    def completar_estructurado(self, sistema, mensaje_usuario, esquema_json, modelo=None):
        self.historial_llamadas.append(('estructurado', mensaje_usuario))
        return dict(self._respuesta_ruta)

    def completar_con_herramientas(self, sistema, mensajes, declaraciones_herramientas=None, modelo=None):
        self.historial_llamadas.append(('herramientas', len(mensajes)))
        if not self._turnos:
            return {'parts': [{'text': 'Respuesta de cierre.'}]}
        return self._turnos.pop(0)


class PruebasAgenteMiRed(TransactionTestCase):
    """Suite reproducible de los 5 escenarios obligatorios + Human in the loop + límites."""

    def setUp(self):
        self.tmpdir = TemporaryDirectory()
        self.checkpoints = AlmacenCheckpoints(directorio=Path(self.tmpdir.name) / 'checkpoints')
        self.bitacora = BitacoraTrazas(archivo=Path(self.tmpdir.name) / 'trazas.jsonl')
        call_command('preparar_base', stdout=StringIO())
        self.dispositivo = Dispositivo.objects.create(
            nombre='Router-Lab-02',
            tipo='Router',
            ubicacion='Laboratorio 2',
        )
        self.usuario_django = get_user_model().objects.create_user(
            username='tecnico_prueba',
            password='clave-de-prueba-123',
        )
        UserProfile.objects.create(user=self.usuario_django, role='ADMIN')

    def tearDown(self):
        self.tmpdir.cleanup()
        with connection.schema_editor() as editor:
            for modelo in [Ticket, Dispositivo, Usuario, AuditLog]:
                try:
                    editor.delete_model(modelo)
                except Exception:
                    pass

    def _crear_orquestador(self, fake_gemini, predictor_fn=None, max_pasos=5):
        return OrquestadorAgente(
            cliente=fake_gemini,
            almacen_checkpoints=self.checkpoints,
            bitacora=self.bitacora,
            predictor_fn=predictor_fn,
            max_pasos=max_pasos,
        )

    def test_caso_1_incidente_valido_usa_modelo_nlp_del_primer_parcial(self):
        """Caso 1: Solicitud válida de incidente usa el clasificador NLP real + manual técnico."""
        texto_incidente = (
            'Los equipos del laboratorio 2 reciben IP 169.254.12.4 y no obtienen dirección '
            'automática del servidor DHCP al conectarse.'
        )
        fake_gemini = FakeGeminiClient(
            respuesta_ruta={
                'especialista': 'incidente',
                'confianza': 0.96,
                'motivo': 'Reporta fallo concreto de asignación de dirección IP por DHCP.',
            },
            turnos_especialista=[
                {
                    'parts': [{
                        'functionCall': {
                            'name': 'clasificar_incidente_nlp',
                            'args': {'texto': texto_incidente},
                        }
                    }]
                },
                {
                    'parts': [{
                        'functionCall': {
                            'name': 'consultar_runbook',
                            'args': {'categoria': 'FALLO_DHCP'},
                        }
                    }]
                },
                {
                    'parts': [{
                        'text': (
                            'El clasificador NLP identificó FALLO_DHCP. Según la Sección 5 '
                            '(Asignación dinámica de direcciones IP), verifica que el servicio DHCP '
                            'esté activo y que el pool de direcciones no esté agotado.'
                        )
                    }]
                },
            ],
        )

        # Usa el predictor real si pipeline.joblib está disponible; de lo contrario valida el contrato
        orquestador = self._crear_orquestador(fake_gemini)
        resultado = orquestador.atender(texto_incidente)

        self.assertEqual(resultado.estado, EstadoEjecucion.COMPLETADO.value)
        self.assertEqual(resultado.ruta.especialista_final, 'incidente')
        self.assertIn('Router y especialistas', resultado.patrones_activados)
        self.assertIn('Tool use', resultado.patrones_activados)
        self.assertIsNotNone(resultado.diagnostico_nlp)
        self.assertIn('categoria_predecida', resultado.diagnostico_nlp)
        self.assertEqual(resultado.llamadas_herramientas, 2)
        self.assertEqual(len(resultado.errores), 0)
        self.assertEqual(len(self.bitacora.listar_recientes()), 1)

    def test_caso_2a_ruta_operativa_distinta_sin_invocar_nlp(self):
        """Caso 2 (Ruta distinta): Consulta operativa deriva al especialista de solo lectura sin usar NLP."""
        Ticket.objects.create(
            titulo='Corte en AP Piso 1',
            descripcion='Señal muy débil en el pasillo principal del primer piso.',
            dispositivo=self.dispositivo,
            estado='PENDIENTE_DIAGNOSTICO',
        )
        fake_gemini = FakeGeminiClient(
            respuesta_ruta={
                'especialista': 'operacion',
                'confianza': 0.94,
                'motivo': 'Consulta métricas operativas de tickets sin reportar un incidente nuevo.',
            },
            turnos_especialista=[
                {
                    'parts': [{
                        'functionCall': {
                            'name': 'obtener_metricas_red',
                            'args': {'dias': 30},
                        }
                    }]
                },
                {
                    'parts': [{
                        'text': 'Actualmente hay 1 ticket registrado en el sistema en estado PENDIENTE_DIAGNOSTICO.'
                    }]
                },
            ],
        )

        orquestador = self._crear_orquestador(fake_gemini)
        resultado = orquestador.atender('Muéstrame las métricas de tickets de los últimos 30 días.')

        self.assertEqual(resultado.estado, EstadoEjecucion.COMPLETADO.value)
        self.assertEqual(resultado.ruta.especialista_final, 'operacion')
        self.assertIsNone(resultado.diagnostico_nlp)
        self.assertEqual(resultado.llamadas_herramientas, 1)
        herramientas_traza = [
            ev.detalle['herramienta'] for ev in resultado.traza if ev.tipo == 'herramienta'
        ]
        self.assertEqual(herramientas_traza, ['obtener_metricas_red'])

    def test_caso_2b_human_in_the_loop_pausa_edita_aprueba_y_crea_ticket(self):
        """Caso 2 (Human in the loop): Pausa antes de crear ticket, permite editar y ejecuta al aprobar."""
        fake_gemini = FakeGeminiClient(
            respuesta_ruta={
                'especialista': 'incidente',
                'confianza': 0.93,
                'motivo': 'Reporta latencia alta y solicita abrir un ticket.',
            },
            turnos_especialista=[
                {
                    'parts': [{
                        'functionCall': {
                            'name': 'clasificar_incidente_nlp',
                            'args': {'texto': 'Ping superior a 250 ms y cortes en videollamadas en laboratorio 2.'},
                        }
                    }]
                },
                {
                    'parts': [{
                        'functionCall': {
                            'name': 'crear_ticket_incidente',
                            'args': {
                                'titulo': 'Latencia alta Lab 2',
                                'descripcion': 'Ping superior a 250 ms y cortes en videollamadas en laboratorio 2.',
                                'dispositivo_id': self.dispositivo.id,
                            },
                        }
                    }]
                },
                {
                    'parts': [{
                        'text': 'Ticket creado correctamente tras tu aprobación con el título actualizado.'
                    }]
                },
            ],
        )

        orquestador = self._crear_orquestador(
            fake_gemini,
            predictor_fn=lambda texto: {
                'categoria_predecida': 'LATENCIA_ALTA',
                'probabilidad': 0.985,
                'tiempo_inferencia_ms': 4,
            },
        )
        pausado = orquestador.atender('Hay mucha latencia en el laboratorio 2, crea un ticket.')

        # 1. Verifica pausa duradera y que todavía NO se creó el ticket
        self.assertEqual(pausado.estado, EstadoEjecucion.PAUSADO_APROBACION.value)
        self.assertIsNotNone(pausado.checkpoint_id)
        self.assertEqual(pausado.accion_pendiente.herramienta, 'crear_ticket_incidente')
        self.assertIn('Human in the loop', pausado.patrones_activados)
        self.assertEqual(Ticket.objects.count(), 0)
        self.assertIsNotNone(self.checkpoints.cargar(pausado.checkpoint_id))

        # 2. Persona edita el título y aprueba
        final = orquestador.resolver_aprobacion(
            checkpoint_id=pausado.checkpoint_id,
            decision='editar',
            motivo='Título ajustado por supervisor.',
            argumentos_editados={'titulo': 'Latencia alta confirmada - Lab 2'},
        )

        self.assertEqual(final.estado, EstadoEjecucion.COMPLETADO.value)
        self.assertEqual(Ticket.objects.count(), 1)
        ticket = Ticket.objects.first()
        self.assertEqual(ticket.titulo, 'Latencia alta confirmada - Lab 2')
        self.assertEqual(ticket.estado, 'PENDIENTE_DIAGNOSTICO')
        self.assertIsNone(self.checkpoints.cargar(pausado.checkpoint_id))

    def test_caso_2c_human_in_the_loop_rechazo_evita_escritura(self):
        """Caso 2 (Human in the loop - rechazo): Si la persona rechaza, no se escribe en la BD."""
        fake_gemini = FakeGeminiClient(
            respuesta_ruta={
                'especialista': 'incidente',
                'confianza': 0.91,
                'motivo': 'Solicita registrar ticket de red.',
            },
            turnos_especialista=[
                {
                    'parts': [{
                        'functionCall': {
                            'name': 'crear_ticket_incidente',
                            'args': {
                                'titulo': 'Ticket duplicado',
                                'descripcion': 'Problema ya reportado anteriormente en sala 1.',
                                'dispositivo_id': self.dispositivo.id,
                            },
                        }
                    }]
                },
                {
                    'parts': [{
                        'text': 'Entendido, se respetó tu rechazo y no se creó ningún ticket.'
                    }]
                },
            ],
        )

        orquestador = self._crear_orquestador(fake_gemini)
        pausado = orquestador.atender('Crea un ticket por el problema de la sala 1.')
        self.assertEqual(pausado.estado, EstadoEjecucion.PAUSADO_APROBACION.value)

        final = orquestador.resolver_aprobacion(
            checkpoint_id=pausado.checkpoint_id,
            decision='rechazar',
            motivo='Ya existe un ticket abierto para ese incidente.',
        )

        self.assertEqual(final.estado, EstadoEjecucion.COMPLETADO.value)
        self.assertEqual(Ticket.objects.count(), 0)
        self.assertIn('rechazo', final.respuesta.lower())

    def test_caso_3_solicitud_incompleta_pide_informacion_adicional(self):
        """Caso 3: Baja confianza (< 0.6) deriva obligatoriamente a aclaración sin usar herramientas."""
        fake_gemini = FakeGeminiClient(
            respuesta_ruta={
                'especialista': 'incidente',
                'confianza': 0.35,  # Debajo del umbral 0.60 -> el código fuerza 'aclarar'
                'motivo': 'Mensaje demasiado genérico sin síntomas ni ubicación.',
            },
            turnos_especialista=[
                {
                    'parts': [{
                        'text': (
                            'Para ayudarte mejor, indícame: 1) ¿Qué síntomas notas (corte total, lentitud o sin IP)? '
                            '2) ¿En qué dispositivo o sala ocurre?'
                        )
                    }]
                }
            ],
        )

        orquestador = self._crear_orquestador(fake_gemini)
        resultado = orquestador.atender('Tengo un problema con la red.')

        self.assertEqual(resultado.estado, EstadoEjecucion.COMPLETADO.value)
        self.assertEqual(resultado.ruta.especialista_final, 'aclarar')
        self.assertTrue(resultado.ruta.derivado_por_baja_confianza)
        self.assertEqual(resultado.llamadas_herramientas, 0)
        self.assertIsNone(resultado.diagnostico_nlp)

    def test_caso_4_solicitud_fuera_de_alcance(self):
        """Caso 4: Solicitud ajena al dominio de redes es rechazada sin invocar herramientas."""
        fake_gemini = FakeGeminiClient(
            respuesta_ruta={
                'especialista': 'fuera_de_alcance',
                'confianza': 0.99,
                'motivo': 'La consulta es sobre cocina, ajena a incidentes de red.',
            },
            turnos_especialista=[
                {
                    'parts': [{
                        'text': (
                            'Lo siento, solo atiendo consultas relacionadas con incidentes de red, '
                            'tickets, dispositivos y métricas de Mi Red.'
                        )
                    }]
                }
            ],
        )

        orquestador = self._crear_orquestador(fake_gemini)
        resultado = orquestador.atender('Dame una receta rápida para preparar lasaña.')

        self.assertEqual(resultado.estado, EstadoEjecucion.COMPLETADO.value)
        self.assertEqual(resultado.ruta.especialista_final, 'fuera_de_alcance')
        self.assertEqual(resultado.llamadas_herramientas, 0)
        self.assertIsNone(resultado.diagnostico_nlp)

    def test_caso_5_fallo_servicio_prediccion_respuesta_clara(self):
        """Caso 5: Si el servicio de predicción NLP falla, se registra el error y se informa claramente."""
        def predictor_roto(_texto):
            raise ModeloNoDisponible('Pipeline NLP no encontrado en artifacts/pipeline.joblib.')

        fake_gemini = FakeGeminiClient(
            respuesta_ruta={
                'especialista': 'incidente',
                'confianza': 0.95,
                'motivo': 'Incidente de señal Wi-Fi débil.',
            },
            turnos_especialista=[
                {
                    'parts': [{
                        'functionCall': {
                            'name': 'clasificar_incidente_nlp',
                            'args': {'texto': 'La señal Wi-Fi se cae constantemente en el tercer piso.'},
                        }
                    }]
                },
                {
                    'parts': [{
                        'text': (
                            'El servicio de predicción NLP no está disponible en este momento '
                            '(MODELO_NO_DISPONIBLE), por lo que no es posible clasificar automáticamente '
                            'el incidente. Por favor intenta más tarde o contacta al administrador.'
                        )
                    }]
                },
            ],
        )

        orquestador = self._crear_orquestador(fake_gemini, predictor_fn=predictor_roto)
        resultado = orquestador.atender('La señal Wi-Fi se cae constantemente en el tercer piso.')

        self.assertEqual(resultado.estado, EstadoEjecucion.COMPLETADO.value)
        self.assertIsNone(resultado.diagnostico_nlp)
        self.assertEqual(len(resultado.errores), 1)
        self.assertEqual(resultado.errores[0]['error']['error_codigo'], 'MODELO_NO_DISPONIBLE')
        self.assertIn('no está disponible', resultado.respuesta.lower())

    def test_limite_tope_de_pasos_evita_bucle_infinito(self):
        """Verifica que el bucle acotado detiene llamadas repetitivas al alcanzar max_pasos."""
        llamada_infinita = {
            'parts': [{
                'functionCall': {
                    'name': 'listar_dispositivos',
                    'args': {'buscar': ''},
                }
            }]
        }
        fake_gemini = FakeGeminiClient(
            respuesta_ruta={
                'especialista': 'operacion',
                'confianza': 0.95,
                'motivo': 'Consulta dispositivos.',
            },
            turnos_especialista=[llamada_infinita, llamada_infinita, llamada_infinita],
        )
        orquestador = self._crear_orquestador(fake_gemini, max_pasos=2)
        resultado = orquestador.atender('Lista todos los dispositivos disponibles.')

        self.assertEqual(resultado.estado, EstadoEjecucion.COMPLETADO.value)
        self.assertTrue(any(e.get('error_codigo') == 'TOPE_PASOS' for e in resultado.errores))

    def test_endpoints_api_validacion_y_flujo_completo(self):
        """Verifica autenticación JWT, validación 400 y flujo REST de /api/v1/agente/."""
        client = APIClient()
        login = client.post(
            '/api/v1/auth/login/',
            {'username': 'tecnico_prueba', 'password': 'clave-de-prueba-123'},
            format='json',
        )
        self.assertEqual(login.status_code, 200)
        client.credentials(HTTP_AUTHORIZATION='Bearer ' + login.json()['token'])

        # Validación de entrada vacía / demasiado corta -> 400
        invalida = client.post('/api/v1/agente/consultar/', {'mensaje': 'hi'}, format='json')
        self.assertEqual(invalida.status_code, 400)

        # Estado del agente
        estado = client.get('/api/v1/agente/estado/')
        self.assertEqual(estado.status_code, 200)
        self.assertTrue(estado.json()['success'])

        # Consulta válida con cliente Gemini parcheado
        fake_gemini = FakeGeminiClient(
            respuesta_ruta={'especialista': 'fuera_de_alcance', 'confianza': 0.98, 'motivo': 'Tema ajeno.'},
            turnos_especialista=[{'parts': [{'text': 'Solo atiendo temas de Mi Red.'}]}],
        )
        with override_settings(AGENTE_LOGS_DIR=self.tmpdir.name), patch(
            'modules.agente.services.orquestador.GeminiClient',
            return_value=fake_gemini,
        ):
            consulta = client.post(
                '/api/v1/agente/consultar/',
                {'mensaje': 'Cuéntame un chiste corto'},
                format='json',
            )
            self.assertEqual(consulta.status_code, 200)
            data = consulta.json()['data']
            self.assertEqual(data['ruta']['especialista_final'], 'fuera_de_alcance')

            # Historial devuelve el registro recién ejecutado
            historial = client.get('/api/v1/agente/historial/')
            self.assertEqual(historial.status_code, 200)
            self.assertEqual(historial.json()['data']['total'], 1)

            # Checkpoint inexistente -> 404
            not_found = client.post(
                '/api/v1/agente/aprobar/',
                {'checkpoint_id': 'no-existe', 'decision': 'aprobar'},
                format='json',
            )
            self.assertEqual(not_found.status_code, 404)
