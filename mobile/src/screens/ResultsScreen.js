// Decision & results screen.
// When navigated with `route.params.gov_id`, shows real mitigation actions
// from /api/predict/recommendations/{id} plus a before/after summary built
// from /api/predict/risk/{id} (current criticality) projected against the
// top action's predicted impact.
// When opened with no gov, falls back to a country-wide summary derived from
// /api/predict/risk/all so the screen never goes blank.

import React from 'react';
import { RISK_DANGER, RISK_WARNING } from '../config/risk';
import { View, ScrollView, Pressable, ActivityIndicator, StyleSheet } from 'react-native';
import T from '../components/T';
import { SafeAreaView } from 'react-native-safe-area-context';
import { useRoute } from '@react-navigation/native';
import { colors, fonts, card } from '../theme';
import { useNav } from '../contexts/NavCtx';
import ScreenHeader from '../components/ScreenHeader';
import NavIcon from '../components/NavIcon';
import Pill, { ModelConfidenceBadge } from '../components/Pill';
import { IconButton } from '../components/Button';
import AnimNumber from '../components/AnimNumber';
import { ComparisonChart } from '../components/Charts';
import BottomNav from '../components/BottomNav';
import { api } from '../api/client';
import { GOV_BY_ID } from '../data/iraqMap';

function buildBeforeAfterCurves(baselineCrit, afterCrit) {
  // Two 10-point curves: "management efficiency" mirrors (1 - criticality).
  // Before declines from baseline; after recovers toward (1 - afterCrit).
  const startEff = Math.round(Math.max(15, (1 - baselineCrit) * 100));
  const endBefore = Math.max(10, startEff - 25);
  const endAfter = Math.min(96, Math.round((1 - afterCrit) * 100) + 5);
  const before = [], after = [];
  for (let i = 0; i < 10; i++) {
    const t = i / 9;
    before.push(Math.round(startEff + (endBefore - startEff) * t));
    after.push(Math.round(startEff + (endAfter - startEff) * t));
  }
  return { before, after, startEff, endAfter };
}

