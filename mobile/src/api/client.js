// Nahrain AI backend client.
//
// Base URL resolution priority:
//   1. EXPO_PUBLIC_API_URL env var (set at bundle time)
//   2. window.location.hostname (web)
//   3. Metro bundle URL host (native dev)
//   4. http://localhost:8000 (last resort)
//
// In dev, this means the device/simulator talks to the same machine that runs
// Metro — no manual IP config needed.

import { NativeModules, Platform } from 'react-native';

const PORT = 8000;

function resolveBase() {
  const envUrl =
    typeof process !== 'undefined' && process.env && process.env.EXPO_PUBLIC_API_URL;
  if (envUrl) return envUrl.replace(/\/$/, '');

  if (Platform.OS === 'web' && typeof window !== 'undefined' && window.location) {
    return `http://${window.location.hostname || 'localhost'}:${PORT}`;
  }

  try {
    const scriptURL = NativeModules?.SourceCode?.scriptURL || '';
    const match = scriptURL.match(/https?:\/\/([^/:]+)(?::\d+)?\//);
    if (match) return `http://${match[1]}:${PORT}`;
  } catch (_) {}

  return `http://localhost:${PORT}`;
}

export const API_BASE = resolveBase();
export const WS_BASE = API_BASE.replace(/^http/i, 'ws');

// One-shot startup log so we can see what URL the bundle resolved to. Look
// for this line in the Metro console when the app boots — if it says
// "localhost", the device almost certainly can't reach it.
// eslint-disable-next-line no-console
console.log('[nahrain] API_BASE =', API_BASE, '  EXPO_PUBLIC_API_URL =',
  (typeof process !== 'undefined' && process.env && process.env.EXPO_PUBLIC_API_URL) || '(unset)');

const DEFAULT_TIMEOUT_MS = 8000;
// Chat round-trips include an LLM call (15-70s on Qwen 2.5 72B), so the chat
// endpoint needs its own much-higher timeout.
const CHAT_TIMEOUT_MS = 90000;

// Expert bearer token. Kept in-memory for the session (AuthCtx owns the React
// state); set on login so the backend attributes captured insights to the
// logged-in expert. Swap to expo-secure-store if cross-restart persistence is
// needed later.
let authToken = null;
export function setAuthToken(token) {
  authToken = token || null;
}
export function getAuthToken() {
  return authToken;
}

export async function apiGet(path, { timeoutMs = DEFAULT_TIMEOUT_MS, signal } = {}) {
  return apiRequest('GET', path, undefined, { timeoutMs, signal });
}

export async function apiRequest(
  method,
  path,
  body,
  { timeoutMs = DEFAULT_TIMEOUT_MS, signal } = {}
) {
  const url = `${API_BASE}${path}`;
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  if (signal) {
    if (signal.aborted) controller.abort();
    else signal.addEventListener('abort', () => controller.abort(), { once: true });
  }
  const headers = {};
  if (body !== undefined) headers['Content-Type'] = 'application/json';
  if (authToken) headers['Authorization'] = `Bearer ${authToken}`;
  const init = {
    method,
    signal: controller.signal,
    headers: Object.keys(headers).length ? headers : undefined,
    body: body !== undefined ? JSON.stringify(body) : undefined,
  };
  try {
    const res = await fetch(url, init);
    if (!res.ok) {
      const text = await res.text().catch(() => '');
      throw new Error(`HTTP ${res.status} on ${path}: ${text.slice(0, 200)}`);
    }
    return await res.json();
  } finally {
    clearTimeout(timer);
  }
}

// Convenience wrappers — typed in JSDoc so editors can autocomplete.
export const api = {
  health: () => apiGet('/api/health'),
  dashboard: () => apiGet('/api/stats/dashboard'),
  history: (points = 12) => apiGet(`/api/stats/history?points=${points}`),
  alerts: () => apiGet('/api/stats/alerts'),
  byRegion: () => apiGet('/api/stats/by-region'),
  dams: () => apiGet('/api/dams'),
  dam: (id) => apiGet(`/api/dams/${id}`),
  rivers: () => apiGet('/api/rivers'),
  riverFlow: (id) => apiGet(`/api/rivers/${id}/flow`),
  governorates: () => apiGet('/api/governorates'),
  governorate: (id) => apiGet(`/api/governorates/${id}`),
  governorateRisk: (id) => apiGet(`/api/governorates/${id}/risk`),
  lakes: () => apiGet('/api/lakes'),
  marshes: () => apiGet('/api/marshes'),
  waterSources: () => apiGet('/api/water-sources'),
  waterDeps: () => apiGet('/api/water-sources/dependencies'),
  predictRisk: (id) => apiGet(`/api/predict/risk/${id}`),
  predictRiskAll: () => apiGet('/api/predict/risk/all'),
  predictFlow: (riverId, days = 30) =>
    apiGet(`/api/predict/flow/${riverId}?days=${days}`),
  predictAnomalies: () => apiGet('/api/predict/anomalies'),
  // v2 secondary models (synthetic digital-twin). All return a
  // `model_metadata` block with validated_on_real_world_data: false.
  // AI conversations history (Phase 6 — backed by /api/ai/conversations).
  listConversations: () => apiGet('/api/ai/conversations'),
  getConversation: (id) => apiGet(`/api/ai/conversations/${id}`),
  deleteConversation: (id) => apiRequest('DELETE', `/api/ai/conversations/${id}`),
  predictDemand: (id) => apiGet(`/api/predict/demand/${id}`),
  predictQuality: (id) => apiGet(`/api/predict/quality/${id}`),
  predictDrought: (id) => apiGet(`/api/predict/drought/${id}`),
  recommendActions: (id, topK = 5) =>
    apiGet(`/api/predict/recommendations/${id}?top_k=${topK}`),
  clusterScenario: (id) => apiGet(`/api/predict/cluster/${id}`),
  detectAnomalyV2: (id) => apiGet(`/api/predict/anomaly-v2/${id}`),
  weather: () => apiGet('/api/weather'),
  weatherGov: (id) => apiGet(`/api/weather/${id}`),
  weatherForecast: (id, days = 3) =>
    apiGet(`/api/weather/${id}/forecast?days=${days}`),
  listScenarios: () => apiGet('/api/scenarios'),
  createScenario: (payload) => apiRequest('POST', '/api/scenarios', payload),
  deleteScenario: (id) => apiRequest('DELETE', `/api/scenarios/${id}`),

  // ----- AI orchestrator (Phase 6) -----
  // New endpoint. Returns { answer, conversation_id, model, fallback_used,
  // latency_ms, sources[], meta{} }.
  aiChat: ({ message, conversation_id, history, persist = true, signal } = {}) =>
    apiRequest(
      'POST',
      '/api/ai/chat',
      { message, conversation_id, history, persist },
      { timeoutMs: CHAT_TIMEOUT_MS, signal }
    ),

  // Legacy rule-based chat. Kept as fallback behind a feature flag.
  // Returns { answer, intent, entities, session_id, turn_id, live, ... }.
  legacyExpertAsk: ({ message, session_id, author, signal } = {}) =>
    apiRequest(
      'POST',
      '/api/expert/ask',
      { message, session_id, author },
      { timeoutMs: DEFAULT_TIMEOUT_MS, signal }
    ),

  // Expert auth. Login returns { token, expert }. Once a token is set via
  // setAuthToken(), chat captures are attributed to this expert.
  expertLogin: ({ username, password } = {}) =>
    apiRequest('POST', '/api/auth/expert/login', { username, password }),
  expertMe: () => apiGet('/api/auth/expert/me'),
};

// SSE streaming chat. React Native's fetch does not expose ReadableStream,
// so this uses XHR's onprogress + responseText accumulation to parse
// `event: X\ndata: Y\n\n` chunks as they arrive. Returns { abort } so the
// caller can cancel an in-flight stream.
//
// Callbacks:
//   onMeta({ conversation_id, sources, meta, classification_intent })
//   onDelta(textChunk)             — called multiple times
//   onDone({ model, fallback_used, latency_ms })
//   onError(Error)                  — terminal; no further callbacks
export function aiChatStream(
  { message, conversation_id, history, persist = true },
  { onMeta, onDelta, onDone, onError } = {}
) {
  const xhr = new XMLHttpRequest();
  let cursor = 0;
  let buffer = '';
  let terminated = false;

  const terminate = (err) => {
    if (terminated) return;
    terminated = true;
    try { xhr.abort(); } catch (_) {}
    if (err && onError) onError(err);
  };

  xhr.open('POST', `${API_BASE}/api/ai/chat/stream`, true);
  xhr.setRequestHeader('Content-Type', 'application/json');
  xhr.setRequestHeader('Accept', 'text/event-stream');
  if (authToken) xhr.setRequestHeader('Authorization', `Bearer ${authToken}`);
  xhr.timeout = CHAT_TIMEOUT_MS;

  xhr.onprogress = () => {
    if (terminated) return;
    const chunk = xhr.responseText.slice(cursor);
    cursor = xhr.responseText.length;
    buffer += chunk;

    // Parse complete SSE events terminated by blank line.
    let sep;
    while ((sep = buffer.indexOf('\n\n')) !== -1) {
      const raw = buffer.slice(0, sep);
      buffer = buffer.slice(sep + 2);
      let eventType = 'message';
      let dataLines = [];
      for (const line of raw.split('\n')) {
        if (line.startsWith('event:')) eventType = line.slice(6).trim();
        else if (line.startsWith('data:')) dataLines.push(line.slice(5).trim());
      }
      if (dataLines.length === 0) continue;
      let parsed;
      try { parsed = JSON.parse(dataLines.join('\n')); } catch (_) { continue; }
      if (eventType === 'meta') onMeta && onMeta(parsed);
      else if (eventType === 'delta') onDelta && onDelta(parsed.text || '');
      else if (eventType === 'done') {
        if (onDone) onDone(parsed);
        terminated = true; // mark terminal so onload doesn't double-fire
      } else if (eventType === 'error') {
        terminate(new Error(parsed.error || 'stream error'));
        return;
      }
    }
  };

  xhr.onerror = () => terminate(new Error('Network error during stream'));
  xhr.ontimeout = () => terminate(new Error('Stream timed out'));
  xhr.onload = () => {
    if (!terminated && onError && xhr.status >= 400) {
      onError(new Error(`HTTP ${xhr.status}: ${(xhr.responseText || '').slice(0, 200)}`));
    }
  };

  xhr.send(JSON.stringify({ message, conversation_id, history, persist }));

  return { abort: () => terminate(null) };
}

// WebSocket helper for live simulation.
// Caller pattern:
//   const sim = openSimulation({ onResult, onError });
//   sim.update({ turkey_reduction: 30, ... });
//   sim.close();
export function openSimulation({ onResult, onError, onOpen, onClose } = {}) {
  const url = `${WS_BASE}/ws/simulate`;
  let ws;
  try {
    ws = new WebSocket(url);
  } catch (err) {
    onError && onError(err);
    return { update() {}, loadScenario() {}, close() {}, isOpen: () => false };
  }

  ws.onopen = () => onOpen && onOpen();
  ws.onerror = (e) => onError && onError(e);
  ws.onclose = () => onClose && onClose();
  ws.onmessage = (evt) => {
    try {
      const data = JSON.parse(evt.data);
      if (data.type === 'simulation_result') onResult && onResult(data);
      else if (data.type === 'error') onError && onError(new Error(data.error || 'sim error'));
    } catch (err) {
      onError && onError(err);
    }
  };

  const safeSend = (payload) => {
    if (ws.readyState === WebSocket.OPEN) {
      ws.send(JSON.stringify(payload));
    } else if (ws.readyState === WebSocket.CONNECTING) {
      ws.addEventListener('open', () => ws.send(JSON.stringify(payload)), { once: true });
    }
  };

  return {
    update(params) {
      safeSend({ type: 'update', params });
    },
    loadScenario(scenarioId) {
      safeSend({ type: 'load_scenario', scenario_id: scenarioId });
    },
    close() {
      try { ws.close(); } catch (_) {}
    },
    isOpen: () => ws.readyState === WebSocket.OPEN,
  };
}
