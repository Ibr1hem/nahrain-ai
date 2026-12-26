import React from 'react';
import { View, StyleSheet } from 'react-native';
import T from './T';
import { colors, fonts, card } from '../theme';
import NavIcon from './NavIcon';
import AnimNumber from './AnimNumber';
import BarTrack from './BarTrack';
import { DAMS } from '../data/iraqMap';

const SOURCE_AR = {
  Tigris: 'دجلة',
  Euphrates: 'الفرات',
  'Shatt al-Arab': 'شط العرب',
  'Greater Zab': 'الزاب الكبير',
  'Lesser Zab': 'الزاب الصغير',
  Diyala: 'ديالى',
  Sirwan: 'سيروان',
  'Diyala/Sirwan': 'ديالى/سيروان',
  Khabur: 'الخابور',
  Adhaim: 'العظيم',
  Karkheh: 'الكرخة',
  Karun: 'الكارون',
  'Tharthar Lake': 'بحيرة الثرثار',
  'Lake Tharthar': 'بحيرة الثرثار',
  'Habbaniyah Lake': 'بحيرة الحبانية',
  'Razzaza Lake': 'بحيرة الرزازة',
  Marshes: 'الأهوار',
  groundwater: 'مياه جوفية',
  Groundwater: 'مياه جوفية',
  rainfall: 'الأمطار',
  Rainfall: 'الأمطار',
};

const SALINITY_AR = { low: 'منخفضة', medium: 'متوسطة', high: 'مرتفعة' };
const SECTOR_LABEL = {
  agriculture: 'زراعي',
  domestic: 'منزلي',
  industry: 'صناعي',
  services: 'خدمي',
};
const SECTOR_COLOR = {
  agriculture: '#10B981',
  domestic: '#2563EB',
  industry: '#7C3AED',
  services: '#F59E0B',
};
const UD_AR = {
  upstream: 'منبع',
  midstream: 'وسط',
  downstream: 'مصب',
  delta: 'دلتا',
};

function fmt(n) {
  if (n == null) return '—';
  return Math.round(n).toLocaleString('en-US');
}
function formatPop(n) {
  if (n == null) return '—';
  if (n >= 1_000_000) return (n / 1_000_000).toFixed(1) + 'M';
  if (n >= 1_000) return Math.round(n / 1_000) + 'K';
  return String(n);
}
function translateSource(s) {
  return SOURCE_AR[s] || s.replace(/_/g, ' ');
}

