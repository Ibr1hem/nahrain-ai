// Fetches all 6 v2 secondary-model predictions for a governorate in parallel.
// Each model is tracked independently so a slow/failed model doesn't block the
// rest of the panel.

import React from 'react';
import { api } from './client';

const SECTIONS = ['demand', 'quality', 'drought', 'recommendations', 'cluster', 'anomaly'];

function emptyState() {
  const s = {};
  for (const k of SECTIONS) s[k] = { data: null, loading: true, error: null };
  return s;
}

/**
 * @param {string|null} govId
 * @returns {{
 *   sections: Record<string, { data: any, loading: boolean, error: string|null }>,
 *   anyLoading: boolean,
 *   refresh: () => void,
 *   lastFetchedAt: number|null,
 * }}
 */
export function useIntelligence(govId) {
  const [sections, setSections] = React.useState(emptyState);
  const [lastFetchedAt, setLastFetchedAt] = React.useState(null);
  const [nonce, setNonce] = React.useState(0);

  React.useEffect(() => {
    if (!govId) {
      setSections(emptyState());
      return;
    }
    let cancelled = false;
    setSections(emptyState());

    function update(key, patch) {
      if (cancelled) return;
      setSections((prev) => ({ ...prev, [key]: { ...prev[key], ...patch } }));
    }

    async function run(key, promise) {
      try {
        const data = await promise;
        // Backend may return { error: "..." } instead of HTTP error for unavailable models
        if (data && data.error) {
          update(key, { data: null, loading: false, error: data.error });
        } else {
          update(key, { data, loading: false, error: null });
        }
      } catch (err) {
        update(key, { data: null, loading: false, error: String(err?.message || err) });
      }
    }

    // Parallel — each section settles on its own
    run('demand', api.predictDemand(govId));
    run('quality', api.predictQuality(govId));
    run('drought', api.predictDrought(govId));
    run('recommendations', api.recommendActions(govId, 3));
    run('cluster', api.clusterScenario(govId));
    run('anomaly', api.detectAnomalyV2(govId));

    setLastFetchedAt(Date.now());
    return () => {
      cancelled = true;
    };
  }, [govId, nonce]);

  const anyLoading = React.useMemo(
    () => SECTIONS.some((k) => sections[k]?.loading),
    [sections]
  );

  const refresh = React.useCallback(() => setNonce((n) => n + 1), []);

  return { sections, anyLoading, refresh, lastFetchedAt };
}
