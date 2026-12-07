"""
Persistencia duradera para Human in the loop (puntos de control en disco)
y bitácora reproducible de ejecuciones (JSONL + auditoría no bloqueante en BD).
"""
import json
import logging
from pathlib import Path
from typing import Any, Dict, List, Optional

from django.conf import settings
from django.utils import timezone

logger = logging.getLogger(__name__)


def _directorio_base_logs() -> Path:
    ruta = getattr(settings, 'AGENTE_LOGS_DIR', None)
    if ruta:
        return Path(ruta)
    return Path(settings.BASE_DIR) / 'logs_agente'


class AlmacenCheckpoints:
    """Guarda y recupera pausas duraderas de Human in the loop en archivos JSON."""

    def __init__(self, directorio: Optional[Path] = None):
        self.directorio = Path(directorio) if directorio else (_directorio_base_logs() / 'checkpoints')

    def _ruta(self, checkpoint_id: str) -> Path:
        limpio = ''.join(ch for ch in checkpoint_id if ch.isalnum() or ch in ('-', '_'))
        return self.directorio / f'{limpio}.checkpoint.json'

    def guardar(self, checkpoint_id: str, estado: Dict[str, Any]) -> Path:
        self.directorio.mkdir(parents=True, exist_ok=True)
        archivo = self._ruta(checkpoint_id)
        payload = {
            **estado,
            'checkpoint_id': checkpoint_id,
            'actualizado_en': timezone.now().isoformat(),
        }
        archivo.write_text(json.dumps(payload, ensure_ascii=False, indent=2, default=str), encoding='utf-8')
        return archivo

    def cargar(self, checkpoint_id: str) -> Optional[Dict[str, Any]]:
        archivo = self._ruta(checkpoint_id)
        if not archivo.exists():
            return None
        try:
            return json.loads(archivo.read_text(encoding='utf-8'))
        except (OSError, json.JSONDecodeError):
            logger.exception('No se pudo leer el checkpoint %s.', checkpoint_id)
            return None

    def eliminar(self, checkpoint_id: str) -> None:
        archivo = self._ruta(checkpoint_id)
        try:
            if archivo.exists():
                archivo.unlink()
        except OSError:
            logger.warning('No se pudo eliminar el checkpoint %s.', checkpoint_id)


class BitacoraTrazas:
    """Registro append-only en JSONL para reproducir demostraciones y auditoría."""

    def __init__(self, archivo: Optional[Path] = None):
        self.archivo = Path(archivo) if archivo else (_directorio_base_logs() / 'trazas.jsonl')

    def registrar(self, resultado_dict: Dict[str, Any], usuario: str = 'Anonymous', ip_origen: str = '127.0.0.1') -> None:
        registro = {
            'timestamp': timezone.now().isoformat(),
            'usuario': usuario,
            **resultado_dict,
        }
        try:
            self.archivo.parent.mkdir(parents=True, exist_ok=True)
            with self.archivo.open('a', encoding='utf-8') as f:
                f.write(json.dumps(registro, ensure_ascii=False, default=str) + '\n')
        except OSError as exc:
            logger.warning('No se pudo escribir en la bitácora del agente: %s', exc)

        # Registro no bloqueante en audit_logs si la tabla existe en la BD activa
        try:
            from modules.autenticacion.domain.models import AuditLog

            diagnostico = resultado_dict.get('diagnostico_nlp') or {}
            AuditLog.objects.create(
                usuario=usuario[:100],
                ip_origen=ip_origen[:45],
                metodo_accion=f"agente:{resultado_dict.get('ruta', {}).get('especialista_final', 'desconocido')}"[:100],
                parametros_entrada=json.dumps({
                    'ejecucion_id': resultado_dict.get('ejecucion_id'),
                    'estado': resultado_dict.get('estado'),
                    'patrones': resultado_dict.get('patrones_activados', []),
                    'herramientas': resultado_dict.get('llamadas_herramientas', 0),
                }, ensure_ascii=False),
                texto_analizado=(resultado_dict.get('mensaje_usuario') or '')[:2000],
                prediccion_emitida=str(diagnostico.get('categoria_predecida'))[:100]
                if diagnostico.get('categoria_predecida') else None,
                tiempo_ejecucion_ms=int(resultado_dict.get('duracion_total_ms') or 0),
            )
        except Exception as exc:
            logger.debug('Auditoría BD de agente omitida: %s', exc)

    def listar_recientes(self, limite: int = 15) -> List[Dict[str, Any]]:
        if not self.archivo.exists():
            return []
        try:
            lineas = self.archivo.read_text(encoding='utf-8').splitlines()
        except OSError:
            return []
        registros: List[Dict[str, Any]] = []
        for linea in reversed(lineas):
            if not linea.strip():
                continue
            try:
                registros.append(json.loads(linea))
            except json.JSONDecodeError:
                continue
            if len(registros) >= limite:
                break
        return registros
