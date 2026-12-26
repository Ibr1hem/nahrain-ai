// SVG overlay that renders an animated weather effect over each governorate
// centroid. Designed to live INSIDE an <Svg> tree (no <Svg> root of its own)
// and to be `pointerEvents="none"` so it never intercepts taps on the map.

import React from 'react';
import { Animated, Easing } from 'react-native';
import { G, Circle, Path, Line, Polygon, Text as SvgText } from 'react-native-svg';

const AG = Animated.createAnimatedComponent(G);
const ACircle = Animated.createAnimatedComponent(Circle);
const ALine = Animated.createAnimatedComponent(Line);

const COLORS = {
  rain: '#2563EB',
  storm: '#1E40AF',
  snow: '#E0E7FF',
  cloud: '#94A3B8',
  wind: '#64748B',
  fog: '#CBD5E1',
  sun: '#F59E0B',
  clear: '#FCD34D',
};

// Repeating 0→1 driver — used to drive falling raindrops, spinning storms etc.
function useLoop(durationMs) {
  const ref = React.useRef(new Animated.Value(0));
  React.useEffect(() => {
    ref.current.setValue(0);
    const anim = Animated.loop(
      Animated.timing(ref.current, {
        toValue: 1,
        duration: durationMs,
        easing: Easing.linear,
        useNativeDriver: true,
      })
    );
    anim.start();
    return () => anim.stop();
  }, [durationMs]);
  return ref.current;
}

function RainCell({ cx, cy, intensity }) {
  // Number of drops + their speed scales with rain intensity.
  const count = intensity === 'heavy' ? 6 : intensity === 'moderate' ? 4 : 2;
  const duration = intensity === 'heavy' ? 700 : 1100;
  const t = useLoop(duration);
  const drops = [];
  for (let i = 0; i < count; i++) {
    const offsetX = (i - (count - 1) / 2) * 3;
    const phase = i / count;
    // Each drop is a short blue line that translates downward and fades.
    const ty = t.interpolate({
      inputRange: [0, 1],
      outputRange: [-6, 10],
    });
    const op = t.interpolate({
      inputRange: [0, 0.2, 0.8, 1],
      outputRange: [0, 0.9, 0.9, 0],
    });
    drops.push(
      <AG key={i} style={{ transform: [{ translateY: ty }] }} opacity={op}>
        <Line
          x1={cx + offsetX}
          y1={cy - 8 + phase * 4}
          x2={cx + offsetX}
          y2={cy - 4 + phase * 4}
          stroke={COLORS.rain}
          strokeWidth={1.1}
          strokeLinecap="round"
        />
      </AG>
    );
  }
  return <G>{drops}</G>;
}

function StormCell({ cx, cy }) {
  // Rotating cluster of two dark clouds + a single yellow bolt that flickers.
  const spin = useLoop(2400);
  const flash = useLoop(1100);
  const rotate = spin.interpolate({
    inputRange: [0, 1],
    outputRange: ['0deg', '360deg'],
  });
  const flashOp = flash.interpolate({
    inputRange: [0, 0.1, 0.2, 0.25, 1],
    outputRange: [0, 1, 0, 0, 0],
  });
  return (
    <G>
      <AG style={{ transform: [{ rotate }] }} origin={`${cx}, ${cy}`}>
        <Circle cx={cx - 3} cy={cy - 2} r={3} fill={COLORS.storm} opacity={0.85} />
        <Circle cx={cx + 3} cy={cy - 2} r={3} fill={COLORS.storm} opacity={0.85} />
        <Circle cx={cx} cy={cy} r={3} fill={COLORS.storm} />
      </AG>
      {/* Rain underneath the storm cloud */}
      <RainCell cx={cx} cy={cy + 6} intensity="heavy" />
      <AG opacity={flashOp}>
        <Polygon
          points={`${cx - 1},${cy + 1} ${cx + 1.5},${cy + 5} ${cx - 0.5},${cy + 5} ${cx + 2},${cy + 9}`}
          fill="#FDE047"
          stroke="#F59E0B"
          strokeWidth={0.4}
        />
      </AG>
    </G>
  );
}

function SnowCell({ cx, cy, intensity }) {
  const count = intensity === 'heavy' ? 5 : 3;
  const t = useLoop(2200);
  const dots = [];
  for (let i = 0; i < count; i++) {
    const offsetX = (i - (count - 1) / 2) * 3;
    const ty = t.interpolate({ inputRange: [0, 1], outputRange: [-6, 10] });
    const op = t.interpolate({
      inputRange: [0, 0.2, 0.8, 1],
      outputRange: [0, 0.95, 0.95, 0],
    });
    dots.push(
      <AG key={i} style={{ transform: [{ translateY: ty }] }} opacity={op}>
        <Circle
          cx={cx + offsetX}
          cy={cy - 4}
          r={1.1}
          fill="white"
          stroke={COLORS.snow}
          strokeWidth={0.4}
        />
      </AG>
    );
  }
  return <G>{dots}</G>;
}

function CloudCell({ cx, cy }) {
  // Two slightly drifting puffs.
  const t = useLoop(5500);
  const dx = t.interpolate({
    inputRange: [0, 0.5, 1],
    outputRange: [-1.4, 1.4, -1.4],
  });
  return (
    <AG style={{ transform: [{ translateX: dx }] }}>
      <Circle cx={cx - 3} cy={cy} r={2.6} fill={COLORS.cloud} opacity={0.7} />
      <Circle cx={cx + 1} cy={cy - 1.4} r={3} fill={COLORS.cloud} opacity={0.75} />
      <Circle cx={cx + 4} cy={cy + 0.6} r={2.2} fill={COLORS.cloud} opacity={0.65} />
    </AG>
  );
}

