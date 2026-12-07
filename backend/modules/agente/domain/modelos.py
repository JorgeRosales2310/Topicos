"""Modelos de dominio para el agente de mesa de ayuda Mi Red."""
from dataclasses import asdict, dataclass, field
from enum import Enum
from typing import Any, Dict, List, Optional


class EspecialistaTipo(str, Enum):
    INCIDENTE = 'incidente'
    OPERACION = 'operacion'
    ACLARAR = 'aclarar'
    FUERA_DE_ALCANCE = 'fuera_de_alcance'


class NivelRiesgo(str, Enum):
    AUTOMATICO = 'automatico'
    NOTIFICAR = 'notificar'
    APROBAR = 'aprobar'


class EstadoEjecucion(str, Enum):
    COMPLETADO = 'COMPLETADO'
    PAUSADO_APROBACION = 'PAUSADO_APROBACION'
    ERROR = 'ERROR'


@dataclass
class Ruta:
    especialista: str
    confianza: float
    motivo: str
    especialista_final: str = ''
    umbral_confianza: float = 0.6
    derivado_por_baja_confianza: bool = False
    modelo: str = ''
    duracion_ms: int = 0

    def a_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class AccionPendiente:
    herramienta: str
    argumentos: Dict[str, Any]
    descripcion_accion: str
    motivo_riesgo: str
    campos_editables: List[str] = field(default_factory=list)

    def a_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class DecisionHumana:
    decision: str  # 'aprobar' | 'editar' | 'rechazar'
    usuario: str
    motivo: str = ''
    argumentos_editados: Optional[Dict[str, Any]] = None

    def a_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class EventoTraza:
    paso: int
    tipo: str  # 'enrutamiento' | 'herramienta' | 'pausa_humana' | 'decision_humana' | 'respuesta' | 'error'
    detalle: Dict[str, Any]
    duracion_ms: int = 0

    def a_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class ResultadoAgente:
    ejecucion_id: str
    estado: str
    mensaje_usuario: str
    respuesta: str
    ruta: Ruta
    patrones_activados: List[str]
    diagnostico_nlp: Optional[Dict[str, Any]] = None
    checkpoint_id: Optional[str] = None
    accion_pendiente: Optional[AccionPendiente] = None
    traza: List[EventoTraza] = field(default_factory=list)
    errores: List[Dict[str, Any]] = field(default_factory=list)
    llamadas_modelo: int = 0
    llamadas_herramientas: int = 0
    duracion_total_ms: int = 0

    def a_dict(self) -> Dict[str, Any]:
        return {
            'ejecucion_id': self.ejecucion_id,
            'estado': self.estado,
            'mensaje_usuario': self.mensaje_usuario,
            'respuesta': self.respuesta,
            'ruta': self.ruta.a_dict(),
            'patrones_activados': self.patrones_activados,
            'diagnostico_nlp': self.diagnostico_nlp,
            'checkpoint_id': self.checkpoint_id,
            'accion_pendiente': self.accion_pendiente.a_dict() if self.accion_pendiente else None,
            'traza': [evento.a_dict() for evento in self.traza],
            'errores': self.errores,
            'llamadas_modelo': self.llamadas_modelo,
            'llamadas_herramientas': self.llamadas_herramientas,
            'duracion_total_ms': self.duracion_total_ms,
        }
