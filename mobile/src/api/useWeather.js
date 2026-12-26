// Polls /api/weather every 5 minutes (server cache is 10 min anyway).
// Returns { byId, summary, fetchedAt, online }.

import React from 'react';
import { api } from './client';

const POLL_MS = 5 * 60 * 1000;

export function useWeather() {
  const [state, setState] = React.useState({
    byId: {},
    summary: null,
    fetchedAt: null,
    online: false,
  });

  React.useEffect(() => {
    let cancelled = false;

    async function tick() {
      try {
        const data = await api.weather();
        if (cancelled) return;
        setState({
          byId: data.by_governorate || {},
          summary: data.summary || null,
          fetchedAt: data.fetched_at || null,
          online: true,
        });
      } catch (_) {
        if (!cancelled) setState((s) => ({ ...s, online: false }));
      }
    }

    tick();
    const id = setInterval(tick, POLL_MS);
    return () => {
      cancelled = true;
      clearInterval(id);
    };
  }, []);

  return state;
}