function WindCell({ cx, cy }) {
  // Three horizontal streaks that translate left→right.
  const t = useLoop(1700);
  const dx = t.interpolate({
    inputRange: [0, 1],
    outputRange: [-10, 10],
  });
  const op = t.interpolate({
    inputRange: [0, 0.2, 0.8, 1],
    outputRange: [0, 0.85, 0.85, 0],
  });
  return (
    <AG style={{ transform: [{ translateX: dx }] }} opacity={op}>
      <Line
        x1={cx - 4}
        y1={cy - 2}
        x2={cx + 4}
        y2={cy - 2}
        stroke={COLORS.wind}
        strokeWidth={1}
        strokeLinecap="round"
      />
      <Line
        x1={cx - 5}
        y1={cy}
        x2={cx + 5}
        y2={cy}
        stroke={COLORS.wind}
        strokeWidth={1}
        strokeLinecap="round"
      />
      <Line
        x1={cx - 3}
        y1={cy + 2}
        x2={cx + 3}
        y2={cy + 2}
        stroke={COLORS.wind}
        strokeWidth={1}
        strokeLinecap="round"
      />
    </AG>
  );
}

function SunCell({ cx, cy, isDay }) {
  // Pulsing core. Hidden at night (handled by parent).
  const t = useLoop(2600);
  const r = t.interpolate({
    inputRange: [0, 0.5, 1],
    outputRange: [2.2, 3, 2.2],
  });
  const color = isDay ? COLORS.sun : COLORS.clear;
  return (
    <G>
      <ACircle cx={cx} cy={cy} r={r} fill={color} opacity={0.9} />
      {/* 6 short rays */}
      {[0, 60, 120, 180, 240, 300].map((deg) => {
        const rad = (deg * Math.PI) / 180;
        const x1 = cx + Math.cos(rad) * 4;
        const y1 = cy + Math.sin(rad) * 4;
        const x2 = cx + Math.cos(rad) * 6.2;
        const y2 = cy + Math.sin(rad) * 6.2;
        return (
          <Line
            key={deg}
            x1={x1}
            y1={y1}
            x2={x2}
            y2={y2}
            stroke={color}
            strokeWidth={1.1}
            strokeLinecap="round"
            opacity={0.85}
          />
        );
      })}
    </G>
  );
}

function FogCell({ cx, cy }) {
  const t = useLoop(3800);
  const dx = t.interpolate({ inputRange: [0, 1], outputRange: [-2, 2] });
  return (
    <AG style={{ transform: [{ translateX: dx }] }} opacity={0.7}>
      <Line x1={cx - 5} y1={cy - 2} x2={cx + 5} y2={cy - 2} stroke={COLORS.fog} strokeWidth={1.6} strokeLinecap="round" />
      <Line x1={cx - 6} y1={cy} x2={cx + 6} y2={cy} stroke={COLORS.fog} strokeWidth={1.6} strokeLinecap="round" />
      <Line x1={cx - 4} y1={cy + 2} x2={cx + 4} y2={cy + 2} stroke={COLORS.fog} strokeWidth={1.6} strokeLinecap="round" />
    </AG>
  );
}

function Cell({ point, weather }) {
  if (!weather || !weather.available) return null;
  // Offset the effect above the centroid label so it doesn't collide with text.
  const cx = point.cx;
  const cy = point.cy + 10;
  switch (weather.category) {
    case 'rain':
      return <RainCell cx={cx} cy={cy} intensity={weather.intensity} />;
    case 'storm':
      return <StormCell cx={cx} cy={cy} />;
    case 'snow':
      return <SnowCell cx={cx} cy={cy} intensity={weather.intensity} />;
    case 'cloud':
      return <CloudCell cx={cx} cy={cy} />;
    case 'wind':
      return <WindCell cx={cx} cy={cy} />;
    case 'fog':
      return <FogCell cx={cx} cy={cy} />;
    case 'sun':
      return <SunCell cx={cx} cy={cy} isDay={true} />;
    case 'clear':
      return <SunCell cx={cx} cy={cy} isDay={false} />;
    default:
      return null;
  }
}

// Public component. `governorates` is the iraqMap GOVERNORATES array; the
// overlay reads `g.id, g.cx, g.cy`. `weatherById` maps id → backend snapshot.
export default function WeatherOverlay({ governorates, weatherById, showTemp = false }) {
  if (!weatherById || Object.keys(weatherById).length === 0) return null;
  return (
    <G pointerEvents="none">
      {governorates.map((g) => {
        const w = weatherById[g.id];
        if (!w) return null;
        return (
          <G key={g.id}>
            <Cell point={g} weather={w} />
            {showTemp && w.available && (
              <SvgText
                x={g.cx}
                y={g.cy + 20}
                textAnchor="middle"
                fontFamily="JetBrainsMono_500Medium"
                fontSize={7}
                fill="#0F172A"
                opacity={0.75}
              >
                {Math.round(w.temp_c)}°
              </SvgText>
            )}
          </G>
        );
      })}
    </G>
  );
}
