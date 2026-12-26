import React from 'react';
import { View, ScrollView, Pressable, StyleSheet, useWindowDimensions } from 'react-native';
import T from '../components/T';
import { SafeAreaView } from 'react-native-safe-area-context';
import Slider from '@react-native-community/slider';
import { colors, fonts, card } from '../theme';
import { useNav } from '../contexts/NavCtx';
import ScreenHeader from '../components/ScreenHeader';
import NavIcon from '../components/NavIcon';
import Pill, { StatusDot, RiskBadge, ModelConfidenceBadge } from '../components/Pill';
import { IconButton } from '../components/Button';
import IraqMap from '../components/IraqMap';
import AnimNumber from '../components/AnimNumber';
import BottomNav from '../components/BottomNav';
import { GOVERNORATES } from '../data/iraqMap';
import { useSim } from '../contexts/SimProvider';
import { useWeather } from '../api/useWeather';
import ConsequencesPanel from '../components/ConsequencesPanel';
import ScenariosModal from '../components/ScenariosModal';
import { useLang } from '../contexts/LangCtx';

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

const RTL = { writingDirection: 'rtl', textAlign: 'right' };

function gOwnsSource(gov, names) {
  const list = (gov.data?.main_water_sources || []).map((s) => s.toLowerCase());
  return names.some((n) => list.includes(n.toLowerCase()));
}

// Build dynamic AI recommendations from slider values. Returns 1-5 cards.
function aiSuggestions(vals) {
  const out = [];
  if (vals.turkey >= 50 || vals.iran >= 40) {
    out.push({
      title: 'تعزيز التفاوض الإقليمي',
      detail: 'بدء محادثات عاجلة مع تركيا وإيران لضمان حد أدنى من الإطلاقات (≥ 500 م³/ث في دجلة).',
      impact: '+8.4',
    });
  }
  if (vals.agri >= 60) {
    out.push({
      title: 'تحديث منظومة الري',
      detail: 'تحويل قنوات الري المفتوحة إلى الري بالتنقيط وجدولة الري وفق احتياج المحاصيل.',
      impact: '+5.2',
    });
  }
  if (vals.rain <= 35) {
    out.push({
      title: 'تفعيل المخزون الاستراتيجي',
      detail: 'سحب من بحيرة الثرثار وحماية مخزون السدود الكبرى (الموصل، حديثة، دوكان).',
      impact: '+4.1',
    });
  }
  if (vals.dom >= 60) {
    out.push({
      title: 'ترشيد الاستهلاك المنزلي',
      detail: 'حملات توعية + تركيب عدادات ذكية في 3 محافظات رئيسية لتقليل الفاقد ٢٠٪.',
      impact: '+2.6',
    });
  }
  if (vals.qual >= 50) {
    out.push({
      title: 'تحسين جودة المعالجة',
      detail: 'رفع كفاءة محطات التحلية في الجنوب وتقليل الملوحة في شط العرب.',
      impact: '+3.8',
    });
  }
  if (vals.dam >= 55) {
    out.push({
      title: 'تنظيم إطلاقات السدود',
      detail: 'إعادة جدولة إطلاقات سدّي الموصل وسامراء بما يحفظ مخزوناً ثابتاً للصيف.',
      impact: '+3.1',
    });
  }
  if (out.length === 0) {
    out.push({
      title: 'استمرار الوضع الحالي',
      detail: 'الإجراءات الحالية كافية للحفاظ على التوازن المائي. تابع المؤشرات أسبوعياً.',
      impact: '+0.5',
    });
  }
  return out;
}

