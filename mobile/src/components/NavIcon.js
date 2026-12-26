import React from 'react';
import Svg, { Path, Circle, Rect } from 'react-native-svg';

// 1:1 port of the SVG icon library from components.jsx
export default function NavIcon({ name, size = 22, color = '#0F172A' }) {
  const s = {
    width: size,
    height: size,
    viewBox: '0 0 24 24',
  };
  const p = {
    fill: 'none',
    stroke: color,
    strokeWidth: 1.8,
    strokeLinecap: 'round',
    strokeLinejoin: 'round',
  };
  switch (name) {
    case 'home':
      return (
        <Svg {...s}>
          <Path {...p} d="M3 11l9-7 9 7v9a2 2 0 0 1-2 2h-4v-7H9v7H5a2 2 0 0 1-2-2v-9z" />
        </Svg>
      );
    case 'map':
      return (
        <Svg {...s}>
          <Path {...p} d="M9 4 3 6v14l6-2 6 2 6-2V4l-6 2-6-2zM9 4v14M15 6v14" />
        </Svg>
      );
    case 'sim':
      return (
        <Svg {...s}>
          <Path {...p} d="M5 12h2l2-7 4 14 2-7h4" />
        </Svg>
      );
    case 'chat':
      return (
        <Svg {...s}>
          <Path {...p} d="M21 12a8 8 0 1 1-3.5-6.6L21 4l-1 3.6A8 8 0 0 1 21 12z" />
          <Circle cx="9" cy="12" r="0.8" fill={color} />
          <Circle cx="12.5" cy="12" r="0.8" fill={color} />
          <Circle cx="16" cy="12" r="0.8" fill={color} />
        </Svg>
      );
    case 'chart':
      return (
        <Svg {...s}>
          <Path {...p} d="M3 20h18M5 16l4-6 4 3 6-9" />
        </Svg>
      );
    case 'bell':
      return (
        <Svg {...s}>
          <Path {...p} d="M18 16v-5a6 6 0 1 0-12 0v5l-2 2h16l-2-2zM10 20a2 2 0 1 0 4 0" />
        </Svg>
      );
    case 'search':
      return (
        <Svg {...s}>
          <Circle {...p} cx="11" cy="11" r="7" />
          <Path {...p} d="m20 20-3.5-3.5" />
        </Svg>
      );
    case 'menu':
      return (
        <Svg {...s}>
          <Path {...p} d="M4 6h16M4 12h16M4 18h16" />
        </Svg>
      );
    case 'back':
      return (
        <Svg {...s}>
          <Path {...p} d="M15 6l6 6-6 6M21 12H3" />
        </Svg>
      );
    case 'history':
      return (
        <Svg {...s}>
          <Path {...p} d="M3 12a9 9 0 1 0 3-6.7L3 8M3 3v5h5M12 7v5l3 2" />
        </Svg>
      );
    case 'mic':
      return (
        <Svg {...s}>
          <Rect {...p} x="9" y="3" width="6" height="12" rx="3" />
          <Path {...p} d="M5 11a7 7 0 0 0 14 0M12 18v3" />
        </Svg>
      );
    case 'close':
      return (
        <Svg {...s}>
          <Path {...p} d="M6 6l12 12M18 6l-12 12" />
        </Svg>
      );
    case 'sparkle':
      return (
        <Svg {...s}>
          <Path {...p} d="M12 3v4M12 17v4M3 12h4M17 12h4M6 6l2.5 2.5M15.5 15.5L18 18M6 18l2.5-2.5M15.5 8.5 18 6" />
        </Svg>
      );
    case 'drop':
      return (
        <Svg {...s}>
          <Path {...p} d="M12 3s-7 8-7 13a7 7 0 0 0 14 0c0-5-7-13-7-13z" />
        </Svg>
      );
    case 'dam':
      return (
        <Svg {...s}>
          <Path {...p} d="M3 18V6h2v12M19 18V6h2v12M7 6c2 2 8 2 10 0M7 11c2 2 8 2 10 0M7 16c2 2 8 2 10 0" />
        </Svg>
      );
    case 'layers':
      return (
        <Svg {...s}>
          <Path {...p} d="m12 3-9 5 9 5 9-5-9-5zM3 13l9 5 9-5M3 18l9 5 9-5" />
        </Svg>
      );
    case 'filter':
      return (
        <Svg {...s}>
          <Path {...p} d="M3 5h18l-7 9v5l-4 2v-7L3 5z" />
        </Svg>
      );
    case 'send':
      return (
        <Svg {...s}>
          <Path {...p} d="M22 2 11 13M22 2 15 22l-4-9-9-4 20-7z" />
        </Svg>
      );
    case 'check':
      return (
        <Svg {...s}>
          <Path {...p} d="m4 12 5 5 11-12" />
        </Svg>
      );
    case 'plus':
      return (
        <Svg {...s}>
          <Path {...p} d="M12 5v14M5 12h14" />
        </Svg>
      );
    case 'play':
      return (
        <Svg {...s}>
          <Path d="M7 4v16l13-8z" fill={color} />
        </Svg>
      );
    case 'refresh':
      return (
        <Svg {...s}>
          <Path {...p} d="M3 12a9 9 0 0 1 15-6.7L21 8M21 3v5h-5M21 12a9 9 0 0 1-15 6.7L3 16M3 21v-5h5" />
        </Svg>
      );
    case 'info':
      return (
        <Svg {...s}>
          <Circle {...p} cx="12" cy="12" r="9" />
          <Path {...p} d="M12 8v.01M11 12h1v5h1" />
        </Svg>
      );
    case 'shield':
      return (
        <Svg {...s}>
          <Path {...p} d="M12 3 4 6v6c0 5 3.5 8.5 8 9 4.5-.5 8-4 8-9V6l-8-3z" />
        </Svg>
      );
    case 'alert':
      return (
        <Svg {...s}>
          <Path {...p} d="M12 3 2 21h20L12 3zM12 10v5M12 18v.01" />
        </Svg>
      );
    case 'wave':
      return (
        <Svg {...s}>
          <Path {...p} d="M2 8c2.5 0 2.5 3 5 3s2.5-3 5-3 2.5 3 5 3 2.5-3 5-3M2 14c2.5 0 2.5 3 5 3s2.5-3 5-3 2.5 3 5 3 2.5-3 5-3" />
        </Svg>
      );
    case 'pin':
      return (
        <Svg {...s}>
          <Path {...p} d="M12 22s7-7 7-12a7 7 0 1 0-14 0c0 5 7 12 7 12z" />
          <Circle {...p} cx="12" cy="10" r="2.5" />
        </Svg>
      );
    default:
      return null;
  }
}
