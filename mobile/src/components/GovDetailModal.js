import React from 'react';
import { Modal, View, Pressable, ScrollView, StyleSheet, useWindowDimensions } from 'react-native';
import T from './T';
import { colors, fonts } from '../theme';
import NavIcon from './NavIcon';
import Pill, { RiskBadge, SourceBadge } from './Pill';
import GovDetailBody from './GovDetailBody';
import IntelligencePanel from './IntelligencePanel';

const REGION_AR = {
  Kurdistan: 'إقليم كردستان',
  North: 'الشمال',
  Center: 'الوسط',
  Central: 'الوسط',
  South: 'الجنوب',
};

// Bottom-sheet popup showing the same content as the standalone gov screen:
// hero stats, sector breakdown, water sources, dams, coverage, risks, AI
// summary — plus an action footer (close + apply recommendation).
export default function GovDetailModal({ gov, onClose, onApply }) {
  const { height } = useWindowDimensions();
  const visible = !!gov;
  return (
    <Modal
      visible={visible}
      animationType="slide"
      transparent
      onRequestClose={onClose}
      statusBarTranslucent
    >
      <View style={styles.fill}>
        <Pressable style={styles.backdrop} onPress={onClose} />
        <View style={[styles.sheet, { height: height * 0.9 }]}>
          <View style={styles.handle} />

          <View style={styles.header}>
            <View style={{ flex: 1, minWidth: 0 }}>
              <T style={styles.subtitle}>تفاصيل المحافظة</T>
              <T style={styles.title}>{gov?.name}</T>
              <View style={styles.chips}>
                <RiskBadge level={gov?.risk} />
                <SourceBadge source="real" />
                {gov?.data?.region && (
                  <Pill tone="info">{REGION_AR[gov.data.region] || gov.data.region}</Pill>
                )}
              </View>
            </View>
            <Pressable onPress={onClose} style={styles.closeBtn}>
              <NavIcon name="close" color={colors.slate700} size={18} />
            </Pressable>
          </View>

          <ScrollView
            style={{ flex: 1 }}
            contentContainerStyle={{ padding: 16 }}
            showsVerticalScrollIndicator={false}
          >
            {gov && <GovDetailBody gov={gov} />}
            {gov && <IntelligencePanel govId={gov.id} />}
          </ScrollView>

          <View style={styles.footer}>
            <Pressable onPress={onClose} style={[styles.actionBtn, styles.actionSecondary]}>
              <T style={[styles.actionText, { color: colors.slate900 }]}>إغلاق</T>
            </Pressable>
            {onApply && (
              <Pressable onPress={onApply} style={[styles.actionBtn, styles.actionPrimary]}>
                <T style={[styles.actionText, { color: '#fff' }]}>تطبيق التوصية</T>
              </Pressable>
            )}
          </View>
        </View>
      </View>
    </Modal>
  );
}

const styles = StyleSheet.create({
  fill: { flex: 1, justifyContent: 'flex-end' },
  backdrop: {
    ...StyleSheet.absoluteFillObject,
    backgroundColor: 'rgba(15, 23, 42, 0.4)',
  },
  sheet: {
    backgroundColor: colors.bg,
    borderTopLeftRadius: 28,
    borderTopRightRadius: 28,
    paddingTop: 10,
    shadowColor: '#0F172A',
    shadowOffset: { width: 0, height: -8 },
    shadowOpacity: 0.18,
    shadowRadius: 30,
    elevation: 12,
  },
  handle: {
    alignSelf: 'center',
    width: 40,
    height: 4,
    borderRadius: 2,
    backgroundColor: colors.slate200,
    marginBottom: 8,
  },
  header: {
    flexDirection: 'row',
    alignItems: 'flex-start',
    paddingHorizontal: 20,
    paddingBottom: 10,
    borderBottomWidth: 1,
    borderBottomColor: colors.border,
    gap: 10,
  },
  subtitle: { fontSize: 11, color: colors.slate500, fontFamily: fonts.ar, marginBottom: 2, writingDirection: 'rtl', textAlign: 'right' },
  title: { fontSize: 22, fontFamily: fonts.arBold, color: colors.slate900, writingDirection: 'rtl', textAlign: 'right' },
  chips: { flexDirection: 'row', gap: 6, marginTop: 8, flexWrap: 'wrap' },
  closeBtn: {
    width: 32,
    height: 32,
    borderRadius: 16,
    backgroundColor: colors.slate100,
    alignItems: 'center',
    justifyContent: 'center',
    marginTop: 4,
  },

  footer: {
    flexDirection: 'row',
    gap: 8,
    paddingHorizontal: 16,
    paddingTop: 12,
    paddingBottom: 24,
    borderTopWidth: 1,
    borderTopColor: colors.border,
    backgroundColor: 'white',
  },
  actionBtn: {
    flex: 1,
    paddingVertical: 13,
    borderRadius: 14,
    alignItems: 'center',
    justifyContent: 'center',
  },
  actionSecondary: { backgroundColor: colors.slate100 },
  actionPrimary: { backgroundColor: colors.blue },
  actionText: { fontFamily: fonts.arSemi, fontSize: 14 },
});