// Overflow / surplus scenarios — Turkey, Iran, and local rainfall surges.
function aiOverflowSuggestions(vals, t) {
  const out = [];
  if ((vals.turkeyOf || 0) >= 35) {
    out.push({
      title: t('فيضان وارد من تركيا', 'Turkey inflow surge'),
      detail: t(
        'إطلاقات مرتفعة من دجلة والفرات ترفع التدفق في نينوى وصلاح الدين وبغداد: ضغط على سدي الموصل وسامراء، غمر أراضٍ زراعية، وإعادة جدولة إطلاقات طوارئ.',
        'High Tigris/Euphrates releases raise flow through Nineveh, Salah al-Din, and Baghdad: pressure on Mosul and Samarra dams, farmland inundation, and emergency release scheduling.'
      ),
      impact: t('تحذير', 'Warning'),
    });
  }
  if ((vals.iranOf || 0) >= 35) {
    out.push({
      title: t('فيضان وارد من إيران', 'Iran inflow surge'),
      detail: t(
        'زيادة واردات الكارون والكرخة وديالى تضغط على ميسان والبصرة وواسط: ارتفاع الملوحة المؤقت ثم تراكم مياه في الأهوار، مع خطر على شبكات الري في الجنوب.',
        'Higher Karun, Karkheh, and Diyala inflows stress Maysan, Basra, and Wasit: temporary salinity spikes, marsh inundation, and irrigation network risk in the south.'
      ),
      impact: t('تحذير', 'Warning'),
    });
  }
  if ((vals.rainOf || 0) >= 40) {
    out.push({
      title: t('فيضانات محلية من الأمطار', 'Local rainfall floods'),
      detail: t(
        'موجة أمطار شديدة ترفع جريان الأودية وتغمر أحياء عمرانية في بغداد وديالى وكركوك: تصريف طوارئ، إغلاق طرق، وتلوث مؤقت لمصادر المياه السطحية.',
        'Heavy rainfall raises wadi flows and floods urban districts in Baghdad, Diyala, and Kirkuk: emergency drainage, road closures, and temporary surface-water contamination.'
      ),
      impact: t('تحذير', 'Warning'),
    });
  }
  const combined = (vals.turkeyOf || 0) + (vals.iranOf || 0) + (vals.rainOf || 0);
  if (combined >= 120) {
    out.push({
      title: t('فيضان مركّب متعدد المصادر', 'Compound multi-source flood'),
      detail: t(
        'اجتماع فيضان شمالي + وارد إيراني + أمطار محلية يخلق ضغطاً وطنياً على السدود والأراضي الزراعية: تفعيل غرف عمليات مشتركة وتنسيق إطلاقات على مستوى الأنهار الرئيسية.',
        'Combined northern surge, Iranian inflow, and local rain create national dam and farmland pressure: activate joint operations rooms and coordinate releases across main rivers.'
      ),
      impact: t('حرج', 'Critical'),
    });
  }
  if (out.length === 0 && combined >= 50) {
    out.push({
      title: t('مراقبة فيضانات', 'Flood monitoring'),
      detail: t(
        'ارتفاع معتدل في الواردات — راقب مستويات السدود والأودية في المحافظات الشمالية والوسطى خلال ٤٨ ساعة.',
        'Moderate inflow rise — monitor dam and wadi levels in northern and central governorates over the next 48 hours.'
      ),
      impact: '+1.2',
    });
  }
  return out;
}

// Per-gov reasons & advice based on slider state + gov characteristics.
function reasonsForGov(gov, vals) {
  const reasons = [];
  if (vals.turkey >= 50 && gOwnsSource(gov, ['Tigris', 'Euphrates', 'Khabur'])) {
    reasons.push('انخفاض واردات تركيا');
  }
  if (
    vals.iran >= 40 &&
    (gOwnsSource(gov, ['Karun', 'Karkheh', 'Diyala/Sirwan', 'Sirwan', 'Lesser Zab']) ||
      gov.id === 'basra' ||
      gov.id === 'maysan' ||
      gov.id === 'diyala')
  ) {
    reasons.push('تقليل واردات إيران');
  }
  if (vals.rain <= 35 && gov.data?.region !== 'Kurdistan') {
    reasons.push('تأخر موسم الأمطار');
  }
  if (vals.agri >= 60 && (gov.data?.sector_demand_percent?.agriculture || 0) >= 50) {
    reasons.push('ضغط القطاع الزراعي العالي');
  }
  if (vals.dom >= 60 && (gov.data?.population || 0) >= 1500000) {
    reasons.push('ارتفاع الطلب المنزلي');
  }
  if (vals.dam >= 50 && (gov.data?.dams_in_governorate?.length || 0) > 0) {
    reasons.push('انخفاض امتلاء السدود');
  }
  if (vals.qual >= 50 && gov.data?.salinity_risk === 'high') {
    reasons.push('تدهور جودة المياه والملوحة');
  }
  if ((vals.turkeyOf || 0) >= 35 && gOwnsSource(gov, ['Tigris', 'Euphrates', 'Khabur'])) {
    reasons.push('فيضان وارد من تركيا');
  }
  if (
    (vals.iranOf || 0) >= 35 &&
    (gOwnsSource(gov, ['Karun', 'Karkheh', 'Diyala/Sirwan', 'Sirwan', 'Lesser Zab']) ||
      gov.id === 'basra' ||
      gov.id === 'maysan' ||
      gov.id === 'diyala')
  ) {
    reasons.push('فيضان وارد من إيران');
  }
  if ((vals.rainOf || 0) >= 40 && gov.data?.region !== 'South') {
    reasons.push('فيضانات محلية من الأمطار');
  }
  if (reasons.length === 0) reasons.push('ضغط عام على الموارد المائية');
  return reasons;
}

