// AI Intelligence panel: surfaces the 6 v2 synthetic-twin model outputs for
// the currently viewed governorate. Each card is independently loading /
// failing, so a slow model never blanks the whole panel.
//
// Responsive: switches between 1 / 2 / 3 columns based on container width.
// At <600 it's a single column (phones), 600–900 a 2-col grid (small tablets,
// landscape phones), ≥900 a 3-col grid (tablets, desktop web).

import React from 'react';
import { View, Pressable, ActivityIndicator, StyleSheet, useWindowDimensions } from 'react-native';
import T from './T';
import { colors, fonts, card } from '../theme';
import NavIcon from './NavIcon';
import Pill from './Pill';
import BarTrack from './BarTrack';
import { useIntelligence } from '../api/useIntelligence';

// --- Arabic labels ---------------------------------------------------------
const PRESSURE_AR = { low: 'منخفض', medium: 'متوسط', high: 'مرتفع', critical: 'حرج' };
const SALINITY_AR = { low: 'منخفضة', medium: 'متوسطة', high: 'مرتفعة', critical: 'حرجة' };
const DROUGHT_AR = { normal: 'طبيعي', moderate: 'متوسط', severe: 'شديد', extreme: 'متطرف' };
const PRESSURE_TONE = { low: 'safe', medium: 'info', high: 'warn', critical: 'danger' };
const SALINITY_TONE = { low: 'safe', medium: 'info', high: 'warn', critical: 'danger' };
const DROUGHT_TONE = { normal: 'safe', moderate: 'info', severe: 'warn', extreme: 'danger' };

const RTL = { writingDirection: 'rtl', textAlign: 'right' };

function fmtNum(v, digits = 0) {
  if (v == null || isNaN(v)) return '—';
  return Number(v).toLocaleString('en-US', {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  });
}

// --- Responsive column count ----------------------------------------------
function useColumnCount(containerWidth) {
  return React.useMemo(() => {
    if (containerWidth >= 900) return 3;
    if (containerWidth >= 600) return 2;
    return 1;
  }, [containerWidth]);
}

// --- Generic card wrapper with loading / error states ---------------------
function ModelCard({ title, iconName, iconColor, loading, error, children, footer }) {
  return (
    <View style={[card, styles.modelCard]}>
      <View style={styles.cardHeader}>
        <View style={[styles.iconBadge, { backgroundColor: (iconColor || colors.blue) + '15' }]}>
          <NavIcon name={iconName || 'sparkle'} size={16} color={iconColor || colors.blue} />
        </View>
        <T style={styles.cardTitle}>{title}</T>
      </View>
      <View style={styles.cardBody}>
        {loading ? (
          <View style={styles.center}>
            <ActivityIndicator size="small" color={colors.blue} />
          </View>
        ) : error ? (
          <View style={styles.errorWrap}>
            <T style={styles.errorText} numberOfLines={3}>
              {error}
            </T>
          </View>
        ) : (
          children
        )}
      </View>
      {footer && !loading && !error ? <View style={styles.cardFooter}>{footer}</View> : null}
    </View>
  );
}

// --- Per-model body renderers ---------------------------------------------

function DemandCard({ section }) {
  const d = section.data;
  const horizon = d?.predicted_demand_mcm;
  const level = d?.demand_pressure_level_30d;
  return (
    <ModelCard
      title="توقع الطلب"
      iconName="chart"
      iconColor={colors.blue}
      loading={section.loading}
      error={section.error}
    >
      {d && (
        <View>
          <View style={styles.row}>
            <T style={styles.metricLabel}>٣٠ يوم</T>
            <T style={styles.metricValue}>{fmtNum(horizon?.horizon_30d)} م م³</T>
          </View>
          <View style={styles.row}>
            <T style={styles.metricLabel}>٩٠ يوم</T>
            <T style={styles.metricValue}>{fmtNum(horizon?.horizon_90d)} م م³</T>
          </View>
          <View style={styles.pillRow}>
            <Pill tone={PRESSURE_TONE[level] || 'neutral'} dot>
              ضغط {PRESSURE_AR[level] || '—'}
            </Pill>
          </View>
        </View>
      )}
    </ModelCard>
  );
}

