import React from 'react';
import { View, ScrollView, StyleSheet } from 'react-native';
import T from '../components/T';
import { SafeAreaView } from 'react-native-safe-area-context';
import { colors, fonts, card } from '../theme';
import ScreenHeader from '../components/ScreenHeader';
import NavIcon from '../components/NavIcon';
import { SourceBadge } from '../components/Pill';
import { IconButton } from '../components/Button';
import AnimNumber from '../components/AnimNumber';
import BottomNav from '../components/BottomNav';

const ITEMS = [
  { name: 'سعة سد الموصل', src: 'real', year: 2023, conf: 96, by: 'وزارة الموارد المائية' },
  { name: 'الخزين الحالي – سد حديثة', src: 'est', year: 2026, conf: 74, by: 'تقدير من بيانات الأقمار' },
  { name: 'سيناريو الجفاف – جنوب العراق', src: 'sim', year: 2026, conf: 81, by: 'نموذج الذكاء الاصطناعي' },
  { name: 'متوسط تدفق دجلة', src: 'real', year: 2024, conf: 91, by: 'محطات الرصد الرسمية' },
  { name: 'جودة المياه – البصرة', src: 'est', year: 2025, conf: 68, by: 'دراسات ميدانية' },
  { name: 'سيناريو خفض واردات تركيا', src: 'sim', year: 2026, conf: 78, by: 'نموذج محلي + خبير' },
];

export default function CredibilityScreen() {
  const counts = {
    real: ITEMS.filter((i) => i.src === 'real').length,
    est: ITEMS.filter((i) => i.src === 'est').length,
    sim: ITEMS.filter((i) => i.src === 'sim').length,
  };

  return (
    <SafeAreaView style={styles.screen} edges={['top']}>
      <ScreenHeader
        title="موثوقية البيانات"
        subtitle="شفافية كاملة حول مصادر النظام"
        topInset={6}
        trailing={
          <IconButton>
            <NavIcon name="info" color={colors.slate700} />
          </IconButton>
        }
      />

      <ScrollView style={{ flex: 1 }} contentContainerStyle={{ padding: 16, paddingBottom: 110 }}>
        <View style={{ flexDirection: 'row', gap: 10 }}>
          <View style={[card, styles.statCard, { backgroundColor: '#ECFDF5', borderColor: 'rgba(16,185,129,0.2)' }]}>
            <SourceBadge source="real" />
            <AnimNumber value={counts.real} style={[styles.statNum, { color: '#047857' }]} />
            <T style={[styles.statLbl, { color: '#047857' }]}>بيانات حقيقية</T>
          </View>
          <View style={[card, styles.statCard, { backgroundColor: '#FFFBEB', borderColor: 'rgba(245,158,11,0.2)' }]}>
            <SourceBadge source="est" />
            <AnimNumber value={counts.est} style={[styles.statNum, { color: '#B45309' }]} />
            <T style={[styles.statLbl, { color: '#B45309' }]}>تقديرية</T>
          </View>
          <View style={[card, styles.statCard, { backgroundColor: '#F5F3FF', borderColor: 'rgba(124,58,237,0.2)' }]}>
            <SourceBadge source="sim" />
            <AnimNumber value={counts.sim} style={[styles.statNum, { color: '#6D28D9' }]} />
            <T style={[styles.statLbl, { color: '#6D28D9' }]}>محاكاة</T>
          </View>
        </View>

        <View style={[card, { marginTop: 12, padding: 14 }]}>
          <T style={{ fontSize: 12, color: colors.slate600, lineHeight: 22, fontFamily: fonts.ar }}>
            تم توليد هذه النتائج بواسطة نموذج تعلم آلي. بعض القيم تقديرية ويمكن استبدالها ببيانات رسمية عند توفرها.
          </T>
        </View>

        <View style={[styles.section, { marginTop: 14 }]}>
          <T style={styles.sectionTitle}>قائمة عناصر البيانات</T>
        </View>
        <View style={[card, { padding: 0 }]}>
          {ITEMS.map((it, i) => (
            <View
              key={it.name}
              style={[
                styles.itemRow,
                i > 0 && { borderTopWidth: 1, borderTopColor: colors.border },
              ]}
            >
              <View
                style={{
                  flexDirection: 'row',
                  alignItems: 'center',
                  justifyContent: 'space-between',
                  marginBottom: 6,
                }}
              >
                <T style={{ flex: 1, fontSize: 13, fontFamily: fonts.arSemi }}>{it.name}</T>
                <SourceBadge source={it.src} />
              </View>
              <View style={{ flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between' }}>
                <T style={{ fontSize: 11, color: colors.slate500, fontFamily: fonts.ar }}>{it.by}</T>
                <View style={{ flexDirection: 'row', gap: 6, alignItems: 'center' }}>
                  <T style={{ fontFamily: fonts.numSemi, fontSize: 11 }}>{it.year}</T>
                  <T style={{ color: colors.slate500 }}>·</T>
                  <T style={{ fontSize: 11, color: colors.slate500, fontFamily: fonts.ar }}>
                    ثقة{' '}
                    <T
                      style={{
                        fontFamily: fonts.numBold,
                        color:
                          it.conf >= 85 ? colors.green : it.conf >= 70 ? colors.blue : colors.amber,
                      }}
                    >
                      {it.conf}%
                    </T>
                  </T>
                </View>
              </View>
            </View>
          ))}
        </View>
      </ScrollView>
      <BottomNav active="home" />
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: colors.bg },
  statCard: { flex: 1 },
  statNum: { fontSize: 24, fontFamily: fonts.numBold, marginTop: 6 },
  statLbl: { fontSize: 11, fontFamily: fonts.arMedium },
  section: { paddingHorizontal: 4, paddingBottom: 4 },
  sectionTitle: { fontSize: 13, fontFamily: fonts.arSemi, color: colors.slate700 },
  itemRow: { paddingHorizontal: 14, paddingVertical: 12 },
});
