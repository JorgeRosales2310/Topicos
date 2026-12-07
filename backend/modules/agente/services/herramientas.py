"""
Patrón 1 · Tool use: contrato tipado de herramientas y registro ejecutable.
Conecta el agente con el servicio real de predicción NLP y los modelos de Mi Red.
"""
from dataclasses import dataclass
from typing import Any, Callable, Dict, List, Optional

from django.db.models import Q
from rest_framework.exceptions import APIException, ValidationError

from modules.agente.domain.runbook import buscar_en_runbook, obtener_procedimiento
from modules.nlp.adapters.modelo_entrenado import ModeloNoDisponible, predecir_diagnostico
from modules.nlp.services.diagnostico_service import diagnosticar_ticket
from modules.reports.services.report_service import extraer_metricas
from modules.tickets.domain.models import Dispositivo, Ticket, TicketEstado
from modules.tickets.services.usuario_service import resolver_usuario_negocio


@dataclass
class Herramienta:
    nombre: str
    descripcion: str
    parametros: Dict[str, Any]
    requeridos: List[str]
    funcion: Callable[..., Dict[str, Any]]

    def a_gemini(self) -> Dict[str, Any]:
        """Serializa el contrato de la herramienta al formato functionDeclaration de Gemini."""
        return {
            'name': self.nombre,
            'description': self.descripcion,
            'parameters': {
                'type': 'OBJECT',
                'properties': self.parametros,
                'required': self.requeridos,
            },
        }


class RegistroHerramientas:
    """Catálogo acotado de herramientas permitidas para un especialista."""

    def __init__(self, herramientas: Optional[List[Herramienta]] = None):
        self._herramientas: Dict[str, Herramienta] = {}
        for herramienta in (herramientas or []):
            self.registrar(herramienta)

    def registrar(self, herramienta: Herramienta) -> None:
        self._herramientas[herramienta.nombre] = herramienta

    def obtener(self, nombre: str) -> Optional[Herramienta]:
        return self._herramientas.get(nombre)

    def nombres(self) -> List[str]:
        return list(self._herramientas.keys())

    def a_gemini(self) -> List[Dict[str, Any]]:
        return [h.a_gemini() for h in self._herramientas.values()]

    def ejecutar(self, nombre: str, argumentos: Dict[str, Any]) -> Dict[str, Any]:
        herramienta = self._herramientas.get(nombre)
        if herramienta is None:
            return {
                'ok': False,
                'error_codigo': 'HERRAMIENTA_NO_PERMITIDA',
                'mensaje': f'La herramienta "{nombre}" no está habilitada para este especialista.',
            }
        try:
            args = argumentos if isinstance(argumentos, dict) else {}
            return herramienta.funcion(**args)
        except TypeError as exc:
            return {
                'ok': False,
                'error_codigo': 'ARGUMENTOS_INVALIDOS',
                'mensaje': f'Argumentos inválidos para {nombre}: {exc}',
            }
        except Exception as exc:
            return {
                'ok': False,
                'error_codigo': 'ERROR_HERRAMIENTA',
                'mensaje': f'Error al ejecutar {nombre}: {exc}',
            }