function QualityCard({ section }) {
  const d = section.data;
  const wqi = d?.predicted_wqi_30d;
  const stress = d?.water_quality_stress_index;
  const sal = d?.salinity_risk_level;
  return (
    <ModelCard
      title="جودة المياه"
      iconName="drop"
      iconColor={colors.cyan}
      loading={section.loading}
      error={section.error}
    >
      {d && (
        <View>
          <View style={styles.row}>
            <T style={styles.metricLabel}>مؤشر الجودة بعد ٣٠ يوم</T>
            <T style={styles.metricValue}>{fmtNum(wqi, 0)}/100</T>
          </View>
          {stress != null && (
            <View style={{ marginTop: 6 }}>
              <View style={styles.barLabelRow}>
                <T style={styles.smallLabel}>ضغط الجودة</T>
                <T style={styles.smallValueNum}>{(stress * 100).toFixed(0)}%</T>
              </View>
              <BarTrack
                value={Math.max(0, Math.min(100, stress * 100))}
                color={stress >= 0.6 ? colors.red : stress >= 0.35 ? colors.amber : colors.green}
              />
            </View>
          )}
          <View style={styles.pillRow}>
            <Pill tone={SALINITY_TONE[sal] || 'neutral'} dot>
              ملوحة {SALINITY_AR[sal] || '—'}
            </Pill>
          </View>
        </View>
      )}
    </ModelCard>
  );
}

function DroughtCard({ section }) {
  const d = section.data;
  const index = d?.drought_index;
  const level = d?.drought_level;
  const sig = d?.physics_signals;
  return (
    <ModelCard
      title="شدّة الجفاف"
      iconName="alert"
      iconColor={colors.amber}
      loading={section.loading}
      error={section.error}
    >
      {d && (
        <View>
          <View style={styles.barLabelRow}>
            <T style={styles.smallLabel}>مؤشر الجفاف</T>
            <T style={styles.smallValueNum}>{index != null ? (index * 100).toFixed(0) + '%' : '—'}</T>
          </View>
          <BarTrack
            value={Math.max(0, Math.min(100, (index ?? 0) * 100))}
            color={
              level === 'extreme'
                ? colors.red
                : level === 'severe'
                ? colors.amber
                : level === 'moderate'
                ? colors.blue
                : colors.green
            }
          />
          <View style={styles.pillRow}>
            <Pill tone={DROUGHT_TONE[level] || 'neutral'} dot>
              {DROUGHT_AR[level] || '—'}
            </Pill>
          </View>
          {sig && (
            <View style={styles.miniGrid}>
              <MiniStat label="عجز المطر" value={(sig.rainfall_deficit_ratio * 100).toFixed(0) + '%'} />
              <MiniStat label="عجز التدفق" value={(sig.flow_deficit_ratio * 100).toFixed(0) + '%'} />
              <MiniStat label="حرارة" value={(sig.temperature_anomaly_norm * 100).toFixed(0) + '%'} />
              <MiniStat label="عجز السدود" value={(sig.dam_deficit_ratio * 100).toFixed(0) + '%'} />
            </View>
          )}
        </View>
      )}
    </ModelCard>
  );
}

function RecommendationsCard({ section }) {
  const d = section.data;
  const actions = d?.ranked_actions || [];
  return (
    <ModelCard
      title="التوصيات المقترحة"
      iconName="sparkle"
      iconColor={colors.purple}
      loading={section.loading}
      error={section.error}
    >
      {actions.length === 0 ? (
        <T style={styles.emptyText}>لا توجد توصيات</T>
      ) : (
        <View style={{ gap: 8 }}>
          {actions.map((a, i) => (
            <View key={a.action_id || i} style={styles.actionRow}>
              <View style={[styles.actionRank, { backgroundColor: i === 0 ? colors.purple : colors.slate200 }]}>
                <T style={[styles.actionRankText, { color: i === 0 ? '#fff' : colors.slate700 }]}>
                  {i + 1}
                </T>
              </View>
              <View style={{ flex: 1 }}>
                <T style={styles.actionDesc} numberOfLines={2}>
                  {a.description || a.action_id}
                </T>
                <T style={styles.actionImpact}>
                  انخفاض متوقع للحرجية: −{(a.predicted_criticality_reduction * 100).toFixed(1)}%
                </T>
              </View>
            </View>
          ))}
        </View>
      )}
    </ModelCard>
  );
}