function adviceForGov(gov, vals) {
  const overflow =
    (vals.turkeyOf || 0) >= 35 ||
    (vals.iranOf || 0) >= 35 ||
    (vals.rainOf || 0) >= 40;
  if (overflow && gov.data?.upstream_downstream === 'upstream') {
    return 'تفريغ احتياطي للسدود، إنذار مبكر للأحياء المنخفضة، وحماية محطات الضخ من الغمر.';
  }
  if (overflow && gov.data?.upstream_downstream === 'downstream') {
    return 'تنسيق إطلاقات طوارئ، مراقبة الملوحة، وتأجيل الري في المناطق المغمورة.';
  }
  if (gov.data?.upstream_downstream === 'downstream' && (vals.turkey >= 50 || vals.iran >= 40)) {
    return 'إعطاء أولوية لمياه الشرب وتفعيل سحب احتياطي من السدود والمخزون.';
  }
  if ((gov.data?.sector_demand_percent?.agriculture || 0) >= 60 && vals.agri >= 60) {
    return 'تقليل الاستهلاك الزراعي 15-20% وتحديث الري وتقنين المحاصيل العطشى.';
  }
  if (gov.data?.salinity_risk === 'high' && vals.qual >= 40) {
    return 'تركيب محطات تحلية إضافية وتعزيز معالجة شط العرب.';
  }
  if (vals.rain <= 35) {
    return 'الاعتماد على الخزين الاستراتيجي وتفعيل خطة الطوارئ للمياه.';
  }
  return 'مراقبة دقيقة + تطبيق توصيات وزارة الموارد المائية.';
}

const SLIDERS = [
  { k: 'turkey', label: 'تقليل واردات تركيا', unit: '%' },
  { k: 'iran', label: 'تقليل واردات إيران', unit: '%' },
  { k: 'rain', label: 'تغير الأمطار', unit: '%' },
  { k: 'agri', label: 'زيادة الطلب الزراعي', unit: '%' },
  { k: 'dom', label: 'زيادة الطلب المنزلي', unit: '%' },
  { k: 'qual', label: 'تدهور جودة المياه', unit: '%' },
  { k: 'dam', label: 'انخفاض امتلاء السدود', unit: '%' },
];

const OVERFLOW_SLIDERS = [
  { k: 'turkeyOf', label: 'فيضان وارد من تركيا', unit: '%' },
  { k: 'iranOf', label: 'فيضان وارد من إيران', unit: '%' },
  { k: 'rainOf', label: 'فيضانات محلية (أمطار)', unit: '%' },
];

const RISK_ORDER = ['safe', 'medium', 'high', 'critical'];

// (paramsFromSliders lives in SimProvider now — single source of truth.)

// Translate a backend status ("safe" | "warning" | "danger") to the UI's risk
// vocabulary ("safe" | "medium" | "high" | "critical"). The UI distinguishes
// "high" vs "critical" by deficit_pct.
function backendStatusToUiRisk(status, deficitPct) {
  if (status === 'danger') return deficitPct >= 40 ? 'critical' : 'high';
  if (status === 'warning') return 'medium';
  return 'safe';
}

// Map a 0-100 simulation pressure score into a per-gov risk level by bumping
// each governorate's baseline severity. Higher pressure → more govs in red.
function computeGovRisks(pressure) {
  let bump = 0;
  if (pressure > 75) bump = 2;
  else if (pressure > 55) bump = 1;
  // Soften the bump for govs that are upstream / less exposed.
  return Object.fromEntries(
    GOVERNORATES.map((g) => {
      const idx = RISK_ORDER.indexOf(g.risk === 'critical' ? 'critical' : g.risk);
      const baseIdx = idx < 0 ? 0 : idx;
      const upstream = g.data?.upstream_downstream === 'upstream' && bump > 0 ? bump - 1 : bump;
      const newIdx = Math.min(3, baseIdx + upstream);
      return [g.id, RISK_ORDER[newIdx]];
    })
  );
}

function SectorBar({ sectors }) {
  const entries = Object.entries(sectors || {});
  if (entries.length === 0) return null;
  return (
    <>
      <View style={dangerStyles.sectorBar}>
        {entries.map(([k, v]) => (
          <View
            key={k}
            style={{ width: `${v}%`, backgroundColor: SECTOR_COLOR[k] || colors.slate400, height: '100%' }}
          />
        ))}
      </View>
      <View style={dangerStyles.sectorLegend}>
        {entries.map(([k, v]) => (
          <View key={k} style={dangerStyles.sectorLegendRow}>
            <View style={{ width: 8, height: 8, borderRadius: 2, backgroundColor: SECTOR_COLOR[k] || colors.slate400 }} />
            <T style={dangerStyles.sectorLegendLabel}>{SECTOR_LABEL[k] || k}</T>
            <T style={dangerStyles.sectorLegendPct}>{v}%</T>
          </View>
        ))}
      </View>
    </>
  );
}

