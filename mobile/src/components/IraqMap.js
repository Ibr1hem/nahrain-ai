import React from 'react';
import Svg, {
  Path,
  Circle,
  Rect,
  G,
  Ellipse,
  Defs,
  LinearGradient,
  Stop,
  Pattern,
  Text as SvgText,
} from 'react-native-svg';
import {
  GOVERNORATES,
  DAMS,
  LAKES,
  MARSHES,
  RIVERS,
  VIEWBOX,
  riskColor,
  riskFill,
} from '../data/iraqMap';
import WeatherOverlay from './WeatherOverlay';

// Rendering layers (front-to-back is opposite of draw order):
//   1. Background gradient
//   2. Governorate polygons — sole tap targets for governorates
//   3. Marshes / lakes — their own tap targets
//   4. Rivers — pointer-transparent so they never block polygon taps
//   5. Dams — small tap targets
//   6. Decoration (dots, labels) — pointer-transparent, kept small so a
//      decoration of one gov never visually crosses into another
// No halos at all — selected state is shown via a thicker, coloured polygon
// stroke. This keeps tap detection clean for every gov regardless of selection.
function IraqMapImpl({
  width = 360,
  height = 440,
  onSelect,
  layers = { rivers: true, dams: true, lakes: true, marshes: true, quality: false, risk: true },
  selectedId,
  showLabels = true,
  // Optional map of gov id → risk level. When passed, overrides each gov's
  // baseline risk for visualization (used by the simulation screen).
  riskOverride,
  // Map of gov id → backend weather snapshot. When supplied, animated weather
  // effects render at each governorate centroid (rain, storm, snow, etc.).
  weatherById,
  showWeatherTemps = false,
}) {
  const select = (payload) => onSelect && onSelect(payload);
  const effectiveRisk = (g) => (riskOverride && riskOverride[g.id]) || g.risk;

  return (
    <Svg width={width} height={height} viewBox={`0 0 ${VIEWBOX.w} ${VIEWBOX.h}`}>
      <Defs>
        <LinearGradient id="iraqBg" x1="0" y1="0" x2="0" y2="1">
          <Stop offset="0%" stopColor="#F0F7FF" />
          <Stop offset="100%" stopColor="#E0F2FE" />
        </LinearGradient>
        <Pattern id="marshPat" width="6" height="6" patternUnits="userSpaceOnUse">
          <Circle cx="3" cy="3" r="1" fill="#06B6D4" opacity="0.45" />
        </Pattern>
      </Defs>

      <Rect width={VIEWBOX.w} height={VIEWBOX.h} fill="url(#iraqBg)" />

      {/* Polygons — the tap target for each governorate */}
      {GOVERNORATES.map((g) => {
        const isSelected = selectedId === g.id;
        const risk = effectiveRisk(g);
        const fill = layers.risk ? riskFill(risk) : '#F8FAFC';
        const stroke = isSelected ? riskColor(risk) : '#94A3B8';
        return (
          <Path
            key={g.id}
            d={g.path}
            fill={fill}
            stroke={stroke}
            strokeWidth={isSelected ? 2.2 : 0.7}
            strokeLinejoin="round"
            onPress={() => select({ type: 'gov', ...g })}
          />
        );
      })}

      {/* Marshes */}
      {layers.marshes &&
        MARSHES.map((m) => (
          <Ellipse
            key={m.id}
            cx={m.x}
            cy={m.y}
            rx={m.rx}
            ry={m.ry}
            fill="url(#marshPat)"
            stroke="#06B6D4"
            strokeOpacity={0.45}
            strokeWidth={0.8}
            onPress={() => select({ type: 'marsh', ...m })}
          />
        ))}

      {/* Lakes */}
      {layers.lakes &&
        LAKES.map((l) => (
          <G key={l.id} onPress={() => select({ type: 'lake', ...l })}>
            <Circle cx={l.x} cy={l.y} r={l.r} fill="#06B6D4" opacity={0.55} />
            <Circle
              cx={l.x}
              cy={l.y}
              r={l.r}
              fill="none"
              stroke="#0E63C7"
              strokeOpacity={0.55}
              strokeWidth={0.6}
            />
          </G>
        ))}

      {/* Rivers — pointer-transparent */}
      {layers.rivers && (
        <G pointerEvents="none">
          {RIVERS.map((r) => (
            <G key={r.id}>
              <Path
                d={r.path}
                fill="none"
                stroke="#2563EB"
                strokeWidth={r.type === 'main_river' ? 2.4 : 2}
                strokeLinecap="round"
                strokeLinejoin="round"
                opacity={0.85}
              />
              <Path
                d={r.path}
                fill="none"
                stroke="#06B6D4"
                strokeWidth={r.type === 'main_river' ? 1.2 : 1}
                strokeLinecap="round"
                strokeLinejoin="round"
                strokeDasharray="5 4"
                opacity={0.8}
              />
            </G>
          ))}
        </G>
      )}

      {/* Dams */}
      {layers.dams &&
        DAMS.map((d) => (
          <Rect
            key={d.id}
            x={d.x - 4.5}
            y={d.y - 4.5}
            width={9}
            height={9}
            rx={2}
            fill="#7C3AED"
            stroke="white"
            strokeWidth={1.2}
            onPress={() => select({ type: 'dam', ...d })}
          />
        ))}

      {/* Decoration — pointer-transparent. Kept small so nothing crosses
          a polygon boundary. */}
      <G pointerEvents="none">
        {GOVERNORATES.map((g) => {
          const isSelected = selectedId === g.id;
          const risk = effectiveRisk(g);
          return (
            <G key={g.id}>
              <Circle
                cx={g.cx}
                cy={g.cy}
                r={isSelected ? 4 : 2.6}
                fill={riskColor(risk)}
                stroke="white"
                strokeWidth={1.1}
              />
              {showLabels && (
                <SvgText
                  x={g.cx}
                  y={g.cy - 6}
                  textAnchor="middle"
                  fontFamily="IBMPlexSansArabic_600SemiBold"
                  fontSize={isSelected ? 9 : 8}
                  fill="#0F172A"
                >
                  {g.name}
                </SvgText>
              )}
            </G>
          );
        })}
      </G>

      {/* Animated weather overlay — sits above polygons but below compass labels */}
      <WeatherOverlay
        governorates={GOVERNORATES}
        weatherById={weatherById}
        showTemp={showWeatherTemps}
      />

      {/* Compass + neighbor labels */}
      <G pointerEvents="none">
        <G x={VIEWBOX.w - 24} y={18}>
          <Circle r={11} fill="white" stroke="#E2E8F0" />
          <SvgText textAnchor="middle" y={3} fontFamily="Inter_700Bold" fontSize={9} fill="#0F172A">
            N
          </SvgText>
        </G>
        <SvgText
          x={VIEWBOX.w / 2}
          y={12}
          textAnchor="middle"
          fontFamily="IBMPlexSansArabic_500Medium"
          fontSize={9}
          fill="#475569"
        >
          ↓ تركيا
        </SvgText>
        <SvgText
          x={VIEWBOX.w - 24}
          y={VIEWBOX.h / 2}
          textAnchor="middle"
          fontFamily="IBMPlexSansArabic_500Medium"
          fontSize={9}
          fill="#475569"
        >
          إيران
        </SvgText>
        <SvgText
          x={20}
          y={VIEWBOX.h / 3}
          textAnchor="middle"
          fontFamily="IBMPlexSansArabic_500Medium"
          fontSize={9}
          fill="#475569"
        >
          سوريا
        </SvgText>
      </G>
    </Svg>
  );
}

