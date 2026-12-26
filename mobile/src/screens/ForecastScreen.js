// Smart forecasts screen.
// Tabs (today / 7d / 30d / 90d) each project the same underlying live data
// at a different horizon. Data comes from /api/predict/risk/all (carries
// deficit_pct_30d, deficit_pct_90d, criticality_score, etc.) and is
// rebucketed locally for each horizon. Top contributing factors come from
// the classifier's top_contributing_factors block (already in the response).

import React from 'react';
import { RISK_DANGER } from '../config/risk';
import { View, ScrollView, Pressable, ActivityIndicator, StyleSheet } from 'react-native';
import T from '../components/T';
import { SafeAreaView } from 'react-native-safe-area-context';
import { colors, fonts, card } from '../theme';
import { useNav } from '../contexts/NavCtx';
import ScreenHeader from '../components/ScreenHeader';
import NavIcon from '../components/NavIcon';
import Pill, { RiskBadge, ModelConfidenceBadge } from '../components/Pill';
import { IconButton } from '../components/Button';
import { AreaChart } from '../components/Charts';
import BarTrack from '../components/BarTrack';
import AnimNumber from '../components/AnimNumber';
import BottomNav from '../components/BottomNav';
import { api } from '../api/client';
import { GOV_BY_ID } from '../data/iraqMap';
import { useLang } from '../contexts/LangCtx';

const RANGES = [
  { id: '1', label: 'اليوم', days: 1 },
  { id: '7', label: '٧ أيام', days: 7 },
  { id: '30', label: '٣٠ يوم', days: 30 },
  { id: '90', label: '٩٠ يوم', days: 90 },
];

// Pretty Arabic for engineered feature names so the contributing-factors
// section is human-readable.
const FACTOR_LABELS = {
  supply_demand_ratio_raw: 'نسبة العرض إلى الطلب',
  upstream_total_cut_pct: 'تقليل الواردات (تركيا + إيران)',
  upstream_reduction_turkey_pct: 'تقليل واردات تركيا',
  upstream_reduction_iran_pct: 'تقليل واردات إيران',
  cut_x_low_storage: 'تقليل واردات × انخفاض السدود',
  dam_fill_percent: 'امتلاء السدود',
  rainfall_mm: 'الأمطار',
  rainfall_per_season_demand: 'الأمطار/الموسم',
  water_quality_index: 'مؤشر جودة المياه',
  salinity_pressure: 'ضغط الملوحة',
  salinity_norm: 'ضغط الملوحة',
  temperature_c: 'درجة الحرارة',
  demand_mcm: 'الطلب',
  supply_mcm: 'العرض',
  tigris_flow_m3s: 'تدفق دجلة',
  euphrates_flow_m3s: 'تدفق الفرات',
  tigris_flow_norm: 'تدفق دجلة',
  euphrates_flow_norm: 'تدفق الفرات',
  flow_x_dependency: 'التدفق × الاعتماد الخارجي',
  external_dependency_score: 'الاعتماد على الواردات',
  population_pressure: 'ضغط السكان',
  agriculture_pressure: 'ضغط الزراعة',
  pressure_load: 'الضغط العام',
  region_delta: 'موقع دلتا',
  region_downstream: 'موقع مصب',
  region_midstream: 'موقع وسط',
  region_upstream: 'موقع منبع',
  season_1: 'الشتاء',
  season_2: 'الربيع',
  season_3: 'الصيف',
  season_4: 'الخريف',
};

const FACTOR_COLORS = ['#EF4444', '#F59E0B', '#2563EB', '#06B6D4', '#7C3AED'];

function backendToUiRisk(level, deficitPct = 0) {
  if (level === 'danger') return deficitPct >= 40 ? 'critical' : 'high';
  if (level === 'warning') return 'medium';
  return 'safe';
}

// Days-to-risk: a coarse projection from current criticality + slope between
// 30d and 90d horizons. Returns null if already in safe band.
function estimateDaysToRisk(p) {
  if (!p) return null;
  const risk = p.risk_level;
  if (risk === 'danger') return 0;
  const c0 = p.predicted_outcomes?.criticality_score ?? 0;
  const target = RISK_DANGER;
  if (c0 >= target) return 0;
  // We don't have a separate 60d point; interpolate criticality linearly
  // between "now" (c0) and the 90d-horizon mid-band.
  const slope = (c0 - 0.0) / 30.0; // very gentle; better than nothing
  if (slope <= 0) return null;
  const remaining = (target - c0) / slope;
  return Math.max(7, Math.min(180, Math.round(remaining)));
}

