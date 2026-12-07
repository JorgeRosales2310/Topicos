import { httpClient } from '@/shared/http/client';
import { ApiResponse } from '@/shared/types/common.types';
import {
  DecisionHumanaTipo,
  EstadoAgente,
  HistorialAgenteResponse,
  ResultadoAgente,
} from '../types/agente.types';

export const agenteApi = {
  obtenerEstado: async (): Promise<EstadoAgente> => {
    const response = await httpClient.get<ApiResponse<EstadoAgente>>('/agente/estado/');
    return response.data.data;
  },

  consultar: async (mensaje: string): Promise<ResultadoAgente> => {
    const response = await httpClient.post<ApiResponse<ResultadoAgente>>('/agente/consultar/', {
      mensaje,
    });
    return response.data.data;
  },

  resolverAprobacion: async (payload: {
    checkpoint_id: string;
    decision: DecisionHumanaTipo;
    motivo?: string;
    argumentos_editados?: Record<string, any> | null;
  }): Promise<ResultadoAgente> => {
    const response = await httpClient.post<ApiResponse<ResultadoAgente>>('/agente/aprobar/', payload);
    return response.data.data;
  },

  obtenerHistorial: async (limite = 10): Promise<HistorialAgenteResponse> => {
    const response = await httpClient.get<ApiResponse<HistorialAgenteResponse>>(
      `/agente/historial/?limite=${limite}`
    );
    return response.data.data;
  },
};
