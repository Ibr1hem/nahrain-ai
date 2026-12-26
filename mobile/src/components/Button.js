import React from 'react';
import { Pressable, View, StyleSheet } from 'react-native';
import T from './T';
import { colors, fonts } from '../theme';

const VARIANTS = {
  primary: { bg: colors.blue, fg: '#fff' },
  secondary: { bg: colors.slate100, fg: colors.slate900 },
  ghost: { bg: 'transparent', fg: colors.blue },
  danger: { bg: colors.red50, fg: '#B91C1C' },
};

export default function Button({
  variant = 'primary',
  block,
  large,
  onPress,
  children,
  style,
  icon,
  disabled,
}) {
  const v = VARIANTS[variant] || VARIANTS.primary;
  return (
    <Pressable
      onPress={onPress}
      disabled={disabled}
      style={({ pressed }) => [
        styles.btn,
        large && styles.btnLarge,
        block && styles.btnBlock,
        { backgroundColor: v.bg },
        pressed && { opacity: 0.85 },
        style,
      ]}
    >
      {icon && <View style={{ marginLeft: 6 }}>{icon}</View>}
      <T style={[styles.label, { color: v.fg, fontSize: large ? 15 : 14 }]}>{children}</T>
    </Pressable>
  );
}

export function IconButton({ onPress, solid, children, style }) {
  return (
    <Pressable
      onPress={onPress}
      style={({ pressed }) => [
        styles.iconBtn,
        { backgroundColor: solid ? colors.blue : colors.slate100 },
        pressed && { opacity: 0.7 },
        style,
      ]}
    >
      {children}
    </Pressable>
  );
}

const styles = StyleSheet.create({
  btn: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'center',
    paddingHorizontal: 16,
    paddingVertical: 12,
    borderRadius: 14,
    gap: 6,
  },
  btnLarge: {
    paddingVertical: 14,
    paddingHorizontal: 18,
    borderRadius: 16,
  },
  btnBlock: { width: '100%' },
  label: {
    fontFamily: fonts.arSemi,
    lineHeight: 16,
  },
  iconBtn: {
    width: 38,
    height: 38,
    borderRadius: 12,
    alignItems: 'center',
    justifyContent: 'center',
  },
});
