"""Cliente REST para la API oficial de Google Gemini (sin frameworks externos)."""
import json
import logging
import os
import time
from typing import Any, Dict, List, Optional

import requests

from core.exceptions import DomainException

logger = logging.getLogger(__name__)

GEMINI_API_BASE = 'https://generativelanguage.googleapis.com/v1beta/models'
DEFAULT_GEMINI_MODEL = 'gemini-3.5-flash-lite'
DEFAULT_GEMINI_ROUTER_MODEL = 'gemini-3.5-flash-lite'


class GeminiClient:
    """
    Cliente ligero sobre requests para Gemini generateContent:
    - Salida estructurada JSON (usada por el patrón Router y especialistas).
    - Llamadas nativas a herramientas / function calling (usadas por Tool use).
    """

    def __init__(
        self,
        api_key: Optional[str] = None,
        model: Optional[str] = None,
        router_model: Optional[str] = None,
        timeout: Optional[int] = None,
        base_url: Optional[str] = None,
    ):
        self.api_key = api_key if api_key is not None else os.environ.get('GEMINI_API_KEY', '').strip()
        self.model = model or os.environ.get('GEMINI_MODEL', DEFAULT_GEMINI_MODEL).strip() or DEFAULT_GEMINI_MODEL
        self.router_model = (
            router_model
            or os.environ.get('GEMINI_ROUTER_MODEL', self.model).strip()
            or DEFAULT_GEMINI_ROUTER_MODEL
        )
        self.timeout = timeout or int(os.environ.get('GEMINI_TIMEOUT_SECONDS', '30'))
        self.base_url = (base_url or os.environ.get('GEMINI_API_URL', '').strip() or GEMINI_API_BASE).rstrip('/')
        self.max_reintentos_429 = int(os.environ.get('GEMINI_MAX_REINTENTOS_429', '2'))

    def _invocar(self, payload: Dict[str, Any], modelo: Optional[str] = None) -> Dict[str, Any]:
        if not self.api_key:
            raise DomainException(
                'GEMINI_API_KEY no está configurada en backend/.env.',
                code='GEMINI_NOT_CONFIGURED',
            )

        modelo_objetivo = modelo or self.model
        url = f'{self.base_url}/{modelo_objetivo}:generateContent'

        response = None
        for intento in range(self.max_reintentos_429 + 1):
            try:
                response = requests.post(
                    url,
                    headers={
                        'Content-Type': 'application/json',
                        'x-goog-api-key': self.api_key,
                    },
                    json=payload,
                    timeout=self.timeout,
                )
            except requests.Timeout as exc:
                raise DomainException('Gemini no respondió dentro del tiempo límite.', code='GEMINI_TIMEOUT') from exc
            except requests.RequestException as exc:
                raise DomainException(f'Error de conexión con Gemini: {exc}', code='GEMINI_CONNECTION_ERROR') from exc

            if response.status_code == 429 and intento < self.max_reintentos_429:
                espera = 20 * (intento + 1)
                logger.info('Gemini respondió HTTP 429; reintentando en %s s (intento %s/%s).', espera, intento + 1, self.max_reintentos_429)
                time.sleep(espera)
                continue
            if response.status_code in (500, 502, 503, 504) and intento < self.max_reintentos_429:
                espera = 2 * (intento + 1)
                logger.info('Gemini respondió HTTP %s; reintentando en %s s (intento %s/%s).', response.status_code, espera, intento + 1, self.max_reintentos_429)
                time.sleep(espera)
                continue
            break

        if response.status_code != 200:
            logger.warning('Gemini respondió HTTP %s: %s', response.status_code, response.text[:500])
            mensajes = {
                400: 'Solicitud inválida enviada a Gemini (HTTP 400). Revisa el modelo configurado.',
                401: 'La clave GEMINI_API_KEY no es válida (HTTP 401).',
                403: 'La clave GEMINI_API_KEY no tiene permisos para este modelo (HTTP 403).',
                404: f'El modelo Gemini "{modelo_objetivo}" no existe o no está disponible (HTTP 404).',
                429: 'Se superó la cuota o límite de peticiones de Gemini (HTTP 429). Intenta en unos segundos.',
                503: 'Los servidores de Gemini están temporalmente saturados (HTTP 503). Vuelve a presionar Enviar en unos segundos.',
            }
            raise DomainException(
                mensajes.get(response.status_code, f'Gemini respondió con HTTP {response.status_code}.'),
                code='GEMINI_REQUEST_FAILED',
            )

        try:
            data = response.json()
            candidates = data.get('candidates') or []
            if not candidates:
                raise ValueError('Sin candidatos en la respuesta de Gemini.')
            content = candidates[0].get('content')
            if not isinstance(content, dict) or not content.get('parts'):
                raise ValueError('El candidato de Gemini no contiene partes válidas.')
            return content
        except (ValueError, KeyError, IndexError, TypeError) as exc:
            raise DomainException('Respuesta de Gemini con formato inesperado.', code='GEMINI_BAD_RESPONSE') from exc

    def completar_estructurado(
        self,
        sistema: str,
        mensaje_usuario: str,
        esquema_json: Dict[str, Any],
        modelo: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Solicita una salida JSON estricta acorde a responseSchema."""
        payload = {
            'systemInstruction': {'parts': [{'text': sistema}]},
            'contents': [{'role': 'user', 'parts': [{'text': mensaje_usuario}]}],
            'generationConfig': {
                'temperature': 0.0,
                'responseMimeType': 'application/json',
                'responseSchema': esquema_json,
            },
        }
        content = self._invocar(payload, modelo=modelo or self.router_model)
        texto = extraer_texto(content)
        try:
            return json.loads(texto)
        except json.JSONDecodeError as exc:
            raise DomainException(
                'Gemini no devolvió un JSON válido en la etapa de clasificación.',
                code='GEMINI_INVALID_JSON',
            ) from exc

    def completar_con_herramientas(
        self,
        sistema: str,
        mensajes: List[Dict[str, Any]],
        declaraciones_herramientas: Optional[List[Dict[str, Any]]] = None,
        modelo: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Ejecuta un turno conversacional con soporte nativo para function calling."""
        payload: Dict[str, Any] = {
            'systemInstruction': {'parts': [{'text': sistema}]},
            'contents': mensajes,
            'generationConfig': {
                'temperature': 0.2,
            },
        }
        if declaraciones_herramientas:
            payload['tools'] = [{'functionDeclarations': declaraciones_herramientas}]
            payload['toolConfig'] = {'functionCallingConfig': {'mode': 'AUTO'}}

        return self._invocar(payload, modelo=modelo or self.model)


def extraer_texto(content: Dict[str, Any]) -> str:
    """Concatena los bloques de texto no-pensamiento de una respuesta de Gemini."""
    partes = content.get('parts') or []
    textos = [
        parte['text'].strip()
        for parte in partes
        if isinstance(parte, dict) and 'text' in parte and not parte.get('thought')
    ]
    return '\n'.join(t for t in textos if t).strip()


def extraer_llamadas_herramienta(content: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Extrae las peticiones functionCall devueltas por Gemini."""
    partes = content.get('parts') or []
    llamadas = []
    for parte in partes:
        if isinstance(parte, dict) and 'functionCall' in parte:
            fc = parte['functionCall'] or {}
            llamadas.append({
                'nombre': fc.get('name', ''),
                'argumentos': fc.get('args') if isinstance(fc.get('args'), dict) else {},
            })
    return llamadas
