import React from 'react';
import { View, ScrollView, Pressable, ActivityIndicator, StyleSheet } from 'react-native';
import TI from '../components/TI';
import T from '../components/T';
import { SafeAreaView } from 'react-native-safe-area-context';
import { colors, fonts, card } from '../theme';
import { useNav } from '../contexts/NavCtx';
import ScreenHeader from '../components/ScreenHeader';
import NavIcon from '../components/NavIcon';
import Pill from '../components/Pill';
import { IconButton } from '../components/Button';
import AnimNumber from '../components/AnimNumber';
import BottomNav from '../components/BottomNav';
import { api } from '../api/client';

// Bucket a timestamp into the Arabic day-bucket the UI groups by.
function bucketForTimestamp(unixSec) {
  if (!unixSec) return 'سابقاً';
  const now = Date.now() / 1000;
  const diffDays = Math.floor((now - unixSec) / 86400);
  if (diffDays <= 0) return 'اليوم';
  if (diffDays === 1) return 'أمس';
  if (diffDays <= 6) return `${diffDays} أيام`;
  if (diffDays <= 13) return 'أسبوع';
  return 'سابقاً';
}

// Human-friendly time string for the right side of each row.
function fmtTime(unixSec) {
  if (!unixSec) return '';
  const d = new Date(unixSec * 1000);
  const hh = d.getHours();
  const mm = d.getMinutes();
  const am = hh < 12;
  const h12 = ((hh + 11) % 12) + 1;
  return `${h12}:${String(mm).padStart(2, '0')} ${am ? 'ص' : 'م'}`;
}

const BUCKET_ORDER = ['اليوم', 'أمس', '2 أيام', '3 أيام', '4 أيام', '5 أيام', '6 أيام', 'أسبوع', 'سابقاً'];

const TIMES = [
  { id: 'all', label: 'الكل' },
  { id: 'اليوم', label: 'اليوم' },
  { id: 'أمس', label: 'أمس' },
  { id: 'أسبوع', label: 'هذا الأسبوع' },
];

// Build a display row from a backend conversation summary by also calling
// the per-id endpoint for the first user+assistant pair (so the card shows
// the actual question text, not a generic title).
async function hydrate(conv) {
  let userQ = conv.title || '';
  let assistantA = '';
  try {
    const full = await api.getConversation(conv.id);
    const msgs = full.messages || [];
    const u = msgs.find((m) => m.role === 'user');
    const a = msgs.find((m) => m.role === 'assistant');
    if (u) userQ = u.content || userQ;
    if (a) assistantA = a.content || '';
  } catch {
    // leave defaults
  }
  return {
    id: conv.id,
    q: userQ || '(بدون عنوان)',
    a: assistantA,
    bucket: bucketForTimestamp(conv.updated_at || conv.created_at),
    time: fmtTime(conv.updated_at || conv.created_at),
    ts: conv.updated_at || conv.created_at || 0,
  };
}

