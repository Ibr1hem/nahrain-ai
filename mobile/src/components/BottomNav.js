import React from 'react';
import { View, Pressable, StyleSheet, Platform } from 'react-native';
import T from './T';
import { BlurView } from 'expo-blur';
import { useSafeAreaInsets } from 'react-native-safe-area-context';
import { useNav } from '../contexts/NavCtx';
import { useLang } from '../contexts/LangCtx';
import { colors, fonts } from '../theme';
import NavIcon from './NavIcon';

const NAV_ITEMS = [
  { id: 'home', label: 'الرئيسية', en: 'Home', icon: 'home' },
  { id: 'map', label: 'الخريطة', en: 'Map', icon: 'map' },
  { id: 'sim', label: 'المحاكاة', en: 'Simulation', icon: 'sim' },
  { id: 'expert', label: 'الخبير', en: 'Expert', icon: 'chat' },
  { id: 'fcast', label: 'التوقعات', en: 'Forecast', icon: 'chart' },
];

// Approximate visible height of the nav (icon + label + paddings), exported so
// screens can reserve space above the floating nav consistently.
export const NAV_BAR_CONTENT = 56;

export default function BottomNav({ active = 'home' }) {
  const { go } = useNav();
  const { isAr } = useLang();
  const insets = useSafeAreaInsets();
  const bottomPad = Math.max(insets.bottom, 12);

  return (
    <BlurView intensity={60} tint="light" style={styles.wrap}>
      <View style={[styles.row, { paddingBottom: bottomPad }]}>
        {NAV_ITEMS.map((item) => {
          const isActive = active === item.id;
          const color = isActive ? colors.blue : colors.slate500;
          return (
            <Pressable
              key={item.id}
              onPress={() => go(item.id)}
              style={({ pressed }) => [styles.item, pressed && { opacity: 0.6 }]}
            >
              <NavIcon name={item.icon} size={22} color={color} />
              <T style={[styles.label, { color }]}>{isAr ? item.label : item.en}</T>
            </Pressable>
          );
        })}
      </View>
    </BlurView>
  );
}

const styles = StyleSheet.create({
  wrap: {
    position: 'absolute',
    bottom: 0,
    left: 0,
    right: 0,
    backgroundColor: Platform.OS === 'android' ? 'rgba(255,255,255,0.94)' : 'rgba(255,255,255,0.6)',
    borderTopWidth: 1,
    borderTopColor: colors.border,
    zIndex: 10,
  },
  row: {
    flexDirection: 'row',
    paddingTop: 10,
    paddingHorizontal: 8,
  },
  item: {
    flex: 1,
    alignItems: 'center',
    gap: 3,
    paddingVertical: 6,
    paddingHorizontal: 2,
  },
  label: {
    fontSize: 10,
    fontFamily: fonts.arSemi,
  },
});
