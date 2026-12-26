import React from 'react';
import { RISK_CRITICAL, RISK_DANGER, RISK_WARNING } from '../config/risk';
import { View, Pressable, StyleSheet, useWindowDimensions } from 'react-native';
import T from '../components/T';
import { SafeAreaView, useSafeAreaInsets } from 'react-native-safe-area-context';
import { colors, fonts } from '../theme';
import { useNav } from '../contexts/NavCtx';
import ScreenHeader from '../components/ScreenHeader';
import NavIcon from '../components/NavIcon';
import { IconButton } from '../components/Button';
import IraqMap from '../components/IraqMap';
import { useWeather } from '../api/useWeather';
import BottomNav, { NAV_BAR_CONTENT } from '../components/BottomNav';
import GovDetailModal from '../components/GovDetailModal';
import { api } from '../api/client';
import { useSim } from '../contexts/SimProvider';

// Backend status word ("safe"/"warning"/"danger") + deficit → UI risk vocab
// ("safe"/"medium"/"high"/"critical") used by IraqMap's color palette.
function backendToUiRisk(status, deficitPct = 0) {
  if (status === 'danger') return deficitPct >= 40 ? 'critical' : 'high';
  if (status === 'warning') return 'medium';
  return 'safe';
}

// For the "forecast" tab — bucket the v2 criticality_score (0..1) into the
// same vocab so the map keeps its single color legend.
function criticalityToUiRisk(c) {
  if (c == null) return 'safe';
  if (c >= RISK_CRITICAL) return 'critical';
  if (c >= RISK_DANGER) return 'high';
  if (c >= RISK_WARNING) return 'medium';
  return 'safe';
}

const MAP_ASPECT = 440 / 360;

const MODE_TABS = [
  { id: 'current', label: 'الوضع الحالي' },
  { id: 'sim', label: 'بعد المحاكاة' },
  { id: 'forecast', label: 'توقع ٣٠ يوم' },
];

const LAYER_DEFS = [
  ['risk', 'المخاطر', '#EF4444'],
  ['rivers', 'الأنهار', '#2563EB'],
  ['dams', 'السدود', '#7C3AED'],
  ['lakes', 'البحيرات', '#06B6D4'],
  ['marshes', 'الأهوار', '#06B6D4'],
];

const LEGEND = [
  ['آمن', '#10B981'],
  ['متوسط', '#F59E0B'],
  ['مرتفع', '#EF4444'],
  ['حرج', '#B91C1C'],
];