// Renders the entire body of governorate details — used both as a standalone
// screen body (GovernorateScreen) and inside the popup (GovDetailModal).
export default function GovDetailBody({ gov }) {
  const data = gov?.data || {};
  const deficit = data.deficit_mcm_year;
  const surplus = deficit != null && deficit <= 0;
  const sources = data.main_water_sources || [];
  const sectorEntries = Object.entries(data.sector_demand_percent || {});
  const damsHere = (data.dams_in_governorate || [])
    .map((id) => DAMS.find((d) => d.id === id))
    .filter(Boolean);

  return (
    <View>
      <View style={[card, styles.tintedBlue]}>
        <View style={styles.grid2}>
          <View style={styles.statBlock}>
            <T style={styles.statLabel}>المتاحة</T>
            <View style={{ flexDirection: 'row', alignItems: 'baseline', gap: 2 }}>
              <T style={styles.statValue}>{fmt(data.supply_mcm_year)}</T>
              <T style={styles.statUnit}> م م³</T>
            </View>
          </View>
          <View style={styles.statBlock}>
            <T style={styles.statLabel}>الطلب</T>
            <View style={{ flexDirection: 'row', alignItems: 'baseline', gap: 2 }}>
              <T style={styles.statValue}>{fmt(data.demand_mcm_year)}</T>
              <T style={styles.statUnit}> م م³</T>
            </View>
          </View>
          <View style={styles.statBlock}>
            <T style={styles.statLabel}>{surplus ? 'الفائض' : 'العجز'}</T>
            <View style={{ flexDirection: 'row', alignItems: 'baseline', gap: 2 }}>
              <T style={[styles.statValue, { color: surplus ? colors.green : colors.red }]}>
                {surplus ? '+' + fmt(Math.abs(deficit ?? 0)) : '−' + fmt(deficit)}
              </T>
              <T style={styles.statUnit}> م م³</T>
            </View>
          </View>
          <View style={styles.statBlock}>
            <T style={styles.statLabel}>جودة المياه</T>
            <View style={{ flexDirection: 'row', alignItems: 'baseline', gap: 2 }}>
              <AnimNumber value={data.water_quality_index ?? 0} style={styles.statValue} />
              <T style={styles.statUnit}>/100</T>
            </View>
          </View>
        </View>
        <View style={styles.divider} />
        <View style={{ flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between' }}>
          <T style={{ color: colors.slate500, fontSize: 12 }}>الأيام المتبقية حتى الخطر</T>
          <T
            style={{
              color: data.days_to_risk == null ? colors.green : colors.red,
              fontFamily: fonts.numBold,
              fontSize: 18,
            }}
          >
            {data.days_to_risk == null ? 'لا يوجد خطر' : `${data.days_to_risk} يوم`}
          </T>
        </View>
      </View>

      <View style={{ flexDirection: 'row', gap: 10, marginTop: 12 }}>
        <View style={[card, { flex: 1 }]}>
          <T style={styles.statLabel}>السكان</T>
          <T style={styles.statValue}>{formatPop(data.population)}</T>
        </View>
        <View style={[card, { flex: 1 }]}>
          <T style={styles.statLabel}>الموقع المائي</T>
          <T style={[styles.statValue, { fontFamily: fonts.arSemi, fontSize: 14 }]}>
            {UD_AR[data.upstream_downstream] || '—'}
          </T>
        </View>
        <View style={[card, { flex: 1 }]}>
          <T style={styles.statLabel}>الملوحة</T>
          <T style={[styles.statValue, { fontFamily: fonts.arSemi, fontSize: 14 }]}>
            {SALINITY_AR[data.salinity_risk] || '—'}
          </T>
        </View>
      </View>

      {sectorEntries.length > 0 && (
        <View style={[card, { marginTop: 12 }]}>
          <T style={styles.cardHeading}>الطلب المائي حسب القطاع</T>
          <View style={styles.sectorBar}>
            {sectorEntries.map(([k, v]) => (
              <View
                key={k}
                style={{
                  width: `${v}%`,
                  backgroundColor: SECTOR_COLOR[k] || colors.slate400,
                  height: '100%',
                }}
              />
            ))}
          </View>
          <View style={styles.sectorList}>
            {sectorEntries.map(([k, v]) => (
              <View key={k} style={styles.sectorRow}>
                <View
                  style={{
                    width: 8,
                    height: 8,
                    borderRadius: 2,
                    backgroundColor: SECTOR_COLOR[k] || colors.slate400,
                  }}
                />
                <T style={[styles.sectorLabel, { flex: 1 }]}>{SECTOR_LABEL[k] || k}</T>
                <T style={styles.sectorPct}>{v}%</T>
              </View>
            ))}
          </View>
        </View>
      )}

      {sources.length > 0 && (
        <View style={[card, { marginTop: 12 }]}>
          <T style={styles.cardHeading}>مصادر المياه الرئيسية</T>
          <View style={styles.sourceChips}>
            {sources.map((s) => (
              <View key={s} style={styles.sourceChip}>
                <NavIcon name="drop" size={14} color={colors.blue} />
                <T style={styles.sourceText}>{translateSource(s)}</T>
              </View>
            ))}
          </View>
        </View>
      )}

      {damsHere.length > 0 && (
        <View style={[card, { marginTop: 12 }]}>
          <T style={styles.cardHeading}>السدود في المحافظة</T>
          <View style={{ gap: 8 }}>
            {damsHere.map((d) => (
              <View key={d.id} style={styles.damRow}>
                <View style={[styles.iconBadge, { backgroundColor: colors.slate100 }]}>
                  <NavIcon name="dam" color={colors.purple} size={18} />
                </View>
                <View style={{ flex: 1 }}>
                  <T style={{ fontFamily: fonts.arSemi, fontSize: 13 }}>{d.name}</T>
                  <T style={{ fontSize: 11, color: colors.slate500 }}>
                    السعة {d.capacityBcm} مليار م³ · بُني {d.yearCompleted}
                  </T>
                </View>
                {d.fill != null && (
                  <T style={{ fontFamily: fonts.numBold, fontSize: 13 }}>{d.fill}%</T>
                )}
              </View>
            ))}
          </View>
        </View>
      )}

      <View style={[card, { marginTop: 12 }]}>
        <T style={styles.cardHeading}>الاكتفاء المائي</T>
        <View style={{ marginTop: 4 }}>
          <View
            style={{ flexDirection: 'row', justifyContent: 'space-between', marginBottom: 4 }}
          >
            <T style={{ color: colors.slate700, fontSize: 12, fontFamily: fonts.arMedium }}>
              نسبة تغطية الطلب
            </T>
            <T style={{ fontFamily: fonts.numSemi, fontSize: 12 }}>
              {data.demand_mcm_year
                ? Math.min(
                    100,
                    Math.round(((data.supply_mcm_year || 0) / data.demand_mcm_year) * 100)
                  ) + '%'
                : '—'}
            </T>
          </View>
          <BarTrack
            value={
              data.demand_mcm_year
                ? Math.min(100, ((data.supply_mcm_year || 0) / data.demand_mcm_year) * 100)
                : 0
            }
            color={
              gov?.risk === 'safe'
                ? colors.green
                : gov?.risk === 'medium'
                ? colors.amber
                : colors.red
            }
          />
        </View>
      </View>

      {data.main_risks && data.main_risks.length > 0 && (
        <View style={[card, styles.tintedAmber, { marginTop: 12 }]}>
          <View style={{ flexDirection: 'row', alignItems: 'center', gap: 8, marginBottom: 8 }}>
            <View style={[styles.iconBadge, { backgroundColor: colors.amber }]}>
              <NavIcon name="alert" size={16} color="#fff" />
            </View>
            <T style={[styles.cardHeading, { flex: 1, marginBottom: 0, color: '#92400E' }]}>
              المخاطر الرئيسية
            </T>
          </View>
          <View style={{ gap: 6 }}>
            {data.main_risks.map((r) => (
              <View key={r} style={styles.riskRow}>
                <View
                  style={{
                    width: 4,
                    height: 4,
                    borderRadius: 2,
                    backgroundColor: colors.amber,
                    marginTop: 8,
                  }}
                />
                <T style={styles.riskText}>{r}</T>
              </View>
            ))}
          </View>
        </View>
      )}

      <View style={[card, styles.tintedPurple, { marginTop: 12 }]}>
        <View style={{ flexDirection: 'row', alignItems: 'center', gap: 8, marginBottom: 8 }}>
          <View style={[styles.iconBadge, { backgroundColor: colors.purple }]}>
            <NavIcon name="sparkle" size={16} color="#fff" />
          </View>
          <T style={[styles.cardHeading, { flex: 1, marginBottom: 0 }]}>
            توقع الذكاء الاصطناعي
          </T>
        </View>
        <T style={styles.body13}>
          {gov?.risk === 'safe'
            ? `لا يوجد خطر مائي حالي في ${gov?.name}. التوصية: الحفاظ على معدلات الاستهلاك ومتابعة الجودة دورياً.`
            : gov?.risk === 'medium'
            ? `${gov?.name} ضمن منطقة تحذير؛ يُنصح بتقليل الفاقد في شبكات التوزيع ومراقبة جودة المياه.`
            : `الوضع المائي في ${gov?.name} حرج. التوصية: تفعيل خطة الطوارئ خلال أسبوع وإعادة توزيع الإطلاقات من السدود.`}
        </T>
      </View>
    </View>
  );
}

const RTL = { writingDirection: 'rtl', textAlign: 'right' };

const styles = StyleSheet.create({
  grid2: { flexDirection: 'row', flexWrap: 'wrap', gap: 14 },
  statBlock: { flexBasis: '47%', flexGrow: 1 },
  statLabel: { fontSize: 11.5, color: colors.slate500, fontFamily: fonts.arMedium, marginBottom: 6, ...RTL },
  statValue: { fontSize: 22, fontFamily: fonts.numBold, color: colors.slate900, textAlign: 'right' },
  statUnit: { fontSize: 11, color: colors.slate500, ...RTL },
  divider: { height: 1, backgroundColor: colors.border, marginVertical: 12 },
  tintedBlue: { backgroundColor: '#F0F7FF', borderColor: 'rgba(37, 99, 235, 0.1)' },
  tintedPurple: { backgroundColor: '#F8F5FF', borderColor: 'rgba(124, 58, 237, 0.12)' },
  tintedAmber: { backgroundColor: '#FFFBEB', borderColor: 'rgba(245,158,11,0.2)' },
  cardHeading: { fontSize: 13, fontFamily: fonts.arSemi, marginBottom: 10, ...RTL },
  body13: { fontSize: 13, lineHeight: 22, color: colors.slate700, fontFamily: fonts.ar, ...RTL },
  iconBadge: { width: 28, height: 28, borderRadius: 9, alignItems: 'center', justifyContent: 'center' },

  sectorBar: { flexDirection: 'row', height: 10, borderRadius: 6, overflow: 'hidden', marginBottom: 10 },
  sectorList: { gap: 6 },
  sectorRow: { flexDirection: 'row', alignItems: 'center', gap: 6 },
  sectorLabel: { fontSize: 12, color: colors.slate600, fontFamily: fonts.ar, ...RTL },
  sectorPct: { fontSize: 12, fontFamily: fonts.numSemi },

  sourceChips: { flexDirection: 'row', flexWrap: 'wrap', gap: 6 },
  sourceChip: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 5,
    paddingHorizontal: 10,
    paddingVertical: 6,
    borderRadius: 999,
    backgroundColor: colors.blue50,
  },
  sourceText: { fontSize: 12, color: colors.slate800, fontFamily: fonts.arMedium, ...RTL },

  damRow: { flexDirection: 'row', alignItems: 'center', gap: 10 },

  riskRow: { flexDirection: 'row', alignItems: 'flex-start', gap: 8 },
  riskText: { flex: 1, fontSize: 12, color: '#92400E', lineHeight: 20, fontFamily: fonts.ar, ...RTL },
});