function ClusterCard({ section }) {
  const d = section.data;
  const drivers = d?.dominant_drivers || [];
  return (
    <ModelCard
      title="الملف المرجعي"
      iconName="layers"
      iconColor={colors.slate700}
      loading={section.loading}
      error={section.error}
    >
      {d && (
        <View>
          <T style={styles.clusterName} numberOfLines={2}>
            {d.cluster_name || `مجموعة ${d.cluster_id ?? '—'}`}
          </T>
          {d.dominant_risk_level && (
            <View style={styles.pillRow}>
              <Pill tone={d.dominant_risk_level === 'danger' ? 'danger' : d.dominant_risk_level === 'warning' ? 'warn' : 'safe'} dot>
                خطر سائد: {d.dominant_risk_level === 'safe' ? 'آمن' : d.dominant_risk_level === 'warning' ? 'تحذير' : 'خطر'}
              </Pill>
            </View>
          )}
          {drivers.length > 0 && (
            <View style={{ marginTop: 8, gap: 4 }}>
              <T style={styles.smallLabel}>المحركات الرئيسية</T>
              {drivers.slice(0, 3).map((dr, i) => (
                <View key={i} style={styles.driverRow}>
                  <T style={styles.driverFeat} numberOfLines={1}>
                    {dr.feature}
                  </T>
                  <T
                    style={[
                      styles.driverZ,
                      { color: dr.z_score > 0 ? colors.red : colors.blue },
                    ]}
                  >
                    {dr.z_score > 0 ? '+' : ''}
                    {dr.z_score.toFixed(2)}σ
                  </T>
                </View>
              ))}
            </View>
          )}
        </View>
      )}
    </ModelCard>
  );
}

function AnomalyCard({ section }) {
  const d = section.data;
  const isAnom = d?.is_anomaly;
  const flagged = d?.flagged_by || [];
  const both = d?.both_detectors_agree;
  const tone = isAnom ? (both ? 'danger' : 'warn') : 'safe';
  return (
    <ModelCard
      title="كاشف الشذوذ"
      iconName="shield"
      iconColor={isAnom ? colors.red : colors.green}
      loading={section.loading}
      error={section.error}
    >
      {d && (
        <View>
          <View style={styles.pillRow}>
            <Pill tone={tone} dot>
              {isAnom ? (both ? 'شذوذ مؤكد' : 'شذوذ محتمل') : 'ضمن النطاق'}
            </Pill>
          </View>
          {flagged.length > 0 && (
            <View style={styles.miniGrid}>
              {flagged.map((f) => (
                <View key={f} style={styles.detectorChip}>
                  <T style={styles.detectorText}>
                    {f === 'isolation_forest' ? 'IsolationForest' : 'LOF'}
                  </T>
                </View>
              ))}
            </View>
          )}
          {d.reason && (
            <T style={[styles.reasonText, { marginTop: 8 }]} numberOfLines={3}>
              السبب: {d.reason}
            </T>
          )}
        </View>
      )}
    </ModelCard>
  );
}

function MiniStat({ label, value }) {
  return (
    <View style={styles.miniStat}>
      <T style={styles.miniStatLabel}>{label}</T>
      <T style={styles.miniStatValue}>{value}</T>
    </View>
  );
}

// --- Main panel ------------------------------------------------------------

export default function IntelligencePanel({ govId, title = 'تحليل الذكاء الاصطناعي' }) {
  const { sections, anyLoading, refresh, lastFetchedAt } = useIntelligence(govId);
  const { width: screenWidth } = useWindowDimensions();
  const [containerWidth, setContainerWidth] = React.useState(screenWidth);
  const cols = useColumnCount(containerWidth);

  // The renderers (one per section, in display order)
  const cardElements = React.useMemo(
    () => [
      { key: 'demand', el: <DemandCard section={sections.demand} /> },
      { key: 'quality', el: <QualityCard section={sections.quality} /> },
      { key: 'drought', el: <DroughtCard section={sections.drought} /> },
      { key: 'recommendations', el: <RecommendationsCard section={sections.recommendations} /> },
      { key: 'cluster', el: <ClusterCard section={sections.cluster} /> },
      { key: 'anomaly', el: <AnomalyCard section={sections.anomaly} /> },
    ],
    [sections]
  );

  const cardWidthPercent = `${100 / cols - 0.5}%`;

  if (!govId) return null;

  return (
    <View
      style={styles.wrap}
      onLayout={(e) => setContainerWidth(e.nativeEvent.layout.width)}
    >
      <View style={styles.header}>
        <View style={{ flexDirection: 'row', alignItems: 'center', gap: 8, flex: 1 }}>
          <View style={[styles.iconBadge, { backgroundColor: colors.purple + '15' }]}>
            <NavIcon name="sparkle" size={16} color={colors.purple} />
          </View>
          <T style={styles.headerTitle}>{title}</T>
        </View>
        <Pressable
          onPress={refresh}
          disabled={anyLoading}
          style={({ pressed }) => [styles.refreshBtn, pressed && { opacity: 0.6 }]}
        >
          {anyLoading ? (
            <ActivityIndicator size="small" color={colors.slate500} />
          ) : (
            <NavIcon name="refresh" size={16} color={colors.slate600} />
          )}
        </Pressable>
      </View>
      <T style={styles.subtitle}>
        ٦ نماذج تشغيلية على بيانات التوأم الرقمي · غير مُتحقق منها على بيانات حقيقية
      </T>

      <View style={styles.grid}>
        {cardElements.map(({ key, el }) => (
          <View key={key} style={{ width: cardWidthPercent, minWidth: 240, marginBottom: 10 }}>
            {el}
          </View>
        ))}
      </View>
    </View>
  );
}

