import React from 'react';
import { Pressable, StyleSheet } from 'react-native';
import T from './T';
import { useLang } from '../contexts/LangCtx';
import { colors, fonts } from '../theme';

export default function LanguageToggle() {
  const { isAr, toggleLang } = useLang();

  return (
    <Pressable
      onPress={toggleLang}
      accessibilityRole="button"
      accessibilityLabel={isAr ? 'Switch to English' : 'التبديل إلى العربية'}
      style={({ pressed }) => [styles.btn, pressed && { opacity: 0.8 }]}
    >
      <T style={styles.label}>{isAr ? 'English' : 'العربية'}</T>
    </Pressable>
  );
}

const styles = StyleSheet.create({
  btn: {
    minWidth: 72,
    height: 38,
    paddingHorizontal: 12,
    borderRadius: 999,
    borderWidth: 1,
    borderColor: colors.borderStrong,
    backgroundColor: colors.slate100,
    alignItems: 'center',
    justifyContent: 'center',
  },
  label: {
    fontSize: 12,
    fontFamily: fonts.arSemi,
    color: colors.slate700,
  },
});