// `gov` is a STABLE reference straight out of GOVERNORATES (no spread).
// `risk` and `vals` are passed separately so React.memo can short-circuit
// whenever this gov's risk didn't change between renders.
function DangerCardImpl({ gov, vals, risk }) {
  const { isAr, t } = useLang();
  const reasons = React.useMemo(() => reasonsForGov(gov, vals), [gov, vals]);
  const advice = React.useMemo(() => adviceForGov(gov, vals), [gov, vals]);
  return (
    <View style={[card, dangerStyles.card]}>
      <View style={dangerStyles.head}>
        <View style={{ flex: 1, minWidth: 0 }}>
          <T style={dangerStyles.name}>{isAr ? gov.name : (gov.nameEn || gov.name)}</T>
          <T style={dangerStyles.sub}>
            {gov.data?.population
              ? `${Math.round(gov.data.population / 1000).toLocaleString('en-US')}K ${t('نسمة', 'people')} · `
              : ''}
            {gov.data?.upstream_downstream === 'downstream'
              ? t('مصب', 'Downstream')
              : gov.data?.upstream_downstream === 'upstream'
              ? t('منبع', 'Upstream')
              : t('وسط', 'Midstream')}
          </T>
        </View>
        <RiskBadge level={risk} />
      </View>

      <T style={dangerStyles.sectionLabel}>استخدام المياه في المحافظة</T>
      <SectorBar sectors={gov.data?.sector_demand_percent} />

      <T style={[dangerStyles.sectionLabel, { marginTop: 12 }]}>الأسباب</T>
      <View style={{ gap: 4 }}>
        {reasons.map((r) => (
          <View key={r} style={dangerStyles.reasonRow}>
            <View style={dangerStyles.reasonDot} />
            <T style={dangerStyles.reasonText}>{r}</T>
          </View>
        ))}
      </View>

      <View style={dangerStyles.adviceBox}>
        <NavIcon name="sparkle" size={14} color={colors.purple} />
        <T style={dangerStyles.adviceText}>{advice}</T>
      </View>
    </View>
  );
}

// Compare vals by reference (parent throttles to a single committed object
// per frame) and risk by value. With this, re-renders only happen when this
// specific gov's risk class changes — not on every slider tick.
const DangerCard = React.memo(
  DangerCardImpl,
  (prev, next) =>
    prev.gov === next.gov && prev.risk === next.risk && prev.vals === next.vals
);

// Slider row extracted so dragging one slider doesn't force the other 6 to
// re-render. The row holds its own "live" value during a drag and only pushes
// the committed value up on slidingComplete (mobile) or a coalesced frame.
const SliderRow = React.memo(function SliderRow({ k, label, unit, value, onCommit }) {
  // Track the in-flight thumb position locally so the pill follows the finger
  // smoothly without re-rendering the parent (which has the heavy map/cards).
  const [live, setLive] = React.useState(value);
  // Keep `live` in sync if parent reset the value externally (e.g. preset load)
  React.useEffect(() => { setLive(value); }, [value]);
  return (
    <View>
      <View style={styles.sliderHead}>
        <T style={styles.sliderLabel}>{label}</T>
        <Pill tone="info">
          {Math.round(live)}
          {unit}
        </Pill>
      </View>
      <Slider
        minimumValue={0}
        maximumValue={100}
        step={1}
        value={value}
        minimumTrackTintColor={colors.blue}
        maximumTrackTintColor={colors.slate200}
        thumbTintColor={colors.blue}
        onValueChange={setLive}
        onSlidingComplete={(v) => onCommit(k, v)}
      />
    </View>
  );
});

