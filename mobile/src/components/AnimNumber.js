import React from 'react';
import { Text } from 'react-native';
import { fonts } from '../theme';

// Animated number — eases toward `value` whenever it changes.
export default function AnimNumber({ value, decimals = 0, duration = 600, style }) {
  const [display, setDisplay] = React.useState(value);
  const fromRef = React.useRef(value);

  React.useEffect(() => {
    const from = fromRef.current;
    const to = value;
    if (from === to) {
      setDisplay(to);
      return;
    }
    const start = Date.now();
    let raf;
    const step = () => {
      const p = Math.min(1, (Date.now() - start) / duration);
      const eased = 1 - Math.pow(1 - p, 3);
      setDisplay(from + (to - from) * eased);
      if (p < 1) raf = requestAnimationFrame(step);
      else fromRef.current = to;
    };
    raf = requestAnimationFrame(step);
    return () => cancelAnimationFrame(raf);
  }, [value, duration]);

  return (
    <Text style={[{ fontFamily: fonts.numSemi }, style]}>
      {display.toFixed(decimals)}
    </Text>
  );
}
