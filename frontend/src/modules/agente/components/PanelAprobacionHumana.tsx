import React, { useEffect, useState } from 'react';
import { AccionPendienteAgente, DecisionHumanaTipo } from '../types/agente.types';

interface Props {
  checkpointId: string;
  accion: AccionPendienteAgente;
  aprobando: boolean;
  onDecidir: (
    checkpointId: string,
    decision: DecisionHumanaTipo,
    motivo?: string,
    argumentosEditados?: Record<string, any> | null
  ) => void;
}

export const PanelAprobacionHumana: React.FC<Props> = ({
  checkpointId,
  accion,
  aprobando,
  onDecidir,
}) => {
  const [valores, setValores] = useState<Record<string, string>>({});
  const [motivo, setMotivo] = useState('');

  useEffect(() => {
    const inicial: Record<string, string> = {};
    const campos = accion.campos_editables.length > 0
      ? accion.campos_editables
      : Object.keys(accion.argumentos);
    for (const campo of campos) {
      const val = accion.argumentos[campo];
      inicial[campo] = val !== undefined && val !== null ? String(val) : '';
    }
    setValores(inicial);
    setMotivo('');
  }, [checkpointId, accion]);

  const construirEditados = (): Record<string, any> => {
    const editados: Record<string, any> = {};
    for (const [clave, valor] of Object.entries(valores)) {
      if (clave === 'ticket_id' || clave === 'dispositivo_id') {
        const limpio = valor.trim();
        editados[clave] = limpio ? Number(limpio) : null;
      } else {
        editados[clave] = valor;
      }
    }
    return editados;
  };

  return (
    <section className="agente-hitl-panel" aria-label="Aprobación humana requerida">
      <div>
        <span className="agente-etiqueta" style={{ color: '#fcd34d' }}>
          Patrón 9 · Human in the loop · Pausa duradera
        </span>
        <h2>Aprobación requerida antes de modificar la base de datos</h2>
        <p style={{ marginTop: 6, color: '#fef3c7' }}>
          <strong>Acción propuesta:</strong> {accion.descripcion_accion} (<code>{accion.herramienta}</code>)
        </p>
        <p style={{ marginTop: 4, color: '#fde68a', fontSize: 13 }}>
          <strong>Motivo de riesgo:</strong> {accion.motivo_riesgo}
        </p>
      </div>

      <div className="agente-hitl-campos">
        {Object.entries(valores).map(([campo, valor]) => (
          <div className="agente-hitl-campo" key={campo}>
            <label htmlFor={`hitl-${campo}`}>{campo}</label>
            {campo === 'descripcion' ? (
              <textarea
                id={`hitl-${campo}`}
                rows={3}
                value={valor}
                disabled={aprobando}
                onChange={(e) => setValores((prev) => ({ ...prev, [campo]: e.target.value }))}
              />
            ) : (
              <input
                id={`hitl-${campo}`}
                type={campo.endsWith('_id') ? 'number' : 'text'}
                value={valor}
                disabled={aprobando}
                onChange={(e) => setValores((prev) => ({ ...prev, [campo]: e.target.value }))}
              />
            )}
          </div>
        ))}

        <div className="agente-hitl-campo">
          <label htmlFor="hitl-motivo">Comentario de auditoría (opcional)</label>
          <input
            id="hitl-motivo"
            type="text"
            placeholder="Ej. Aprobado tras validar el incidente en sala 2 / Rechazado por duplicado"
            value={motivo}
            disabled={aprobando}
            onChange={(e) => setMotivo(e.target.value)}
          />
        </div>
      </div>

      <div className="agente-botones">
        <button
          type="button"
          className="agente-btn-aprobar"
          disabled={aprobando}
          onClick={() => onDecidir(checkpointId, 'aprobar', motivo, null)}
        >
          {aprobando ? 'Procesando...' : 'Aprobar y ejecutar'}
        </button>
        <button
          type="button"
          className="agente-btn-editar"
          disabled={aprobando}
          onClick={() => onDecidir(checkpointId, 'editar', motivo, construirEditados())}
        >
          Editar parámetros y aprobar
        </button>
        <button
          type="button"
          className="agente-btn-rechazar"
          disabled={aprobando}
          onClick={() => onDecidir(checkpointId, 'rechazar', motivo || 'Acción rechazada por el usuario.', null)}
        >
          Rechazar acción
        </button>
      </div>
    </section>
  );
};
