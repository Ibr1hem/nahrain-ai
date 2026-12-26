import React from 'react';
import { View, ScrollView, StyleSheet } from 'react-native';
import T from '../components/T';
import { SafeAreaView } from 'react-native-safe-area-context';
import Svg, { Circle, Text as SvgText } from 'react-native-svg';
import { colors, fonts, card } from '../theme';
import ScreenHeader from '../components/ScreenHeader';
import NavIcon from '../components/NavIcon';
import Pill from '../components/Pill';
import { IconButton } from '../components/Button';
import AnimNumber from '../components/AnimNumber';
import { AreaChart } from '../components/Charts';
import BarTrack from '../components/BarTrack';
import BottomNav from '../components/BottomNav';
import waterSources from '../data/water_sources.json';

const COUNTRY_COLORS = {
  Turkey: '#EF4444',
  Iran: '#F59E0B',
  Syria: '#06B6D4',
};

const INTERNAL_COLORS = {
  precipitation: '#7C3AED',
  aquifer: '#F59E0B',
};

const TREND = [70, 68, 65, 62, 60, 58, 55, 52, 50, 48];

function totalInflow(s) {
  if (s.annual_inflow_bcm && typeof s.annual_inflow_bcm === 'object') {
    return s.annual_inflow_bcm.total ?? Object.values(s.annual_inflow_bcm).reduce((a, b) => a + b, 0);
  }
  if (typeof s.annual_inflow_bcm === 'number') return s.annual_inflow_bcm;
  if (typeof s.annual_inflow_bcm_total === 'number') return s.annual_inflow_bcm_total;
  return null;
}

