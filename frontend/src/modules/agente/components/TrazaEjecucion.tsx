import React, { useState } from 'react';
import { ResultadoAgente } from '../types/agente.types';

interface Props {
  resultado: ResultadoAgente;
}

const ETIQUETAS_TIPO: Record<string, string> = {
  enrutamiento: 'Router · Clasificación de intención',
  herramienta: 'Tool use · Ejecución de herramienta',
  pausa_humana: 'Human in the loop · Pausa guardada',
  decision_humana: 'Human in the loop · Decisión humana',
  respuesta: 'Especialista · Respuesta final',
  error: 'Límite / Error',
};

export const TrazaEjecucion: React.FC<Props> = ({ resultado }) => {
  const [copiado, setCopiado] = useState(false);

  const copiarJson = async () => {
    try {
      await navigator.clipboard.writeText(JSON.stringify(resultado, null, 2));
      setCopiado(true);
      setTimeout(() => setCopiado(false), 2000);
    } catch {
      setCopiado(false);
    }
  };

  return (
    <section className="agente-tarjeta" aria-label="Traza de ejecución">
      <div className="agente-acciones">
        <div>
          <span className="agente-etiqueta">Registro reproducible · Auditoría</span>
          <h2>Traza de ejecución ({resultado.traza.length} eventos)</h2>
        </div>
        <button type="button" className="agente-btn-secundario" onClick={() => void copiarJson()}>
          {copiado ? 'JSON copiado' : 'Copiar registro JSON'}
        </button>
      </div>

      <p style={{ fontSize: 12, color: '#94a3b8' }}>
        ID: <code>{resultado.ejecucion_id}</code> · Llamadas al modelo: <strong>{resultado.llamadas_modelo}</strong> ·
        Herramientas: <strong>{resultado.llamadas_herramientas}</strong> · Duración total:{' '}
        <strong>{resultado.duracion_total_ms} ms</strong>
      </p>

      <div className="agente-traza-lista">
        {resultado.traza.map((evento, idx) => (
          <div className={`agente-traza-evento tipo-${evento.tipo}`} key={`${evento.paso}-${evento.tipo}-${idx}`}>
            <div className="agente-traza-cabecera">
              <strong>
                Paso {evento.paso} · {ETIQUETAS_TIPO[evento.tipo] || evento.tipo}
              </strong>
              <span style={{ fontSize: 12, color: '#94a3b8' }}>{evento.duracion_ms} ms</span>
            </div>
            <pre className="agente-traza-json">{JSON.stringify(evento.detalle, null, 2)}</pre>
          </div>
        ))}
      </div>
    </section>
  );
};