// Shallow-compare layers + content-compare riskOverride + weatherById.
// SimulationScreen rebuilds `riskOverride` on every slider tick, but its
// content rarely changes — only when a gov crosses a threshold. Without this
// memo, the full SVG (18 polygons + rivers + dams + lakes + weather) re-
// renders 60×/sec during a drag, which is the main source of glitchiness.
function shallowEqMap(a, b) {
  if (a === b) return true;
  if (!a || !b) return a === b;
  const ka = Object.keys(a);
  if (ka.length !== Object.keys(b).length) return false;
  for (const k of ka) if (a[k] !== b[k]) return false;
  return true;
}

function shallowEqLayers(a, b) {
  if (a === b) return true;
  if (!a || !b) return a === b;
  for (const k of ['rivers', 'dams', 'lakes', 'marshes', 'risk', 'quality']) {
    if (a[k] !== b[k]) return false;
  }
  return true;
}

function arePropsEqual(prev, next) {
  return (
    prev.width === next.width &&
    prev.height === next.height &&
    prev.onSelect === next.onSelect &&
    prev.selectedId === next.selectedId &&
    prev.showLabels === next.showLabels &&
    prev.showWeatherTemps === next.showWeatherTemps &&
    shallowEqLayers(prev.layers, next.layers) &&
    shallowEqMap(prev.riskOverride, next.riskOverride) &&
    shallowEqMap(prev.weatherById, next.weatherById)
  );
}

const IraqMap = React.memo(IraqMapImpl, arePropsEqual);
export default IraqMap;
