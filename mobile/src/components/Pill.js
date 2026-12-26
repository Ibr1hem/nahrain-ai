import React from 'react';
import { View, StyleSheet } from 'react-native';
import T from './T';
import { colors, fonts } from '../theme';

const TONES = {
  safe: { bg: colors.green50, fg: '#047857' },
  warn: { bg: colors.amber50, fg: '#B45309' },
  danger: { bg: colors.red50, fg: '#B91C1C' },
  info: { bg: colors.blue50, fg: '#1D4ED8' },
  ai: { bg: colors.purple50, fg: '#6D28D9' },
  neutral: { bg: colors.slate100, fg: colors.slate600 },
};

export default function Pill({ tone = 'neutral', dot = false, children, style }) {
  const t = TONES[tone] || TONES.neutral;
  return (
    <View style={[styles.pill, { backgroundColor: t.bg }, style]}>
      {dot && <View style={[styles.dot, { backgroundColor: t.fg }]} />}
      <T style={[styles.text, { color: t.fg }]}>{children}</T>
    </View>
  );
}

export function RiskBadge({ level }) {
  const map = {
    safe: { tone: 'safe', label: 'آمن' },
    low: { tone: 'safe', label: 'منخفض' },
    medium: { tone: 'warn', label: 'متوسط' },
    high: { tone: 'danger', label: 'مرتفع' },
    critical: { tone: 'danger', label: 'حرج' },
  }[level] || { tone: 'neutral', label: '—' };
  return (
    <Pill tone={map.tone} dot>
      {map.label}
    </Pill>
  );
}

export function ConfidenceBadge({ value }) {
  const tone = value >= 85 ? 'safe' : value >= 70 ? 'info' : 'warn';
  return (
    <Pill tone={tone}>
      <T style={{ fontFamily: fonts.numSemi }}>{value}%</T> ثقة
    </Pill>
  );
}

// Classifier probabilities come from models trained and tested on synthetic
// scenarios, so they sit near 100% and say nothing about real-world accuracy.
// Only show the percentage once the backend reports real-world validation.
export function ModelConfidenceBadge({ value, validated = false }) {
  if (validated && Number.isFinite(value)) return <ConfidenceBadge value={value} />;
  return <Pill tone="ai">نتيجة محاكاة</Pill>;
}

export function SourceBadge({ source }) {
  const map = {
    real: { tone: 'safe', label: 'حقيقي' },
    est: { tone: 'warn', label: 'تقديري' },
    sim: { tone: 'ai', label: 'محاكاة' },
  }[source] || { tone: 'neutral', label: source };
  return <Pill tone={map.tone}>{map.label}</Pill>;
}

export function StatusDot({ tone = 'safe' }) {
  const c =
    { safe: '#10B981', warn: '#F59E0B', danger: '#EF4444', info: '#2563EB', ai: '#7C3AED' }[tone] ||
    '#94A3B8';
  return <View style={{ width: 8, height: 8, borderRadius: 4, backgroundColor: c }} />;
}

const styles = StyleSheet.create({
  pill: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 5,
    paddingHorizontal: 9,
    paddingVertical: 4,
    borderRadius: 999,
    alignSelf: 'flex-start',
  },
  dot: { width: 6, height: 6, borderRadius: 3 },
  text: {
    fontSize: 11,
    fontFamily: fonts.arSemi,
    lineHeight: 14,
  },
});