// --- Styles ----------------------------------------------------------------

const styles = StyleSheet.create({
  wrap: { marginTop: 12 },
  header: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', marginBottom: 4 },
  headerTitle: { fontSize: 14, fontFamily: fonts.arBold, color: colors.slate900, ...RTL },
  subtitle: {
    fontSize: 11,
    color: colors.slate500,
    marginBottom: 10,
    ...RTL,
  },
  refreshBtn: {
    width: 32,
    height: 32,
    borderRadius: 10,
    backgroundColor: colors.slate100,
    alignItems: 'center',
    justifyContent: 'center',
  },
  grid: {
    flexDirection: 'row',
    flexWrap: 'wrap',
    justifyContent: 'flex-start',
    gap: 10,
  },

  modelCard: { padding: 12, minHeight: 140 },
  cardHeader: { flexDirection: 'row', alignItems: 'center', gap: 8, marginBottom: 10 },
  cardTitle: { fontSize: 13, fontFamily: fonts.arSemi, color: colors.slate900, flex: 1, ...RTL },
  cardBody: { minHeight: 80, justifyContent: 'center' },
  cardFooter: { marginTop: 10, paddingTop: 8, borderTopWidth: 1, borderTopColor: colors.border },

  iconBadge: { width: 28, height: 28, borderRadius: 9, alignItems: 'center', justifyContent: 'center' },

  center: { alignItems: 'center', justifyContent: 'center', padding: 12 },

  errorWrap: { backgroundColor: colors.amber50, padding: 8, borderRadius: 8 },
  errorText: { fontSize: 11, color: '#92400E', ...RTL },

  row: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', marginBottom: 6 },
  metricLabel: { fontSize: 11, color: colors.slate500, fontFamily: fonts.arMedium, ...RTL },
  metricValue: { fontSize: 13, fontFamily: fonts.numSemi, color: colors.slate900 },

  pillRow: { flexDirection: 'row', flexWrap: 'wrap', gap: 6, marginTop: 8 },

  barLabelRow: { flexDirection: 'row', justifyContent: 'space-between', marginBottom: 4 },
  smallLabel: { fontSize: 11, color: colors.slate500, fontFamily: fonts.arMedium, ...RTL },
  smallValueNum: { fontSize: 11, fontFamily: fonts.numSemi, color: colors.slate700 },

  miniGrid: { flexDirection: 'row', flexWrap: 'wrap', gap: 6, marginTop: 8 },
  miniStat: {
    flexBasis: '47%',
    flexGrow: 1,
    backgroundColor: colors.slate50,
    padding: 6,
    borderRadius: 6,
  },
  miniStatLabel: { fontSize: 10, color: colors.slate500, fontFamily: fonts.arMedium, ...RTL },
  miniStatValue: { fontSize: 12, fontFamily: fonts.numSemi, color: colors.slate800 },

  emptyText: { fontSize: 12, color: colors.slate500, ...RTL },

  actionRow: { flexDirection: 'row', alignItems: 'flex-start', gap: 8 },
  actionRank: {
    width: 22, height: 22, borderRadius: 11, alignItems: 'center', justifyContent: 'center',
  },
  actionRankText: { fontSize: 11, fontFamily: fonts.numBold },
  actionDesc: { fontSize: 12, color: colors.slate800, fontFamily: fonts.arMedium, ...RTL },
  actionImpact: { fontSize: 11, color: colors.purple, fontFamily: fonts.numSemi, marginTop: 2, textAlign: 'right' },

  clusterName: { fontSize: 12, color: colors.slate800, fontFamily: fonts.arSemi, ...RTL },
  driverRow: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center' },
  driverFeat: { fontSize: 11, color: colors.slate700, fontFamily: fonts.num, flex: 1 },
  driverZ: { fontSize: 11, fontFamily: fonts.numSemi },

  detectorChip: {
    backgroundColor: colors.slate100,
    paddingHorizontal: 8,
    paddingVertical: 4,
    borderRadius: 6,
  },
  detectorText: { fontSize: 10, fontFamily: fonts.numSemi, color: colors.slate700 },
  reasonText: { fontSize: 11, color: colors.slate600, lineHeight: 18, ...RTL },
});