export default function ChatHistoryScreen() {
  const { go } = useNav();
  const [query, setQuery] = React.useState('');
  const [time, setTime] = React.useState('all');
  const [items, setItems] = React.useState([]);
  const [status, setStatus] = React.useState('loading'); // loading | ok | empty | error
  const [error, setError] = React.useState(null);
  const [refreshKey, setRefreshKey] = React.useState(0);

  React.useEffect(() => {
    let cancelled = false;
    setStatus('loading');
    (async () => {
      try {
        const r = await api.listConversations();
        const list = Array.isArray(r?.conversations) ? r.conversations : [];
        if (list.length === 0) {
          if (!cancelled) { setItems([]); setStatus('empty'); }
          return;
        }
        // Hydrate first 30 in parallel (keep payload light).
        const hydrated = await Promise.all(list.slice(0, 30).map(hydrate));
        if (cancelled) return;
        // Most-recent first
        hydrated.sort((a, b) => b.ts - a.ts);
        setItems(hydrated);
        setStatus('ok');
      } catch (e) {
        if (!cancelled) { setError(String(e?.message || e)); setStatus('error'); }
      }
    })();
    return () => { cancelled = true; };
  }, [refreshKey]);

  const filtered = React.useMemo(() => {
    return items.filter((h) => {
      if (time !== 'all') {
        if (time === 'أسبوع') {
          // include everything within the week buckets
          if (h.bucket === 'سابقاً') return false;
        } else if (h.bucket !== time) {
          return false;
        }
      }
      if (query && !((h.q || '').includes(query) || (h.a || '').includes(query))) return false;
      return true;
    });
  }, [items, time, query]);

  const groups = React.useMemo(() => {
    const out = {};
    for (const h of filtered) {
      (out[h.bucket] = out[h.bucket] || []).push(h);
    }
    // Stable bucket order
    const ordered = {};
    for (const key of BUCKET_ORDER) if (out[key]) ordered[key] = out[key];
    for (const key of Object.keys(out)) if (!ordered[key]) ordered[key] = out[key];
    return ordered;
  }, [filtered]);

  const handleDelete = React.useCallback(async (id) => {
    try {
      await api.deleteConversation(id);
      setItems((cur) => cur.filter((x) => x.id !== id));
    } catch {
      // soft-fail; user can retry
    }
  }, []);

  return (
    <SafeAreaView style={styles.screen} edges={['top']}>
      <ScreenHeader
        title="سجل المحادثات"
        topInset={6}
        subtitle={
          <>
            <AnimNumber value={items.length} style={{ fontSize: 12, color: colors.slate500 }} />
            <T style={{ fontSize: 12, color: colors.slate500, fontFamily: fonts.ar }}> محادثة سابقة</T>
          </>
        }
        trailing={
          <View style={{ flexDirection: 'row', gap: 6 }}>
            <IconButton onPress={() => setRefreshKey((k) => k + 1)}>
              <NavIcon name="refresh" color={colors.slate700} />
            </IconButton>
            <IconButton onPress={() => go('expert')}>
              <NavIcon name="plus" color={colors.slate700} />
            </IconButton>
          </View>
        }
      />

      <View style={styles.controls}>
        <View style={styles.searchWrap}>
          <NavIcon name="search" color={colors.slate400} size={18} />
          <TI
            value={query}
            onChangeText={setQuery}
            placeholder="ابحث في المحادثات…"
            placeholderTextColor={colors.slate400}
            style={styles.searchInput}
          />
          {query ? (
            <Pressable onPress={() => setQuery('')} style={styles.clearBtn}>
              <NavIcon name="close" color={colors.slate600} size={14} />
            </Pressable>
          ) : null}
        </View>

        <ScrollView
          horizontal
          showsHorizontalScrollIndicator={false}
          contentContainerStyle={{ gap: 6, alignItems: 'center', paddingVertical: 8 }}
        >
          <T style={{ fontSize: 11, color: colors.slate500, fontFamily: fonts.ar, marginRight: 4 }}>الوقت:</T>
          {TIMES.map((t) => {
            const active = time === t.id;
            return (
              <Pressable
                key={t.id}
                onPress={() => setTime(t.id)}
                style={[styles.chip, active && styles.chipActive, { paddingHorizontal: 10, paddingVertical: 5 }]}
              >
                <T style={[styles.chipText, active && { color: colors.blue }, { fontSize: 11 }]}>{t.label}</T>
              </Pressable>
            );
          })}
        </ScrollView>
      </View>

      <ScrollView style={{ flex: 1 }} contentContainerStyle={{ paddingBottom: 110 }}>
        {status === 'loading' && (
          <View style={{ padding: 60, alignItems: 'center' }}>
            <ActivityIndicator color={colors.blue} />
            <T style={{ marginTop: 10, fontSize: 12, color: colors.slate500 }}>جاري التحميل…</T>
          </View>
        )}

        {status === 'error' && (
          <View style={{ padding: 40, alignItems: 'center' }}>
            <T style={{ fontSize: 48, marginBottom: 10 }}>⚠️</T>
            <T style={{ fontSize: 14, fontFamily: fonts.arSemi, color: colors.slate700 }}>تعذّر تحميل السجل</T>
            <T style={{ fontSize: 11, marginTop: 4, color: colors.slate500, textAlign: 'center', paddingHorizontal: 24 }}>
              {error}
            </T>
            <Pressable onPress={() => setRefreshKey((k) => k + 1)} style={[styles.retryBtn, { marginTop: 14 }]}>
              <T style={{ fontSize: 12, color: '#fff', fontFamily: fonts.arSemi }}>إعادة المحاولة</T>
            </Pressable>
          </View>
        )}

        {status === 'empty' && (
          <View style={{ padding: 60, alignItems: 'center' }}>
            <T style={{ fontSize: 48, marginBottom: 10 }}>💬</T>
            <T style={{ fontSize: 14, fontFamily: fonts.arSemi, color: colors.slate700 }}>لا توجد محادثات سابقة</T>
            <T style={{ fontSize: 12, marginTop: 4, color: colors.slate500 }}>ابدأ محادثة جديدة مع الخبير المائي</T>
            <Pressable onPress={() => go('expert')} style={[styles.retryBtn, { marginTop: 14 }]}>
              <T style={{ fontSize: 12, color: '#fff', fontFamily: fonts.arSemi }}>محادثة جديدة</T>
            </Pressable>
          </View>
        )}

        {status === 'ok' && Object.keys(groups).length === 0 && (
          <View style={{ padding: 60, alignItems: 'center' }}>
            <T style={{ fontSize: 48, marginBottom: 10 }}>🔎</T>
            <T style={{ fontSize: 14, fontFamily: fonts.arSemi, color: colors.slate600 }}>لا توجد نتائج</T>
            <T style={{ fontSize: 12, marginTop: 4, color: colors.slate400 }}>جرّب كلمات أخرى أو غيّر التصفية</T>
          </View>
        )}

        {status === 'ok' && Object.keys(groups).length > 0 && (
          <View style={{ paddingVertical: 14 }}>
            {Object.entries(groups).map(([bucket, list]) => (
              <View key={bucket}>
                <T style={styles.groupTitle}>{bucket}</T>
                <View style={{ paddingHorizontal: 16, gap: 8 }}>
                  {list.map((h) => (
                    <Pressable
                      key={h.id}
                      onPress={() => go('expert', { conversation_id: h.id })}
                      onLongPress={() => handleDelete(h.id)}
                      style={[card, { padding: 12 }]}
                    >
                      <View style={{ flexDirection: 'row', alignItems: 'flex-start', gap: 10 }}>
                        <View style={styles.iconBadge}>
                          <NavIcon name="sparkle" size={16} color={colors.purple} />
                        </View>
                        <View style={{ flex: 1 }}>
                          <T numberOfLines={1} style={styles.q}>
                            {h.q}
                          </T>
                          {h.a ? (
                            <T numberOfLines={2} style={styles.a}>
                              {h.a}
                            </T>
                          ) : null}
                          <View style={styles.metaRow}>
                            <Pill tone="ai">محادثة</Pill>
                            <T style={styles.timeText}>{h.time}</T>
                          </View>
                        </View>
                      </View>
                    </Pressable>
                  ))}
                </View>
              </View>
            ))}
          </View>
        )}
      </ScrollView>
      <BottomNav active="expert" />
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: colors.bg },
  controls: {
    paddingHorizontal: 16,
    paddingTop: 12,
    paddingBottom: 4,
    backgroundColor: 'white',
    borderBottomWidth: 1,
    borderBottomColor: colors.border,
  },
  searchWrap: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 8,
    backgroundColor: colors.slate100,
    borderRadius: 12,
    paddingHorizontal: 14,
  },
  searchInput: {
    flex: 1,
    paddingVertical: 10,
    fontSize: 14,
    color: colors.slate900,
    fontFamily: fonts.ar,
  },
  clearBtn: {
    width: 22,
    height: 22,
    borderRadius: 11,
    backgroundColor: colors.slate200,
    alignItems: 'center',
    justifyContent: 'center',
  },
  chip: {
    paddingHorizontal: 12,
    paddingVertical: 7,
    borderRadius: 999,
    borderWidth: 1,
    borderColor: colors.border,
    backgroundColor: colors.slate50,
  },
  chipActive: { backgroundColor: colors.blue50, borderColor: 'rgba(37,99,235,0.3)' },
  chipText: { fontSize: 12, color: colors.slate700, fontFamily: fonts.ar },
  groupTitle: {
    paddingHorizontal: 20,
    paddingTop: 10,
    paddingBottom: 6,
    fontSize: 11,
    fontFamily: fonts.arSemi,
    color: colors.slate500,
    letterSpacing: 0.5,
  },
  iconBadge: {
    width: 32,
    height: 32,
    borderRadius: 9,
    backgroundColor: colors.purple50,
    alignItems: 'center',
    justifyContent: 'center',
  },
  q: { fontSize: 13.5, fontFamily: fonts.arBold, color: colors.slate900 },
  a: { fontSize: 12, color: colors.slate500, marginTop: 4, lineHeight: 18, fontFamily: fonts.ar },
  metaRow: { flexDirection: 'row', alignItems: 'center', gap: 6, marginTop: 8, flexWrap: 'wrap' },
  timeText: { marginRight: 'auto', fontSize: 11, color: colors.slate400, fontFamily: fonts.numSemi },
  retryBtn: {
    paddingHorizontal: 16,
    paddingVertical: 9,
    borderRadius: 10,
    backgroundColor: colors.blue,
  },
});
