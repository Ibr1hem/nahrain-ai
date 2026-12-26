import React from 'react';
import { View, StyleSheet, Animated } from 'react-native';
import { colors } from '../theme';

// Animated horizontal bar — width transitions when `value` changes.
export default function BarTrack({ value = 0, color = colors.blue, bg = colors.slate100, height = 6, style, trackStyle }) {
  const w = React.useRef(new Animated.Value(0)).current;
  React.useEffect(() => {
    Animated.timing(w, {
      toValue: Math.max(0, Math.min(100, value)),
      duration: 800,
      useNativeDriver: false,
    }).start();
  }, [value, w]);
  const widthInterpolated = w.interpolate({ inputRange: [0, 100], outputRange: ['0%', '100%'] });
  return (
    <View style={[styles.track, { backgroundColor: bg, height }, trackStyle, style]}>
      <Animated.View style={{ height: '100%', width: widthInterpolated, backgroundColor: color, borderRadius: 999 }} />
    </View>
  );
}

const styles = StyleSheet.create({
  track: {
    width: '100%',
    borderRadius: 999,
    overflow: 'hidden',
  },
});