export default function MapScreen() {
  const { go } = useNav();
  const { width: screenW, height: screenH } = useWindowDimensions();
  const insets = useSafeAreaInsets();
  const bottomReserved = NAV_BAR_CONTENT + Math.max(insets.bottom, 12) + 8;
  const [mode, setMode] = React.useState('current');
  const [layers, setLayers] = React.useState({
    rivers: true,
    dams: true,
    lakes: true,
    marshes: true,
    quality: false,
    risk: true,
  });
  const weather = useWeather();
  const sim = useSim();
  const [selectedGov, setSelectedGov] = React.useState(null);
  const toggle = (k) => setLayers((l) => ({ ...l, [k]: !l[k] }));

  // --- per-mode risk override -------------------------------------------
  // current: /api/predict/risk/all
  // forecast: same call but colored by predicted criticality_score
  // sim: read the last simulation snapshot from the WS provider (currently
  //      lives only inside SimulationScreen; until that's lifted to context,
  //      we fall back to the current snapshot for the sim tab).
  const [riskMaps, setRiskMaps] = React.useState({ current: null, forecast: null });
  const [riskStatus, setRiskStatus] = React.useState('loading');

  React.useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const r = await api.predictRiskAll();
        if (cancelled) return;
        const preds = r?.predictions || [];
        const current = {};
        const forecast = {};
        for (const p of preds) {
          if (!p?.governorate_id) continue;
          current[p.governorate_id] = backendToUiRisk(
            p.risk_level === 'danger' ? 'danger' : p.risk_level === 'warning' ? 'warning' : 'safe',
            (p.predicted_outcomes?.deficit_pct_30d) || 0
          );
          // Forecast uses the 90d criticality projection — same prediction
          // dict carries it for free.
          forecast[p.governorate_id] = criticalityToUiRisk(
            p.predicted_outcomes?.criticality_score
          );
        }
        setRiskMaps({ current, forecast });
        setRiskStatus('ok');
      } catch {
        if (!cancelled) setRiskStatus('error');
      }
    })();
    return () => { cancelled = true; };
  }, []);

  // Sim mode reads the live WebSocket snapshot from SimProvider. Each gov's
  // status is mapped into the UI's 4-tier risk vocab so the map color scheme
  // is consistent across all three modes.
  const simRiskOverride = React.useMemo(() => {
    const r = sim.result;
    if (!r || !r.governorates) return null;
    const out = {};
    for (const [gid, payload] of Object.entries(r.governorates)) {
      out[gid] = backendToUiRisk(payload.status, payload.deficit_pct);
    }
    return out;
  }, [sim.result]);

  const riskOverride = React.useMemo(() => {
    if (mode === 'forecast') return riskMaps.forecast;
    if (mode === 'sim') {
      // Prefer the live simulation snapshot; if the user hasn't moved any
      // slider yet, fall back to current so the map isn't blank.
      return simRiskOverride || riskMaps.current;
    }
    return riskMaps.current;
  }, [mode, riskMaps, simRiskOverride]);

  const handleSelect = (payload) => {
    if (payload?.type === 'gov') setSelectedGov(payload);
  };

  // Compute the map size to fit between tabs and the BottomNav.
  const RESERVED_V = insets.top + 100 /* header */ + 56 /* tabs */ + bottomReserved;
  const availableH = screenH - RESERVED_V;
  const mapH = Math.max(320, Math.min(availableH, screenW * MAP_ASPECT));
  const mapW = mapH / MAP_ASPECT;

  return (
    <SafeAreaView style={[styles.screen, { backgroundColor: '#E0F2FE' }]} edges={['top']}>
      <ScreenHeader
        title="الخريطة المائية للعراق"
        subtitle="١٨ محافظة · ١١ سد · ٣ بحيرات وأهوار"
        topInset={6}
        leading={null}
        trailing={
          <IconButton>
            <NavIcon name="layers" color={colors.slate700} />
          </IconButton>
        }
      />

      <View style={styles.tabsBar}>
        <View style={styles.tabsRow}>
          {MODE_TABS.map((t) => {
            const active = mode === t.id;
            return (
              <Pressable
                key={t.id}
                onPress={() => setMode(t.id)}
                style={[styles.tab, active && styles.tabActive]}
              >
                <T style={[styles.tabText, { color: active ? colors.blue : colors.slate500 }]}>
                  {t.label}
                </T>
              </Pressable>
            );
          })}
        </View>
      </View>

      <View style={[styles.mapWrap, { paddingBottom: bottomReserved }]}>
        <View style={{ width: mapW, height: mapH }}>
          <IraqMap
            width={mapW}
            height={mapH}
            layers={layers}
            onSelect={handleSelect}
            selectedId={selectedGov?.id}
            weatherById={weather.byId}
            showWeatherTemps={true}
            riskOverride={riskOverride}
          />
          {riskStatus === 'loading' && (
            <View style={styles.modeBanner}>
              <T style={styles.modeBannerText}>جاري تحميل المؤشرات…</T>
            </View>
          )}
          {riskStatus === 'error' && (
            <View style={[styles.modeBanner, { backgroundColor: 'rgba(239,68,68,0.92)' }]}>
              <T style={[styles.modeBannerText, { color: '#fff' }]}>
                تعذّر تحميل المؤشرات — يعرض الوضع الافتراضي
              </T>
            </View>
          )}
          {riskStatus === 'ok' && mode === 'forecast' && (
            <View style={[styles.modeBanner, { backgroundColor: 'rgba(124,58,237,0.92)' }]}>
              <T style={[styles.modeBannerText, { color: '#fff' }]}>
                توقّع ٣٠ يوم · مبني على نماذج التوأم الرقمي
              </T>
            </View>
          )}
          {riskStatus === 'ok' && mode === 'sim' && (
            <View style={[styles.modeBanner, { backgroundColor: 'rgba(6,182,212,0.92)' }]}>
              <T style={[styles.modeBannerText, { color: '#fff' }]}>
                {sim.result
                  ? sim.hasUserAdjusted
                    ? `وضع المحاكاة · ${sim.result.summary?.in_danger ?? 0} محافظة في خطر`
                    : 'وضع المحاكاة — اضبط السيناريو من شاشة المحاكاة'
                  : 'يتصل بمحرك المحاكاة…'}
              </T>
            </View>
          )}
        </View>

        <View style={styles.layerStack}>
          {LAYER_DEFS.map(([k, label, c]) => {
            const on = layers[k];
            return (
              <Pressable
                key={k}
                onPress={() => toggle(k)}
                style={[
                  styles.layerChip,
                  { backgroundColor: on ? 'white' : 'rgba(255,255,255,0.7)' },
                ]}
              >
                <View
                  style={{
                    width: 7,
                    height: 7,
                    borderRadius: 4,
                    backgroundColor: on ? c : colors.slate300,
                  }}
                />
                <T
                  style={[styles.layerChipText, { color: on ? colors.slate900 : colors.slate400 }]}
                >
                  {label}
                </T>
              </Pressable>
            );
          })}
        </View>

        <View style={styles.legend}>
          <T style={styles.legendTitle}>مستوى الخطر</T>
          {LEGEND.map(([n, c]) => (
            <View key={n} style={styles.legendRow}>
              <View style={{ width: 8, height: 8, borderRadius: 4, backgroundColor: c }} />
              <T style={styles.legendText}>{n}</T>
            </View>
          ))}
        </View>
      </View>

      <BottomNav active="map" />

      <GovDetailModal
        gov={selectedGov}
        onClose={() => setSelectedGov(null)}
        onApply={() => {
          const id = selectedGov?.id;
          setSelectedGov(null);
          go('results', id ? { gov_id: id } : undefined);
        }}
      />
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  screen: { flex: 1 },
  tabsBar: {
    backgroundColor: 'white',
    paddingHorizontal: 16,
    paddingVertical: 10,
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
    shadowOffset: { width: 0, height: 1 },
    shadowOpacity: 0.06,
    shadowRadius: 3,
    elevation: 1,
  },
  tabText: { fontSize: 12, fontFamily: fonts.arSemi },

  mapWrap: {
    flex: 1,
    alignItems: 'center',
    justifyContent: 'center',
    position: 'relative',
  },

  layerStack: {
    position: 'absolute',
    top: 12,
    right: 12,
    gap: 6,
    zIndex: 5,
  },
  layerChip: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 6,
    paddingHorizontal: 10,
    paddingVertical: 6,
    borderRadius: 999,
    borderWidth: 1,
    borderColor: colors.border,
  },
  layerChipText: { fontSize: 11, fontFamily: fonts.arSemi },

  legend: {
    position: 'absolute',
    top: 12,
    left: 12,
    backgroundColor: 'white',
    paddingHorizontal: 10,
    paddingVertical: 8,
    borderRadius: 10,
    borderWidth: 1,
    borderColor: colors.border,
    zIndex: 5,
  },
  legendTitle: { fontSize: 10, fontFamily: fonts.arSemi, marginBottom: 4 },
  legendRow: { flexDirection: 'row', alignItems: 'center', gap: 4, marginTop: 2 },
  legendText: { fontSize: 10, color: colors.slate700, fontFamily: fonts.ar },

  modeBanner: {
    position: 'absolute',
    bottom: 8,
    alignSelf: 'center',
    backgroundColor: 'rgba(15,23,42,0.85)',
    paddingHorizontal: 12,
    paddingVertical: 6,
    borderRadius: 999,
    zIndex: 6,
  },
  modeBannerText: { color: '#fff', fontSize: 11, fontFamily: fonts.arSemi },
});
