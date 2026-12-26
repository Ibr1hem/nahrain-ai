import React from 'react';
import { View, ScrollView, Pressable, KeyboardAvoidingView, Modal, Platform, StyleSheet } from 'react-native';
import TI from '../components/TI';
import T from '../components/T';
import { SafeAreaView, useSafeAreaInsets } from 'react-native-safe-area-context';
import { useRoute } from '@react-navigation/native';
import { colors, fonts, card } from '../theme';
import { useNav } from '../contexts/NavCtx';
import NavIcon from '../components/NavIcon';
import Pill, { StatusDot, ConfidenceBadge } from '../components/Pill';
import { IconButton } from '../components/Button';
import BottomNav, { NAV_BAR_CONTENT } from '../components/BottomNav';
import ExpertAuthButton from '../components/ExpertAuthButton';
import Markdown from '../components/Markdown';
import { api, aiChatStream } from '../api/client';
import {
  USE_NEW_AI_CHAT,
  ENABLE_LEGACY_FALLBACK,
  SHOW_META_FOOTER,
} from '../config/featureFlags';

// ---------- helpers ----------

// Rough language guess for layout direction. The backend echoes the user's
// language; we use this only to choose RTL vs LTR rendering on the client.
function isMostlyArabic(text) {
  if (!text) return true;
  let ar = 0;
  let lt = 0;
  for (const c of text) {
    if (c >= '؀' && c <= 'ۿ') ar++;
    else if (/[A-Za-z]/.test(c)) lt++;
  }
  return ar >= lt;
}

// Render a string with **bold** segments highlighted. Renders as one <T>
// so RN's bidi algorithm + RTL layout work with mixed Arabic + numbers.
function RichText({ text, style, rtl }) {
  const parts = (text || '').split(/(\*\*[^*]+\*\*)/g);
  const dir = rtl
    ? { writingDirection: 'rtl', textAlign: 'right' }
    : { writingDirection: 'ltr', textAlign: 'left' };
  return (
    <T style={[dir, style]}>
      {parts.map((p, i) =>
        p.startsWith('**') && p.endsWith('**') ? (
          <T key={i} style={{ color: colors.purple, fontFamily: fonts.arBold }}>
            {p.slice(2, -2)}
          </T>
        ) : (
          <T key={i}>{p}</T>
        )
      )}
    </T>
  );
}

// Blinking cursor shown at the end of streaming text. The model is "typing"
// via SSE deltas; this is just a visual hint that text is still coming.
function StreamingCursor() {
  const [on, setOn] = React.useState(true);
  React.useEffect(() => {
    const id = setInterval(() => setOn((v) => !v), 450);
    return () => clearInterval(id);
  }, []);
  return on ? <T style={{ color: colors.purple }}>▍</T> : <T> </T>;
}

// Typewriter — used only for the legacy non-streaming fallback path. The
// streaming path renders deltas directly as they arrive.
function Typewriter({ text, speed = 14, style, rtl }) {
  const [shown, setShown] = React.useState('');
  const [done, setDone] = React.useState(false);
  React.useEffect(() => {
    setShown('');
    setDone(false);
    let i = 0;
    let to;
    const tick = () => {
      i += 1;
      setShown(text.slice(0, i));
      if (i < text.length) to = setTimeout(tick, speed);
      else setDone(true);
    };
    to = setTimeout(tick, speed);
    return () => clearTimeout(to);
  }, [text, speed]);

  const parts = shown.split(/(\*\*[^*]+\*\*)/g);
  const dir = rtl
    ? { writingDirection: 'rtl', textAlign: 'right' }
    : { writingDirection: 'ltr', textAlign: 'left' };
  return (
    <T style={[dir, style]}>
      {parts.map((p, i) =>
        p.startsWith('**') && p.endsWith('**') ? (
          <T key={i} style={{ color: colors.purple, fontFamily: fonts.arBold }}>
            {p.slice(2, -2)}
          </T>
        ) : (
          <T key={i}>{p}</T>
        )
      )}
      {!done && <T style={{ color: colors.purple }}>▍</T>}
    </T>
  );
}

