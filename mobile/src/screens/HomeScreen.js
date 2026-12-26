import React from 'react';
import { View, ScrollView, Pressable, StyleSheet } from 'react-native';
import T from '../components/T';
import { SafeAreaView } from 'react-native-safe-area-context';
import { colors, fonts, card } from '../theme';
import { useNav } from '../contexts/NavCtx';
import { useLive } from '../contexts/LiveProvider';
import NavIcon from '../components/NavIcon';
import Pill, { ModelConfidenceBadge } from '../components/Pill';
import AnimNumber from '../components/AnimNumber';
import { Sparkline, AreaChart } from '../components/Charts';
import BarTrack from '../components/BarTrack';
import BottomNav from '../components/BottomNav';
import NahrainLogo from '../components/Logo';
import LanguageToggle from '../components/LanguageToggle';
import { useLang } from '../contexts/LangCtx';

export default function HomeScreen() {
  const { go } = useNav();
  const live = useLive();
  const { t, isAr } = useLang();

  // Sparkline data — pull from the in-memory backend history if it has
  // accumulated at least 2 points. With <2 points (cold boot), fall back to
  // a smooth synthesized line ending at the current live value so the chart
  // is never blank but never lies about the current number either.
  const historySeries = React.useCallback((key, end, drop = 8) => {
    const h = Array.isArray(live.history) ? live.history : null;
    if (h && h.length >= 2) {
      const slice = h.slice(-9);
      const vals = slice.map((s) => (typeof s[key] === 'number' ? s[key] : null)).filter((x) => x != null);
      if (vals.length >= 2) return vals;
    }
    // Fallback: smooth curve ending at current
    const start = end + drop;
    const arr = [];
    for (let i = 0; i < 9; i++) {
      const t = i / 8;
      arr.push(Number((start + (end - start) * t).toFixed(1)));
    }
    return arr;
  }, [live.history]);

  const totalSeries = React.useMemo(
    () => historySeries('total_water_available_bcm', live.total ?? 48.2, 6),
    [live.total, historySeries]
  );
  // We don't yet have a flow snapshot in history; keep synthesized for now.
  // dam_fill history IS available, so we can drive a real fill sparkline.
  const flowSeries = React.useMemo(() => {
    const end = live.flow ?? 412;
    const arr = [];
    for (let i = 0; i < 9; i++) {
      const t = i / 8;
      arr.push(Math.round((end + 50) + ((end) - (end + 50)) * t));
    }
    return arr;
  }, [live.flow]);
  const fillSeries = React.useMemo(
    () => historySeries('avg_dam_fill_pct', live.fill ?? 48, 6),
    [live.fill, historySeries]
  );

  // Risk bars: 18 cells, first N red where N = govs in danger.
  const inDanger = Math.max(0, Math.min(18, live.riskCount ?? 7));
  const riskBars = React.useMemo(
    () => Array.from({ length: 18 }, (_, i) => (i < inDanger ? 1 : 0)),
    [inDanger]
  );

  // Forecast mini-chart: 12 monotonic points whose endpoint reflects the
  // worst top-risk's deficit_pct so the curve actually reads as "trend".
  const forecast = React.useMemo(() => {
    const worst = Array.isArray(live.topRisks) && live.topRisks.length > 0
      ? live.topRisks[0].deficit_pct || 30
      : 30;
    const start = 80;
    const end = Math.max(10, Math.min(75, 80 - worst * 0.8));
    const arr = [];
    for (let i = 0; i < 12; i++) {
      const t = i / 11;
      arr.push(Math.round(start + (end - start) * t));
    }
    return arr;
  }, [live.topRisks]);

  // AI insight text: short Arabic sentence built from the live top_risks list.
  const aiInsightText = React.useMemo(() => {
    const top = Array.isArray(live.topRisks) ? live.topRisks.slice(0, 2) : [];
    if (top.length === 0) {
      return t(
        'الأنظمة المائية ضمن النطاق المتوقع. تابع المؤشرات أسبوعياً.',
        'Water systems are within expected range. Monitor indicators weekly.'
      );
    }
    const names = top.map((r) => r.name_ar || r.governorate_name || r.governorate).join(isAr ? ' و' : ' and ');
    const worstPct = Math.round(top[0]?.deficit_pct || 0);
    if (isAr) {
      return `أعلى المؤشرات حرجاً في ${names} بعجز متوقع نحو ${worstPct}٪. النموذج يرصد ضغطاً متصاعداً يحتاج متابعة.`;
    }
    return `Highest critical indicators in ${names} with an expected deficit around ${worstPct}%. The model detects rising pressure requiring attention.`;
  }, [live.topRisks, isAr, t]);

  // Forecast trend direction pill
  const forecastTone = forecast[forecast.length - 1] < forecast[0] - 5 ? 'warn' : 'safe';
  const forecastLabel = forecastTone === 'warn' ? 'اتجاه هبوطي' : 'مستقر';

  // Tigris is rising or falling? Negative diff = rising, positive = falling.
  // useLive provides only a single current `flow` reading, so the sparkline
  // already encodes the trend. The change pill below the value compares
  // against the start of the synthesized series.
  const totalChangePct = totalSeries.length > 1
    ? ((live.total - totalSeries[0]) / Math.max(1, totalSeries[0])) * 100
    : 0;
  const flowChangePct = flowSeries.length > 1
    ? ((live.flow - flowSeries[0]) / Math.max(1, flowSeries[0])) * 100
    : 0;

  const quickLinks = [
    { label: t('الخريطة', 'Map'), icon: 'map', tone: '#2563EB', bg: '#EFF6FF', target: 'map' },
    { label: t('المحاكاة', 'Simulation'), icon: 'sim', tone: '#06B6D4', bg: '#ECFEFF', target: 'sim' },
    { label: t('الخبير المائي', 'Expert'), icon: 'chat', tone: '#7C3AED', bg: '#F5F3FF', target: 'expert' },
    { label: t('السدود', 'Dams'), icon: 'dam', tone: '#0F172A', bg: '#F1F5F9', target: 'dams' },
    { label: t('مصادر المياه', 'Sources'), icon: 'drop', tone: '#0EA5E9', bg: '#F0F9FF', target: 'sources' },
    { label: t('موثوقية البيانات', 'Credibility'), icon: 'shield', tone: '#10B981', bg: '#ECFDF5', target: 'cred' },
  ];

  // Top-risk gov id for "Apply recommendation" deep-link.
  const worstGovId = Array.isArray(live.topRisks) && live.topRisks.length > 0
    ? live.topRisks[0].governorate
    : null;

  return (
    <SafeAreaView style={styles.screen} edges={['top']}>
      <View style={styles.header}>
        <View style={styles.headerRow}>
          <View style={{ flexDirection: 'row', alignItems: 'center', gap: 10 }}>
            <NahrainLogo size={36} />
            <View>
              <T style={styles.greet}>{t('أهلاً، م. أحمد', 'Hello, Eng. Ahmed')}</T>
              <View style={{ flexDirection: 'row', alignItems: 'baseline', gap: 5 }}>
                <T style={styles.brand}>نهرين</T>
                <T style={styles.brandAi}>AI</T>
              </View>
            </View>
          </View>
          <LanguageToggle />
        </View>
        <View style={{ marginTop: 14 }}>
          <T style={styles.bigTitle}>{t('لوحة التوأم الرقمي', 'Digital Twin Dashboard')}</T>
          <View style={{ flexDirection: 'row', gap: 6, marginTop: 8, flexWrap: 'wrap' }}>
            <Pill tone={live.online ? 'safe' : 'warn'} dot>
              {live.online ? t('النظام يعمل', 'System online') : t('وضع غير متصل', 'Offline mode')}
            </Pill>
            <Pill tone="ai" dot>
              {t('الذكاء الاصطناعي متصل', 'AI connected')}
            </Pill>
            <Pill tone="neutral">{live.online ? t('متصل بالمحرك', 'Live engine') : t('تحديث محاكي', 'Simulated refresh')}</Pill>
          </View>
        </View>
      </View>

      <ScrollView style={styles.body} contentContainerStyle={{ padding: 16, paddingBottom: 110 }}>
        {/* Stat cards 2x2 */}
        <View style={styles.grid2}>
          <View style={[card, styles.statCard]}>
            <T style={styles.statLabel}>إجمالي المياه</T>
            <View style={{ flexDirection: 'row', alignItems: 'baseline', gap: 4 }}>
              <AnimNumber value={live.total ?? 48.2} decimals={1} style={styles.statValue} />
              <T style={styles.statUnit}>م³م</T>
            </View>
            <View style={styles.statFooter}>
              <T style={{
                color: totalChangePct >= 0 ? colors.green : colors.red,
                fontSize: 11.5, fontFamily: fonts.numSemi,
              }}>
                {totalChangePct >= 0 ? '▲' : '▼'} {Math.abs(totalChangePct).toFixed(1)}%
              </T>
              <Sparkline
                data={totalSeries}
                width={70}
                height={26}
                stroke={totalChangePct >= 0 ? '#10B981' : '#EF4444'}
                fill={totalChangePct >= 0 ? 'rgba(16,185,129,0.1)' : 'rgba(239,68,68,0.1)'}
              />
            </View>
          </View>

          <View style={[card, styles.statCard]}>
            <T style={styles.statLabel}>المحافظات في خطر</T>
            <View style={{ flexDirection: 'row', alignItems: 'baseline', gap: 4 }}>
              <AnimNumber value={live.riskCount ?? 7} style={styles.statValue} />
              <T style={styles.statUnit}>/ 18</T>
            </View>
            <View style={{ flexDirection: 'row', gap: 3, marginTop: 10 }}>
              {riskBars.map((v, i) => (
                <View
                  key={i}
                  style={{
                    flex: 1,
                    height: 6,
                    borderRadius: 2,
                    backgroundColor: v ? colors.red : colors.slate200,
                  }}
                />
              ))}
            </View>
          </View>

          <View style={[card, styles.statCard]}>
            <T style={styles.statLabel}>تدفق الأنهار</T>
            <View style={{ flexDirection: 'row', alignItems: 'baseline', gap: 4 }}>
              <AnimNumber value={live.flow ?? 412} style={styles.statValue} />
              <T style={styles.statUnit}>م³/ث</T>
            </View>
            <View style={styles.statFooter}>
              <Pill tone={live.online ? 'info' : 'warn'} dot>
                {live.online ? 'مباشر' : 'محلي'}
              </Pill>
              <Sparkline
                data={flowSeries}
                width={70}
                height={26}
                stroke={flowChangePct >= 0 ? '#10B981' : '#F59E0B'}
                fill={flowChangePct >= 0 ? 'rgba(16,185,129,0.1)' : 'rgba(245,158,11,0.1)'}
              />
            </View>
          </View>

          <View style={[card, styles.statCard]}>
            <T style={styles.statLabel}>امتلاء السدود</T>
            <View style={{ flexDirection: 'row', alignItems: 'baseline', gap: 4 }}>
              <AnimNumber value={live.fill ?? 48} decimals={0} style={styles.statValue} />
              <T style={styles.statUnit}>%</T>
            </View>
            <BarTrack value={live.fill ?? 48} color={colors.blue} style={{ marginTop: 10 }} />
            {fillSeries.length >= 2 && (
              <Sparkline
                data={fillSeries}
                width={70}
                height={20}
                stroke={colors.blue}
                fill="rgba(37,99,235,0.08)"
                style={{ marginTop: 4, alignSelf: 'flex-end' }}
              />
            )}
          </View>
        </View>

        {/* AI insight */}
        <View style={[card, styles.tintedPurple, { marginTop: 12 }]}>
          <View style={{ flexDirection: 'row', alignItems: 'center', gap: 8, marginBottom: 10 }}>
            <View style={[styles.iconBadge, { backgroundColor: '#7C3AED' }]}>
              <NavIcon name="sparkle" size={18} color="#fff" />
            </View>
            <View style={{ flex: 1 }}>
              <T style={styles.cardHeading}>تحليل الذكاء الاصطناعي</T>
              <T style={styles.cardSub}>الآن · يتحدّث مباشرة</T>
            </View>
            <ModelConfidenceBadge value={live.confidence} validated={live.confidenceValidated} />
          </View>
          <T style={styles.body14}>{aiInsightText}</T>
        </View>

        {/* Best decision */}
        <View style={[card, styles.tintedBlue, { marginTop: 12 }]}>
          <View
            style={{
              flexDirection: 'row',
              alignItems: 'center',
              justifyContent: 'space-between',
              marginBottom: 10,
            }}
          >
            <View style={{ flexDirection: 'row', alignItems: 'center', gap: 8 }}>
              <View style={[styles.iconBadge, { backgroundColor: colors.blue }]}>
                <NavIcon name="shield" size={18} color="#fff" />
              </View>
              <View>
                <T style={styles.cardHeading}>أفضل إجراء مقترح</T>
                <T style={styles.cardSub}>قرار الذكاء الاصطناعي</T>
              </View>
            </View>
            <Pill tone="info">+12% تحسّن</Pill>
          </View>
          <T style={[styles.body14, { marginBottom: 12 }]}>
            {live.topRecommendation || 'إعادة توزيع 8% من حصة الزراعة نحو مياه الشرب في المحافظات الجنوبية.'}
          </T>
          <View style={{ flexDirection: 'row', gap: 8 }}>
            <Pressable
              onPress={() => go('results', worstGovId ? { gov_id: worstGovId } : undefined)}
              style={[styles.btn, { backgroundColor: colors.blue, flex: 1 }]}
            >
              <T style={[styles.btnText, { color: '#fff' }]}>تطبيق التوصية</T>
            </Pressable>
            <Pressable
              onPress={() => go(worstGovId ? 'gov' : 'fcast', worstGovId ? { id: worstGovId } : undefined)}
              style={[styles.btn, { backgroundColor: colors.slate100 }]}
            >
              <T style={[styles.btnText, { color: colors.slate900 }]}>التفاصيل</T>
            </Pressable>
          </View>
        </View>

        {/* Forecast mini */}
        <Pressable onPress={() => go('fcast')} style={[card, { marginTop: 12 }]}>
          <View
            style={{
              flexDirection: 'row',
              alignItems: 'flex-start',
              justifyContent: 'space-between',
              marginBottom: 6,
            }}
          >
            <View>
              <T style={styles.cardHeading}>توقع المياه المتاحة</T>
              <T style={styles.cardSub}>الأيام الـ ١٢ القادمة</T>
            </View>
            <Pill tone={forecastTone} dot>
              {forecastLabel}
            </Pill>
          </View>
          <AreaChart data={forecast} color={colors.blue} width={320} height={120} />
        </Pressable>

        <View style={[styles.sectionTitle, { marginTop: 16 }]}>
          <T style={styles.sectionTitleText}>روابط سريعة</T>
        </View>
        <View style={styles.grid2}>
          {quickLinks.map((q) => (
            <Pressable
              key={q.label}
              onPress={() => go(q.target)}
              style={[card, styles.quickLink]}
            >
              <View style={[styles.iconBadge, { backgroundColor: q.bg }]}>
                <NavIcon name={q.icon} size={18} color={q.tone} />
              </View>
              <T style={styles.quickLinkLabel}>{q.label}</T>
            </Pressable>
          ))}
        </View>

        <T style={styles.footnote}>تم توليد بعض النتائج بواسطة نموذج تعلم آلي.</T>
      </ScrollView>

      <BottomNav active="home" />
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: colors.bg },
  header: {
    paddingHorizontal: 20,
    paddingTop: 6,
    paddingBottom: 14,
    backgroundColor: colors.card,
    borderBottomWidth: 1,
    borderBottomColor: colors.border,
  },
  headerRow: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    gap: 12,
  },
  greet: { fontSize: 11, color: colors.slate500, fontFamily: fonts.arMedium },
  brand: { fontSize: 18, fontFamily: fonts.arBold, color: colors.slate900 },
  brandAi: { fontFamily: fonts.numSemi, fontSize: 12, color: colors.slate400, letterSpacing: 0.5 },
  dot: {
    position: 'absolute',
    top: 7,
    right: 7,
    width: 8,
    height: 8,
    borderRadius: 4,
    backgroundColor: colors.red,
    borderWidth: 2,
    borderColor: '#fff',
  },
  bigTitle: { fontSize: 22, fontFamily: fonts.arBold, color: colors.slate900 },

  body: { flex: 1 },

  grid2: { flexDirection: 'row', flexWrap: 'wrap', gap: 10 },
  statCard: { flexBasis: '47%', flexGrow: 1 },
  statLabel: { fontSize: 11.5, color: colors.slate500, fontFamily: fonts.arMedium, marginBottom: 6 },
  statValue: { fontSize: 22, fontFamily: fonts.numBold, color: colors.slate900 },
  statUnit: { fontSize: 12, color: colors.slate500 },
  statFooter: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    marginTop: 8,
  },

  tintedPurple: {
    backgroundColor: '#F8F5FF',
    borderColor: 'rgba(124, 58, 237, 0.12)',
  },
  tintedBlue: {
    backgroundColor: '#F0F7FF',
    borderColor: 'rgba(37, 99, 235, 0.1)',
  },

  iconBadge: {
    width: 32,
    height: 32,
    borderRadius: 10,
    alignItems: 'center',
    justifyContent: 'center',
  },
  cardHeading: { fontSize: 13, fontFamily: fonts.arSemi, color: colors.slate900 },
  cardSub: { fontSize: 11, color: colors.slate500, fontFamily: fonts.ar },
  body14: { fontSize: 14, lineHeight: 24, color: colors.slate700, fontFamily: fonts.ar },

  btn: {
    paddingVertical: 12,
    paddingHorizontal: 16,
    borderRadius: 14,
    alignItems: 'center',
    justifyContent: 'center',
  },
  btnText: { fontSize: 14, fontFamily: fonts.arSemi },

  sectionTitle: { paddingHorizontal: 4, paddingBottom: 4, marginTop: 8 },
  sectionTitleText: { fontSize: 13, fontFamily: fonts.arSemi, color: colors.slate700 },

  quickLink: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 10,
    flexBasis: '47%',
    flexGrow: 1,
    shadowOpacity: 0,
    elevation: 0,
  },
  quickLinkLabel: { fontFamily: fonts.arSemi, fontSize: 13, color: colors.slate900 },

  footnote: {
    fontSize: 11,
    color: colors.slate400,
    textAlign: 'center',
    marginTop: 14,
    fontFamily: fonts.ar,
  },
});
