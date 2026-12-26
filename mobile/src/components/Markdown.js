// Lightweight Markdown renderer for AI answers.
//
// Handles the subset the model actually emits:
//   #/##/### headings, **bold**, - / * / • bullets, 1. numbered lists,
//   and GitHub-style pipe tables (rendered as a real table).
// Everything else falls through as a paragraph. RTL-aware (the app is forced RTL).
import React from 'react';
import { View, StyleSheet } from 'react-native';
import T from './T';
import { colors, fonts } from '../theme';

// ---- inline: **bold** inside a line ----
function Inline({ text }) {
  const parts = String(text ?? '').split(/(\*\*[^*]+\*\*)/g);
  return (
    <>
      {parts.map((p, i) =>
        p.startsWith('**') && p.endsWith('**') ? (
          <T key={i} style={styles.bold}>{p.slice(2, -2)}</T>
        ) : (
          <T key={i}>{p}</T>
        )
      )}
    </>
  );
}

const isRow = (l) => /^\s*\|.*\|\s*$/.test(l);
const isSep = (l) => /^\s*\|?[\s:|-]*-{2,}[\s:|-]*\|?\s*$/.test(l);
const cells = (l) =>
  l.trim().replace(/^\|/, '').replace(/\|$/, '').split('|').map((c) => c.trim());

function parse(text) {
  const lines = String(text ?? '').replace(/\r/g, '').split('\n');
  const blocks = [];
  let i = 0;
  while (i < lines.length) {
    const line = lines[i];

    // table: header row + separator + body rows
    if (isRow(line) && i + 1 < lines.length && isSep(lines[i + 1])) {
      const header = cells(line);
      const rows = [];
      i += 2;
      while (i < lines.length && isRow(lines[i]) && !isSep(lines[i])) {
        rows.push(cells(lines[i]));
        i += 1;
      }
      blocks.push({ type: 'table', header, rows });
      continue;
    }

    const h = line.match(/^(#{1,4})\s+(.*)$/);
    if (h) { blocks.push({ type: 'h', level: h[1].length, text: h[2] }); i += 1; continue; }

    const b = line.match(/^\s*[-*•]\s+(.*)$/);
    if (b) { blocks.push({ type: 'bullet', text: b[1] }); i += 1; continue; }

    const n = line.match(/^\s*(\d+)[.)]\s+(.*)$/);
    if (n) { blocks.push({ type: 'num', num: n[1], text: n[2] }); i += 1; continue; }

    if (line.trim() === '') { blocks.push({ type: 'space' }); i += 1; continue; }

    blocks.push({ type: 'p', text: line });
    i += 1;
  }
  return blocks;
}

export default function Markdown({ text, style, rtl = true }) {
  const dir = rtl
    ? { writingDirection: 'rtl', textAlign: 'right' }
    : { writingDirection: 'ltr', textAlign: 'left' };
  const blocks = parse(text);

  return (
    <View>
      {blocks.map((bl, idx) => {
        if (bl.type === 'space') return <View key={idx} style={{ height: 6 }} />;

        if (bl.type === 'h') {
          const size = bl.level <= 1 ? 18 : bl.level === 2 ? 16 : 14;
          return (
            <T key={idx} style={[styles.h, dir, { fontSize: size }]}>
              <Inline text={bl.text} />
            </T>
          );
        }

        if (bl.type === 'bullet') {
          return (
            <View key={idx} style={styles.listRow}>
              <T style={[styles.bulletDot, style]}>•</T>
              <T style={[styles.p, style, dir, { flex: 1 }]}><Inline text={bl.text} /></T>
            </View>
          );
        }

        if (bl.type === 'num') {
          return (
            <View key={idx} style={styles.listRow}>
              <T style={[styles.numMark, style]}>{bl.num}.</T>
              <T style={[styles.p, style, dir, { flex: 1 }]}><Inline text={bl.text} /></T>
            </View>
          );
        }

        if (bl.type === 'table') return <Table key={idx} {...bl} dir={dir} />;

        return (
          <T key={idx} style={[styles.p, style, dir]}><Inline text={bl.text} /></T>
        );
      })}
    </View>
  );
}

function Table({ header, rows, dir }) {
  const cols = Math.max(header.length, ...rows.map((r) => r.length), 1);
  const widthPct = `${100 / cols}%`;
  return (
    <View style={styles.table}>
      <View style={[styles.tr, styles.trHead]}>
        {Array.from({ length: cols }).map((_, c) => (
          <View key={c} style={[styles.td, { width: widthPct }]}>
            <T style={[styles.tdHead, dir]}><Inline text={header[c] || ''} /></T>
          </View>
        ))}
      </View>
      {rows.map((r, ri) => (
        <View key={ri} style={[styles.tr, ri % 2 ? styles.trAlt : null]}>
          {Array.from({ length: cols }).map((_, c) => (
            <View key={c} style={[styles.td, { width: widthPct }]}>
              <T style={[styles.tdCell, dir]}><Inline text={r[c] || ''} /></T>
            </View>
          ))}
        </View>
      ))}
    </View>
  );
}

const styles = StyleSheet.create({
  bold: { fontFamily: fonts.arBold, color: colors.purple },
  h: { fontFamily: fonts.arBold, color: colors.slate900, marginTop: 8, marginBottom: 4, lineHeight: 26 },
  p: { fontFamily: fonts.ar, color: colors.slate800, fontSize: 14, lineHeight: 22, marginBottom: 2 },

  listRow: { flexDirection: 'row', alignItems: 'flex-start', gap: 6, marginBottom: 2 },
  bulletDot: { color: colors.purple, fontFamily: fonts.arBold, fontSize: 14, lineHeight: 22 },
  numMark: { color: colors.purple, fontFamily: fonts.numSemi, fontSize: 13, lineHeight: 22 },

  table: {
    borderWidth: 1,
    borderColor: colors.borderStrong,
    borderRadius: 10,
    overflow: 'hidden',
    marginVertical: 8,
  },
  tr: { flexDirection: 'row', borderBottomWidth: 1, borderBottomColor: colors.border },
  trHead: { backgroundColor: colors.slate100 },
  trAlt: { backgroundColor: colors.slate50 },
  td: { paddingVertical: 7, paddingHorizontal: 8, borderLeftWidth: 1, borderLeftColor: colors.border },
  tdHead: { fontFamily: fonts.arBold, color: colors.slate900, fontSize: 12.5 },
  tdCell: { fontFamily: fonts.ar, color: colors.slate700, fontSize: 12.5, lineHeight: 18 },
});