def construir_herramientas_incidente(
    request=None,
    predictor_fn: Optional[Callable[[str], Dict[str, Any]]] = None,
    diagnosticar_fn: Optional[Callable[..., Dict[str, Any]]] = None,
) -> RegistroHerramientas:
    """Herramientas del especialista en atención de incidentes de red."""
    predecir = predictor_fn or predecir_diagnostico
    diagnosticar = diagnosticar_fn or diagnosticar_ticket

    def clasificar_incidente_nlp(texto: str) -> Dict[str, Any]:
        limpio = (texto or '').strip()
        if len(limpio) < 10 or len(limpio) > 2000:
            return {
                'ok': False,
                'error_codigo': 'TEXTO_INVALIDO',
                'mensaje': 'La descripción para el clasificador NLP debe tener entre 10 y 2000 caracteres.',
            }
        try:
            prediccion = predecir(limpio)
        except ModeloNoDisponible as exc:
            return {
                'ok': False,
                'error_codigo': 'MODELO_NO_DISPONIBLE',
                'mensaje': str(exc.detail),
            }
        except Exception as exc:
            return {
                'ok': False,
                'error_codigo': 'ERROR_PREDICCION',
                'mensaje': f'El servicio de predicción NLP falló: {exc}',
            }
        return {
            'ok': True,
            'categoria_predecida': prediccion['categoria_predecida'],
            'probabilidad': prediccion['probabilidad'],
            'tiempo_inferencia_ms': prediccion['tiempo_inferencia_ms'],
        }

    def consultar_runbook(categoria: str) -> Dict[str, Any]:
        procedimiento = obtener_procedimiento(categoria)
        if not procedimiento:
            return {
                'ok': False,
                'error_codigo': 'CATEGORIA_NO_ENCONTRADA',
                'mensaje': f'No existe un procedimiento documentado para la categoría "{categoria}".',
            }
        return {'ok': True, 'procedimiento': procedimiento}

    def listar_dispositivos(buscar: str = '') -> Dict[str, Any]:
        qs = Dispositivo.objects.order_by('nombre')
        termino = (buscar or '').strip()
        if termino:
            qs = qs.filter(
                Q(nombre__icontains=termino)
                | Q(tipo__icontains=termino)
                | Q(ubicacion__icontains=termino)
            )
        dispositivos = [
            {
                'id': d.id,
                'nombre': d.nombre,
                'tipo': d.tipo,
                'ubicacion': d.ubicacion,
            }
            for d in qs[:15]
        ]
        return {'ok': True, 'total': len(dispositivos), 'dispositivos': dispositivos}

    def crear_ticket_incidente(
        titulo: str,
        descripcion: str,
        dispositivo_id: Optional[int] = None,
    ) -> Dict[str, Any]:
        titulo_limpio = (titulo or '').strip()
        desc_limpia = (descripcion or '').strip()
        if not titulo_limpio or len(titulo_limpio) > 255:
            return {
                'ok': False,
                'error_codigo': 'TITULO_INVALIDO',
                'mensaje': 'El título del ticket es obligatorio y no puede superar 255 caracteres.',
            }
        if len(desc_limpia) < 10 or len(desc_limpia) > 2000:
            return {
                'ok': False,
                'error_codigo': 'DESCRIPCION_INVALIDA',
                'mensaje': 'La descripción del ticket debe tener entre 10 y 2000 caracteres.',
            }

        dispositivo = None
        if dispositivo_id not in (None, ''):
            try:
                dispositivo = Dispositivo.objects.get(pk=int(dispositivo_id))
            except (Dispositivo.DoesNotExist, ValueError, TypeError):
                return {
                    'ok': False,
                    'error_codigo': 'DISPOSITIVO_NO_ENCONTRADO',
                    'mensaje': f'No se encontró el dispositivo con ID {dispositivo_id}.',
                }
        else:
            dispositivo = Dispositivo.objects.order_by('id').first()

        usuario_negocio = None
        if request is not None and getattr(request, 'user', None) and request.user.is_authenticated:
            usuario_negocio = resolver_usuario_negocio(request.user)

        ticket = Ticket.objects.create(
            titulo=titulo_limpio,
            descripcion=desc_limpia,
            dispositivo=dispositivo,
            usuario=usuario_negocio,
            estado=TicketEstado.PENDIENTE_DIAGNOSTICO,
        )
        return {
            'ok': True,
            'ticket_id': ticket.id,
            'titulo': ticket.titulo,
            'estado': ticket.estado,
            'dispositivo': dispositivo.nombre if dispositivo else None,
        }

    def diagnosticar_ticket_pendiente(ticket_id: int) -> Dict[str, Any]:
        try:
            tid = int(ticket_id)
            if tid <= 0:
                raise ValueError('ID inválido')
        except (ValueError, TypeError):
            return {
                'ok': False,
                'error_codigo': 'TICKET_ID_INVALIDO',
                'mensaje': 'El ticket_id debe ser un número entero positivo.',
            }

        try:
            resultado = diagnosticar(ticket_id=tid, request=request)
        except ModeloNoDisponible as exc:
            return {
                'ok': False,
                'error_codigo': 'MODELO_NO_DISPONIBLE',
                'mensaje': str(exc.detail),
            }
        except (ValidationError, APIException) as exc:
            return {
                'ok': False,
                'error_codigo': 'ERROR_DIAGNOSTICO_TICKET',
                'mensaje': str(getattr(exc, 'detail', exc)),
            }
        except Exception as exc:
            return {
                'ok': False,
                'error_codigo': 'TICKET_NO_ENCONTRADO',
                'mensaje': f'No se pudo diagnosticar el ticket #{tid}: {exc}',
            }

        return {'ok': True, **resultado}

    return RegistroHerramientas([
        Herramienta(
            nombre='clasificar_incidente_nlp',
            descripcion=(
                'Invoca el clasificador NLP real del primer parcial de Mi Red para predecir la categoría '
                'de un incidente de red (SENAL_DEBIL, LATENCIA_ALTA, RIESGO_SEGURIDAD_DNS, CONGESTION_WIFI, '
                'FALLO_DHCP o FUNCIONAMIENTO_NORMAL), devolviendo categoría, probabilidad y tiempo en ms. '
                'Úsala SIEMPRE que el usuario describa un síntoma o problema de red.'
            ),
            parametros={
                'texto': {
                    'type': 'STRING',
                    'description': 'Descripción detallada del incidente de red (entre 10 y 2000 caracteres).',
                },
            },
            requeridos=['texto'],
            funcion=clasificar_incidente_nlp,
        ),
        Herramienta(
            nombre='consultar_runbook',
            descripcion=(
                'Obtiene el procedimiento documentado oficial del manual técnico de Mi Red para una categoría '
                'devuelta por el clasificador NLP, incluyendo sección, severidad sugerida y pasos de remediación.'
            ),
            parametros={
                'categoria': {
                    'type': 'STRING',
                    'description': 'Categoría exacta: SENAL_DEBIL, LATENCIA_ALTA, RIESGO_SEGURIDAD_DNS, CONGESTION_WIFI, FALLO_DHCP o FUNCIONAMIENTO_NORMAL.',
                },
            },
            requeridos=['categoria'],
            funcion=consultar_runbook,
        ),
        Herramienta(
            nombre='listar_dispositivos',
            descripcion='Lista dispositivos de red registrados en el catálogo de Mi Red (opcionalmente filtrando por nombre, tipo o ubicación).',
            parametros={
                'buscar': {
                    'type': 'STRING',
                    'description': 'Texto opcional para filtrar por nombre, tipo o ubicación.',
                },
            },
            requeridos=[],
            funcion=listar_dispositivos,
        ),
        Herramienta(
            nombre='crear_ticket_incidente',
            descripcion=(
                'Registra un nuevo ticket de incidente en la base de datos de Mi Red con estado PENDIENTE_DIAGNOSTICO. '
                'Úsala SOLO cuando el usuario solicite explícitamente registrar, crear o abrir un ticket. '
                'Esta operación requiere aprobación humana antes de ejecutarse.'
            ),
            parametros={
                'titulo': {
                    'type': 'STRING',
                    'description': 'Título breve y claro del incidente de red.',
                },
                'descripcion': {
                    'type': 'STRING',
                    'description': 'Descripción completa de los síntomas reportados (10 a 2000 caracteres).',
                },
                'dispositivo_id': {
                    'type': 'INTEGER',
                    'description': 'ID numérico opcional del dispositivo afectado obtenido con listar_dispositivos.',
                },
            },
            requeridos=['titulo', 'descripcion'],
            funcion=crear_ticket_incidente,
        ),
        Herramienta(
            nombre='diagnosticar_ticket_pendiente',
            descripcion=(
                'Ejecuta el diagnóstico NLP oficial sobre un ticket existente en estado PENDIENTE_DIAGNOSTICO '
                'y guarda la categoría, probabilidad y nuevo estado DIAGNOSTICADO en la base de datos. '
                'Úsala SOLO cuando el usuario indique un número/ID de ticket para diagnosticar y guardar. '
                'Requiere aprobación humana antes de modificar el ticket.'
            ),
            parametros={
                'ticket_id': {
                    'type': 'INTEGER',
                    'description': 'ID numérico del ticket pendiente a diagnosticar.',
                },
            },
            requeridos=['ticket_id'],
            funcion=diagnosticar_ticket_pendiente,
        ),
    ])


