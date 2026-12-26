// Renders the backend's `consequences` block as a series of human-readable
// "what this means on the ground" cards. Drop into a ScrollView.

import React from 'react';
import { View, StyleSheet } from 'react-native';
import T from './T';
import { colors, fonts, card } from '../theme';
import Pill from './Pill';
import NavIcon from './NavIcon';

const RTL = { writingDirection: 'rtl', textAlign: 'right' };

function formatInt(n) {
  if (n == null) return '0';
  const num = Math.round(n);
  if (num >= 1_000_000) return (num / 1_000_000).toFixed(1) + 'M';
  if (num >= 1_000) return (num / 1_000).toFixed(0) + 'K';
  return String(num);
}

function ImpactCard({ tone, icon, iconColor, iconBg, title, value, unit, sub }) {
  return (
    <View style={[card, styles.impactCard]}>
      <View style={[styles.iconBadge, { backgroundColor: iconBg }]}>
        <NavIcon name={icon} size={18} color={iconColor} />
      </View>
      <T style={styles.impactTitle}>{title}</T>
      <View style={{ flexDirection: 'row', alignItems: 'baseline', gap: 4 }}>
        <T style={styles.impactValue}>{value}</T>
        {unit && <T style={styles.impactUnit}>{unit}</T>}
      </View>
      {sub && <T style={styles.impactSub}>{sub}</T>}
    </View>
  );
}

function TimelineRow({ days, severity, headline, detail }) {
  const tone =
    severity === 'danger' ? colors.red : severity === 'warning' ? colors.amber : colors.blue;
  const bg =
    severity === 'danger' ? '#FEF2F2' : severity === 'warning' ? '#FFFBEB' : '#EFF6FF';
  return (
    <View style={[styles.timelineRow, { backgroundColor: bg, borderColor: tone + '33' }]}>
      <View style={[styles.timelinePill, { backgroundColor: tone }]}>
        <T style={styles.timelinePillText}>{days}</T>
        <T style={styles.timelinePillUnit}>يوم</T>
      </View>
      <View style={{ flex: 1 }}>
        <T style={[styles.timelineHeadline, { color: tone }]}>{headline}</T>
        {detail && <T style={styles.timelineDetail}>{detail}</T>}
      </View>
    </View>
  );
}

