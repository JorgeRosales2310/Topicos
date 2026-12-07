"""
Orquestador principal del Agente de Mesa de Ayuda "Mi Red".
Combina los tres patrones seleccionados en un mismo flujo trazable:
  1. Patrón 7 · Router y especialistas (clasificación con umbral de confianza + aislamiento de herramientas)
  2. Patrón 1 · Tool use (bucle acotado con herramientas reales, incluido el clasificador NLP del 1.er parcial)
  3. Patrón 9 · Human in the loop (política de riesgo en código + pausa duradera antes de escribir en BD)
"""
from time import perf_counter
from typing import Any, Callable, Dict, List, Optional
from uuid import uuid4

from modules.agente.adapters.gemini_client import (
    GeminiClient,
    extraer_llamadas_herramienta,
    extraer_texto,
)
from modules.agente.domain.modelos import (
    DecisionHumana,
    EspecialistaTipo,
    EstadoEjecucion,
    EventoTraza,
    NivelRiesgo,
    ResultadoAgente,
    Ruta,
)
from modules.agente.services.checkpoint import AlmacenCheckpoints, BitacoraTrazas
from modules.agente.services.enrutador import Enrutador, UMBRAL_CONFIANZA_POR_DEFECTO
from modules.agente.services.herramientas import (
    RegistroHerramientas,
    construir_herramientas_incidente,
    construir_herramientas_operacion,
)
from modules.agente.services.politica import PoliticaAprobacion

MAX_PASOS_BUCLE = 5
MAX_LLAMADAS_HERRAMIENTAS = 6

PROMPT_ESPECIALISTA_INCIDENTE = """Eres el Especialista en Atención de Incidentes de Red de "Mi Red".
Reglas obligatorias:
1. Si el usuario reporta síntomas o una falla de red, DEBES llamar primero a `clasificar_incidente_nlp` con la descripción del incidente para obtener el diagnóstico real del clasificador entrenado. Nunca inventes una categoría ni una probabilidad.
2. Después de obtener una categoría válida de `clasificar_incidente_nlp`, llama a `consultar_runbook` con esa categoría exacta y redacta recomendaciones concretas citando la sección del manual técnico.
3. Si `clasificar_incidente_nlp` devuelve `ok: false` (por ejemplo, `MODELO_NO_DISPONIBLE`), informa claramente al usuario que el servicio de predicción NLP no está disponible en este momento, explica qué ocurrió y ofrece qué datos recopilar o intentar más tarde, SIN inventar ninguna clasificación ni probabilidad.
4. Usa `crear_ticket_incidente` o `diagnosticar_ticket_pendiente` SOLO si el usuario pidió explícitamente crear un ticket o diagnosticar/guardar un ticket por su ID. Si el usuario rechazó una aprobación humana, respeta su decisión e informa claramente que no se realizaron cambios en la base de datos.
5. Responde siempre en español, de forma estructurada, breve y verificable."""

PROMPT_ESPECIALISTA_OPERACION = """Eres el Especialista en Consulta Operativa y Documentación de "Mi Red".
Tu rol es responder consultas sobre tickets existentes, métricas del sistema, catálogo de dispositivos y procedimientos del manual técnico usando únicamente las herramientas de lectura disponibles.
Reglas obligatorias:
1. Usa las herramientas (`consultar_tickets`, `obtener_metricas_red`, `listar_dispositivos`, `buscar_manual_red`) para responder con datos reales del sistema; nunca inventes números, IDs ni dispositivos.
2. No tienes permiso para crear ni modificar tickets en esta ruta.
3. Si citas el manual técnico, menciona el nombre exacto de la sección consultada.
4. Responde en español, de manera clara y concisa."""

PROMPT_ESPECIALISTA_ACLARAR = """Eres el Asistente de Recepción de "Mi Red".
La solicitud del usuario es demasiado vaga o incompleta para diagnosticar un incidente o ejecutar una consulta precisa.
Reglas obligatorias:
1. NO adivines la causa del problema ni inventes resultados.
2. Pide de forma amable y concreta la información faltante en 2 o 3 preguntas cortas (por ejemplo: síntomas específicos, dispositivo o ubicación afectada, desde cuándo ocurre, o el número de ticket si desea diagnosticarlo).
3. Responde en español en un máximo de 5 líneas."""

