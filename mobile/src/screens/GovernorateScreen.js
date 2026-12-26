import React from 'react';
import { View, ScrollView, Pressable, StyleSheet } from 'react-native';
import T from '../components/T';
import { SafeAreaView } from 'react-native-safe-area-context';
import { useRoute } from '@react-navigation/native';
import { colors, fonts } from '../theme';
import { useNav } from '../contexts/NavCtx';
import ScreenHeader from '../components/ScreenHeader';
import NavIcon from '../components/NavIcon';
import Pill, { RiskBadge, SourceBadge } from '../components/Pill';
import { IconButton } from '../components/Button';
import GovDetailBody from '../components/GovDetailBody';
import IntelligencePanel from '../components/IntelligencePanel';
import BottomNav from '../components/BottomNav';
import { GOV_BY_ID, GOVERNORATES } from '../data/iraqMap';
import { api } from '../api/client';
import { useLang } from '../contexts/LangCtx';

// ML risk_level → the badge's UI vocab (matches the map's coloring).
const ML_TO_UI = { danger: 'high', warning: 'medium', safe: 'safe' };

const REGION_AR = {
  Kurdistan: 'إقليم كردستان',
  North: 'الشمال',
  Center: 'الوسط',
  Central: 'الوسط',
  South: 'الجنوب',
};

export default function GovernorateScreen() {
  const { go } = useNav();
  const { isAr } = useLang();
  const route = useRoute();
  const requestedId = route.params?.id;

  const gov =
    GOV_BY_ID.get(requestedId) || GOV_BY_ID.get('basra') || GOVERNORATES[0];

  // Live risk from the ML model so the badge matches the map/home (not the
  // static `status` baked into the bundled data).
  const [mlLevel, setMlLevel] = React.useState(null);
  React.useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const r = await api.predictRisk(gov.id);
        if (!cancelled && r?.risk_level) setMlLevel(ML_TO_UI[r.risk_level] || 'safe');
      } catch (_) {}
    })();
    return () => { cancelled = true; };
  }, [gov.id]);

  return (
    <SafeAreaView style={styles.screen} edges={['top']}>
      <ScreenHeader
        title={isAr ? gov.name : (gov.nameEn || gov.name)}
        subtitle="تفاصيل المحافظة"
        topInset={6}
        trailing={
          <IconButton>
            <NavIcon name="pin" color={colors.slate700} />
          </IconButton>
        }
        chips={
          <>
            <RiskBadge level={mlLevel || gov.risk} />
            <SourceBadge source="real" />
            {gov.data?.region && (
              <Pill tone="info">{REGION_AR[gov.data.region] || gov.data.region}</Pill>
            )}
          </>
        }
      />

      <ScrollView style={{ flex: 1 }} contentContainerStyle={{ padding: 16, paddingBottom: 110 }}>
        <GovDetailBody gov={gov} />

        <IntelligencePanel govId={gov.id} />

        <View style={{ flexDirection: 'row', gap: 8, marginTop: 12 }}>
          <Pressable
            onPress={() => go('map')}
            style={[styles.btn, { backgroundColor: colors.slate100, flex: 1 }]}
          >
            <T style={[styles.btnText, { color: colors.slate900 }]}>عرض على الخريطة</T>
          </Pressable>
          <Pressable
            onPress={() => go('results', { gov_id: gov.id })}
            style={[styles.btn, { backgroundColor: colors.blue, flex: 1 }]}
          >
            <T style={[styles.btnText, { color: '#fff' }]}>تطبيق التوصية</T>
          </Pressable>
        </View>
      </ScrollView>
      <BottomNav active="map" />
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: colors.bg },
  btn: { paddingVertical: 12, paddingHorizontal: 16, borderRadius: 14, alignItems: 'center' },
  btnText: { fontSize: 14, fontFamily: fonts.arSemi },
});