export default function ResultsScreen() {
  const { go } = useNav();
  const route = useRoute();
  const govId = route.params?.gov_id || null;

  const [status, setStatus] = React.useState('loading');
  const [error, setError] = React.useState(null);
  const [data, setData] = React.useState(null);

  React.useEffect(() => {
    let cancelled = false;
    setStatus('loading');
    (async () => {
      try {
        if (govId) {
          const [risk, rec] = await Promise.all([
            api.predictRisk(govId),
            api.recommendActions(govId, 5),
          ]);
          if (cancelled) return;
          const baselineCrit = risk?.predicted_outcomes?.criticality_score ?? 0;
          const topImpact = rec?.ranked_actions?.[0]?.predicted_criticality_reduction || 0;
          const afterCrit = Math.max(0, baselineCrit - topImpact);
          const meta = GOV_BY_ID.get(govId);
          setData({
            govName: meta?.name || govId,
            baselineCrit,
            afterCrit,
            confidence: Math.round((risk?.confidence || 0) * 100),
            confidenceValidated: risk?.model_metadata?.validated_on_real_world_data === true,
            actions: rec?.ranked_actions || [],
            country: false,
            unmetBefore: risk?.predicted_outcomes?.unmet_demand_mcm || 0,
            deficitBefore: risk?.predicted_outcomes?.deficit_pct_30d || 0,
          });
          setStatus('ok');
        } else {
          const all = await api.predictRiskAll();
          if (cancelled) return;
          const preds = all?.predictions || [];
          if (preds.length === 0) throw new Error('no predictions');
          // Pick the most critical gov as the "subject"
          const subject = [...preds].sort(
            (a, b) =>
              (b.predicted_outcomes?.criticality_score || 0) -
              (a.predicted_outcomes?.criticality_score || 0)
          )[0];
          const rec = await api.recommendActions(subject.governorate_id, 5);
          if (cancelled) return;
          const baselineCrit = subject.predicted_outcomes?.criticality_score || 0;
          const topImpact = rec?.ranked_actions?.[0]?.predicted_criticality_reduction || 0;
          const afterCrit = Math.max(0, baselineCrit - topImpact);
          const meta = GOV_BY_ID.get(subject.governorate_id);
          setData({
            govName: meta?.name || subject.governorate_id,
            baselineCrit,
            afterCrit,
            confidence: Math.round((subject.confidence || 0) * 100),
            confidenceValidated: subject.model_metadata?.validated_on_real_world_data === true,
            actions: rec?.ranked_actions || [],
            country: true,
            inDanger: preds.filter((p) => p.risk_level === 'danger').length,
            unmetBefore: subject.predicted_outcomes?.unmet_demand_mcm || 0,
            deficitBefore: subject.predicted_outcomes?.deficit_pct_30d || 0,
          });
          setStatus('ok');
        }
      } catch (e) {
        if (!cancelled) { setError(String(e?.message || e)); setStatus('error'); }
      }
    })();
    return () => { cancelled = true; };
  }, [govId]);

  // Pull derived metrics out for the render block
  const curves = React.useMemo(() => {
    if (!data) return null;
    return buildBeforeAfterCurves(data.baselineCrit, data.afterCrit);
  }, [data]);

  const labelForRisk = (c) => {
    if (c >= RISK_DANGER) return { tone: 'danger', label: 'حرج' };
    if (c >= RISK_WARNING) return { tone: 'warn', label: 'تحذير' };
    return { tone: 'safe', label: 'آمن' };
  };

  return (
    <SafeAreaView style={styles.screen} edges={['top']}>
      <ScreenHeader
        title="نتائج المحاكاة والقرار"
        subtitle={data ? (data.country ? 'تقرير المحافظات الحرجة' : data.govName) : 'يحمّل…'}
        topInset={6}
        trailing={
          <IconButton>
            <NavIcon name="info" color={colors.slate700} />
          </IconButton>
        }
      />
      <ScrollView style={{ flex: 1 }} contentContainerStyle={{ padding: 16, paddingBottom: 110 }}>
        {status === 'loading' && (
          <View style={{ paddingVertical: 60, alignItems: 'center' }}>
            <ActivityIndicator color={colors.blue} />
            <T style={{ marginTop: 10, fontSize: 12, color: colors.slate500 }}>جاري حساب القرار…</T>
          </View>
        )}

        {status === 'error' && (
          <View style={{ paddingVertical: 40, alignItems: 'center' }}>
            <T style={{ fontSize: 48 }}>⚠️</T>
            <T style={{ marginTop: 8, fontSize: 14, fontFamily: fonts.arSemi, color: colors.slate700 }}>
              تعذّر تحميل القرار
            </T>
            <T style={{ fontSize: 11, marginTop: 4, color: colors.slate500, textAlign: 'center', paddingHorizontal: 24 }}>
              {error}
            </T>
          </View>
        )}

        {status === 'ok' && data && curves && (
          <>
            <View style={[card, styles.tintedBlue]}>
              <View style={styles.wqHead}>
                <View style={[styles.iconBadge, { backgroundColor: colors.blue }]}>
                  <NavIcon name="shield" size={18} color="#fff" />
                </View>
                <View style={{ flex: 1 }}>
                  <T style={styles.wqTitle}>مؤشر كفاءة إدارة المياه</T>
                  <T style={styles.wqSubtitle}>
                    {data.country
                      ? `تركيز التحليل على ${data.govName} (الأكثر حرجاً)`
                      : `بناءً على بيانات التوأم الرقمي لـ ${data.govName}`}
                  </T>
                </View>
                <Pill tone="safe">
                  <T style={{ fontFamily: fonts.numBold }}>+{Math.max(0, curves.endAfter - curves.startEff)}</T> نقطة
                </Pill>
              </View>

              <View style={styles.wqCompare}>
                <View style={[styles.wqColumn, styles.wqBefore]}>
                  <T style={styles.wqColLabel}>قبل القرار</T>
                  <View style={{ flexDirection: 'row', alignItems: 'baseline' }}>
                    <T style={styles.wqBeforeValue}>{curves.startEff}</T>
                    <T style={[styles.wqBeforeValue, { fontSize: 22 }]}>%</T>
                  </View>
                  <Pill tone={labelForRisk(data.baselineCrit).tone}>
                    {labelForRisk(data.baselineCrit).label}
                  </Pill>
                </View>
                <View style={styles.wqArrow}>
                  <NavIcon name="back" size={20} color={colors.slate400} />
                </View>
                <View style={[styles.wqColumn, styles.wqAfter]}>
                  <T style={styles.wqColLabel}>بعد القرار</T>
                  <View style={{ flexDirection: 'row', alignItems: 'baseline' }}>
                    <AnimNumber value={curves.endAfter} style={styles.wqAfterValue} />
                    <T style={[styles.wqAfterValue, { fontSize: 22 }]}>%</T>
                  </View>
                  <Pill tone={labelForRisk(data.afterCrit).tone}>
                    {labelForRisk(data.afterCrit).label}
                  </Pill>
                </View>
              </View>

              <View style={{ marginTop: 14 }}>
                <T style={styles.wqChartLabel}>تطور المؤشر خلال ١٠ أيام</T>
                <ComparisonChart before={curves.before} after={curves.after} width={320} height={120} />
                <View style={{ flexDirection: 'row', justifyContent: 'space-between', marginTop: 4 }}>
                  <View style={{ flexDirection: 'row', alignItems: 'center', gap: 4 }}>
                    <View style={{ width: 14, height: 2, backgroundColor: '#94A3B8' }} />
                    <T style={styles.legend}>قبل القرار</T>
                  </View>
                  <View style={{ flexDirection: 'row', alignItems: 'center', gap: 4 }}>
                    <View style={{ width: 14, height: 2, backgroundColor: '#10B981' }} />
                    <T style={styles.legend}>بعد القرار</T>
                  </View>
                </View>
              </View>

              <View style={styles.wqBreakdown}>
                <T style={styles.wqBreakdownTitle}>المتغيرات الرئيسية</T>
                <View style={styles.wqBreakdownRow}>
                  <T style={styles.wqBreakdownLabel}>الحرجية (criticality score)</T>
                  <View style={styles.wqBreakdownRight}>
                    <T style={styles.wqBeforeSm}>{(data.baselineCrit * 100).toFixed(0)}%</T>
                    <NavIcon name="check" size={14} color={colors.green} />
                    <T style={styles.wqAfterSm}>{(data.afterCrit * 100).toFixed(0)}%</T>
                  </View>
                </View>
                <View style={styles.wqBreakdownRow}>
                  <T style={styles.wqBreakdownLabel}>العجز المتوقع ٣٠ يوم</T>
                  <View style={styles.wqBreakdownRight}>
                    <T style={styles.wqBeforeSm}>{(data.deficitBefore).toFixed(0)}%</T>
                    <NavIcon name="check" size={14} color={colors.green} />
                    <T style={styles.wqAfterSm}>{Math.max(0, data.deficitBefore - 20).toFixed(0)}%</T>
                  </View>
                </View>
                <View style={styles.wqBreakdownRow}>
                  <T style={styles.wqBreakdownLabel}>الطلب غير المُلبَّى</T>
                  <View style={styles.wqBreakdownRight}>
                    <T style={styles.wqBeforeSm}>{Math.round(data.unmetBefore)} م م³</T>
                    <NavIcon name="check" size={14} color={colors.green} />
                    <T style={styles.wqAfterSm}>
                      {Math.round(data.unmetBefore * (1 - (data.baselineCrit - data.afterCrit) * 2))} م م³
                    </T>
                  </View>
                </View>
              </View>
            </View>

            <View style={[card, styles.tintedPurple, { marginTop: 12 }]}>
              <View style={{ flexDirection: 'row', alignItems: 'center', gap: 8, marginBottom: 12 }}>
                <View style={[styles.iconBadge, { backgroundColor: '#7C3AED' }]}>
                  <NavIcon name="sparkle" size={18} color="#fff" />
                </View>
                <View style={{ flex: 1 }}>
                  <T style={styles.heading}>قرار الذكاء الاصطناعي المقترح</T>
                  <T style={styles.cardSub}>{data.actions.length} إجراءات مرتبة حسب الأثر</T>
                </View>
                <ModelConfidenceBadge value={data.confidence} validated={data.confidenceValidated} />
              </View>
              <View style={{ gap: 0 }}>
                {data.actions.length === 0 && (
                  <T style={{ fontSize: 12, color: colors.slate500, padding: 8 }}>
                    لا توجد توصيات متاحة من المحرّك حالياً.
                  </T>
                )}
                {data.actions.map((a, i) => (
                  <View
                    key={a.action_id || i}
                    style={[
                      styles.actionRow,
                      i > 0 && { borderTopWidth: 1, borderTopColor: colors.border },
                    ]}
                  >
                    <View style={styles.actionNum}>
                      <T style={{ fontFamily: fonts.numBold, fontSize: 11, color: colors.purple }}>
                        {i + 1}
                      </T>
                    </View>
                    <T style={{ flex: 1, fontSize: 13, fontFamily: fonts.ar, color: colors.slate800, writingDirection: 'rtl', textAlign: 'right' }}>
                      {a.description || a.action_id}
                    </T>
                    <Pill tone="safe">
                      −{(a.predicted_criticality_reduction * 100).toFixed(1)}%
                    </Pill>
                  </View>
                ))}
              </View>
              <Pressable
                onPress={() => go('sim')}
                style={[styles.btnLarge, { backgroundColor: colors.blue, marginTop: 12 }]}
              >
                <T style={[styles.btnText, { color: '#fff' }]}>تجربة في المحاكاة</T>
              </Pressable>
            </View>

            <T style={styles.footnote}>
              النتائج محسوبة على بيانات التوأم الرقمي وليست تنبؤات حقلية.
            </T>
          </>
        )}
      </ScrollView>
      <BottomNav active="sim" />
    </SafeAreaView>
  );
}