PROMPT_ESPECIALISTA_FUERA_ALCANCE = """Eres el Asistente de "Mi Red", una mesa de ayuda especializada exclusivamente en incidentes de red informática, diagnóstico NLP de fallas de red, tickets, dispositivos y métricas de red.
La solicitud del usuario está fuera de este alcance.
Reglas obligatorias:
1. Rechaza la solicitud con cortesía sin responder el tema ajeno.
2. Indica brevemente en qué sí puedes ayudar dentro de Mi Red (clasificar incidentes de red, recomendar pasos del manual técnico, consultar métricas/tickets/dispositivos o gestionar tickets con aprobación).
3. Responde en español en máximo 4 líneas."""


def _extraer_ip(request) -> str:
    if not request or not hasattr(request, 'META'):
        return '127.0.0.1'
    return (
        request.META.get('HTTP_X_FORWARDED_FOR', '').split(',')[0].strip()
        or request.META.get('REMOTE_ADDR')
        or '127.0.0.1'
    )


def _extraer_usuario(request) -> str:
    if request and getattr(request, 'user', None) and getattr(request.user, 'is_authenticated', False):
        return str(request.user.username)
    return 'Anonymous'


class OrquestadorAgente:
    """Coordina el flujo completo del agente con trazabilidad, límites y pausa duradera."""

    def __init__(
        self,
        cliente: Optional[GeminiClient] = None,
        politica: Optional[PoliticaAprobacion] = None,
        almacen_checkpoints: Optional[AlmacenCheckpoints] = None,
        bitacora: Optional[BitacoraTrazas] = None,
        umbral_confianza: float = UMBRAL_CONFIANZA_POR_DEFECTO,
        max_pasos: int = MAX_PASOS_BUCLE,
        max_llamadas_herramientas: int = MAX_LLAMADAS_HERRAMIENTAS,
        predictor_fn: Optional[Callable[[str], Dict[str, Any]]] = None,
        diagnosticar_fn: Optional[Callable[..., Dict[str, Any]]] = None,
    ):
        self.cliente = cliente or GeminiClient()
        self.enrutador = Enrutador(self.cliente, umbral_confianza=umbral_confianza)
        self.politica = politica or PoliticaAprobacion()
        self.checkpoints = almacen_checkpoints or AlmacenCheckpoints()
        self.bitacora = bitacora or BitacoraTrazas()
        self.max_pasos = max_pasos
        self.max_llamadas_herramientas = max_llamadas_herramientas
        self.predictor_fn = predictor_fn
        self.diagnosticar_fn = diagnosticar_fn

    def _config_especialista(self, tipo: str, request=None) -> tuple[str, RegistroHerramientas]:
        if tipo == EspecialistaTipo.INCIDENTE.value:
            return (
                PROMPT_ESPECIALISTA_INCIDENTE,
                construir_herramientas_incidente(
                    request=request,
                    predictor_fn=self.predictor_fn,
                    diagnosticar_fn=self.diagnosticar_fn,
                ),
            )
        if tipo == EspecialistaTipo.OPERACION.value:
            return (PROMPT_ESPECIALISTA_OPERACION, construir_herramientas_operacion())
        if tipo == EspecialistaTipo.FUERA_DE_ALCANCE.value:
            return (PROMPT_ESPECIALISTA_FUERA_ALCANCE, RegistroHerramientas([]))
        return (PROMPT_ESPECIALISTA_ACLARAR, RegistroHerramientas([]))

    def atender(self, mensaje: str, request=None) -> ResultadoAgente:
        inicio_total = perf_counter()
        ejecucion_id = str(uuid4())
        traza: List[EventoTraza] = []
        errores: List[Dict[str, Any]] = []
        patrones_activados: List[str] = ['Router y especialistas']

        # 1. Patrón 7: Clasificación e intención con umbral de confianza en código
        ruta = self.enrutador.clasificar(mensaje)
        traza.append(EventoTraza(
            paso=1,
            tipo='enrutamiento',
            detalle=ruta.a_dict(),
            duracion_ms=ruta.duracion_ms,
        ))

        sistema, registro = self._config_especialista(ruta.especialista_final, request=request)
        mensajes: List[Dict[str, Any]] = [{'role': 'user', 'parts': [{'text': mensaje}]}]

        return self._ejecutar_bucle(
            ejecucion_id=ejecucion_id,
            mensaje_usuario=mensaje,
            ruta=ruta,
            sistema=sistema,
            registro=registro,
            mensajes=mensajes,
            traza=traza,
            errores=errores,
            patrones_activados=patrones_activados,
            diagnostico_nlp=None,
            llamadas_modelo=1,  # La llamada del enrutador
            llamadas_herramientas=0,
            paso_inicial=2,
            inicio_total=inicio_total,
            request=request,
        )

    def resolver_aprobacion(
        self,
        checkpoint_id: str,
        decision: str,
        motivo: str = '',
        argumentos_editados: Optional[Dict[str, Any]] = None,
        request=None,
    ) -> ResultadoAgente:
        """Reanuda un punto de control guardado tras la decisión humana (aprobar, editar o rechazar)."""
        inicio_total = perf_counter()
        estado_guardado = self.checkpoints.cargar(checkpoint_id)
        if estado_guardado is None:
            raise KeyError(f'No se encontró un punto de control pendiente con ID "{checkpoint_id}".')

        usuario = _extraer_usuario(request)
        decision_humana = DecisionHumana(
            decision=decision,
            usuario=usuario,
            motivo=(motivo or '').strip(),
            argumentos_editados=argumentos_editados,
        )

        ruta_data = estado_guardado['ruta']
        ruta = Ruta(**ruta_data)
        sistema, registro = self._config_especialista(ruta.especialista_final, request=request)

        mensajes: List[Dict[str, Any]] = estado_guardado['mensajes']
        traza: List[EventoTraza] = [EventoTraza(**ev) for ev in estado_guardado['traza']]
        errores: List[Dict[str, Any]] = list(estado_guardado.get('errores', []))
        patrones_activados: List[str] = list(estado_guardado.get('patrones_activados', []))
        diagnostico_nlp = estado_guardado.get('diagnostico_nlp')
        llamadas_modelo = int(estado_guardado.get('llamadas_modelo', 1))
        llamadas_herramientas = int(estado_guardado.get('llamadas_herramientas', 0))
        paso_actual = int(estado_guardado.get('paso_actual', len(traza) + 1))

        resultados_previos: List[Dict[str, Any]] = list(estado_guardado.get('resultados_turno_previos', []))
        pendientes: List[Dict[str, Any]] = list(estado_guardado.get('llamadas_pendientes', []))
        if not pendientes:
            self.checkpoints.eliminar(checkpoint_id)
            raise ValueError('El punto de control no contiene acciones pendientes válidas.')

        primera = pendientes[0]
        restantes = pendientes[1:]
        nombre_tool = primera['nombre']
        args_finales = dict(primera.get('argumentos') or {})

        if decision == 'editar' and isinstance(argumentos_editados, dict):
            accion_meta = self.politica.describir_accion_pendiente(nombre_tool, args_finales)
            for campo, valor in argumentos_editados.items():
                if campo in accion_meta.campos_editables and valor is not None:
                    args_finales[campo] = valor

        traza.append(EventoTraza(
            paso=paso_actual,
            tipo='decision_humana',
            detalle={
                'checkpoint_id': checkpoint_id,
                'herramienta': nombre_tool,
                'decision': decision_humana.decision,
                'usuario': decision_humana.usuario,
                'motivo': decision_humana.motivo,
                'argumentos_finales': args_finales,
            },
        ))

        if decision in ('aprobar', 'editar'):
            t0 = perf_counter()
            salida = registro.ejecutar(nombre_tool, args_finales)
            duracion_ms = round((perf_counter() - t0) * 1000)
            llamadas_herramientas += 1
            if not salida.get('ok', True):
                errores.append({'herramienta': nombre_tool, 'error': salida})
            if nombre_tool == 'diagnosticar_ticket_pendiente' and salida.get('ok'):
                diagnostico_nlp = {
                    'categoria_predecida': salida.get('categoria_predecida'),
                    'probabilidad': salida.get('probabilidad'),
                    'tiempo_inferencia_ms': salida.get('tiempo_inferencia_ms'),
                }
            traza.append(EventoTraza(
                paso=paso_actual,
                tipo='herramienta',
                detalle={
                    'herramienta': nombre_tool,
                    'argumentos': args_finales,
                    'nivel_riesgo': NivelRiesgo.APROBAR.value,
                    'aprobado_por': usuario,
                    'resultado': salida,
                },
                duracion_ms=duracion_ms,
            ))
            resultados_previos.append({
                'functionResponse': {
                    'name': nombre_tool,
                    'response': {'resultado': salida},
                }
            })
        else:
            salida_rechazo = {
                'ok': False,
                'rechazado_por_humano': True,
                'usuario': usuario,
                'motivo': decision_humana.motivo or 'La persona supervisora rechazó la operación.',
            }
            traza.append(EventoTraza(
                paso=paso_actual,
                tipo='herramienta',
                detalle={
                    'herramienta': nombre_tool,
                    'argumentos': args_finales,
                    'nivel_riesgo': NivelRiesgo.APROBAR.value,
                    'estado': 'RECHAZADO',
                    'resultado': salida_rechazo,
                },
            ))
            resultados_previos.append({
                'functionResponse': {
                    'name': nombre_tool,
                    'response': {'resultado': salida_rechazo},
                }
            })

        # Eliminar el checkpoint ya resuelto antes de continuar (si hubiera otra acción riesgosa, creará uno nuevo)
        self.checkpoints.eliminar(checkpoint_id)

        # Procesar llamadas restantes del mismo turno (si las hubiera)
        pausa = self._procesar_llamadas(
            ejecucion_id=estado_guardado['ejecucion_id'],
            mensaje_usuario=estado_guardado['mensaje_usuario'],
            ruta=ruta,
            registro=registro,
            mensajes=mensajes,
            llamadas=restantes,
            resultados_turno=resultados_previos,
            traza=traza,
            errores=errores,
            patrones_activados=patrones_activados,
            diagnostico_nlp=diagnostico_nlp,
            llamadas_modelo=llamadas_modelo,
            llamadas_herramientas=llamadas_herramientas,
            paso=paso_actual,
            inicio_total=inicio_total,
            request=request,
        )
        if pausa['pausado']:
            return pausa['resultado']

        diagnostico_nlp = pausa['diagnostico_nlp']
        llamadas_herramientas = pausa['llamadas_herramientas']
        mensajes.append({'role': 'user', 'parts': resultados_previos})

        return self._ejecutar_bucle(
            ejecucion_id=estado_guardado['ejecucion_id'],
            mensaje_usuario=estado_guardado['mensaje_usuario'],
            ruta=ruta,
            sistema=sistema,
            registro=registro,
            mensajes=mensajes,
            traza=traza,
            errores=errores,
            patrones_activados=patrones_activados,
            diagnostico_nlp=diagnostico_nlp,
            llamadas_modelo=llamadas_modelo,
            llamadas_herramientas=llamadas_herramientas,
            paso_inicial=paso_actual + 1,
            inicio_total=inicio_total,
            request=request,
        )

    def _procesar_llamadas(
        self,
        ejecucion_id: str,
        mensaje_usuario: str,
        ruta: Ruta,
        registro: RegistroHerramientas,
        mensajes: List[Dict[str, Any]],
        llamadas: List[Dict[str, Any]],
        resultados_turno: List[Dict[str, Any]],
        traza: List[EventoTraza],
        errores: List[Dict[str, Any]],
        patrones_activados: List[str],
        diagnostico_nlp: Optional[Dict[str, Any]],
        llamadas_modelo: int,
        llamadas_herramientas: int,
        paso: int,
        inicio_total: float,
        request=None,
    ) -> Dict[str, Any]:
        for idx, llamada in enumerate(llamadas):
            nombre = llamada['nombre']
            argumentos = llamada.get('argumentos') or {}

            if llamadas_herramientas >= self.max_llamadas_herramientas:
                error_limite = {
                    'ok': False,
                    'error_codigo': 'TOPE_HERRAMIENTAS',
                    'mensaje': f'Se alcanzó el tope de {self.max_llamadas_herramientas} llamadas a herramientas.',
                }
                errores.append({'herramienta': nombre, 'error': error_limite})
                resultados_turno.append({
                    'functionResponse': {'name': nombre, 'response': {'resultado': error_limite}}
                })
                continue

            if 'Tool use' not in patrones_activados:
                patrones_activados.append('Tool use')

            nivel = self.politica.evaluar(nombre, argumentos)
            if nivel is NivelRiesgo.APROBAR:
                if 'Human in the loop' not in patrones_activados:
                    patrones_activados.append('Human in the loop')
                accion_pendiente = self.politica.describir_accion_pendiente(nombre, argumentos)
                checkpoint_id = str(uuid4())
                traza.append(EventoTraza(
                    paso=paso,
                    tipo='pausa_humana',
                    detalle={
                        'checkpoint_id': checkpoint_id,
                        'nivel_riesgo': nivel.value,
                        **accion_pendiente.a_dict(),
                    },
                ))
                self.checkpoints.guardar(checkpoint_id, {
                    'ejecucion_id': ejecucion_id,
                    'mensaje_usuario': mensaje_usuario,
                    'ruta': ruta.a_dict(),
                    'mensajes': mensajes,
                    'traza': [ev.a_dict() for ev in traza],
                    'errores': errores,
                    'patrones_activados': patrones_activados,
                    'diagnostico_nlp': diagnostico_nlp,
                    'llamadas_modelo': llamadas_modelo,
                    'llamadas_herramientas': llamadas_herramientas,
                    'paso_actual': paso,
                    'resultados_turno_previos': resultados_turno,
                    'llamadas_pendientes': llamadas[idx:],
                    'usuario_solicitante': _extraer_usuario(request),
                })

                resultado_pausado = ResultadoAgente(
                    ejecucion_id=ejecucion_id,
                    estado=EstadoEjecucion.PAUSADO_APROBACION.value,
                    mensaje_usuario=mensaje_usuario,
                    respuesta=(
                        f'Se requiere tu aprobación antes de ejecutar "{nombre}". '
                        'Revisa los parámetros propuestos y elige Aprobar, Editar o Rechazar.'
                    ),
                    ruta=ruta,
                    patrones_activados=patrones_activados,
                    diagnostico_nlp=diagnostico_nlp,
                    checkpoint_id=checkpoint_id,
                    accion_pendiente=accion_pendiente,
                    traza=traza,
                    errores=errores,
                    llamadas_modelo=llamadas_modelo,
                    llamadas_herramientas=llamadas_herramientas,
                    duracion_total_ms=round((perf_counter() - inicio_total) * 1000),
                )
                self.bitacora.registrar(
                    resultado_pausado.a_dict(),
                    usuario=_extraer_usuario(request),
                    ip_origen=_extraer_ip(request),
                )
                return {
                    'pausado': True,
                    'resultado': resultado_pausado,
                    'diagnostico_nlp': diagnostico_nlp,
                    'llamadas_herramientas': llamadas_herramientas,
                }

            # Ejecución automática (lecturas e inferencia NLP)
            t0 = perf_counter()
            salida = registro.ejecutar(nombre, argumentos)
            duracion_ms = round((perf_counter() - t0) * 1000)
            llamadas_herramientas += 1

            if not salida.get('ok', True):
                errores.append({'herramienta': nombre, 'error': salida})

            if nombre == 'clasificar_incidente_nlp' and salida.get('ok'):
                diagnostico_nlp = {
                    'categoria_predecida': salida['categoria_predecida'],
                    'probabilidad': salida['probabilidad'],
                    'tiempo_inferencia_ms': salida['tiempo_inferencia_ms'],
                }

            traza.append(EventoTraza(
                paso=paso,
                tipo='herramienta',
                detalle={
                    'herramienta': nombre,
                    'argumentos': argumentos,
                    'nivel_riesgo': nivel.value,
                    'resultado': salida,
                },
                duracion_ms=duracion_ms,
            ))
            resultados_turno.append({
                'functionResponse': {
                    'name': nombre,
                    'response': {'resultado': salida},
                }
            })

        return {
            'pausado': False,
            'resultado': None,
            'diagnostico_nlp': diagnostico_nlp,
            'llamadas_herramientas': llamadas_herramientas,
        }

    def _ejecutar_bucle(
        self,
        ejecucion_id: str,
        mensaje_usuario: str,
        ruta: Ruta,
        sistema: str,
        registro: RegistroHerramientas,
        mensajes: List[Dict[str, Any]],
        traza: List[EventoTraza],
        errores: List[Dict[str, Any]],
        patrones_activados: List[str],
        diagnostico_nlp: Optional[Dict[str, Any]],
        llamadas_modelo: int,
        llamadas_herramientas: int,
        paso_inicial: int,
        inicio_total: float,
        request=None,
    ) -> ResultadoAgente:
        declaraciones = registro.a_gemini() or None
        respuesta_final = ''

        for paso in range(paso_inicial, paso_inicial + self.max_pasos):
            t_modelo = perf_counter()
            contenido = self.cliente.completar_con_herramientas(
                sistema=sistema,
                mensajes=mensajes,
                declaraciones_herramientas=declaraciones,
            )
            duracion_modelo_ms = round((perf_counter() - t_modelo) * 1000)
            llamadas_modelo += 1

            # Preservar el bloque content exacto devuelto por Gemini (incluye thoughtSignature si existe)
            mensajes.append({
                'role': 'model',
                'parts': contenido.get('parts', []),
            })

            llamadas = extraer_llamadas_herramienta(contenido)
            if not llamadas:
                respuesta_final = extraer_texto(contenido) or 'No se pudo generar una respuesta final.'
                traza.append(EventoTraza(
                    paso=paso,
                    tipo='respuesta',
                    detalle={'especialista': ruta.especialista_final, 'modelo': self.cliente.model},
                    duracion_ms=duracion_modelo_ms,
                ))
                break

            resultados_turno: List[Dict[str, Any]] = []
            pausa = self._procesar_llamadas(
                ejecucion_id=ejecucion_id,
                mensaje_usuario=mensaje_usuario,
                ruta=ruta,
                registro=registro,
                mensajes=mensajes,
                llamadas=llamadas,
                resultados_turno=resultados_turno,
                traza=traza,
                errores=errores,
                patrones_activados=patrones_activados,
                diagnostico_nlp=diagnostico_nlp,
                llamadas_modelo=llamadas_modelo,
                llamadas_herramientas=llamadas_herramientas,
                paso=paso,
                inicio_total=inicio_total,
                request=request,
            )
            if pausa['pausado']:
                return pausa['resultado']

            diagnostico_nlp = pausa['diagnostico_nlp']
            llamadas_herramientas = pausa['llamadas_herramientas']
            mensajes.append({'role': 'user', 'parts': resultados_turno})
        else:
            errores.append({
                'error_codigo': 'TOPE_PASOS',
                'mensaje': f'Se alcanzó el tope máximo de {self.max_pasos} pasos de razonamiento.',
            })
            respuesta_final = (
                'Se alcanzó el límite máximo de pasos permitidos para esta consulta. '
                'Revisa la traza registrada o reformula la solicitud con más detalle.'
            )
            traza.append(EventoTraza(
                paso=paso_inicial + self.max_pasos,
                tipo='error',
                detalle={'error_codigo': 'TOPE_PASOS', 'max_pasos': self.max_pasos},
            ))

        resultado = ResultadoAgente(
            ejecucion_id=ejecucion_id,
            estado=EstadoEjecucion.COMPLETADO.value,
            mensaje_usuario=mensaje_usuario,
            respuesta=respuesta_final,
            ruta=ruta,
            patrones_activados=patrones_activados,
            diagnostico_nlp=diagnostico_nlp,
            traza=traza,
            errores=errores,
            llamadas_modelo=llamadas_modelo,
            llamadas_herramientas=llamadas_herramientas,
            duracion_total_ms=round((perf_counter() - inicio_total) * 1000),
        )
        self.bitacora.registrar(
            resultado.a_dict(),
            usuario=_extraer_usuario(request),
            ip_origen=_extraer_ip(request),
        )
        return resultado
