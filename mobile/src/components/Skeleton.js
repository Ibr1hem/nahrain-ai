import React from 'react';
import { Animated, StyleSheet, View } from 'react-native';
import { colors } from '../theme';

export function Skl({ w = '100%', h = 14, r = 8, style }) {
  const opacity = React.useRef(new Animated.Value(0.6)).current;
  React.useEffect(() => {
    const loop = Animated.loop(
      Animated.sequence([
        Animated.timing(opacity, { toValue: 1, duration: 700, useNativeDriver: true }),
        Animated.timing(opacity, { toValue: 0.6, duration: 700, useNativeDriver: true }),
      ])
    );
    loop.start();
    return () => loop.stop();
  }, [opacity]);
  return (
    <Animated.View
      style={[
        { width: w, height: h, borderRadius: r, backgroundColor: '#EDF1F6', opacity },
        style,
      ]}
    />
  );
}

export function SkeletonScreen() {
  return (
    <View style={styles.screen}>
      <View style={styles.header}>
        <View style={styles.headerRow}>
          <Skl w={38} h={38} r={12} />
          <View style={{ flex: 1, paddingHorizontal: 8 }}>
            <Skl w={120} h={12} style={{ marginBottom: 8 }} />
            <Skl w={180} h={18} />
          </View>
          <Skl w={38} h={38} r={12} />
        </View>
      </View>
      <View style={styles.body}>
        <View style={{ gap: 12 }}>
          <View style={styles.card}>
            <Skl w={90} h={11} style={{ marginBottom: 8 }} />
            <Skl w={140} h={22} style={{ marginBottom: 14 }} />
            <Skl w="100%" h={110} r={12} />
          </View>
          <View style={{ flexDirection: 'row', gap: 10 }}>
            <View style={[styles.card, { flex: 1 }]}>
              <Skl w={70} h={11} style={{ marginBottom: 8 }} />
              <Skl w={90} h={22} />
            </View>
            <View style={[styles.card, { flex: 1 }]}>
              <Skl w={70} h={11} style={{ marginBottom: 8 }} />
              <Skl w={90} h={22} />
            </View>
          </View>
          <View style={styles.card}>
            <Skl w={120} h={12} style={{ marginBottom: 12 }} />
            <Skl w="100%" h={140} r={12} />
          </View>
        </View>
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: colors.bg },
  header: {
    paddingTop: 56,
    paddingBottom: 14,
    paddingHorizontal: 20,
    backgroundColor: colors.card,
    borderBottomWidth: 1,
    borderBottomColor: colors.border,
  },
  headerRow: { flexDirection: 'row', alignItems: 'center', gap: 12 },
  body: { flex: 1, padding: 16 },
  card: {
    backgroundColor: colors.card,
    borderRadius: 18,
    borderWidth: 1,
    borderColor: colors.border,
    padding: 16,
  },
});
