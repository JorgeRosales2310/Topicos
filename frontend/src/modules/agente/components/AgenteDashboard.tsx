import React, { useState } from 'react';
import { useAgente } from '../hooks/useAgente';
import { PanelAprobacionHumana } from './PanelAprobacionHumana';
import { TrazaEjecucion } from './TrazaEjecucion';
import '../styles/agente.css';

const EJEMPLOS_DEMO = [
  {
    etiqueta: '1. Incidente de red (NLP + Manual)',
    texto: 'Los equipos del laboratorio 2 reciben IP 169.254.x.x y no pueden obtener dirección automática al conectarse a la red.',
  },
  {
    etiqueta: '2. Consulta operativa (otra ruta)',
    texto: 'Muéstrame las métricas de incidentes de los últimos 30 días y cuántos tickets están pendientes de diagnóstico.',
  },
  {
    etiqueta: '3. Crear ticket (Human in the loop)',
    texto: 'La conexión Wi-Fi del segundo piso tiene mucha latencia en videollamadas con ping superior a 250 ms. Clasifica el incidente y crea un ticket de reporte.',
  },
  {
    etiqueta: '4. Solicitud incompleta',
    texto: 'Tengo un problema con la red.',
  },
  {
    etiqueta: '5. Fuera de alcance',
    texto: 'Dame una receta rápida para preparar lasaña de carne.',
  },
];

const NOMBRE_ESPECIALISTA: Record<string, string> = {
  incidente: 'Atención de Incidentes (NLP + Runbook)',
  operacion: 'Consulta Operativa (Solo lectura)',
  aclarar: 'Recepción / Aclaración (Sin herramientas)',
  fuera_de_alcance: 'Control de Alcance (Sin herramientas)',
};