export default function SourcesScreen() {
  const ext = waterSources.external_sources;
  const internal = waterSources.internal_sources;
  const summary = waterSources.dependency_summary;

  // Build the donut from external + internal in proportion to surface-water share.
  // Transit countries (Syria) carry no share of their own: their water is already
  // counted at its origin, so they stay out of the donut.
  const segments = ext.filter((s) => Number.isFinite(s.percentage_of_iraq_total_surface_water)).map((s) => ({
    name: s.source_country_ar,
    value: s.percentage_of_iraq_total_surface_water,
    color: COUNTRY_COLORS[s.source_country] || colors.blue,
  }));
  // Internal share = 100% - sum(external)
  const externalSum = segments.reduce((a, s) => a + (s.value || 0), 0);
  const internalShare = Math.max(0, 100 - externalSum);
  // Distribute internal share among rainfall + groundwater roughly by recharge volume.
  const intSizes = internal.map((s) => s.average_annual_bcm ?? s.estimated_annual_recharge_bcm ?? 1);
  const intTotal = intSizes.reduce((a, b) => a + b, 0) || 1;
  internal.forEach((s, i) => {
    segments.push({
      name: s.name_ar,
      value: +(internalShare * (intSizes[i] / intTotal)).toFixed(1),
      color: INTERNAL_COLORS[s.type] || colors.green,
    });
  });

  return (
    <SafeAreaView style={styles.screen} edges={['top']}>
      <ScreenHeader
        title="مصادر المياه"
        topInset={6}
        subtitle={
          <>
            <T style={{ fontSize: 12, color: colors.slate500 }}>الاعتماد على الخارج </T>
            <AnimNumber value={summary.external_dependency_percent} style={{ fontSize: 12, color: colors.slate500 }} />
            <T style={{ fontSize: 12, color: colors.slate500 }}>%</T>
          </>
        }
        trailing={
          <IconButton>
            <NavIcon name="info" color={colors.slate700} />
          </IconButton>
        }
      />

      <ScrollView style={{ flex: 1 }} contentContainerStyle={{ padding: 16, paddingBottom: 110 }}>
        <View style={card}>
          <View style={{ flexDirection: 'row', alignItems: 'center', gap: 18 }}>
            <DonutChart segments={segments} center={summary.external_dependency_percent} />
            <View style={{ flex: 1, gap: 6 }}>
              {segments.map((s) => (
                <View key={s.name} style={{ flexDirection: 'row', alignItems: 'center', gap: 6 }}>
                  <View style={{ width: 8, height: 8, borderRadius: 2, backgroundColor: s.color }} />
                  <T style={{ flex: 1, fontSize: 12, fontFamily: fonts.ar }}>{s.name}</T>
                  <T style={{ fontFamily: fonts.numSemi, fontSize: 12 }}>{Math.round(s.value)}%</T>
                </View>
              ))}
            </View>
          </View>
          <View style={styles.summaryBox}>
            <T style={styles.summaryText}>{summary.key_message_ar}</T>
          </View>
        </View>

        <View style={[card, { marginTop: 12 }]}>
          <View style={{ flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', marginBottom: 6 }}>
            <View>
              <T style={{ fontSize: 13, fontFamily: fonts.arSemi }}>تغير الواردات</T>
              <T style={{ fontSize: 11, color: colors.slate500 }}>آخر ١٠ سنوات (مؤشر تقديري)</T>
            </View>
            <Pill tone="danger">▼ 31%</Pill>
          </View>
          <AreaChart data={TREND} color={colors.red} width={320} height={110} />
        </View>

        <View style={[styles.section, { marginTop: 14 }]}>
          <T style={styles.sectionTitle}>مصادر خارجية</T>
        </View>
        <View style={{ gap: 10 }}>
          {ext.map((s) => {
            const inflow = totalInflow(s);
            const color = COUNTRY_COLORS[s.source_country] || colors.blue;
            const share = s.percentage_of_iraq_total_surface_water;
            const hasShare = Number.isFinite(share);
            return (
              <View key={s.source_country} style={[card, { padding: 14 }]}>
                <View style={{ flexDirection: 'row', alignItems: 'center', gap: 10, marginBottom: 8 }}>
                  <View style={[styles.dropIcon, { backgroundColor: colors.slate100 }]}>
                    <NavIcon name="drop" color={color} />
                  </View>
                  <View style={{ flex: 1 }}>
                    <T style={{ fontFamily: fonts.arBold, fontSize: 14 }}>{s.source_country_ar}</T>
                    <T style={{ fontSize: 11, color: colors.slate500 }}>
                      {(s.rivers_affected || []).join(' · ')}
                    </T>
                  </View>
                  <View style={{ alignItems: 'flex-start' }}>
                    <T style={{ fontFamily: fonts.numBold, fontSize: 18 }}>
                      {hasShare ? `${share}%` : 'عبور'}
                    </T>
                    <T style={{ fontSize: 10, color: colors.slate500 }}>
                      {hasShare ? 'من السطحي' : 'محسوبة ضمن دولة المنبع'}
                    </T>
                  </View>
                </View>
                {hasShare && <BarTrack value={share} color={color} />}
                <View style={{ flexDirection: 'row', gap: 8, marginTop: 10 }}>
                  <View style={{ flex: 1 }}>
                    <T style={styles.metaLabel}>الوارد السنوي</T>
                    <T style={styles.metaValue}>{inflow != null ? inflow + ' مليار م³' : '—'}</T>
                  </View>
                  {s.current_agreement?.year && (
                    <View style={{ flex: 1 }}>
                      <T style={styles.metaLabel}>اتفاقية</T>
                      <T style={styles.metaValue}>{s.current_agreement.year}</T>
                    </View>
                  )}
                </View>
                {s.current_status_2026 && <T style={styles.statusText}>{s.current_status_2026}</T>}
              </View>
            );
          })}
        </View>

        <View style={[styles.section, { marginTop: 14 }]}>
          <T style={styles.sectionTitle}>مصادر داخلية</T>
        </View>
        <View style={{ flexDirection: 'row', gap: 10 }}>
          {internal.map((s) => {
            const bcm = s.average_annual_bcm ?? s.estimated_annual_recharge_bcm;
            return (
              <View key={s.name_en} style={[card, { padding: 12, flex: 1 }]}>
                <T style={{ fontSize: 11, color: colors.slate500, fontFamily: fonts.ar }}>{s.name_ar}</T>
                <T style={{ fontSize: 18, fontFamily: fonts.numBold }}>{bcm}</T>
                <T style={{ fontSize: 10, color: colors.slate500, fontFamily: fonts.ar }}>مليار م³ / سنة</T>
              </View>
            );
          })}
        </View>

        {internal[0]?.year_2026_status && (
          <View style={[card, { marginTop: 12 }]}>
            <T style={styles.cardHeading}>الأمطار · {internal[0].type === 'precipitation' ? '٢٠٢٦' : ''}</T>
            <T style={styles.bodyText}>{internal[0].year_2026_status}</T>
            {internal[0].year_2025_status && (
              <T style={[styles.bodyText, { marginTop: 6, color: colors.slate500 }]}>
                {internal[0].year_2025_status}
              </T>
            )}
          </View>
        )}

        <View style={[card, { marginTop: 12, backgroundColor: '#F8F5FF', borderColor: 'rgba(124,58,237,0.12)' }]}>
          <T style={{ fontSize: 12, color: colors.slate700, lineHeight: 22, fontFamily: fonts.ar }}>
            <T style={{ color: colors.purple, fontFamily: fonts.arBold }}>ملاحظة: </T>
            الاعتماد على الواردات الخارجية ({summary.external_dependency_percent}%) يتجاوز عتبة الأمان المائي الموصى بها (50%).
          </T>
        </View>
      </ScrollView>
      <BottomNav active="home" />
    </SafeAreaView>
  );
}

function DonutChart({ segments, center }) {
  const r = 48;
  const C = 2 * Math.PI * r;
  let off = 0;
  return (
    <Svg width={120} height={120} viewBox="0 0 120 120">
      {segments.map((s, i) => {
        const len = C * (s.value / 100);
        const el = (
          <Circle
            key={i}
            cx="60"
            cy="60"
            r={r}
            fill="none"
            stroke={s.color}
            strokeWidth="16"
            strokeDasharray={`${len} ${C}`}
            strokeDashoffset={-off}
            rotation="-90"
            origin="60, 60"
          />
        );
        off += len;
        return el;
      })}
      <SvgText x="60" y="58" textAnchor="middle" fontSize="20" fontWeight="700" fontFamily="Inter_700Bold">
        {center}%
      </SvgText>
      <SvgText x="60" y="74" textAnchor="middle" fontSize="9" fill="#64748B" fontFamily="IBMPlexSansArabic_400Regular">
        خارجي
      </SvgText>
    </Svg>
  );
}

const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: colors.bg },
  section: { paddingHorizontal: 4, paddingBottom: 4 },
  sectionTitle: { fontSize: 13, fontFamily: fonts.arSemi, color: colors.slate700 },
  dropIcon: {
    width: 36,
    height: 36,
    borderRadius: 10,
    alignItems: 'center',
    justifyContent: 'center',
  },
  metaLabel: { fontSize: 10, color: colors.slate500, fontFamily: fonts.arMedium },
  metaValue: { fontSize: 13, fontFamily: fonts.arSemi, color: colors.slate900, marginTop: 2 },
  statusText: { marginTop: 10, fontSize: 12, color: colors.slate600, lineHeight: 20, fontFamily: fonts.ar },
  summaryBox: { marginTop: 12, paddingTop: 12, borderTopWidth: 1, borderTopColor: colors.border },
  summaryText: { fontSize: 12, color: colors.slate700, lineHeight: 22, fontFamily: fonts.ar },
  cardHeading: { fontSize: 13, fontFamily: fonts.arSemi, marginBottom: 6 },
  bodyText: { fontSize: 12, color: colors.slate700, lineHeight: 20, fontFamily: fonts.ar },
});
