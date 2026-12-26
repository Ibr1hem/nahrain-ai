// Two-mode modal: 'save' lets the user name and persist the current slider
// state; 'load' shows the list of stored scenarios and lets them apply or
// delete one. Server-backed via /api/scenarios.

import React from 'react';
import { Modal, View, Pressable, ScrollView, ActivityIndicator, StyleSheet } from 'react-native';
import TI from './TI';
import T from './T';
import { colors, fonts, card } from '../theme';
import { api } from '../api/client';
import Pill from './Pill';
import NavIcon from './NavIcon';

const RTL = { writingDirection: 'rtl', textAlign: 'right' };

function formatTime(ts) {
  if (!ts) return '';
  try {
    const d = new Date(ts * 1000);
    return d.toLocaleString('ar-IQ', { hour: '2-digit', minute: '2-digit', day: '2-digit', month: '2-digit' });
  } catch {
    return '';
  }
}

export default function ScenariosModal({
  visible,
  mode = 'save', // 'save' | 'load'
  onClose,
  // Save mode props
  paramsToSave,
  summaryToSave,
  consequencesToSave,
  onSaved,
  // Load mode props
  onApply,
}) {
  const [name, setName] = React.useState('');
  const [list, setList] = React.useState([]);
  const [loading, setLoading] = React.useState(false);
  const [error, setError] = React.useState(null);

  // Reset state whenever the modal opens.
  React.useEffect(() => {
    if (!visible) return;
    setError(null);
    setName(mode === 'save' ? `سيناريو ${new Date().toLocaleString('en-GB', { hour: '2-digit', minute: '2-digit' })}` : '');
    if (mode === 'load') {
      refresh();
    }
  }, [visible, mode]);

  const refresh = React.useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await api.listScenarios();
      setList(data.scenarios || []);
    } catch (e) {
      setError(e.message || 'تعذّر الاتصال بالخادم');
    } finally {
      setLoading(false);
    }
  }, []);

  const save = async () => {
    setLoading(true);
    setError(null);
    try {
      const created = await api.createScenario({
        name: name.trim() || 'سيناريو',
        params: paramsToSave || {},
        summary: summaryToSave || null,
        consequences: consequencesToSave || null,
      });
      onSaved && onSaved(created);
      onClose();
    } catch (e) {
      setError(e.message || 'فشل الحفظ');
    } finally {
      setLoading(false);
    }
  };

  const remove = async (id) => {
    try {
      await api.deleteScenario(id);
      setList((s) => s.filter((x) => x.id !== id));
    } catch (e) {
      setError(e.message || 'تعذّر الحذف');
    }
  };

  return (
    <Modal visible={visible} animationType="slide" transparent onRequestClose={onClose}>
      <View style={styles.backdrop}>
        <View style={styles.sheet}>
          <View style={styles.header}>
            <T style={styles.title}>
              {mode === 'save' ? 'حفظ السيناريو' : 'السيناريوهات المحفوظة'}
            </T>
            <Pressable onPress={onClose} hitSlop={10}>
              <NavIcon name="close" size={20} color={colors.slate700} />
            </Pressable>
          </View>

          {error && (
            <View style={styles.errorBox}>
              <T style={styles.errorText}>{error}</T>
            </View>
          )}

          {mode === 'save' ? (
            <View style={{ gap: 12 }}>
              <T style={styles.label}>اسم السيناريو</T>
              <TI
                value={name}
                onChangeText={setName}
                style={styles.input}
                placeholder="مثلاً: جفاف شديد ٢٠٢٦"
                placeholderTextColor={colors.slate400}
                maxLength={80}
              />
              {summaryToSave && (
                <View style={[card, styles.previewCard]}>
                  <T style={styles.previewLabel}>معاينة النتائج</T>
                  <View style={styles.previewRow}>
                    <Pill tone="danger">{summaryToSave.in_danger || 0} خطر</Pill>
                    <Pill tone="warn">{summaryToSave.in_warning || 0} تحذير</Pill>
                    <Pill tone="safe">{summaryToSave.safe || 0} آمن</Pill>
                  </View>
                  <T style={styles.previewSub}>
                    عجز إجمالي: {(summaryToSave.deficit_bcm ?? 0).toFixed?.(1) || 0} مليار م³
                  </T>
                </View>
              )}
              <View style={{ flexDirection: 'row', gap: 8 }}>
                <Pressable
                  onPress={onClose}
                  style={[styles.btn, { backgroundColor: colors.slate100, flex: 1 }]}
                >
                  <T style={[styles.btnText, { color: colors.slate900 }]}>إلغاء</T>
                </Pressable>
                <Pressable
                  onPress={save}
                  disabled={loading || !name.trim()}
                  style={[
                    styles.btn,
                    { backgroundColor: colors.blue, flex: 2, opacity: loading || !name.trim() ? 0.6 : 1 },
                  ]}
                >
                  {loading ? (
                    <ActivityIndicator color="#fff" />
                  ) : (
                    <T style={[styles.btnText, { color: '#fff' }]}>حفظ</T>
                  )}
                </Pressable>
              </View>
            </View>
          ) : (
            <ScrollView style={{ maxHeight: 420 }} contentContainerStyle={{ paddingBottom: 8 }}>
              {loading ? (
                <ActivityIndicator color={colors.blue} style={{ marginVertical: 30 }} />
              ) : list.length === 0 ? (
                <View style={styles.emptyState}>
                  <NavIcon name="map" size={28} color={colors.slate400} />
                  <T style={styles.emptyText}>لا يوجد سيناريوهات محفوظة بعد</T>
                  <T style={styles.emptySub}>اضغط "حفظ" بعد ضبط المتغيرات لحفظ سيناريو جديد</T>
                </View>
              ) : (
                <View style={{ gap: 8 }}>
                  {list.map((s) => (
                    <View key={s.id} style={[card, styles.scenarioRow]}>
                      <View style={{ flex: 1, minWidth: 0 }}>
                        <T style={styles.scenarioName}>{s.name}</T>
                        <T style={styles.scenarioTime}>
                          {formatTime(s.created_at)}
                          {s.summary?.in_danger != null && ` · ${s.summary.in_danger} في خطر`}
                        </T>
                        {s.consequences_headline && (
                          <T style={styles.scenarioHeadline}>{s.consequences_headline}</T>
                        )}
                      </View>
                      <View style={{ flexDirection: 'row', gap: 6 }}>
                        <Pressable
                          onPress={() => {
                            onApply && onApply(s);
                            onClose();
                          }}
                          style={[styles.smallBtn, { backgroundColor: colors.blue }]}
                        >
                          <T style={styles.smallBtnText}>تطبيق</T>
                        </Pressable>
                        <Pressable
                          onPress={() => remove(s.id)}
                          style={[styles.smallBtn, { backgroundColor: '#FEF2F2' }]}
                        >
                          <NavIcon name="close" size={14} color={colors.red} />
                        </Pressable>
                      </View>
                    </View>
                  ))}
                </View>
              )}
            </ScrollView>
          )}
        </View>
      </View>
    </Modal>
  );
}