export const AgenteDashboard: React.FC = () => {
  const [mensaje, setMensaje] = useState('');
  const {
    estadoServicio,
    resultado,
    historial,
    cargando,
    aprobando,
    error,
    enviarConsulta,
    decidirAprobacion,
    seleccionarDelHistorial,
    limpiar,
  } = useAgente();

  const manejarEnvio = (e: React.FormEvent) => {
    e.preventDefault();
    void enviarConsulta(mensaje);
  };

  return (
    <main className="agente-pagina">
      <header className="agente-cabecera">
        <div>
          <span className="agente-etiqueta">Agente de Inteligencia Artificial · Mi Red</span>
          <h1>Mesa de Ayuda Agéntica con Gemini</h1>
          <p style={{ color: '#94a3b8' }}>
            Enruta solicitudes de red, clasifica incidentes con el modelo NLP de Mi Red y solicita aprobación humana antes de modificar tickets.
          </p>
        </div>

        {estadoServicio && (
          <div className="agente-estado-barra">
            <span className={`agente-chip-estado ${estadoServicio.gemini_configurado ? 'agente-chip-ok' : 'agente-chip-alerta'}`}>
              Gemini: {estadoServicio.gemini_configurado ? estadoServicio.modelo_gemini : 'Falta GEMINI_API_KEY'}
            </span>
            <span className={`agente-chip-estado ${estadoServicio.nlp_disponible ? 'agente-chip-ok' : 'agente-chip-alerta'}`}>
              Modelo NLP: {estadoServicio.nlp_disponible ? 'Disponible' : 'No disponible'}
            </span>
          </div>
        )}
      </header>

      <section className="agente-tarjeta">
        <div>
          <span className="agente-etiqueta">Casos rápidos de demostración</span>
          <div className="agente-ejemplos">
            {EJEMPLOS_DEMO.map((ejemplo) => (
              <button
                key={ejemplo.etiqueta}
                type="button"
                className="agente-ejemplo-btn"
                disabled={cargando || aprobando}
                onClick={() => setMensaje(ejemplo.texto)}
              >
                {ejemplo.etiqueta}
              </button>
            ))}
          </div>
        </div>

        <form onSubmit={manejarEnvio} style={{ display: 'grid', gap: 12 }}>
          <label htmlFor="agente-mensaje" style={{ fontWeight: 600 }}>
            Solicitud al agente
          </label>
          <textarea
            id="agente-mensaje"
            className="agente-textarea"
            placeholder="Describe un incidente de red, consulta métricas/tickets o solicita abrir/diagnosticar un ticket..."
            value={mensaje}
            maxLength={2000}
            disabled={cargando || aprobando}
            onChange={(e) => setMensaje(e.target.value)}
          />
          <div className="agente-acciones">
            <span style={{ fontSize: 12, color: '#94a3b8' }}>
              {mensaje.trim().length} / 2000 caracteres · Tope: 5 pasos / 6 llamadas a herramientas
            </span>
            <div className="agente-botones">
              <button
                type="button"
                className="agente-btn-secundario"
                disabled={cargando || aprobando}
                onClick={() => {
                  setMensaje('');
                  limpiar();
                }}
              >
                Limpiar
              </button>
              <button
                type="submit"
                className="agente-btn-primario"
                disabled={cargando || aprobando || mensaje.trim().length < 3}
              >
                {cargando ? 'Ejecutando agente...' : 'Enviar al agente'}
              </button>
            </div>
          </div>
        </form>
      </section>

      {cargando && (
        <div className="agente-cargando" role="status">
          <div className="spinner" />
          <span>Enrutando solicitud con Gemini y ejecutando herramientas permitidas...</span>
        </div>
      )}

      {error && (
        <div className="agente-error" role="alert">
          <strong>Error:</strong> {error}
        </div>
      )}

      {resultado && (
        <>
          {resultado.estado === 'PAUSADO_APROBACION' &&
            resultado.checkpoint_id &&
            resultado.accion_pendiente && (
              <PanelAprobacionHumana
                checkpointId={resultado.checkpoint_id}
                accion={resultado.accion_pendiente}
                aprobando={aprobando}
                onDecidir={(cpId, dec, mot, args) => void decidirAprobacion(cpId, dec, mot, args)}
              />
            )}

          <section className="agente-tarjeta">
            <div className="agente-acciones">
              <div>
                <span className="agente-etiqueta">Resultado verificable · Estado: {resultado.estado}</span>
                <h2>Respuesta del agente</h2>
              </div>
              <div className="agente-patrones">
                {resultado.patrones_activados.map((patron) => (
                  <span className="agente-patron-badge" key={patron}>
                    {patron}
                  </span>
                ))}
              </div>
            </div>

            <div className="agente-respuesta-texto">{resultado.respuesta}</div>

            <div className="agente-grid-meta">
              <div className="agente-subtarjeta">
                <h3>Enrutamiento (Router y especialistas)</h3>
                <div className="agente-ruta-valor">
                  {NOMBRE_ESPECIALISTA[resultado.ruta.especialista_final] || resultado.ruta.especialista_final}
                </div>
                <p style={{ fontSize: 13 }}>
                  Confianza: <strong>{Math.round(resultado.ruta.confianza * 100)}%</strong> (umbral:{' '}
                  {Math.round(resultado.ruta.umbral_confianza * 100)}%)
                  {resultado.ruta.derivado_por_baja_confianza && ' · Derivado a aclaración por baja confianza'}
                </p>
                <p style={{ fontSize: 12, color: '#94a3b8' }}>Motivo: {resultado.ruta.motivo}</p>
              </div>

              <div className="agente-subtarjeta">
                <h3>Diagnóstico del Clasificador NLP</h3>
                {resultado.diagnostico_nlp ? (
                  <>
                    <div className="agente-ruta-valor" style={{ color: '#6ee7b7' }}>
                      {resultado.diagnostico_nlp.categoria_predecida}
                    </div>
                    <p style={{ fontSize: 13 }}>
                      Probabilidad: <strong>{Math.round(resultado.diagnostico_nlp.probabilidad * 100)}%</strong> ·
                      Inferencia: <strong>{resultado.diagnostico_nlp.tiempo_inferencia_ms} ms</strong>
                    </p>
                  </>
                ) : (
                  <p style={{ fontSize: 13, color: '#94a3b8' }}>
                    {resultado.errores.length > 0
                      ? 'El clasificador NLP reportó un fallo controlado (ver detalle en la traza).'
                      : resultado.ruta.especialista_final === 'aclarar'
                        ? 'En espera de más detalles del incidente antes de ejecutar el clasificador.'
                        : 'No aplica en esta ruta: la solicitud no requiere clasificar un incidente de red.'}
                  </p>
                )}
              </div>
            </div>
          </section>

          <TrazaEjecucion resultado={resultado} />
        </>
      )}

      {historial.length > 0 && (
        <section className="agente-tarjeta">
          <div>
            <span className="agente-etiqueta">Bitácora persistida (trazas.jsonl)</span>
            <h2>Ejecuciones recientes</h2>
          </div>
          <div style={{ overflowX: 'auto' }}>
            <table className="agente-tabla">
              <thead>
                <tr>
                  <th>Estado</th>
                  <th>Ruta</th>
                  <th>Solicitud</th>
                  <th>NLP</th>
                  <th>Patrones</th>
                  <th>Duración</th>
                </tr>
              </thead>
              <tbody>
                {historial.map((item) => (
                  <tr key={`${item.ejecucion_id}-${item.estado}-${item.timestamp || ''}`} onClick={() => seleccionarDelHistorial(item)}>
                    <td>{item.estado}</td>
                    <td>{item.ruta?.especialista_final}</td>
                    <td>{item.mensaje_usuario.slice(0, 65)}{item.mensaje_usuario.length > 65 ? '…' : ''}</td>
                    <td>{item.diagnostico_nlp?.categoria_predecida || '—'}</td>
                    <td>{(item.patrones_activados || []).join(', ')}</td>
                    <td>{item.duracion_total_ms} ms</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}
    </main>
  );
};