// Memoized by reference on `consequences`. The parent only assigns a new
// reference when a fresh WebSocket snapshot arrives, so re-renders during
// slider drags are suppressed entirely.
function ConsequencesPanel({ consequences }) {
  if (!consequences) return null;

  const { human = {}, agriculture = {}, energy = {}, ecology = {}, economy = {}, timeline = [], headline_ar } = consequences;

  return (
    <View>
      {/* Headline */}
      <View style={[card, styles.headlineCard]}>
        <View style={styles.headlineRow}>
          <NavIcon name="sparkle" size={18} color="#7C3AED" />
          <T style={styles.headlineLabel}>التأثير الواقعي المتوقع</T>
        </View>
        <T style={styles.headlineText}>{headline_ar}</T>
      </View>

      {/* 2x2 impact cards */}
      <View style={styles.grid}>
        <ImpactCard
          icon="drop"
          iconColor="#2563EB"
          iconBg="#EFF6FF"
          title="مياه الشرب"
          value={formatInt(human.drinking_water_at_risk_persons)}
          unit="شخص متأثر"
          sub={`${human.health_alerts_count || 0} تحذيرات صحية`}
        />
        <ImpactCard
          icon="map"
          iconColor="#10B981"
          iconBg="#ECFDF5"
          title="أراضٍ زراعية"
          value={formatInt(agriculture.failed_hectares)}
          unit="هكتار"
          sub={`${agriculture.crop_loss_pct ?? 0}% من إجمالي المحاصيل`}
        />
        <ImpactCard
          icon="dam"
          iconColor="#F59E0B"
          iconBg="#FFFBEB"
          title="طاقة كهرومائية"
          value={formatInt(energy.hydropower_lost_mw)}
          unit="ميجاواط"
          sub={`خسارة ${energy.loss_pct ?? 0}% من ${formatInt(energy.hydropower_baseline_mw)} م.و`}
        />
        <ImpactCard
          icon="shield"
          iconColor="#EF4444"
          iconBg="#FEF2F2"
          title="خسارة اقتصادية"
          value={formatInt(economy.estimated_loss_usd_million)}
          unit="مليون $"
          sub={`جواميس الأهوار: ${formatInt(agriculture.buffalo_at_risk)}`}
        />
      </View>

      {/* Ecology strip */}
      {(ecology.marshes_drying_pct || 0) > 0 && (
        <View style={[card, styles.ecoCard]}>
          <View style={{ flexDirection: 'row', alignItems: 'center', gap: 8 }}>
            <View style={[styles.iconBadge, { backgroundColor: '#ECFEFF' }]}>
              <NavIcon name="drop" size={16} color="#06B6D4" />
            </View>
            <View style={{ flex: 1 }}>
              <T style={styles.ecoTitle}>الأهوار وجودة المياه</T>
              <T style={styles.ecoSub}>
                {ecology.marshes_drying_pct}% من الأهوار تجف · {ecology.salinity_critical_governorates?.length || 0} محافظات بملوحة حرجة
              </T>
            </View>
            {ecology.delta_critical && <Pill tone="danger" dot>دلتا حرجة</Pill>}
          </View>
        </View>
      )}

      {/* Top affected cities */}
      {human.top_cities && human.top_cities.length > 0 && (
        <View style={[card, { marginTop: 12 }]}>
          <T style={styles.sectionTitle}>أكثر المحافظات تأثراً</T>
          <View style={{ gap: 8, marginTop: 8 }}>
            {human.top_cities.map((c) => (
              <View key={c.id} style={styles.cityRow}>
                <T style={styles.cityName}>{c.name_ar}</T>
                <View style={{ flexDirection: 'row', gap: 6, alignItems: 'center' }}>
                  <T style={styles.cityPersons}>{formatInt(c.affected_persons)} شخص</T>
                  <Pill tone="danger">{Math.round(c.deficit_pct)}% عجز</Pill>
                </View>
              </View>
            ))}
          </View>
        </View>
      )}

      {/* Timeline */}
      <View style={{ marginTop: 12 }}>
        <T style={styles.timelineTitle}>تسلسل الأحداث المتوقع</T>
        <View style={{ gap: 8, marginTop: 8 }}>
          {timeline.map((t, i) => (
            <TimelineRow
              key={i}
              days={t.days_from_now}
              severity={t.severity}
              headline={t.headline_ar}
              detail={t.detail_ar}
            />
          ))}
        </View>
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  headlineCard: {
    backgroundColor: '#F8F5FF',
    borderColor: 'rgba(124,58,237,0.18)',
  },
  headlineRow: { flexDirection: 'row', alignItems: 'center', gap: 8, marginBottom: 6 },
  headlineLabel: { fontSize: 12, color: colors.slate500, fontFamily: fonts.arMedium, ...RTL },
  headlineText: { fontSize: 15, color: '#5B21B6', fontFamily: fonts.arBold, lineHeight: 24, ...RTL },

  grid: { flexDirection: 'row', flexWrap: 'wrap', gap: 10, marginTop: 12 },

  impactCard: { flexBasis: '47%', flexGrow: 1, padding: 12 },
  iconBadge: {
    width: 32,
    height: 32,
    borderRadius: 10,
    alignItems: 'center',
    justifyContent: 'center',
    marginBottom: 8,
  },
  impactTitle: { fontSize: 11.5, color: colors.slate500, fontFamily: fonts.arMedium, marginBottom: 4, ...RTL },
  impactValue: { fontSize: 22, fontFamily: fonts.numBold, color: colors.slate900 },
  impactUnit: { fontSize: 11, color: colors.slate500, fontFamily: fonts.ar },
  impactSub: { fontSize: 11, color: colors.slate600, fontFamily: fonts.ar, marginTop: 6, ...RTL },

  ecoCard: {
    backgroundColor: '#F0F9FF',
    borderColor: 'rgba(6,182,212,0.18)',
    marginTop: 12,
  },
  ecoTitle: { fontSize: 13, fontFamily: fonts.arSemi, color: colors.slate900, ...RTL },
  ecoSub: { fontSize: 11.5, color: colors.slate600, fontFamily: fonts.ar, marginTop: 2, ...RTL },

  sectionTitle: { fontSize: 13, fontFamily: fonts.arSemi, color: colors.slate900, ...RTL },
  cityRow: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    paddingVertical: 6,
    borderBottomWidth: 1,
    borderBottomColor: colors.border,
  },
  cityName: { fontSize: 13, fontFamily: fonts.arSemi, color: colors.slate900, ...RTL },
  cityPersons: { fontSize: 11, fontFamily: fonts.numSemi, color: colors.slate600 },

  timelineTitle: { fontSize: 13, fontFamily: fonts.arSemi, color: colors.slate900, paddingHorizontal: 4, ...RTL },

  timelineRow: {
    flexDirection: 'row',
    gap: 10,
    padding: 10,
    borderRadius: 12,
    borderWidth: 1,
    alignItems: 'center',
  },
  timelinePill: {
    width: 48,
    height: 48,
    borderRadius: 12,
    alignItems: 'center',
    justifyContent: 'center',
  },
  timelinePillText: { fontSize: 16, fontFamily: fonts.numBold, color: '#fff' },
  timelinePillUnit: { fontSize: 8, color: '#fff', fontFamily: fonts.ar, opacity: 0.9 },
  timelineHeadline: { fontSize: 13, fontFamily: fonts.arSemi, lineHeight: 20, ...RTL },
  timelineDetail: { fontSize: 11.5, color: colors.slate600, fontFamily: fonts.ar, lineHeight: 18, marginTop: 2, ...RTL },
});

export default React.memo(ConsequencesPanel);