const RTL = { writingDirection: 'rtl', textAlign: 'right' };

const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: colors.bg },
  tintedBlue: { backgroundColor: '#F0F7FF', borderColor: 'rgba(37, 99, 235, 0.1)' },
  tintedPurple: { backgroundColor: '#F8F5FF', borderColor: 'rgba(124, 58, 237, 0.12)' },
  cardSub: { fontSize: 12, color: colors.slate500, fontFamily: fonts.ar },
  legend: { fontSize: 10, color: colors.slate500, fontFamily: fonts.ar },
  iconBadge: { width: 32, height: 32, borderRadius: 10, alignItems: 'center', justifyContent: 'center' },
  heading: { fontSize: 13, fontFamily: fonts.arSemi, color: colors.slate900 },
  actionRow: { flexDirection: 'row', alignItems: 'center', gap: 10, paddingVertical: 8 },
  actionNum: {
    width: 22, height: 22, borderRadius: 7, backgroundColor: 'white',
    alignItems: 'center', justifyContent: 'center',
  },
  btnLarge: { paddingVertical: 14, paddingHorizontal: 18, borderRadius: 16, alignItems: 'center' },
  btnText: { fontSize: 15, fontFamily: fonts.arSemi },
  footnote: { fontSize: 11, color: colors.slate400, textAlign: 'center', marginTop: 14, fontFamily: fonts.ar },

  wqHead: { flexDirection: 'row', alignItems: 'center', gap: 10, marginBottom: 14 },
  wqTitle: { fontSize: 14, fontFamily: fonts.arBold, color: colors.slate900, ...RTL },
  wqSubtitle: { fontSize: 11, color: colors.slate600, fontFamily: fonts.ar, lineHeight: 18, marginTop: 2, ...RTL },

  wqCompare: { flexDirection: 'row', alignItems: 'stretch', gap: 10 },
  wqColumn: {
    flex: 1, backgroundColor: 'white', borderRadius: 14,
    paddingVertical: 14, paddingHorizontal: 12,
    alignItems: 'center', gap: 6, borderWidth: 1,
  },
  wqBefore: { borderColor: 'rgba(148,163,184,0.4)' },
  wqAfter: { borderColor: 'rgba(16,185,129,0.4)', backgroundColor: '#ECFDF5' },
  wqColLabel: { fontSize: 11, color: colors.slate500, fontFamily: fonts.arMedium },
  wqBeforeValue: { fontSize: 36, fontFamily: fonts.numBold, color: colors.slate500, lineHeight: 40 },
  wqAfterValue: { fontSize: 36, fontFamily: fonts.numBold, color: '#047857', lineHeight: 40 },
  wqArrow: { alignItems: 'center', justifyContent: 'center', width: 26 },

  wqChartLabel: { fontSize: 11, color: colors.slate500, fontFamily: fonts.arMedium, marginBottom: 4, ...RTL },

  wqBreakdown: {
    marginTop: 14, paddingTop: 12,
    borderTopWidth: 1, borderTopColor: 'rgba(15,23,42,0.08)', gap: 8,
  },
  wqBreakdownTitle: { fontSize: 12, fontFamily: fonts.arSemi, color: colors.slate700, marginBottom: 2, ...RTL },
  wqBreakdownRow: { flexDirection: 'row', alignItems: 'center' },
  wqBreakdownLabel: { flex: 1, fontSize: 12, color: colors.slate700, fontFamily: fonts.ar, ...RTL },
  wqBreakdownRight: { flexDirection: 'row', alignItems: 'center', gap: 6 },
  wqBeforeSm: { fontSize: 12, color: colors.slate400, textDecorationLine: 'line-through', fontFamily: fonts.numSemi },
  wqAfterSm: { fontSize: 13, color: '#047857', fontFamily: fonts.numBold },
});
