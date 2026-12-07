import { useCallback, useEffect, useState } from 'react';
import { agenteApi } from '../services/agenteApi';
import {
  DecisionHumanaTipo,
  EstadoAgente,
  ResultadoAgente,
} from '../types/agente.types';

const extraerError = (err: any, fallback: string): string => {
  const errorObj = err?.response?.data?.error;
  if (errorObj?.message) return errorObj.message;
  if (errorObj?.details?.mensaje?.[0]) return errorObj.details.mensaje[0];
  if (errorObj?.details?.detail) return errorObj.details.detail;
  return fallback;
};

export const useAgente = () => {
  const [estadoServicio, setEstadoServicio] = useState<EstadoAgente | null>(null);
  const [resultado, setResultado] = useState<ResultadoAgente | null>(null);
  const [historial, setHistorial] = useState<ResultadoAgente[]>([]);
  const [cargando, setCargando] = useState(false);
  const [aprobando, setAprobando] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const cargarHistorial = useCallback(async () => {
    try {
      const data = await agenteApi.obtenerHistorial(10);
      setHistorial(data.registros);
    } catch {
      // No bloquea la pantalla principal si aún no hay historial
    }
  }, []);

  useEffect(() => {
    const inicializar = async () => {
      try {
        const estado = await agenteApi.obtenerEstado();
        setEstadoServicio(estado);
      } catch {
        // Silencioso; el formulario igualmente mostrará errores reales al enviar
      }
      await cargarHistorial();
    };
    void inicializar();
  }, [cargarHistorial]);

  const enviarConsulta = async (mensaje: string) => {
    const limpio = mensaje.trim();
    if (limpio.length < 3 || limpio.length > 2000) {
      setError('La solicitud debe contener entre 3 y 2000 caracteres.');
      return;
    }
    setCargando(true);
    setError(null);
    setResultado(null);
    try {
      const res = await agenteApi.consultar(limpio);
      setResultado(res);
      await cargarHistorial();
    } catch (err: any) {
      setError(extraerError(err, 'No se pudo procesar la consulta con el agente.'));
    } finally {
      setCargando(false);
    }
  };

  const decidirAprobacion = async (
    checkpointId: string,
    decision: DecisionHumanaTipo,
    motivo?: string,
    argumentosEditados?: Record<string, any> | null
  ) => {
    setAprobando(true);
    setError(null);
    try {
      const res = await agenteApi.resolverAprobacion({
        checkpoint_id: checkpointId,
        decision,
        motivo: motivo || '',
        argumentos_editados: argumentosEditados || null,
      });
      setResultado(res);
      await cargarHistorial();
    } catch (err: any) {
      setError(extraerError(err, 'No se pudo procesar la decisión humana.'));
    } finally {
      setAprobando(false);
    }
  };

  const seleccionarDelHistorial = (item: ResultadoAgente) => {
    setError(null);
    setResultado(item);
  };

  const limpiar = () => {
    setResultado(null);
    setError(null);
  };

  return {
    estadoServicio,
    resultado,
    historial,
    cargando,
    aprobando,
    error,
    enviarConsulta,
    decidirAprobacion,
    seleccionarDelHistorial,
    cargarHistorial,
    limpiar,
  };
};