export default function SimulationScreen() {
  const { go } = useNav();
  const { t, isAr } = useLang();
  const { width: screenW } = useWindowDimensions();
  // Sim state lives in the global SimProvider so MapScreen's "after sim"
  // tab can mirror the user's current scenario without re-opening a socket.
  const sim = useSim();
  const vals = sim.vals;
  const commit = sim.commit;

  // Heuristic UI-only "risk pressure" — used as a fallback when the backend
  // hasn't returned a snapshot yet.
  const heuristicRisk = Math.max(
    0,
    Math.min(
      100,
      (vals.turkey + vals.iran) * 0.4 +
        vals.agri * 0.3 +
        vals.dom * 0.2 -
        vals.rain * 0.5 -
        ((vals.turkeyOf || 0) + (vals.iranOf || 0) + (vals.rainOf || 0)) * 0.15 +
        30
    )
  );
  const overflowBoost = ((vals.turkeyOf || 0) + (vals.iranOf || 0)) * 2.2 + (vals.rainOf || 0) * 1.4;
  const heuristicFlow = Math.max(
    0,
    Math.round(
      560 - vals.turkey * 1.6 - vals.iran * 1.2 + vals.rain * 0.6 + overflowBoost
    )
  );

  // Live weather (per-governorate). Poll every 5 min.
  const weather = useWeather();

  // Sim params + result come from the global SimProvider (`sim` above).
  // `backendParams` retained as a local alias because the save-scenario modal
  // serializes it alongside the UI slider values.
  const backendParams = sim.params;
  const usingBackend = !!sim.result;

  const flow = usingBackend
    ? Math.round(sim.result.rivers?.tigris?.flow_m3s_current ?? heuristicFlow)
    : heuristicFlow;

  const risk = usingBackend
    ? Math.round(
        (sim.result.summary.in_danger * 100 + sim.result.summary.in_warning * 50) /
          Math.max(1, sim.result.summary.in_danger + sim.result.summary.in_warning + sim.result.summary.safe)
      )
    : heuristicRisk;

  // Per-gov risk: prefer the backend's per-governorate status; fall back to the
  // heuristic bump-the-baseline approach if no result yet.
  const govRisks = React.useMemo(() => {
    if (!usingBackend) return computeGovRisks(heuristicRisk);
    const out = {};
    for (const g of GOVERNORATES) {
      const r = sim.result.governorates[g.id];
      if (r) {
        out[g.id] = backendStatusToUiRisk(r.status, r.deficit_pct);
      } else {
        // Some UI ids may differ from backend ids; keep the baseline as fallback.
        out[g.id] = g.risk;
      }
    }
    return out;
  }, [usingBackend, sim.result, heuristicRisk]);

  const govsAtRisk = React.useMemo(
    () =>
      Object.values(govRisks).filter((r) => r === 'high' || r === 'critical').length,
    [govRisks]
  );

  // List of governorates currently flagged danger/critical by the simulation.
  // Crucially we DO NOT spread `{...g, currentRisk}` — keeping the original
  // `g` reference lets React.memo on DangerCard short-circuit re-renders.
  const dangerGovs = React.useMemo(() => {
    const ORDER = { critical: 0, high: 1, medium: 2, safe: 3 };
    return GOVERNORATES.filter((g) => {
      const r = govRisks[g.id];
      return r === 'high' || r === 'critical';
    }).sort((a, b) => ORDER[govRisks[a.id]] - ORDER[govRisks[b.id]]);
  }, [govRisks]);

  const suggestions = React.useMemo(() => {
    const structured = usingBackend ? sim.result?.recommendations_structured || [] : [];
    if (structured.length > 0) {
      return structured.map((r) => ({
        title: isAr ? r.title_ar : r.title_en,
        detail: isAr ? r.detail_ar : r.detail_en,
        impact: `+${Number(r.impact_score || 0).toFixed(1)}`,
      }));
    }
    const fallback = [...aiOverflowSuggestions(vals, t), ...aiSuggestions(vals)];
    return fallback.slice(0, 8);
  }, [vals, usingBackend, sim.result, isAr, t]);

  const reset = () =>
    sim.setAllVals({
      turkey: 0,
      iran: 0,
      rain: 50,
      agri: 50,
      dom: 50,
      qual: 0,
      dam: 50,
      turkeyOf: 0,
      iranOf: 0,
      rainOf: 0,
    });

  // Save / load scenarios.
  const [scenariosMode, setScenariosMode] = React.useState(null); // null | 'save' | 'load'
  const [savedToast, setSavedToast] = React.useState(null);
  React.useEffect(() => {
    if (!savedToast) return;
    const t = setTimeout(() => setSavedToast(null), 2400);
    return () => clearTimeout(t);
  }, [savedToast]);

  const applyScenario = React.useCallback((scenario) => {
    // Saved scenarios store the slider values directly under `params._uiVals`
    // (we tuck the UI state in alongside the backend params). Older saves
    // without `_uiVals` are recovered by mapping the backend params back.
    const p = scenario.params || {};
    if (p._uiVals) {
      sim.setAllVals({ ...p._uiVals });
      return;
    }
    // Inverse-map: best-effort reconstruction of UI slider state.
    sim.setAllVals({
      turkey: Math.round((p.turkey_reduction || 0) * 2),
      iran: Math.round((p.iran_reduction || 0) * 2),
      rain:
        p.rainfall_change == null
          ? 50
          : p.rainfall_change >= 0
          ? Math.round(50 + p.rainfall_change / 0.6)
          : Math.round((p.rainfall_change + 60) / 1.2),
      agri: 50,
      dom: 50,
      qual: Math.round(-(p.quality_change || 0) / 30 * 100),
      dam: Math.round((100 - (p.dam_fill_initial || 70)) / 0.7),
      turkeyOf: Math.round((p.turkey_overflow || 0) * 2),
      iranOf: Math.round((p.iran_overflow || 0) * 2),
      rainOf: Math.round((p.rainfall_overflow || 0) * 2),
    });
    setSavedToast({ kind: 'load', name: scenario.name });
  }, [sim]);

  // Hero map sizing — fill horizontal width minus a small inset.
  const mapW = Math.min(screenW - 24, 380);
  const mapH = mapW * (440 / 360);

  return (
    <SafeAreaView style={styles.screen} edges={['top']}>
      <ScreenHeader
        title="المحاكاة الحية"
        subtitle="التحديث فوري"
        topInset={6}
        leading={null}
        trailing={
          <IconButton onPress={reset}>
            <NavIcon name="refresh" color={colors.slate700} />
          </IconButton>
        }
      />

      <ScrollView style={{ flex: 1 }} contentContainerStyle={{ padding: 12, paddingBottom: 110 }}>
        <View style={[card, { padding: 0, overflow: 'hidden' }]}>
          <View style={[styles.mapHero, { height: mapH + 12 }]}>
            <View style={{ width: mapW, height: mapH, alignSelf: 'center' }}>
              <IraqMap
                width={mapW}
                height={mapH}
                layers={{ rivers: true, dams: true, lakes: true, marshes: true, risk: true, quality: false }}
                riskOverride={govRisks}
                showLabels={true}
                weatherById={weather.byId}
                showWeatherTemps={false}
              />
            </View>
            <View style={styles.simPill}>
              <Pill tone={usingBackend ? 'ai' : 'neutral'} dot>
                {usingBackend ? 'متصل بالمحرك' : sim.status === 'connecting' ? 'يتصل…' : 'محاكاة محلية'}
              </Pill>
            </View>
            {Number.isFinite(weather.summary?.avg_temp_c) && Number.isFinite(weather.summary?.max_wind_kph) && (
              <View style={styles.weatherPill}>
                <Pill tone="info" dot>
                  {Math.round(weather.summary.avg_temp_c)}°C · رياح {Math.round(weather.summary.max_wind_kph)} كم/س
                </Pill>
              </View>
            )}
          </View>
          <View style={styles.outputs}>
            <View style={styles.outputCol}>
              <T style={styles.label}>التدفق</T>
              <View style={{ flexDirection: 'row', alignItems: 'baseline', gap: 2 }}>
                <AnimNumber value={flow} style={styles.outputValue} />
                <T style={styles.outputUnit}> م³/ث</T>
              </View>
            </View>
            <View style={styles.outputCol}>
              <T style={styles.label}>الخطر</T>
              <View style={{ flexDirection: 'row', alignItems: 'baseline' }}>
                <AnimNumber
                  value={Math.round(risk)}
                  style={[
                    styles.outputValue,
                    { color: risk > 70 ? colors.red : risk > 40 ? colors.amber : colors.green },
                  ]}
                />
                <T style={styles.outputUnit}>/100</T>
              </View>
            </View>
            <View style={styles.outputCol}>
              <T style={styles.label}>في خطر</T>
              <View style={{ flexDirection: 'row', alignItems: 'baseline' }}>
                <AnimNumber
                  value={govsAtRisk}
                  style={[styles.outputValue, { color: colors.red }]}
                />
                <T style={styles.outputUnit}> محافظة</T>
              </View>
            </View>
          </View>
        </View>

        <View style={[card, { marginTop: 12 }]}>
          <View style={styles.cardHead}>
            <T style={styles.cardTitle}>متغيرات السيناريو</T>
            <View style={{ flexDirection: 'row', alignItems: 'center', gap: 4 }}>
              <StatusDot tone="ai" />
              <T style={styles.cardHint}>اسحب لتحديث فوري</T>
            </View>
          </View>

          <View style={{ gap: 16 }}>
            {SLIDERS.map((s) => (
              <SliderRow
                key={s.k}
                k={s.k}
                label={s.label}
                unit={s.unit}
                value={vals[s.k]}
                onCommit={commit}
              />
            ))}
          </View>
        </View>

        <View style={[card, styles.tintedBlue, { marginTop: 12 }]}>
          <View style={styles.cardHead}>
            <T style={styles.cardTitle}>{t('سيناريوهات الفيضان والوارد الزائد', 'Overflow & surplus scenarios')}</T>
            <T style={styles.cardHint}>{t('اسحب لمحاكاة فيضانات', 'Drag to simulate floods')}</T>
          </View>
          <View style={{ gap: 16 }}>
            {OVERFLOW_SLIDERS.map((s) => (
              <SliderRow
                key={s.k}
                k={s.k}
                label={s.label}
                unit={s.unit}
                value={vals[s.k] ?? 0}
                onCommit={commit}
              />
            ))}
          </View>
        </View>

        {/* Backend-ranked suggestions — derived from full simulation state. */}
        <View style={[card, styles.tintedPurple, { marginTop: 12 }]}>
          <View style={styles.cardHead}>
            <View style={{ flexDirection: 'row', alignItems: 'center', gap: 8 }}>
              <View style={[styles.iconBadge, { backgroundColor: colors.purple }]}>
                <NavIcon name="sparkle" size={16} color="#fff" />
              </View>
              <View>
                <T style={[styles.cardTitle, { color: colors.slate900 }]}>
                  اقتراحات الذكاء الاصطناعي
                </T>
                <T style={styles.cardHint}>
                  {usingBackend ? t('توصيات مبنية على نتائج المحاكاة', 'Recommendations based on simulation outcomes') : t('توصيات أولية حتى اكتمال المحاكاة', 'Preliminary suggestions until simulation completes')}
                </T>
              </View>
            </View>
            <ModelConfidenceBadge />
          </View>
          <View style={{ gap: 0 }}>
            {suggestions.map((s, i) => (
              <View
                key={i}
                style={[
                  styles.suggestionRow,
                  i > 0 && { borderTopWidth: 1, borderTopColor: colors.border },
                ]}
              >
                <View style={styles.suggestionNum}>
                  <T style={{ fontFamily: fonts.numBold, fontSize: 12, color: colors.purple }}>
                    {i + 1}
                  </T>
                </View>
                <View style={{ flex: 1 }}>
                  <T style={styles.suggestionTitle}>{s.title}</T>
                  <T style={styles.suggestionDetail}>{s.detail}</T>
                </View>
                <Pill tone="safe">{s.impact}</Pill>
              </View>
            ))}
          </View>
        </View>

        {/* Real-life consequences */}
        {usingBackend && sim.result?.consequences && (
          <View style={{ marginTop: 14 }}>
            <ConsequencesPanel consequences={sim.result.consequences} />
          </View>
        )}

        {/* Per-gov danger list */}
        <View style={[styles.sectionHead, { marginTop: 16 }]}>
          <T style={styles.sectionTitle}>محافظات في خطر</T>
          <Pill tone="danger" dot>
            {dangerGovs.length} محافظة
          </Pill>
        </View>
        {dangerGovs.length === 0 ? (
          <View style={[card, styles.safeCard]}>
            <NavIcon name="check" size={18} color={colors.green} />
            <T style={styles.safeText}>
              لا توجد محافظات في خطر بهذا السيناريو. خفّض المتغيرات لاختبار حدود النظام.
            </T>
          </View>
        ) : (
          <View style={{ gap: 10 }}>
            {dangerGovs.map((g) => (
              <DangerCard key={g.id} gov={g} vals={vals} risk={govRisks[g.id]} />
            ))}
          </View>
        )}

        <View style={{ flexDirection: 'row', gap: 8, marginTop: 14 }}>
          <Pressable
            onPress={() => setScenariosMode('load')}
            style={[styles.btn, { backgroundColor: colors.slate100 }]}
          >
            <NavIcon name="history" size={16} color={colors.slate900} />
            <T style={[styles.btnText, { color: colors.slate900 }]}>تحميل</T>
          </Pressable>
          <Pressable
            onPress={() => setScenariosMode('save')}
            style={[styles.btn, { backgroundColor: colors.slate100 }]}
          >
            <NavIcon name="plus" size={16} color={colors.slate900} />
            <T style={[styles.btnText, { color: colors.slate900 }]}>حفظ</T>
          </Pressable>
          <Pressable
            onPress={() => go('results')}
            style={[styles.btn, { backgroundColor: colors.blue, flex: 1 }]}
          >
            <T style={[styles.btnText, { color: '#fff' }]}>عرض النتائج</T>
          </Pressable>
        </View>
      </ScrollView>

      {savedToast && (
        <View style={styles.toast}>
          <NavIcon name="check" size={16} color="#10B981" />
          <T style={styles.toastText}>
            {savedToast.kind === 'save' ? 'تم حفظ السيناريو' : `تم تحميل: ${savedToast.name}`}
          </T>
        </View>
      )}

      <ScenariosModal
        visible={scenariosMode !== null}
        mode={scenariosMode || 'save'}
        onClose={() => setScenariosMode(null)}
        paramsToSave={{ ...backendParams, _uiVals: vals }}
        summaryToSave={sim.result?.summary}
        consequencesToSave={sim.result?.consequences}
        onSaved={(s) => setSavedToast({ kind: 'save', name: s.name })}
        onApply={applyScenario}
      />

      <BottomNav active="sim" />
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: colors.bg },

  mapHero: {
    backgroundColor: '#DBEAFE',
    alignItems: 'center',
    justifyContent: 'center',
    position: 'relative',
    paddingTop: 6,
  },
  simPill: { position: 'absolute', top: 10, right: 10 },
  weatherPill: { position: 'absolute', top: 10, left: 10 },

  toast: {
    position: 'absolute',
    bottom: 100,
    alignSelf: 'center',
    flexDirection: 'row',
    alignItems: 'center',
    gap: 8,
    backgroundColor: '#ECFDF5',
    borderColor: 'rgba(16,185,129,0.4)',
    borderWidth: 1,
    paddingVertical: 10,
    paddingHorizontal: 16,
    borderRadius: 999,
    shadowColor: '#000',
    shadowOpacity: 0.1,
    shadowOffset: { width: 0, height: 4 },
    shadowRadius: 12,
    elevation: 6,
  },
  toastText: { fontSize: 13, fontFamily: fonts.arSemi, color: '#065F46' },

  outputs: {
    padding: 12,
    flexDirection: 'row',
    gap: 8,
    borderTopWidth: 1,
    borderTopColor: colors.border,
  },
  outputCol: { flex: 1 },
  label: { fontSize: 11.5, color: colors.slate500, fontFamily: fonts.arMedium, marginBottom: 2, writingDirection: 'rtl', textAlign: 'right' },
  outputValue: { fontSize: 16, fontFamily: fonts.numBold, color: colors.slate900 },
  outputUnit: { fontSize: 10, color: colors.slate500 },

  cardHead: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    marginBottom: 14,
  },
  cardTitle: { fontSize: 13, fontFamily: fonts.arSemi, writingDirection: 'rtl', textAlign: 'right' },
  cardHint: { fontSize: 11, color: colors.slate500, fontFamily: fonts.ar },
  sliderHead: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', marginBottom: 6 },
  sliderLabel: { fontSize: 13, color: colors.slate700, fontFamily: fonts.arMedium, writingDirection: 'rtl', textAlign: 'right' },

  btn: {
    flexDirection: 'row',
    paddingVertical: 12,
    paddingHorizontal: 16,
    borderRadius: 14,
    alignItems: 'center',
    justifyContent: 'center',
    gap: 6,
  },
  btnText: { fontSize: 14, fontFamily: fonts.arSemi },

  tintedPurple: {
    backgroundColor: '#F8F5FF',
    borderColor: 'rgba(124, 58, 237, 0.12)',
  },
  tintedBlue: {
    backgroundColor: '#F0F7FF',
    borderColor: 'rgba(37, 99, 235, 0.12)',
  },
  iconBadge: { width: 28, height: 28, borderRadius: 9, alignItems: 'center', justifyContent: 'center' },
  suggestionRow: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 10,
    paddingVertical: 10,
  },
  suggestionNum: {
    width: 24,
    height: 24,
    borderRadius: 8,
    backgroundColor: 'white',
    alignItems: 'center',
    justifyContent: 'center',
  },
  suggestionTitle: { fontSize: 13, fontFamily: fonts.arSemi, color: colors.slate900, ...RTL },
  suggestionDetail: { fontSize: 12, lineHeight: 20, color: colors.slate700, fontFamily: fonts.ar, marginTop: 2, ...RTL },

  sectionHead: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    marginBottom: 8,
    paddingHorizontal: 4,
  },
  sectionTitle: { fontSize: 14, fontFamily: fonts.arSemi, color: colors.slate900, ...RTL },

  safeCard: {
    flexDirection: 'row',
    gap: 8,
    alignItems: 'center',
    backgroundColor: '#ECFDF5',
    borderColor: 'rgba(16,185,129,0.2)',
  },
  safeText: { flex: 1, fontSize: 13, color: '#065F46', fontFamily: fonts.ar, ...RTL },
});

