import React from 'react';
import { View } from 'react-native';
import Svg, { Path, Circle, Defs, LinearGradient, Stop } from 'react-native-svg';

export default function NahrainLogo({ size = 36 }) {
  const gradId = React.useMemo(() => 'nl_' + Math.random().toString(36).slice(2, 7), []);
  return (
    <View
      style={{
        width: size,
        height: size,
        borderRadius: size * 0.32,
        alignItems: 'center',
        justifyContent: 'center',
        overflow: 'hidden',
      }}
    >
      <Svg width={size} height={size} viewBox="0 0 60 60">
        <Defs>
          <LinearGradient id={gradId} x1="0" y1="0" x2="1" y2="1">
            <Stop offset="0%" stopColor="#0E63C7" />
            <Stop offset="100%" stopColor="#06B6D4" />
          </LinearGradient>
        </Defs>
        <Path d="M0 0 H60 V60 H0 Z" fill={`url(#${gradId})`} />
        <Path
          d="M14 10 Q 18 24 16 36 Q 14 48 20 56"
          fill="none"
          stroke="white"
          strokeWidth="3.4"
          strokeLinecap="round"
        />
        <Path
          d="M46 10 Q 42 24 44 36 Q 46 48 40 56"
          fill="none"
          stroke="white"
          strokeWidth="3.4"
          strokeLinecap="round"
        />
        <Circle cx="30" cy="32" r="6" fill="#06FFEA" opacity="0.9" />
      </Svg>
    </View>
  );
}