// ---------- sources modal ----------

const KIND_LABEL_AR = {
  platform_data: 'بيانات النظام',
  prediction: 'توقع نموذجي',
  simulation: 'سيناريو محاكاة',
  expert_knowledge: 'معرفة الخبير',
  geography: 'مرجع جغرافي',
  weather: 'طقس مباشر',
};

function SourcesModal({ visible, sources, onClose }) {
  return (
    <Modal
      animationType="slide"
      transparent
      visible={visible}
      onRequestClose={onClose}
    >
      <Pressable style={styles.modalBackdrop} onPress={onClose}>
        <Pressable style={styles.modalCard} onPress={(e) => e.stopPropagation && e.stopPropagation()}>
          <View style={styles.modalHeader}>
            <T style={styles.modalTitle}>المصادر التي استند إليها الجواب</T>
            <Pressable hitSlop={10} onPress={onClose}>
              <T style={{ color: colors.slate500, fontSize: 18 }}>×</T>
            </Pressable>
          </View>
          <ScrollView style={{ maxHeight: 440 }} contentContainerStyle={{ paddingVertical: 8 }}>
            {(sources || []).length === 0 ? (
              <T style={styles.modalEmpty}>
                هذا الجواب لم يستخدم أدوات داخلية — اعتمد على المعرفة العامة فقط.
              </T>
            ) : (
              (sources || []).map((s, i) => (
                <View key={`${s.tool}-${i}`} style={styles.sourceRow}>
                  <View style={{ flexDirection: 'row', alignItems: 'center', gap: 8 }}>
                    <Pill tone="neutral">{KIND_LABEL_AR[s.kind] || s.kind}</Pill>
                    <T style={styles.sourceTool}>{s.tool}</T>
                  </View>
                  <T style={styles.sourceSummary}>{s.summary}</T>
                </View>
              ))
            )}
          </ScrollView>
        </Pressable>
      </Pressable>
    </Modal>
  );
}

// ---------- meta footer ----------

function MetaFooter({ meta, onShowSources, sourcesCount }) {
  if (!meta && !sourcesCount) return null;
  const chips = [];
  if (meta?.is_scenario) chips.push({ tone: 'warn', label: 'سيناريو افتراضي' });
  if (meta?.live_data_used) chips.push({ tone: 'info', label: 'بيانات مباشرة' });
  if (meta?.expert_knowledge_used) chips.push({ tone: 'safe', label: 'معرفة خبير' });
  if ((meta?.unavailable_tools || []).length > 0) {
    chips.push({ tone: 'neutral', label: 'بيانات ناقصة' });
  }
  const conf = meta?.classifier_confidence;
  const showConf = typeof conf === 'number';

  if (chips.length === 0 && !showConf && !sourcesCount) return null;

  return (
    <View style={styles.metaRow}>
      {sourcesCount > 0 ? (
        <Pressable onPress={onShowSources} style={styles.sourcesBtn} hitSlop={6}>
          <NavIcon name="search" color={colors.purple} size={12} />
          <T style={styles.sourcesBtnText}>
            عرض المصادر ({sourcesCount})
          </T>
        </Pressable>
      ) : null}
      {chips.map((c, i) => (
        <Pill key={i} tone={c.tone}>{c.label}</Pill>
      ))}
      {showConf ? <ConfidenceBadge value={Math.round((conf || 0) * 100)} /> : null}
    </View>
  );
}

// ---------- screen ----------

const SUGGESTED = [
  'ما الوضع الحالي في ذي قار؟',
  'ماذا لو انخفض دجلة بنسبة ٢٠٪؟',
  'كم يوم حتى تصل البصرة إلى مستوى الخطر؟',
  'ما هي الملوحة وماذا تعني للزراعة؟',
];

const INITIAL_THREAD = [
  {
    role: 'expert',
    text:
      'مرحباً، أنا الخبير المائي العراقي. مرتبط ببيانات النظام، ونماذج التوقع، ومحرك المحاكاة، وقاعدة معرفة الخبراء المعتمدة. اطرح سؤالك بحرّية أو اختر من المقترحات أدناه.',
  },
];

