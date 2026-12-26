import React from 'react';
import Svg, {
  Path,
  Circle,
  Line,
  Defs,
  LinearGradient,
  Stop,
  Rect,
} from 'react-native-svg';
import { View } from 'react-native';

export function Sparkline({
  data,
  width = 120,
  height = 40,
  stroke = '#2563EB',
  fill = 'rgba(37,99,235,0.12)',
}) {
  const max = Math.max(...data);
  const min = Math.min(...data);
  const range = max - min || 1;
  const stepX = width / (data.length - 1);
  const pts = data.map((v, i) => [i * stepX, height - ((v - min) / range) * (height - 4) - 2]);
  const path = pts
    .map((p, i) => (i === 0 ? 'M' : 'L') + p[0].toFixed(1) + ',' + p[1].toFixed(1))
    .join(' ');
  const area = path + ` L ${width},${height} L 0,${height} Z`;
  return (
    <Svg width={width} height={height} viewBox={`0 0 ${width} ${height}`}>
      <Path d={area} fill={fill} />
      <Path d={path} fill="none" stroke={stroke} strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" />
      <Circle cx={pts[pts.length - 1][0]} cy={pts[pts.length - 1][1]} r="3" fill={stroke} />
    </Svg>
  );
}

export function AreaChart({
  data,
  width = 320,
  height = 160,
  color = '#2563EB',
  annotated = false,
}) {
  const gradId = React.useMemo(() => 'areaGrad_' + Math.random().toString(36).slice(2, 7), []);
  const max = Math.max(...data) * 1.05;
  const min = Math.min(...data) * 0.85;
  const range = max - min || 1;
  const stepX = (width - 30) / (data.length - 1);
  const pts = data.map((v, i) => [20 + i * stepX, height - 24 - ((v - min) / range) * (height - 40)]);
  const path = pts
    .map((p, i) => (i === 0 ? 'M' : 'L') + p[0].toFixed(1) + ',' + p[1].toFixed(1))
    .join(' ');
  const area = path + ` L ${pts[pts.length - 1][0]},${height - 24} L ${pts[0][0]},${height - 24} Z`;
  return (
    <Svg width={width} height={height} viewBox={`0 0 ${width} ${height}`}>
      <Defs>
        <LinearGradient id={gradId} x1="0" y1="0" x2="0" y2="1">
          <Stop offset="0%" stopColor={color} stopOpacity="0.25" />
          <Stop offset="100%" stopColor={color} stopOpacity="0" />
        </LinearGradient>
      </Defs>
      {[0, 0.33, 0.66, 1].map((p, i) => (
        <Line
          key={i}
          x1="20"
          x2={width - 10}
          y1={24 + p * (height - 48)}
          y2={24 + p * (height - 48)}
          stroke="#F1F5F9"
          strokeWidth="1"
          strokeDasharray="2 3"
        />
      ))}
      <Path d={area} fill={`url(#${gradId})`} />
      <Path d={path} fill="none" stroke={color} strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" />
      {annotated &&
        pts.map(
          (p, i) =>
            i % 2 === 0 && (
              <Circle key={i} cx={p[0]} cy={p[1]} r="2.5" fill="white" stroke={color} strokeWidth="1.5" />
            )
        )}
      {annotated && (
        <>
          <Line
            x1={pts[Math.floor(pts.length * 0.7)][0]}
            y1="20"
            x2={pts[Math.floor(pts.length * 0.7)][0]}
            y2={height - 24}
            stroke="#7C3AED"
            strokeWidth="1"
            strokeDasharray="3 3"
          />
          <Circle
            cx={pts[Math.floor(pts.length * 0.7)][0]}
            cy={pts[Math.floor(pts.length * 0.7)][1]}
            r="4"
            fill="#7C3AED"
            stroke="white"
            strokeWidth="2"
          />
        </>
      )}
    </Svg>
  );
}

export function ComparisonChart({ before, after, width = 320, height = 130 }) {
  const all = [...before, ...after];
  const max = Math.max(...all) * 1.05;
  const min = Math.min(...all) * 0.85;
  const range = max - min || 1;
  const sx = (width - 30) / (before.length - 1);
  const mk = (d) => d.map((v, i) => [20 + i * sx, height - 20 - ((v - min) / range) * (height - 32)]);
  const p1 = mk(before),
    p2 = mk(after);
  const toPath = (pts) =>
    pts.map((p, i) => (i === 0 ? 'M' : 'L') + p[0].toFixed(1) + ',' + p[1].toFixed(1)).join(' ');
  return (
    <Svg width={width} height={height} viewBox={`0 0 ${width} ${height}`}>
      {[0, 0.5, 1].map((p, i) => (
        <Line
          key={i}
          x1="20"
          x2={width - 10}
          y1={10 + p * (height - 30)}
          y2={10 + p * (height - 30)}
          stroke="#F1F5F9"
          strokeDasharray="2 3"
        />
      ))}
      <Path d={toPath(p1)} fill="none" stroke="#94A3B8" strokeWidth="2" strokeDasharray="5 4" />
      <Path d={toPath(p2)} fill="none" stroke="#10B981" strokeWidth="2.4" />
    </Svg>
  );
}

export function WaveHero({ height = 130 }) {
  const gradId = 'wh_' + Math.random().toString(36).slice(2, 7);
  return (
    <View style={{ width: '100%' }}>
      <Svg width="100%" height={height} viewBox="0 0 400 130" preserveAspectRatio="none">
        <Defs>
          <LinearGradient id={gradId} x1="0" y1="0" x2="0" y2="1">
            <Stop offset="0%" stopColor="#2563EB" stopOpacity="0.9" />
            <Stop offset="100%" stopColor="#06B6D4" stopOpacity="0.85" />
          </LinearGradient>
        </Defs>
        <Rect width="400" height="130" fill={`url(#${gradId})`} />
        <Path d="M0 90 Q 100 70 200 90 T 400 90 L400 130 L0 130 Z" fill="rgba(255,255,255,0.15)" />
        <Path d="M0 105 Q 100 85 200 105 T 400 105 L400 130 L0 130 Z" fill="rgba(255,255,255,0.18)" />
      </Svg>
    </View>
  );
}
