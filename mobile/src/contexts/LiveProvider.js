// Live dashboard provider.
//
// Polls the backend `/api/stats/dashboard` every 10 s and exposes a stable
// shape compatible with screens that consume `useLive()`. If the backend is
// unreachable, falls back to a slowly-drifting set of placeholder numbers so
// the UI still renders during demos without a server.

import React from 'react';
import { api } from '../api/client';

const LiveCtx = React.createContext(null);

// Reasonable offline defaults — match the fields existing screens read.
const FALLBACK = {
  flow: 412,
  fill: 48,
  total: 48.2,
  riskCount: 7,
  quality: 52,
  basraGap: 0.82,
  tigris: 268,
  euph: 144,
  confidence: null,
  confidenceValidated: false,
};

function fromDashboard(payload) {
  const kpis = payload?.kpis || {};
  const rivers = payload?.rivers || {};
  const topRisks = Array.isArray(payload?.top_risks) ? payload.top_risks : [];
  const basra = topRisks.find((r) => r.governorate === 'basra');
  const tigris = rivers.tigris_flow_m3s ?? FALLBACK.tigris;
  const euph = rivers.euphrates_flow_m3s ?? FALLBACK.euph;
  return {
    // Real river discharge from the backend (m³/s); flow = combined inflow.
    flow: Math.round((rivers.tigris_flow_m3s ?? 0) + (rivers.euphrates_flow_m3s ?? 0)) || FALLBACK.flow,
    fill: Math.round(kpis.avg_dam_fill_pct ?? FALLBACK.fill),
    total: Number(kpis.total_water_available_bcm ?? FALLBACK.total),
    riskCount: kpis.governorates_in_danger ?? FALLBACK.riskCount,
    riskWarning: kpis.governorates_in_warning ?? 0,
    riskSafe: kpis.governorates_safe ?? 0,
    quality: Math.round(kpis.avg_water_quality_index ?? FALLBACK.quality),
    basraGap: basra ? Math.min(1, basra.deficit_pct / 100) : FALLBACK.basraGap,
    tigris,
    euph,
    confidence: kpis.model_confidence_pct ?? null,
    confidenceValidated: kpis.model_validated_on_real_world_data === true,
    topRisks,
    topRecommendation: payload?.top_recommendation || null,
    externalDependencyPct: kpis.external_dependency_pct ?? 71,
    alertsCount: kpis.active_alerts_count ?? 0,
    timestamp: payload?.timestamp || null,
  };
}

export function LiveProvider({ children }) {
  const [v, setV] = React.useState({ ...FALLBACK, online: false, history: null });

  React.useEffect(() => {
    let cancelled = false;

    async function tick() {
      try {
        const payload = await api.dashboard();
        if (cancelled) return;
        // history is fetched in parallel; failures don't block the KPIs.
        let history = null;
        try {
          const h = await api.history(12);
          history = Array.isArray(h?.snapshots) ? h.snapshots : null;
        } catch {
          // ignore — keep last good history
        }
        setV((prev) => ({
          ...prev,
          ...fromDashboard(payload),
          online: true,
          history: history || prev.history,
        }));
      } catch (err) {
        if (cancelled) return;
        // Offline drift so the UI still feels alive during demos.
        setV((s) => ({
          ...s,
          online: false,
          flow: Math.max(380, Math.min(450, s.flow + (Math.random() - 0.55) * 4)),
          fill: Math.max(44, Math.min(52, s.fill + (Math.random() - 0.55) * 0.4)),
          total: Math.max(47, Math.min(49, s.total + (Math.random() - 0.55) * 0.08)),
          quality: Math.max(48, Math.min(58, s.quality + (Math.random() - 0.5) * 0.6)),
          basraGap: Math.max(0.7, Math.min(0.95, s.basraGap + (Math.random() - 0.5) * 0.02)),
          tigris: Math.max(245, Math.min(290, s.tigris + (Math.random() - 0.5) * 3)),
          euph: Math.max(130, Math.min(160, s.euph + (Math.random() - 0.5) * 2)),
        }));
      }
    }

    tick();
    const id = setInterval(tick, 10000);
    return () => {
      cancelled = true;
      clearInterval(id);
    };
  }, []);

  return <LiveCtx.Provider value={v}>{children}</LiveCtx.Provider>;
}

export function useLive() {
  return React.useContext(LiveCtx) || {};
}
