export interface RutaAgente {
  especialista: string;
  especialista_final: string;
  confianza: number;
  umbral_confianza: number;
  derivado_por_baja_confianza: boolean;
  motivo: string;
  modelo: string;
  duracion_ms: number;
}

export interface DiagnosticoNlpAgente {
  categoria_predecida: string;
  probabilidad: number;
  tiempo_inferencia_ms: number;
}

export interface AccionPendienteAgente {
  herramienta: string;
  argumentos: Record<string, any>;
  descripcion_accion: string;
  motivo_riesgo: string;
  campos_editables: string[];
}

export interface EventoTrazaAgente {
  paso: number;
  tipo: 'enrutamiento' | 'herramienta' | 'pausa_humana' | 'decision_humana' | 'respuesta' | 'error' | string;
  detalle: Record<string, any>;
  duracion_ms: number;
}

export interface ResultadoAgente {
  ejecucion_id: string;
  estado: 'COMPLETADO' | 'PAUSADO_APROBACION' | 'ERROR';
  mensaje_usuario: string;
  respuesta: string;
  ruta: RutaAgente;
  patrones_activados: string[];
  diagnostico_nlp: DiagnosticoNlpAgente | null;
  checkpoint_id: string | null;
  accion_pendiente: AccionPendienteAgente | null;
  traza: EventoTrazaAgente[];
  errores: Array<Record<string, any>>;
  llamadas_modelo: number;
  llamadas_herramientas: number;
  duracion_total_ms: number;
  timestamp?: string;
  usuario?: string;
}

export interface EstadoAgente {
  gemini_configurado: boolean;
  modelo_gemini: string;
  modelo_enrutador: string;
  nlp_disponible: boolean;
  patrones: string[];
  limites: {
    max_pasos: number;
    max_llamadas_herramientas: number;
    umbral_confianza_enrutador: number;
  };
}

export interface HistorialAgenteResponse {
  total: number;
  registros: ResultadoAgente[];
}

export type DecisionHumanaTipo = 'aprobar' | 'editar' | 'rechazar';