export default function ExpertScreen() {
  const { go } = useNav();
  const route = useRoute();
  const openConversationId = route.params?.conversation_id || null;
  const insets = useSafeAreaInsets();
  const bottomReserved = NAV_BAR_CONTENT + Math.max(insets.bottom, 12) + 8;

  const [thread, setThread] = React.useState(INITIAL_THREAD);
  const [input, setInput] = React.useState('');
  const [isTyping, setIsTyping] = React.useState(false);
  const [conversationId, setConversationId] = React.useState(null);
  const [sourcesOpen, setSourcesOpen] = React.useState(null); // index of message whose sources to show
  const scrollRef = React.useRef(null);
  const streamRef = React.useRef(null);

  // Open a past conversation when navigated from the history screen.
  React.useEffect(() => {
    if (!openConversationId) return;
    let cancelled = false;
    (async () => {
      try {
        const data = await api.getConversation(openConversationId);
        const msgs = Array.isArray(data?.messages) ? data.messages : [];
        const mapped = msgs
          .filter((m) => (m.content || '').trim())
          .map((m) =>
            m.role === 'user'
              ? { role: 'user', text: m.content, time: '' }
              : { role: 'expert', text: m.content, sources: [], meta: null, streaming: false, live: false }
          );
        if (!cancelled && mapped.length) {
          setThread(mapped);
          setConversationId(openConversationId);
        }
      } catch (_) {
        // leave the default welcome thread on failure
      }
    })();
    return () => { cancelled = true; };
  }, [openConversationId]);

  React.useEffect(() => {
    if (scrollRef.current) {
      requestAnimationFrame(() => scrollRef.current?.scrollToEnd?.({ animated: true }));
    }
  }, [thread, isTyping]);

  // Non-streaming fallback: only used when the feature flag is off OR when the
  // streaming endpoint itself errors before yielding any text and legacy is on.
  const callLegacy = React.useCallback(async (userText) => {
    try {
      const legacy = await api.legacyExpertAsk({ message: userText });
      return {
        ok: true,
        message: {
          role: 'expert',
          text: legacy.answer || legacy.text || '',
          sources: [],
          meta: { classifier_source: 'legacy' },
          live: false,
          streaming: false,
        },
      };
    } catch (err) {
      return { ok: false, error: err?.message || String(err) };
    }
  }, []);

  const send = async (q) => {
    const txt = (q || input).trim();
    if (!txt || isTyping) return;
    setInput('');
    setIsTyping(true);

    // Push user turn first.
    setThread((t) => [...t, { role: 'user', text: txt, time: 'الآن' }]);

    // Legacy-only path (feature flag off).
    if (!USE_NEW_AI_CHAT) {
      const result = await callLegacy(txt);
      setIsTyping(false);
      if (result.ok) {
        setThread((t) => [...t, result.message]);
      } else {
        setThread((t) => [
          ...t,
          {
            role: 'expert',
            text:
              'حدث خطأ أثناء الاتصال بالخادم. حاول مرة أخرى بعد قليل.\n\n(' +
              (result.error || 'unknown error').slice(0, 180) +
              ')',
            meta: null,
            sources: [],
            live: false,
            isError: true,
          },
        ]);
      }
      return;
    }

    // Streaming path. Push an empty assistant bubble; deltas append to it.
    let assistantIndex = -1;
    setThread((t) => {
      assistantIndex = t.length;
      return [
        ...t,
        { role: 'expert', text: '', sources: [], meta: null, streaming: true, live: true },
      ];
    });

    let receivedAnyText = false;

    streamRef.current = aiChatStream(
      { message: txt, conversation_id: conversationId || undefined },
      {
        onMeta: (m) => {
          if (m.conversation_id) setConversationId(m.conversation_id);
          setThread((t) =>
            t.map((msg, i) =>
              i === assistantIndex
                ? { ...msg, sources: m.sources || [], meta: m.meta || null }
                : msg
            )
          );
        },
        onDelta: (text) => {
          if (!text) return;
          receivedAnyText = true;
          setThread((t) =>
            t.map((msg, i) =>
              i === assistantIndex ? { ...msg, text: (msg.text || '') + text } : msg
            )
          );
        },
        onDone: (d) => {
          setThread((t) =>
            t.map((msg, i) =>
              i === assistantIndex
                ? {
                    ...msg,
                    streaming: false,
                    fallback_used: Boolean(d?.fallback_used),
                    latency_ms: d?.latency_ms,
                  }
                : msg
            )
          );
          setIsTyping(false);
          streamRef.current = null;
        },
        onError: async (err) => {
          // If text already started arriving, keep what we have + append note.
          if (receivedAnyText) {
            setThread((t) =>
              t.map((msg, i) =>
                i === assistantIndex
                  ? {
                      ...msg,
                      streaming: false,
                      text:
                        (msg.text || '') +
                        '\n\n(انقطع البث: ' +
                        (err?.message || 'unknown').slice(0, 120) +
                        ')',
                      isError: true,
                    }
                  : msg
              )
            );
            setIsTyping(false);
            streamRef.current = null;
            return;
          }
          // No text yet — optionally try legacy.
          if (ENABLE_LEGACY_FALLBACK) {
            const legacy = await callLegacy(txt);
            if (legacy.ok) {
              setThread((t) =>
                t.map((msg, i) => (i === assistantIndex ? legacy.message : msg))
              );
              setIsTyping(false);
              streamRef.current = null;
              return;
            }
          }
          setThread((t) =>
            t.map((msg, i) =>
              i === assistantIndex
                ? {
                    role: 'expert',
                    text:
                      'حدث خطأ أثناء الاتصال بالخادم. حاول مرة أخرى بعد قليل.\n\n(' +
                      (err?.message || 'unknown error').slice(0, 180) +
                      ')',
                    meta: null,
                    sources: [],
                    live: false,
                    isError: true,
                  }
                : msg
            )
          );
          setIsTyping(false);
          streamRef.current = null;
        },
      }
    );
  };

  return (
    <SafeAreaView style={styles.screen} edges={['top']}>
      <View style={styles.header}>
        <ExpertAuthButton />
        <View style={{ flexDirection: 'row', alignItems: 'center', gap: 10, flex: 1, justifyContent: 'center' }}>
          <View style={styles.avatar}>
            <NavIcon name="sparkle" size={18} color="#fff" />
          </View>
          <View>
            <T style={styles.title}>الخبير المائي العراقي</T>
            <View style={{ flexDirection: 'row', alignItems: 'center', gap: 5 }}>
              <StatusDot tone="safe" />
              <T style={styles.subtitle}>
                متصل · {USE_NEW_AI_CHAT ? 'منسّق الذكاء' : 'الوضع القديم'}
              </T>
            </View>
          </View>
        </View>
        <IconButton onPress={() => go('history')}>
          <NavIcon name="history" color={colors.slate700} />
        </IconButton>
      </View>

      <KeyboardAvoidingView
        style={{ flex: 1 }}
        behavior={Platform.OS === 'ios' ? 'padding' : undefined}
        keyboardVerticalOffset={bottomReserved}
      >
        <ScrollView
          ref={scrollRef}
          style={{ flex: 1 }}
          contentContainerStyle={{ paddingHorizontal: 20, paddingVertical: 18, gap: 24, paddingBottom: 30 }}
        >
          {thread.map((m, i) => {
            const rtl = isMostlyArabic(m.text);
            if (m.role === 'user') {
              return (
                <View key={i} style={[styles.userBubble, !rtl && styles.userBubbleLtr]}>
                  <T style={[styles.userMeta, !rtl && styles.userMetaLtr]}>
                    {rtl ? `أنت سألت · ${m.time}` : `You · ${m.time}`}
                  </T>
                  <T style={[styles.userText, !rtl && styles.userTextLtr]}>{m.text}</T>
                </View>
              );
            }
            return (
              <View key={i} style={{ gap: 12 }}>
                <View style={{ flexDirection: 'row', alignItems: 'center', gap: 8 }}>
                  <View style={styles.avatarSm}>
                    <NavIcon name="sparkle" size={14} color="#fff" />
                  </View>
                  <T style={styles.expertLabel}>الخبير المائي</T>
                  {m.fallback_used ? (
                    <>
                      <T style={{ color: colors.slate400 }}>·</T>
                      <Pill tone="warn">نموذج احتياطي</Pill>
                    </>
                  ) : null}
                  {m.isError ? (
                    <>
                      <T style={{ color: colors.slate400 }}>·</T>
                      <Pill tone="danger">خطأ</Pill>
                    </>
                  ) : null}
                </View>

                {m.streaming ? (
                  <View>
                    <RichText text={m.text || ''} style={styles.expertText} rtl={rtl} />
                    <T style={[styles.expertText, rtl ? { textAlign: 'right' } : null]}>
                      <StreamingCursor />
                    </T>
                  </View>
                ) : (
                  <Markdown text={m.text} style={styles.expertText} rtl={rtl} />
                )}

                {SHOW_META_FOOTER ? (
                  <MetaFooter
                    meta={m.meta}
                    sourcesCount={(m.sources || []).length}
                    onShowSources={() => setSourcesOpen(i)}
                  />
                ) : null}
              </View>
            );
          })}

          {isTyping && (
            <View style={{ flexDirection: 'row', alignItems: 'center', gap: 8 }}>
              <View style={styles.avatarSm}>
                <NavIcon name="sparkle" size={14} color="#fff" />
              </View>
              <T style={{ fontSize: 12, color: colors.purple, fontFamily: fonts.arMedium }}>يحلّل البيانات…</T>
            </View>
          )}
        </ScrollView>

        <View style={[styles.composerWrap, { paddingBottom: bottomReserved }]}>
          <ScrollView
            horizontal
            showsHorizontalScrollIndicator={false}
            contentContainerStyle={{ paddingHorizontal: 14, paddingVertical: 8, gap: 6 }}
          >
            {SUGGESTED.map((q) => (
              <Pressable
                key={q}
                onPress={() => send(q)}
                style={[styles.chip, isTyping && { opacity: 0.5 }]}
                disabled={isTyping}
              >
                <T style={styles.chipText}>{q}</T>
              </Pressable>
            ))}
          </ScrollView>
          <View style={styles.composer}>
            <IconButton>
              <NavIcon name="mic" color={colors.slate700} />
            </IconButton>
            <View style={styles.inputBox}>
              <NavIcon name="search" color={colors.slate400} size={18} />
              <TI
                value={input}
                onChangeText={setInput}
                onSubmitEditing={() => send()}
                placeholder="اطرح سؤالك…"
                placeholderTextColor={colors.slate400}
                style={styles.input}
                editable={!isTyping}
              />
            </View>
            <IconButton
              solid
              onPress={() => send()}
              style={isTyping ? { opacity: 0.5 } : null}
            >
              <NavIcon name="send" color="#fff" />
            </IconButton>
          </View>
        </View>
      </KeyboardAvoidingView>
      <BottomNav active="expert" />

      <SourcesModal
        visible={sourcesOpen !== null}
        sources={sourcesOpen !== null ? thread[sourcesOpen]?.sources : []}
        onClose={() => setSourcesOpen(null)}
      />
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: '#FAFBFD' },
  header: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 12,
    paddingHorizontal: 20,
    paddingVertical: 12,
    backgroundColor: 'white',
    borderBottomWidth: 1,
    borderBottomColor: colors.border,
  },
  avatar: {
    width: 38,
    height: 38,
    borderRadius: 12,
    backgroundColor: '#7C3AED',
    alignItems: 'center',
    justifyContent: 'center',
  },
  avatarSm: {
    width: 24,
    height: 24,
    borderRadius: 7,
    backgroundColor: '#7C3AED',
    alignItems: 'center',
    justifyContent: 'center',
  },
  title: { fontSize: 15, fontFamily: fonts.arBold, color: colors.slate900 },
  subtitle: { fontSize: 11, color: colors.green, fontFamily: fonts.arMedium },

  userBubble: {
    borderRightWidth: 3,
    borderRightColor: colors.blue,
    paddingRight: 14,
    paddingVertical: 4,
  },
  userBubbleLtr: {
    borderRightWidth: 0,
    borderLeftWidth: 3,
    borderLeftColor: colors.blue,
    paddingRight: 0,
    paddingLeft: 14,
  },
  userMeta: { fontSize: 11, color: colors.slate500, fontFamily: fonts.arMedium, marginBottom: 4, writingDirection: 'rtl', textAlign: 'right' },
  userMetaLtr: { writingDirection: 'ltr', textAlign: 'left' },
  userText: { fontSize: 16, fontFamily: fonts.arSemi, color: colors.slate900, lineHeight: 26, writingDirection: 'rtl', textAlign: 'right' },
  userTextLtr: { writingDirection: 'ltr', textAlign: 'left' },

  expertLabel: { fontSize: 12, fontFamily: fonts.arSemi, color: colors.purple },
  expertText: { fontSize: 15, lineHeight: 28, color: colors.slate800, fontFamily: fonts.ar },

  metaRow: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 6,
    flexWrap: 'wrap',
  },
  sourcesBtn: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 6,
    paddingHorizontal: 10,
    paddingVertical: 5,
    borderRadius: 999,
    backgroundColor: colors.purple50,
    borderWidth: 1,
    borderColor: 'rgba(124, 58, 237, 0.18)',
  },
  sourcesBtnText: {
    fontSize: 11,
    color: colors.purple,
    fontFamily: fonts.arSemi,
  },

  modalBackdrop: {
    flex: 1,
    backgroundColor: 'rgba(15, 23, 42, 0.45)',
    justifyContent: 'flex-end',
  },
  modalCard: {
    backgroundColor: '#fff',
    borderTopLeftRadius: 22,
    borderTopRightRadius: 22,
    paddingHorizontal: 18,
    paddingTop: 14,
    paddingBottom: 28,
  },
  modalHeader: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    paddingBottom: 10,
    borderBottomWidth: 1,
    borderBottomColor: colors.border,
  },
  modalTitle: {
    fontSize: 14,
    fontFamily: fonts.arBold,
    color: colors.slate900,
    writingDirection: 'rtl',
    textAlign: 'right',
  },
  modalEmpty: {
    fontSize: 13,
    color: colors.slate500,
    fontFamily: fonts.ar,
    writingDirection: 'rtl',
    textAlign: 'right',
    paddingVertical: 12,
  },
  sourceRow: {
    paddingVertical: 12,
    borderBottomWidth: 1,
    borderBottomColor: colors.border,
    gap: 6,
  },
  sourceTool: { fontFamily: fonts.mono, fontSize: 11, color: colors.slate700 },
  sourceSummary: {
    fontSize: 13,
    color: colors.slate700,
    fontFamily: fonts.ar,
    lineHeight: 22,
    writingDirection: 'rtl',
    textAlign: 'right',
  },

  composerWrap: {
    backgroundColor: 'white',
    borderTopWidth: 1,
    borderTopColor: colors.border,
  },
  chip: {
    paddingHorizontal: 12,
    paddingVertical: 7,
    borderRadius: 999,
    borderWidth: 1,
    borderColor: colors.border,
    backgroundColor: colors.slate50,
  },
  chipText: { fontSize: 12, color: colors.slate700, fontFamily: fonts.ar },
  composer: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 8,
    paddingHorizontal: 12,
    paddingTop: 6,
  },
  inputBox: {
    flex: 1,
    flexDirection: 'row',
    alignItems: 'center',
    gap: 8,
    backgroundColor: colors.slate100,
    borderRadius: 14,
    paddingHorizontal: 14,
  },
  input: {
    flex: 1,
    paddingVertical: Platform.OS === 'ios' ? 12 : 8,
    fontSize: 14,
    color: colors.slate900,
    fontFamily: fonts.ar,
  },
});
