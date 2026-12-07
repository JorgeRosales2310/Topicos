"""Manual técnico (runbook) documentado para las 6 categorías del clasificador NLP de Mi Red."""
from typing import Any, Dict, List, Optional

RUNBOOK_MI_RED: Dict[str, Dict[str, Any]] = {
    'SENAL_DEBIL': {
        'categoria': 'SENAL_DEBIL',
        'seccion': 'Sección 1 · Atenuación y cobertura inalámbrica',
        'titulo': 'Diagnóstico de señal Wi-Fi débil',
        'severidad_sugerida': 'Media',
        'sintomas_comunes': [
            'Desconexiones frecuentes al alejarse del punto de acceso',
            'RSSI inferior a -75 dBm o pocas barras de señal',
            'Velocidad inestable en zonas alejadas o tras muros',
        ],
        'pasos_remediacion': [
            'Verificar si la caída de señal ocurre solo en un equipo o en todos los dispositivos de la misma zona.',
            'Comprobar ubicación física y potencia de transmisión del Access Point (AP) más cercano.',
            'Evaluar obstáculos físicos, interferencia de otros equipos y cambiar a banda 2.4 GHz si requiere mayor alcance o reubicar el AP.',
            'Si la cobertura sigue por debajo de -70 dBm, registrar un ticket para instalar un repetidor o nuevo AP.',
        ],
        'verificacion': 'Confirmar intensidad de señal superior a -67 dBm y estabilidad sin cortes durante 5 minutos.',
    },
    'LATENCIA_ALTA': {
        'categoria': 'LATENCIA_ALTA',
        'seccion': 'Sección 2 · Latencia y pérdida de paquetes',
        'titulo': 'Mitigación de latencia alta en la red',
        'severidad_sugerida': 'Alta',
        'sintomas_comunes': [
            'Retraso elevado en videollamadas o aplicaciones interactivas',
            'Ping elevado (>100 ms) o jitter inconsistente hacia la puerta de enlace o Internet',
            'Tiempos de carga lentos sin pérdida total de conectividad',
        ],
        'pasos_remediacion': [
            'Ejecutar pruebas de ping hacia la puerta de enlace local y hacia un destino externo para aislar si el retardo es interno o del ISP.',
            'Revisar el consumo de ancho de banda y colas QoS en el router principal para detectar descargas masivas o respaldos activos.',
            'Comprobar errores de interfaz, duplex mismatch o cableado defectuoso en el switch asociado.',
            'Si el retardo persiste en el enlace saliente, escalar al proveedor de Internet (ISP) adjuntando el traceroute.',
        ],
        'verificacion': 'Validar latencia interna <10 ms y latencia externa estable <50 ms con 0% de pérdida de paquetes.',
    },
    'RIESGO_SEGURIDAD_DNS': {
        'categoria': 'RIESGO_SEGURIDAD_DNS',
        'seccion': 'Sección 3 · Seguridad DNS e integridad de resolución',
        'titulo': 'Contención de riesgo de seguridad DNS',
        'severidad_sugerida': 'Alta',
        'sintomas_comunes': [
            'Redirecciones a páginas desconocidas o certificados inválidos',
            'Servidores DNS no autorizados configurados en el cliente o router',
            'Alertas de tráfico DNS anómalo o posible DNS spoofing/hijacking',
        ],
        'pasos_remediacion': [
            'Aislar preventivamente el dispositivo afectado si se sospecha compromiso o redirección maliciosa.',
            'Verificar los servidores DNS configurados en el equipo y en el servidor DHCP/router corporativo.',
            'Limpiar la caché DNS del cliente y restaurar servidores DNS autorizados (internos o confiables con DNSSEC/DoH).',
            'Auditar registros DNS y cambiar credenciales administrativas del router si hubo modificación no autorizada.',
        ],
        'verificacion': 'Confirmar resolución legítima con nslookup/dig usando exclusivamente los DNS autorizados y sin alertas activas.',
    },
    'CONGESTION_WIFI': {
        'categoria': 'CONGESTION_WIFI',
        'seccion': 'Sección 4 · Saturación de canal y alta densidad Wi-Fi',
        'titulo': 'Alivio de congestión inalámbrica',
        'severidad_sugerida': 'Media',
        'sintomas_comunes': [
            'Lentitud generalizada en horas pico o salas con muchos usuarios conectados',
            'Buena señal pero rendimiento muy bajo en transmisión de datos',
            'Solapamiento de canales en la banda de 2.4 GHz',
        ],
        'pasos_remediacion': [
            'Revisar la cantidad de clientes concurrentes conectados al punto de acceso afectado.',
            'Migrar tráfico compatible a la banda de 5 GHz y asignar canales no solapados (1, 6 u 11 en 2.4 GHz).',
            'Activar balanceo de carga (band steering / client limit) entre puntos de acceso cercanos.',
            'Aplicar límites de ancho de banda para tráfico no crítico en horarios de alta demanda.',
        ],
        'verificacion': 'Medir utilización de canal inferior al 60% y throughput estable en pruebas concurrentes.',
    },
    'FALLO_DHCP': {
        'categoria': 'FALLO_DHCP',
        'seccion': 'Sección 5 · Asignación dinámica de direcciones IP (DHCP)',
        'titulo': 'Recuperación ante fallo de servicio DHCP',
        'severidad_sugerida': 'Alta',
        'sintomas_comunes': [
            'Equipos reciben dirección APIPA (169.254.x.x) o sin acceso a red',
            'Error al renovar dirección IP al conectarse por cable o Wi-Fi',
            'Agotamiento del pool de direcciones o servidor DHCP detenido',
        ],
        'pasos_remediacion': [
            'Comprobar si el servicio DHCP está activo en el router o servidor correspondiente.',
            'Verificar si el rango (pool) de direcciones IP disponibles está agotado y revisar el tiempo de concesión (lease time).',
            'Descartar presencia de un servidor DHCP no autorizado (rogue DHCP) en la misma VLAN.',
            'Liberar concesiones inactivas, ampliar el rango si es necesario y solicitar renovación IP en el cliente.',
        ],
        'verificacion': 'Confirmar que el cliente recibe IP válida del segmento esperado, máscara, gateway y DNS en menos de 5 segundos.',
    },
    'FUNCIONAMIENTO_NORMAL': {
        'categoria': 'FUNCIONAMIENTO_NORMAL',
        'seccion': 'Sección 6 · Verificación de línea base y operación normal',
        'titulo': 'Confirmación de operación normal de red',
        'severidad_sugerida': 'Baja',
        'sintomas_comunes': [
            'Conectividad estable sin cortes ni degradación reportada',
            'Parámetros de latencia, señal y asignación IP dentro de rangos esperados',
        ],
        'pasos_remediacion': [
            'Confirmar con el usuario si existió un incidente intermitente previo o si se trata de una verificación rutinaria.',
            'Registrar el resultado como verificación preventiva sin abrir escalamiento urgente.',
            'Indicar qué síntomas concretos monitorear en caso de que el problema reaparezca.',
        ],
        'verificacion': 'No se requieren acciones correctivas inmediatas; mantener monitoreo habitual.',
    },
}


def obtener_procedimiento(categoria: str) -> Optional[Dict[str, Any]]:
    """Devuelve el procedimiento documentado para una categoría NLP exacta."""
    clave = (categoria or '').strip().upper()
    return RUNBOOK_MI_RED.get(clave)


def buscar_en_runbook(consulta: str) -> List[Dict[str, Any]]:
    """Busca secciones del manual técnico por categoría o palabras clave."""
    termino = (consulta or '').strip().lower()
    if not termino:
        return list(RUNBOOK_MI_RED.values())

    exacta = RUNBOOK_MI_RED.get(termino.upper())
    if exacta:
        return [exacta]

    coincidencias = []
    palabras = [p for p in termino.split() if len(p) >= 3]
    for entrada in RUNBOOK_MI_RED.values():
        texto_busqueda = ' '.join([
            entrada['categoria'],
            entrada['seccion'],
            entrada['titulo'],
            ' '.join(entrada['sintomas_comunes']),
            ' '.join(entrada['pasos_remediacion']),
        ]).lower()
        if termino in texto_busqueda or any(p in texto_busqueda for p in palabras):
            coincidencias.append(entrada)

    return coincidencias