def construir_herramientas_operacion() -> RegistroHerramientas:
    """Herramientas de solo lectura del especialista en consulta operativa y manuales."""

    def consultar_tickets(
        estado: str = '',
        categoria: str = '',
        limite: int = 10,
    ) -> Dict[str, Any]:
        try:
            lim = max(1, min(int(limite), 20))
        except (ValueError, TypeError):
            lim = 10

        qs = Ticket.objects.select_related('dispositivo', 'usuario').order_by('-fecha_creacion', '-id')
        if estado:
            qs = qs.filter(estado=estado.strip().upper())
        if categoria:
            qs = qs.filter(categoria_predecida=categoria.strip().upper())

        total_coincidencias = qs.count()
        items = [
            {
                'id': t.id,
                'titulo': t.titulo,
                'estado': t.estado,
                'categoria': t.categoria_predecida,
                'probabilidad': float(t.probabilidad) if t.probabilidad is not None else None,
                'prioridad': t.prioridad,
                'dispositivo': t.dispositivo.nombre if t.dispositivo else None,
                'fecha_creacion': t.fecha_creacion.isoformat() if t.fecha_creacion else None,
            }
            for t in qs[:lim]
        ]
        return {'ok': True, 'total_coincidencias': total_coincidencias, 'tickets': items}

    def obtener_metricas_red(dias: int = 7) -> Dict[str, Any]:
        try:
            ventana = max(1, min(int(dias), 365))
        except (ValueError, TypeError):
            ventana = 7
        metricas = extraer_metricas(dias=ventana)
        return {'ok': True, 'metricas': metricas}

    def listar_dispositivos(buscar: str = '') -> Dict[str, Any]:
        qs = Dispositivo.objects.order_by('nombre')
        termino = (buscar or '').strip()
        if termino:
            qs = qs.filter(
                Q(nombre__icontains=termino)
                | Q(tipo__icontains=termino)
                | Q(ubicacion__icontains=termino)
            )
        dispositivos = [
            {
                'id': d.id,
                'nombre': d.nombre,
                'tipo': d.tipo,
                'ubicacion': d.ubicacion,
            }
            for d in qs[:15]
        ]
        return {'ok': True, 'total': len(dispositivos), 'dispositivos': dispositivos}

    def buscar_manual_red(consulta: str = '') -> Dict[str, Any]:
        resultados = buscar_en_runbook(consulta)
        return {
            'ok': True,
            'total': len(resultados),
            'secciones': [
                {
                    'categoria': item['categoria'],
                    'seccion': item['seccion'],
                    'titulo': item['titulo'],
                    'severidad_sugerida': item['severidad_sugerida'],
                    'pasos_remediacion': item['pasos_remediacion'],
                    'verificacion': item['verificacion'],
                }
                for item in resultados
            ],
        }

    return RegistroHerramientas([
        Herramienta(
            nombre='consultar_tickets',
            descripcion='Consulta tickets reales en la base de datos de Mi Red filtrando opcionalmente por estado o categoría NLP.',
            parametros={
                'estado': {
                    'type': 'STRING',
                    'description': 'Filtro opcional de estado: PENDIENTE_DIAGNOSTICO, DIAGNOSTICADO, EN_PROCESO o RESUELTO.',
                },
                'categoria': {
                    'type': 'STRING',
                    'description': 'Filtro opcional por categoría NLP.',
                },
                'limite': {
                    'type': 'INTEGER',
                    'description': 'Cantidad máxima de tickets a devolver (1 a 20).',
                },
            },
            requeridos=[],
            funcion=consultar_tickets,
        ),
        Herramienta(
            nombre='obtener_metricas_red',
            descripcion='Obtiene métricas operativas reales de Mi Red (volumen de tickets, top categorías, probabilidad NLP promedio, distribución por estado y prioridad).',
            parametros={
                'dias': {
                    'type': 'INTEGER',
                    'description': 'Ventana de días para las métricas (1 a 365; por defecto 7).',
                },
            },
            requeridos=[],
            funcion=obtener_metricas_red,
        ),
        Herramienta(
            nombre='listar_dispositivos',
            descripcion='Lista dispositivos de red registrados en Mi Red.',
            parametros={
                'buscar': {
                    'type': 'STRING',
                    'description': 'Texto opcional para buscar por nombre, tipo o ubicación.',
                },
            },
            requeridos=[],
            funcion=listar_dispositivos,
        ),
        Herramienta(
            nombre='buscar_manual_red',
            descripcion='Busca procedimientos y guías documentadas en el manual técnico (runbook) de Mi Red.',
            parametros={
                'consulta': {
                    'type': 'STRING',
                    'description': 'Palabra clave o categoría de red (ej. DHCP, DNS, latencia, Wi-Fi, señal).',
                },
            },
            requeridos=['consulta'],
            funcion=buscar_manual_red,
        ),
    ])
