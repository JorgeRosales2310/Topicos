"""
Patrón 9 · Human in the loop: política de aprobación en código (fuera del LLM).
Clasifica cada herramienta en tres niveles de riesgo: AUTOMATICO, NOTIFICAR o APROBAR.
"""
from typing import Any, Dict, List

from modules.agente.domain.modelos import AccionPendiente, NivelRiesgo

HERRAMIENTAS_SOLO_LECTURA = {
    'clasificar_incidente_nlp',
    'consultar_runbook',
    'consultar_tickets',
    'obtener_metricas_red',
    'listar_dispositivos',
    'buscar_manual_red',
}

HERRAMIENTAS_ESCRITURA_BD = {
    'crear_ticket_incidente': {
        'descripcion': 'Crear un nuevo ticket de incidente en la base de datos de Mi Red',
        'motivo_riesgo': 'Inserta un registro oficial en la tabla tickets que dispara seguimiento operativo.',
        'campos_editables': ['titulo', 'descripcion', 'dispositivo_id'],
    },
    'diagnosticar_ticket_pendiente': {
        'descripcion': 'Ejecutar y persistir el diagnóstico NLP sobre un ticket pendiente',
        'motivo_riesgo': 'Modifica el estado del ticket a DIAGNOSTICADO y guarda la categoría NLP en la base de datos.',
        'campos_editables': ['ticket_id'],
    },
}


class PoliticaAprobacion:
    """
    Evalúa el riesgo de cada acción propuesta por el modelo.
    Regla clave del patrón: la política vive en código determinista, nunca como una sugerencia en el prompt.
    """

    def evaluar(self, nombre_herramienta: str, argumentos: Dict[str, Any]) -> NivelRiesgo:
        if nombre_herramienta in HERRAMIENTAS_SOLO_LECTURA:
            return NivelRiesgo.AUTOMATICO
        if nombre_herramienta in HERRAMIENTAS_ESCRITURA_BD:
            return NivelRiesgo.APROBAR
        # Por seguridad, cualquier herramienta desconocida exige aprobación humana.
        return NivelRiesgo.APROBAR

    def describir_accion_pendiente(
        self,
        nombre_herramienta: str,
        argumentos: Dict[str, Any],
    ) -> AccionPendiente:
        meta = HERRAMIENTAS_ESCRITURA_BD.get(
            nombre_herramienta,
            {
                'descripcion': f'Ejecutar la herramienta "{nombre_herramienta}"',
                'motivo_riesgo': 'Acción no clasificada como solo lectura; requiere validación humana.',
                'campos_editables': list(argumentos.keys()),
            },
        )
        campos: List[str] = list(meta['campos_editables'])
        return AccionPendiente(
            herramienta=nombre_herramienta,
            argumentos=dict(argumentos),
            descripcion_accion=meta['descripcion'],
            motivo_riesgo=meta['motivo_riesgo'],
            campos_editables=campos,
        )