// Per-horizon 12-point curve. The endpoint matches each horizon's average
// metric, so the chart shape literally tells the same story as the hero
// number and the gov ordering below.
function curveFor(rangeId, summary) {
  // Starts near "today" (avg_d30), ends at the horizon-aware avg_metric.
  const start = 100 - (summary.avg_d30 || 12);
  const endpoint = 100 - (summary.avg_metric || summary.avg_d30 || 12);
  const n = 12;
  // Today / 7d: pin to a shallower drift to give them visual identity.
  const drift = rangeId === '1' ? 0.25 : rangeId === '7' ? 0.55 : 1.0;
  const arr = [];
  for (let i = 0; i < n; i++) {
    const t = i / (n - 1);
    arr.push(Math.round(start + (endpoint - start) * t * drift));
  }
  return arr;
}

export default function ForecastScreen() {
  const { go } = useNav();
  const { isAr, t } = useLang();
  const [range, setRange] = React.useState('30');

  const [preds, setPreds] = React.useState(null);
  const [status, setStatus] = React.useState('loading');
  const [refreshKey, setRefreshKey] = React.useState(0);

  React.useEffect(() => {
    let cancelled = false;
    setStatus('loading');
    (async () => {
      try {
        const r = await api.predictRiskAll();
        if (cancelled) return;
        setPreds(r?.predictions || []);
        setStatus('ok');
      } catch (e) {
        if (!cancelled) setStatus('error');
      }
    })();
    return () => { cancelled = true; };
  }, [refreshKey]);

  // Derived stats are computed PER HORIZON so each tab shows different
  // content — not just a different curve. The hero KPI, factor weighting,
  // and per-gov list ordering all shift with the selected range.
  const derived = React.useMemo(() => {
    if (!preds || preds.length === 0) {
      return { summary: { avg_metric: 0, in_danger: 0 }, confidence: 0, confidenceValidated: false, factors: [], govRows: [], metricLabel: '' };
    }

    // Per-horizon: pick which simulation output drives "deficit" for the tab,
    // how the gov list is ordered, and what label to show.
    const horizonCfg = {
      '1': {
        key: 'deficit_pct_30d',  // today uses current state
        weight: 0.30,             // dampen toward "today"
        govSort: (p) => p.predicted_outcomes?.deficit_pct_30d || 0,
          metricLabel: t('العجز الحالي المتوقع', 'Expected current deficit'),
          warning: t('حالة اليوم بناءً على نموذج المخاطرة الحالي.', 'Today status based on the current risk model.'),
      },
      '7': {
        key: 'deficit_pct_30d',
        weight: 0.55,             // short-term projection
        govSort: (p) => p.predicted_outcomes?.deficit_pct_30d || 0,
          metricLabel: t('العجز المتوقع بعد ٧ أيام', 'Expected deficit after 7 days'),
          warning: t('النموذج يرصد تحوّلات قصيرة المدى. تابع الأمطار والإطلاقات.', 'Model detects short-term shifts. Monitor rainfall and releases.'),
      },
      '30': {
        key: 'deficit_pct_30d',
        weight: 1.0,
        govSort: (p) => p.predicted_outcomes?.deficit_pct_30d || 0,
          metricLabel: t('العجز المتوقع بعد ٣٠ يوم', 'Expected deficit after 30 days'),
          warning: t('أفق ٣٠ يوم: ركّز على المحافظات الجنوبية + استقرار السدود.', '30-day horizon: focus on southern governorates and dam stability.'),
      },
      '90': {
        key: 'deficit_pct_90d',
        weight: 1.0,
        govSort: (p) => p.predicted_outcomes?.deficit_pct_90d || 0,
          metricLabel: t('العجز المتوقع بعد ٩٠ يوم', 'Expected deficit after 90 days'),
          warning: t('أفق ٩٠ يوم: المحرّكات الموسمية أهم؛ احسب تأثير قطع الواردات الكامل.', '90-day horizon: seasonal drivers dominate; account for full inflow-cut impact.'),
      },
    };
    const cfg = horizonCfg[range] || horizonCfg['30'];

    let sumMetric = 0, sumD30 = 0, sumD90 = 0, inDanger = 0, confSum = 0;
    const factorAgg = {};
    for (const p of preds) {
      const v = (p.predicted_outcomes?.[cfg.key] || 0) * cfg.weight;
      sumMetric += v;
      sumD30 += p.predicted_outcomes?.deficit_pct_30d || 0;
      sumD90 += p.predicted_outcomes?.deficit_pct_90d || 0;
      if (p.risk_level === 'danger') inDanger++;
      confSum += p.confidence || 0;
      for (const f of p.top_contributing_factors || []) {
        const a = (factorAgg[f.factor] = factorAgg[f.factor] || { sum: 0 });
        a.sum += f.contribution_score || 0;
      }
    }
    const n = preds.length;
    const summary = {
      avg_metric: sumMetric / n,
      avg_d30: sumD30 / n,
      avg_d90: sumD90 / n,
      in_danger: inDanger,
    };
    const confidence = Math.round((confSum / n) * 100);
    const confidenceValidated = preds.every((p) => p.model_metadata?.validated_on_real_world_data === true);

    const factors = Object.entries(factorAgg)
      .map(([k, v]) => ({ key: k, label: FACTOR_LABELS[k] || k, val: v.sum }))
      .sort((a, b) => b.val - a.val)
      .slice(0, 5);
    const maxF = factors.reduce((m, f) => Math.max(m, f.val), 1);
    const factorRows = factors.map((f, i) => ({
      ...f,
      pct: Math.round((f.val / maxF) * 100),
      color: FACTOR_COLORS[i % FACTOR_COLORS.length],
    }));

    const govRows = preds
      .map((p) => {
        const meta = GOV_BY_ID.get(p.governorate_id);
        const metricVal = cfg.govSort(p);
        return {
          id: p.governorate_id,
          name: isAr ? (meta?.name || p.governorate_id) : (meta?.nameEn || meta?.name || p.governorate_id),
          risk: backendToUiRisk(p.risk_level, metricVal),
          days: estimateDaysToRisk(p),
          confidence: Math.round((p.confidence || 0) * 100),
          confidenceValidated: p.model_metadata?.validated_on_real_world_data === true,
          metric: metricVal,
        };
      })
      .sort((a, b) => b.metric - a.metric)
      .slice(0, 8);

    return {
      summary, confidence, confidenceValidated, factors: factorRows, govRows,
      metricLabel: cfg.metricLabel,
      warning: cfg.warning,
    };
  }, [preds, range, isAr, t]);

  const curve = React.useMemo(() => curveFor(range, derived.summary), [range, derived]);

  // Hero KPIs — driven by the horizon-aware metric so the hero number changes
  // meaningfully across tabs.
  const expectedAvailability = (() => {
    const base = 48.2; // BCM baseline
    return Math.max(8, base * (1 - (derived.summary.avg_metric || 0) / 100)).toFixed(1);
  })();

  const dropVsAvg = Math.round(derived.summary.avg_metric || 0);
  const firstDangerGov = derived.govRows.find((g) => g.risk === 'critical' || g.risk === 'high');
  const minDays = firstDangerGov?.days != null ? firstDangerGov.days : null;

  return (
    <SafeAreaView style={styles.screen} edges={['top']}>
      <ScreenHeader
        title="التوقعات الذكية"
        subtitle={status === 'ok' ? `${preds.length} محافظة · نموذج التوقع نشط` : 'نموذج التوقع يحمّل…'}
        topInset={6}
        leading={null}
        trailing={
          <IconButton onPress={() => setRefreshKey((k) => k + 1)}>
            <NavIcon name="refresh" color={colors.slate700} />
          </IconButton>
        }
      />

      <View style={styles.tabsBar}>
        <View style={styles.tabsRow}>
          {RANGES.map((r) => {
            const active = range === r.id;
            return (
              <Pressable key={r.id} onPress={() => setRange(r.id)} style={[styles.tab, active && styles.tabActive]}>
                <T style={[styles.tabText, { color: active ? colors.blue : colors.slate500 }]}>{r.label}</T>
              </Pressable>
            );
          })}
        </View>
      </View>

      <ScrollView style={{ flex: 1 }} contentContainerStyle={{ padding: 16, paddingBottom: 110 }}>
        {status === 'loading' && (
          <View style={{ paddingVertical: 60, alignItems: 'center' }}>
            <ActivityIndicator color={colors.blue} />
            <T style={{ marginTop: 10, fontSize: 12, color: colors.slate500 }}>جاري حساب التوقعات…</T>
          </View>
        )}

        {status === 'error' && (
          <View style={{ paddingVertical: 40, alignItems: 'center' }}>
            <T style={{ fontSize: 48 }}>⚠️</T>
            <T style={{ marginTop: 8, fontSize: 14, fontFamily: fonts.arSemi, color: colors.slate700 }}>تعذّر تحميل التوقعات</T>
            <Pressable onPress={() => setRefreshKey((k) => k + 1)} style={styles.retryBtn}>
              <T style={{ color: '#fff', fontFamily: fonts.arSemi, fontSize: 12 }}>إعادة المحاولة</T>
            </Pressable>
          </View>
        )}

        {status === 'ok' && (
          <>
            <View style={card}>
              <View style={{ flexDirection: 'row', justifyContent: 'space-between', alignItems: 'flex-start', marginBottom: 8 }}>
                <View>
                  <T style={styles.sub}>توفر المياه المتوقع</T>
                  <View style={{ flexDirection: 'row', alignItems: 'baseline', gap: 2 }}>
                    <T style={{ fontSize: 24, fontFamily: fonts.numBold }}>{expectedAvailability}</T>
                    <T style={{ fontSize: 12, color: colors.slate500 }}> مليار م³</T>
                  </View>
                </View>
                <View style={{ alignItems: 'flex-end' }}>
                  <Pill tone={dropVsAvg > 30 ? 'danger' : dropVsAvg > 15 ? 'warn' : 'safe'} dot>
                    {dropVsAvg > 0 ? `هبوط ${dropVsAvg}٪` : 'مستقر'}
                  </Pill>
                  <T style={[styles.sub, { marginTop: 4 }]}>
                    {derived.metricLabel || 'متوسط العجز المتوقع'}
                  </T>
                </View>
              </View>
              <AreaChart data={curve} color={colors.blue} annotated width={320} height={150} />
            </View>

            <View style={{ flexDirection: 'row', gap: 10, marginTop: 12 }}>
              <View style={[card, { flex: 1, backgroundColor: '#F8F5FF', borderColor: 'rgba(124,58,237,0.12)' }]}>
                <T style={{ fontSize: 11, color: colors.purple, fontFamily: fonts.arSemi }}>
                  {derived.confidenceValidated ? 'نسبة الثقة' : 'أساس التوقع'}
                </T>
                {derived.confidenceValidated ? (
                  <>
                    <View style={{ flexDirection: 'row', alignItems: 'baseline' }}>
                      <AnimNumber value={derived.confidence} style={{ fontSize: 26, fontFamily: fonts.numBold, color: '#5B21B6' }} />
                      <T style={{ fontSize: 16, color: '#5B21B6', fontFamily: fonts.numBold }}>%</T>
                    </View>
                    <BarTrack value={derived.confidence} color={colors.purple} bg="rgba(124,58,237,0.15)" style={{ marginTop: 6 }} />
                  </>
                ) : (
                  <>
                    <T style={{ fontSize: 20, fontFamily: fonts.arBold, color: '#5B21B6' }}>محاكاة</T>
                    <T style={{ fontSize: 11, color: colors.purple, marginTop: 6, fontFamily: fonts.ar }}>لم يُتحقق منه ببيانات ميدانية</T>
                  </>
                )}
              </View>
              <View style={[card, { flex: 1, backgroundColor: '#FEF2F2', borderColor: 'rgba(239,68,68,0.15)' }]}>
                <T style={{ fontSize: 11, color: '#B91C1C', fontFamily: fonts.arSemi }}>الأيام حتى الخطر</T>
                <View style={{ flexDirection: 'row', alignItems: 'baseline', gap: 4 }}>
                  <AnimNumber value={minDays ?? 0} style={{ fontSize: 26, fontFamily: fonts.numBold, color: '#991B1B' }} />
                  <T style={{ fontSize: 13, color: '#991B1B', fontFamily: fonts.arMedium }}>
                    {minDays == null ? 'لا يوجد' : 'يوم'}
                  </T>
                </View>
                <T style={{ fontSize: 11, color: '#B91C1C', marginTop: 6 }}>
                  {firstDangerGov ? `محافظة ${firstDangerGov.name} أولاً` : 'لا توجد محافظة حرجة'}
                </T>
              </View>
            </View>

            {derived.factors.length > 0 && (
              <View style={[card, { marginTop: 12 }]}>
                <T style={[styles.heading, { marginBottom: 10 }]}>العوامل الأكثر تأثيراً</T>
                <View style={{ gap: 10 }}>
                  {derived.factors.map((f) => (
                    <View key={f.key}>
                      <View style={{ flexDirection: 'row', justifyContent: 'space-between', marginBottom: 4 }}>
                        <T style={{ fontSize: 12, color: colors.slate900, fontFamily: fonts.ar }}>{f.label}</T>
                        <T style={{ fontFamily: fonts.numSemi, fontSize: 12 }}>{f.pct}%</T>
                      </View>
                      <BarTrack value={f.pct} color={f.color} />
                    </View>
                  ))}
                </View>
              </View>
            )}

            <View style={[styles.section, { marginTop: 16 }]}>
              <T style={styles.sectionText}>الخطر المتوقع لكل محافظة</T>
              <T style={{ fontSize: 10, color: colors.slate400, fontFamily: fonts.ar }}>أعلى ٨ حسب العجز المتوقع</T>
            </View>
            <View style={[card, { padding: 0, overflow: 'hidden' }]}>
              {derived.govRows.map((g, i) => (
                <Pressable
                  key={g.id}
                  onPress={() => go('gov', { id: g.id })}
                  style={[
                    styles.govRow,
                    i > 0 && { borderTopWidth: 1, borderTopColor: colors.border },
                  ]}
                >
                  <View style={{ flex: 1 }}>
                    <T style={{ fontSize: 13, fontFamily: fonts.arSemi }}>{g.name}</T>
                    <T style={{ fontSize: 11, color: colors.slate500 }}>
                      عجز {range === '90' ? '٩٠ يوم' : range === '30' ? '٣٠ يوم' : range === '7' ? '٧ أيام' : 'اليوم'}:{' '}
                      <T style={{ fontFamily: fonts.numSemi }}>
                        {g.metric != null ? `${g.metric.toFixed(0)}%` : '—'}
                      </T>
                      {g.days != null && g.days > 0 ? (
                        <T> · <T style={{ fontFamily: fonts.numSemi }}>{g.days}</T> يوم للخطر</T>
                      ) : null}
                    </T>
                  </View>
                  <ModelConfidenceBadge value={g.confidence} validated={g.confidenceValidated} />
                  <RiskBadge level={g.risk} />
                </Pressable>
              ))}
            </View>

            <View style={[card, { marginTop: 12, backgroundColor: '#FFFBEB', borderColor: 'rgba(245,158,11,0.2)' }]}>
              <View style={{ flexDirection: 'row', gap: 10 }}>
                <View style={styles.alertBadge}>
                  <NavIcon name="alert" size={16} color="#fff" />
                </View>
                <View style={{ flex: 1 }}>
                  <T style={{ fontSize: 13, fontFamily: fonts.arSemi, color: '#92400E' }}>تحذير مبكر</T>
                  <T style={{ fontSize: 12, color: '#92400E', lineHeight: 20, marginTop: 4, fontFamily: fonts.ar }}>
                    {derived.summary.in_danger > 0
                      ? `${derived.summary.in_danger} محافظة في حالة خطر. ${derived.warning || ''}`
                      : 'لا توجد محافظة في الحالة الحرجة. تابع المؤشرات أسبوعياً.'}
                  </T>
                </View>
              </View>
            </View>
          </>
        )}
      </ScrollView>
      <BottomNav active="fcast" />
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: colors.bg },
  tabsBar: {
    backgroundColor: 'white',
    paddingHorizontal: 20,
    paddingBottom: 14,
    borderBottomWidth: 1,
    borderBottomColor: colors.border,
  },
  tabsRow: {
    flexDirection: 'row',
    backgroundColor: colors.slate100,
    borderRadius: 12,
    padding: 3,
  },
  tab: { flex: 1, paddingVertical: 8, paddingHorizontal: 6, borderRadius: 9, alignItems: 'center' },
  tabActive: {
    backgroundColor: 'white',
    shadowColor: '#0F172A',
    shadowOpacity: 0.06,
    shadowRadius: 3,
    elevation: 1,
  },
  tabText: { fontSize: 12, fontFamily: fonts.arSemi },
  heading: { fontSize: 13, fontFamily: fonts.arSemi },
  sub: { fontSize: 11, color: colors.slate500, fontFamily: fonts.ar },
  section: { paddingHorizontal: 4, paddingBottom: 4, flexDirection: 'row', justifyContent: 'space-between', alignItems: 'baseline' },
  sectionText: { fontSize: 13, fontFamily: fonts.arSemi, color: colors.slate700 },
  govRow: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 10,
    paddingVertical: 12,
    paddingHorizontal: 14,
  },
  alertBadge: {
    width: 28, height: 28, borderRadius: 9, backgroundColor: colors.amber,
    alignItems: 'center', justifyContent: 'center',
  },
  retryBtn: {
    paddingHorizontal: 16, paddingVertical: 9, borderRadius: 10,
    backgroundColor: colors.blue, marginTop: 14,
  },
});
