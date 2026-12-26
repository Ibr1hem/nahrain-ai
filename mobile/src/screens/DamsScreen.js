import React from 'react';
import { View, ScrollView, StyleSheet } from 'react-native';
import T from '../components/T';
import { SafeAreaView } from 'react-native-safe-area-context';
import Svg, { Circle } from 'react-native-svg';
import { colors, fonts, card } from '../theme';
import ScreenHeader from '../components/ScreenHeader';
import NavIcon from '../components/NavIcon';
import { RiskBadge } from '../components/Pill';
import { IconButton } from '../components/Button';
import AnimNumber from '../components/AnimNumber';
import BarTrack from '../components/BarTrack';
import BottomNav from '../components/BottomNav';
import { DAMS } from '../data/iraqMap';

// Derive a coarse risk level from fill percentage so the existing RiskBadge
// design keeps working with the real data.
function riskFromFill(p) {
  if (p == null) return 'medium';
  if (p >= 65) return 'low';
  if (p >= 45) return 'medium';
  if (p >= 30) return 'high';
  return 'high';
}

function FillRing({ percent, size = 70 }) {
  const r = (size - 12) / 2;
  const C = 2 * Math.PI * r;
  const safe = Math.max(0, Math.min(100, percent || 0));
  const filled = (C * safe) / 100;
  return (
    <Svg width={size} height={size}>
      <Circle cx={size / 2} cy={size / 2} r={r} stroke="#DBEAFE" strokeWidth="8" fill="white" />
      <Circle
        cx={size / 2}
        cy={size / 2}
        r={r}
        stroke={colors.blue}
        strokeWidth="8"
        fill="none"
        strokeDasharray={`${filled} ${C}`}
        strokeLinecap="round"
        rotation="-90"
        origin={`${size / 2}, ${size / 2}`}
      />
    </Svg>
  );
}

export default function DamsScreen() {
  // Live aggregates from the real dataset.
  const totalCapacity = DAMS.reduce((a, d) => a + (d.capacityBcm || 0), 0);
  const totalCurrent = DAMS.reduce((a, d) => a + (d.currentStorageBcm || 0), 0);
  const avgFillRaw =
    DAMS.filter((d) => d.fill != null).reduce((a, d) => a + d.fill, 0) /
    Math.max(1, DAMS.filter((d) => d.fill != null).length);
  const avgFill = Math.round(avgFillRaw);

  return (
    <SafeAreaView style={styles.screen} edges={['top']}>
      <ScreenHeader
        title="السدود والخزانات"
        subtitle={
          <>
            <T style={{ fontFamily: fonts.numSemi, fontSize: 12 }}>{DAMS.length}</T>
            <T style={{ fontSize: 12, color: colors.slate500 }}> سدود رئيسية · متوسط الامتلاء </T>
            <AnimNumber value={avgFill} style={{ fontSize: 12, color: colors.slate500 }} />
            <T style={{ fontSize: 12, color: colors.slate500 }}>%</T>
          </>
        }
        topInset={6}
        trailing={
          <IconButton>
            <NavIcon name="filter" color={colors.slate700} />
          </IconButton>
        }
      />

      <ScrollView style={{ flex: 1 }} contentContainerStyle={{ padding: 16, paddingBottom: 110 }}>
        <View style={[card, { backgroundColor: '#F0F7FF', borderColor: 'rgba(37,99,235,0.1)' }]}>
          <View style={{ flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between' }}>
            <View>
              <T style={styles.label}>إجمالي الخزين</T>
              <View style={{ flexDirection: 'row', alignItems: 'baseline', gap: 4 }}>
                <T style={{ fontSize: 22, fontFamily: fonts.numBold }}>{totalCurrent.toFixed(1)}</T>
                <T style={{ fontSize: 11, color: colors.slate500 }}>
                  / {totalCapacity.toFixed(1)} مليار م³
                </T>
              </View>
            </View>
            <View style={{ position: 'relative', alignItems: 'center', justifyContent: 'center' }}>
              <FillRing percent={avgFill} />
              <View style={styles.ringCenter}>
                <AnimNumber value={avgFill} style={{ fontFamily: fonts.numBold, fontSize: 14 }} />
                <T style={{ fontFamily: fonts.numBold, fontSize: 14 }}>%</T>
              </View>
            </View>
          </View>
        </View>

        <View style={{ marginTop: 12, gap: 10 }}>
          {DAMS.map((d) => {
            const risk = riskFromFill(d.fill);
            return (
              <View key={d.id} style={[card, { padding: 14 }]}>
                <View style={{ flexDirection: 'row', alignItems: 'center', gap: 10, marginBottom: 10 }}>
                  <View style={styles.iconBox}>
                    <NavIcon name="dam" color={colors.blue} />
                  </View>
                  <View style={{ flex: 1 }}>
                    <T style={{ fontSize: 14, fontFamily: fonts.arBold }}>{d.name}</T>
                    <T style={{ fontSize: 11, color: colors.slate500 }}>
                      {d.river} · {d.governorate}
                    </T>
                  </View>
                  <RiskBadge level={risk} />
                </View>
                {d.fill != null && (
                  <>
                    <View
                      style={{
                        flexDirection: 'row',
                        alignItems: 'center',
                        justifyContent: 'space-between',
                        marginBottom: 4,
                      }}
                    >
                      <T style={{ fontSize: 11, color: colors.slate500 }}>نسبة الامتلاء</T>
                      <T style={{ fontFamily: fonts.numBold, fontSize: 13 }}>{d.fill}%</T>
                    </View>
                    <BarTrack
                      value={d.fill}
                      color={d.fill < 40 ? colors.red : d.fill < 55 ? colors.amber : colors.blue}
                    />
                  </>
                )}
                <View style={{ flexDirection: 'row', gap: 8, marginTop: 12 }}>
                  <View style={{ flex: 1 }}>
                    <T style={{ color: colors.slate500, fontSize: 11 }}>الخزين</T>
                    <T style={{ fontFamily: fonts.numBold, fontSize: 13 }}>
                      {d.currentStorageBcm != null ? d.currentStorageBcm : '—'}
                    </T>
                  </View>
                  <View style={{ flex: 1 }}>
                    <T style={{ color: colors.slate500, fontSize: 11 }}>السعة</T>
                    <T style={{ fontFamily: fonts.numBold, fontSize: 13 }}>{d.capacityBcm ?? '—'}</T>
                  </View>
                  <View style={{ flex: 1 }}>
                    <T style={{ color: colors.slate500, fontSize: 11 }}>سنة الإنشاء</T>
                    <T style={{ fontFamily: fonts.numBold, fontSize: 13 }}>{d.yearCompleted ?? '—'}</T>
                  </View>
                  {d.hydropowerMw != null && (
                    <View style={{ flex: 1 }}>
                      <T style={{ color: colors.slate500, fontSize: 11 }}>توليد</T>
                      <T style={{ fontFamily: fonts.numBold, fontSize: 13 }}>{d.hydropowerMw} MW</T>
                    </View>
                  )}
                </View>
              </View>
            );
          })}
        </View>
      </ScrollView>
      <BottomNav active="home" />
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: colors.bg },
  label: { fontSize: 11, color: colors.slate500, fontFamily: fonts.ar },
  iconBox: {
    width: 42,
    height: 42,
    borderRadius: 11,
    backgroundColor: colors.slate100,
    alignItems: 'center',
    justifyContent: 'center',
  },
  ringCenter: {
    position: 'absolute',
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'center',
  },
});
