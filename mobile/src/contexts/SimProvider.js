// Global simulation provider.
//
// One WebSocket-driven simulation snapshot, shared across screens. Lifted out
// of SimulationScreen so MapScreen's "بعد المحاكاة" tab can mirror the user's
// current slider state without re-opening a second socket.
//
// Public API mirrors what the old useSimulation() hook returned:
//   { result, status, error, params, setSliderVals, vals, loadScenario }
// Plus a couple of new helpers for the map:
//   - hasUserAdjusted: did the user move any slider away from defaults?
//   - lastUpdateAt: epoch ms of the most recent snapshot

import React from 'react';
import { openSimulation } from '../api/client';

const DEBOUNCE_MS = 250;

// Today's conditions: no cuts, usual rain and demand, dams about 70% full.
const DEFAULT_VALS = {
  turkey: 0,
  iran: 0,
  rain: 50,
  agri: 38,
  dom: 37,
  qual: 0,
  dam: 43,
  turkeyOf: 0,
  iranOf: 0,
  rainOf: 0,
};

// Map UI's 0–100 sliders to the backend's parameter ranges. Lifted verbatim
// from SimulationScreen so both consumers compute the same payload.
function paramsFromSliders(v) {
  const rainfall_change = v.rain < 50 ? v.rain * 1.2 - 60 : (v.rain - 50) * 0.6;
  const demand_change = -30 + ((v.agri + v.dom) / 2) * 0.8;
  return {
    turkey_reduction: Math.min(50, v.turkey * 0.5),
    iran_reduction: Math.min(50, v.iran * 0.5),
    turkey_overflow: Math.min(50, (v.turkeyOf || 0) * 0.5),
    iran_overflow: Math.min(50, (v.iranOf || 0) * 0.5),
    rainfall_overflow: Math.min(50, (v.rainOf || 0) * 0.5),
    rainfall_change,
    demand_change,
    quality_change: -(v.qual / 100) * 30,
    dam_fill_initial: Math.max(30, 100 - v.dam * 0.7),
    season: 2,
  };
}

function shallowEqual(a, b) {
  if (a === b) return true;
  if (!a || !b) return false;
  const ka = Object.keys(a);
  if (ka.length !== Object.keys(b).length) return false;
  for (const k of ka) if (a[k] !== b[k]) return false;
  return true;
}

const SimCtx = React.createContext(null);

export function SimProvider({ children }) {
  const [vals, setVals] = React.useState(DEFAULT_VALS);
  const [result, setResult] = React.useState(null);
  const [status, setStatus] = React.useState('connecting');
  const [error, setError] = React.useState(null);
  const [lastUpdateAt, setLastUpdateAt] = React.useState(null);
  const simRef = React.useRef(null);
  const debounceRef = React.useRef(null);

  React.useEffect(() => {
    const sim = openSimulation({
      onOpen: () => setStatus('open'),
      onClose: () => setStatus('closed'),
      onError: (e) => { setStatus('error'); setError(e); },
      onResult: (data) => { setResult(data); setError(null); setLastUpdateAt(Date.now()); },
    });
    simRef.current = sim;
    return () => {
      sim.close();
      if (debounceRef.current) clearTimeout(debounceRef.current);
    };
  }, []);

  // Debounced push whenever vals change.
  const params = React.useMemo(
    () => paramsFromSliders(vals),
    [vals]
  );

  React.useEffect(() => {
    if (!simRef.current) return;
    if (debounceRef.current) clearTimeout(debounceRef.current);
    debounceRef.current = setTimeout(() => {
      simRef.current.update(params);
    }, DEBOUNCE_MS);
    return () => { if (debounceRef.current) clearTimeout(debounceRef.current); };
  }, [params]);

  // Stable committer used by sliders (matches the per-frame commit pattern
  // we built in SimulationScreen).
  const commit = React.useCallback((k, v) => {
    setVals((s) => (s[k] === Math.round(v) ? s : { ...s, [k]: Math.round(v) }));
  }, []);

  const resetVals = React.useCallback(() => setVals(DEFAULT_VALS), []);
  const setAllVals = React.useCallback((next) => {
    setVals((s) => (shallowEqual(s, next) ? s : { ...next }));
  }, []);

  const loadScenario = React.useCallback((id) => {
    simRef.current?.loadScenario(id);
  }, []);

  const hasUserAdjusted = React.useMemo(
    () => !shallowEqual(vals, DEFAULT_VALS),
    [vals]
  );

  const value = React.useMemo(
    () => ({
      vals, commit, resetVals, setAllVals,
      params, result, status, error, lastUpdateAt,
      loadScenario, hasUserAdjusted,
    }),
    [vals, commit, resetVals, setAllVals, params, result, status, error, lastUpdateAt, loadScenario, hasUserAdjusted]
  );

  return <SimCtx.Provider value={value}>{children}</SimCtx.Provider>;
}

export function useSim() {
  const ctx = React.useContext(SimCtx);
  if (!ctx) {
    // Safe default for screens rendered outside the provider (shouldn't
    // happen in production, but keeps tests easy).
    return {
      vals: DEFAULT_VALS,
      commit: () => {},
      resetVals: () => {},
      setAllVals: () => {},
      params: paramsFromSliders(DEFAULT_VALS),
      result: null,
      status: 'closed',
      error: null,
      lastUpdateAt: null,
      loadScenario: () => {},
      hasUserAdjusted: false,
    };
  }
  return ctx;
}

export { DEFAULT_VALS };
