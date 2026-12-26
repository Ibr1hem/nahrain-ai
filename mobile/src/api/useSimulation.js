// React hook around the backend's /ws/simulate WebSocket.
//
// Pass slider values; receive the full simulation snapshot. Pushes are
// debounced (250 ms) so dragging a slider doesn't flood the socket.

import React from 'react';
import { openSimulation } from './client';

const DEBOUNCE_MS = 250;

export function useSimulation(params) {
  const [result, setResult] = React.useState(null);
  const [status, setStatus] = React.useState('connecting'); // connecting | open | error | closed
  const [error, setError] = React.useState(null);
  const simRef = React.useRef(null);
  const debounceRef = React.useRef(null);

  React.useEffect(() => {
    const sim = openSimulation({
      onOpen: () => setStatus('open'),
      onClose: () => setStatus('closed'),
      onError: (e) => {
        setStatus('error');
        setError(e);
      },
      onResult: (data) => {
        setResult(data);
        setError(null);
      },
    });
    simRef.current = sim;

    return () => {
      sim.close();
      if (debounceRef.current) clearTimeout(debounceRef.current);
    };
  }, []);

  // Debounced push whenever params change.
  React.useEffect(() => {
    if (!simRef.current || !params) return;
    if (debounceRef.current) clearTimeout(debounceRef.current);
    debounceRef.current = setTimeout(() => {
      simRef.current.update(params);
    }, DEBOUNCE_MS);
    return () => {
      if (debounceRef.current) clearTimeout(debounceRef.current);
    };
  }, [params]);

  const loadScenario = React.useCallback((scenarioId) => {
    simRef.current?.loadScenario(scenarioId);
  }, []);

  return { result, status, error, loadScenario };
}