const styles = StyleSheet.create({
  backdrop: {
    flex: 1,
    backgroundColor: 'rgba(15, 23, 42, 0.55)',
    justifyContent: 'flex-end',
  },
  sheet: {
    backgroundColor: colors.bg,
    borderTopLeftRadius: 20,
    borderTopRightRadius: 20,
    padding: 18,
    paddingBottom: 30,
    gap: 12,
  },
  header: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
  },
  title: { fontSize: 16, fontFamily: fonts.arBold, color: colors.slate900, ...RTL },
  label: { fontSize: 12, color: colors.slate500, fontFamily: fonts.arMedium, ...RTL },
  input: {
    backgroundColor: 'white',
    borderRadius: 12,
    paddingHorizontal: 14,
    paddingVertical: 12,
    borderWidth: 1,
    borderColor: colors.border,
    fontSize: 14,
    fontFamily: fonts.ar,
    color: colors.slate900,
    ...RTL,
  },
  previewCard: { padding: 12, gap: 6 },
  previewLabel: { fontSize: 11, color: colors.slate500, fontFamily: fonts.arMedium, ...RTL },
  previewRow: { flexDirection: 'row', gap: 6, flexWrap: 'wrap' },
  previewSub: { fontSize: 11.5, color: colors.slate600, fontFamily: fonts.ar, marginTop: 4, ...RTL },
  btn: {
    paddingVertical: 13,
    paddingHorizontal: 16,
    borderRadius: 14,
    alignItems: 'center',
    justifyContent: 'center',
  },
  btnText: { fontSize: 14, fontFamily: fonts.arSemi },
  errorBox: { backgroundColor: '#FEF2F2', padding: 10, borderRadius: 10 },
  errorText: { fontSize: 12, color: '#991B1B', fontFamily: fonts.ar, ...RTL },
  emptyState: { alignItems: 'center', justifyContent: 'center', paddingVertical: 40, gap: 8 },
  emptyText: { fontSize: 13, color: colors.slate700, fontFamily: fonts.arSemi, ...RTL },
  emptySub: { fontSize: 11.5, color: colors.slate500, fontFamily: fonts.ar, textAlign: 'center', ...RTL },
  scenarioRow: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 10,
    padding: 12,
  },
  scenarioName: { fontSize: 13.5, fontFamily: fonts.arSemi, color: colors.slate900, ...RTL },
  scenarioTime: { fontSize: 10.5, color: colors.slate500, fontFamily: fonts.numMedium ?? fonts.ar, marginTop: 2 },
  scenarioHeadline: { fontSize: 11.5, color: '#5B21B6', fontFamily: fonts.ar, marginTop: 4, ...RTL },
  smallBtn: {
    paddingVertical: 8,
    paddingHorizontal: 12,
    borderRadius: 10,
    alignItems: 'center',
    justifyContent: 'center',
  },
  smallBtnText: { fontSize: 12, fontFamily: fonts.arSemi, color: '#fff' },
});
