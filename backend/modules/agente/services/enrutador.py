"""
Patrón 7 · Router y especialistas: clasifica la intención de la solicitud con salida
estructurada y aplica un umbral de confianza determinista en código.
"""
from time import perf_counter

from modules.agente.adapters.gemini_client import GeminiClient
from modules.agente.domain.modelos import EspecialistaTipo, Ruta

UMBRAL_CONFIANZA_POR_DEFECTO = 0.6

SISTEMA_ENRUTADOR = """Eres el enrutador de la mesa de ayuda de red "Mi Red".
Clasifica la solicitud del usuario en exactamente una de estas cuatro categorías:

1. "incidente": El usuario reporta síntomas concretos o una falla de red (Wi-Fi lento, señal débil, latencia/ping alto, fallo DHCP/sin IP, sospecha de DNS/seguridad, congestión, cortes de internet), pide diagnosticar un ticket por su ID o pide registrar un ticket con detalles de un incidente.
2. "operacion": El usuario consulta información operativa o documental sin reportar un incidente nuevo: listar/filtrar tickets existentes, ver métricas del sistema, consultar dispositivos del catálogo o preguntar por procedimientos del manual técnico (runbook).
3. "aclarar": La solicitud menciona un problema de red pero es demasiado vaga o incompleta para clasificar o actuar (por ejemplo "tengo un problema", "no funciona", "ayuda con el internet", "diagnostica un ticket" sin decir qué pasa ni qué ticket).
4. "fuera_de_alcance": La solicitud no pertenece al dominio de redes informáticas ni al sistema Mi Red (por ejemplo recetas de cocina, clima, tareas escolares de historia, chistes, programación general ajena a Mi Red).

Devuelve también una confianza numérica entre 0.0 y 1.0 y un motivo breve en español.
Si la intención no es clara, asigna confianza baja (< 0.6) y usa "aclarar".
"""

ESQUEMA_RUTA = {
    'type': 'OBJECT',
    'properties': {
        'especialista': {
            'type': 'STRING',
            'enum': [
                EspecialistaTipo.INCIDENTE.value,
                EspecialistaTipo.OPERACION.value,
                EspecialistaTipo.ACLARAR.value,
                EspecialistaTipo.FUERA_DE_ALCANCE.value,
            ],
        },
        'confianza': {
            'type': 'NUMBER',
        },
        'motivo': {
            'type': 'STRING',
        },
    },
    'required': ['especialista', 'confianza', 'motivo'],
}


class Enrutador:
    """Clasifica la solicitud usando Gemini y valida la confianza mediante código."""

    def __init__(self, cliente: GeminiClient, umbral_confianza: float = UMBRAL_CONFIANZA_POR_DEFECTO):
        self.cliente = cliente
        self.umbral_confianza = umbral_confianza

    def clasificar(self, mensaje: str) -> Ruta:
        inicio = perf_counter()
        datos = self.cliente.completar_estructurado(
            sistema=SISTEMA_ENRUTADOR,
            mensaje_usuario=f'Solicitud del usuario:\n{mensaje}',
            esquema_json=ESQUEMA_RUTA,
        )
        duracion_ms = round((perf_counter() - inicio) * 1000)

        especialista = str(datos.get('especialista', EspecialistaTipo.ACLARAR.value)).strip()
        valores_validos = {e.value for e in EspecialistaTipo}
        if especialista not in valores_validos:
            especialista = EspecialistaTipo.ACLARAR.value

        try:
            confianza = max(0.0, min(1.0, float(datos.get('confianza', 0.0))))
        except (ValueError, TypeError):
            confianza = 0.0

        motivo = str(datos.get('motivo', '')).strip() or 'Clasificación determinada por el enrutador.'

        # Regla determinista del patrón 7: con poca confianza no se adivina.
        derivado = False
        especialista_final = especialista
        if especialista != EspecialistaTipo.FUERA_DE_ALCANCE.value and confianza < self.umbral_confianza:
            especialista_final = EspecialistaTipo.ACLARAR.value
            derivado = True

        return Ruta(
            especialista=especialista,
            confianza=round(confianza, 2),
            motivo=motivo,
            especialista_final=especialista_final,
            umbral_confianza=self.umbral_confianza,
            derivado_por_baja_confianza=derivado,
            modelo=self.cliente.router_model,
            duracion_ms=duracion_ms,
        )