// Styles for the per-gov danger card. Kept separate to make the file easier
// to read since the card is fairly involved.
const dangerStyles = StyleSheet.create({
  card: { padding: 14, gap: 6 },
  head: { flexDirection: 'row', alignItems: 'center', gap: 10, marginBottom: 8 },
  name: { fontSize: 15, fontFamily: fonts.arBold, color: colors.slate900, ...RTL },
  sub: { fontSize: 11, color: colors.slate500, fontFamily: fonts.ar, marginTop: 2, ...RTL },
  sectionLabel: { fontSize: 11, color: colors.slate500, fontFamily: fonts.arSemi, marginBottom: 6, marginTop: 4, ...RTL },

  sectorBar: {
    flexDirection: 'row',
    height: 8,
    borderRadius: 4,
    overflow: 'hidden',
    marginBottom: 8,
    backgroundColor: colors.slate100,
  },
  sectorLegend: { flexDirection: 'row', flexWrap: 'wrap', gap: 6 },
  sectorLegendRow: { flexDirection: 'row', alignItems: 'center', gap: 4 },
  sectorLegendLabel: { fontSize: 11, color: colors.slate600, fontFamily: fonts.ar, ...RTL },
  sectorLegendPct: { fontSize: 11, color: colors.slate900, fontFamily: fonts.numSemi },

  reasonRow: { flexDirection: 'row', alignItems: 'center', gap: 6 },
  reasonDot: { width: 4, height: 4, borderRadius: 2, backgroundColor: colors.red },
  reasonText: { flex: 1, fontSize: 12, color: colors.slate700, fontFamily: fonts.ar, lineHeight: 20, ...RTL },

  adviceBox: {
    flexDirection: 'row',
    gap: 8,
    alignItems: 'flex-start',
    backgroundColor: '#F8F5FF',
    borderColor: 'rgba(124,58,237,0.18)',
    borderWidth: 1,
    borderRadius: 12,
    padding: 10,
    marginTop: 10,
  },
  adviceText: { flex: 1, fontSize: 12, color: '#5B21B6', fontFamily: fonts.arMedium, lineHeight: 20, ...RTL },
});
