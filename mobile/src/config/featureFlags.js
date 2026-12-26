// Build-time feature flags. Read from Expo public env vars so they're
// inlined at bundle time. To override locally, set them before `expo start`:
//
//   EXPO_PUBLIC_USE_NEW_AI_CHAT=false expo start
//
// Note: Expo only inlines env vars prefixed with `EXPO_PUBLIC_`. Anything
// else is dropped from the JS bundle.

function readBool(name, defaultValue) {
  const raw =
    typeof process !== 'undefined' && process.env && process.env[name];
  if (raw === undefined || raw === null || raw === '') return defaultValue;
  const s = String(raw).trim().toLowerCase();
  if (s === 'false' || s === '0' || s === 'no' || s === 'off') return false;
  if (s === 'true' || s === '1' || s === 'yes' || s === 'on') return true;
  return defaultValue;
}

// Phase 6: route ExpertScreen at the new orchestrator endpoint.
// Default true; flip to false to roll back without redeploy.
export const USE_NEW_AI_CHAT = readBool('EXPO_PUBLIC_USE_NEW_AI_CHAT', true);

// When the new endpoint hard-fails, retry against the legacy /api/expert/* once.
// Off by default; enable in environments where the legacy router is still mounted.
export const ENABLE_LEGACY_FALLBACK = readBool(
  'EXPO_PUBLIC_ENABLE_LEGACY_FALLBACK',
  false
);

// Show the small "details" footer (Scenario/Live/Expert/Confidence chips)
// under assistant messages. Defaults on; off if you want a cleaner UI.
export const SHOW_META_FOOTER = readBool('EXPO_PUBLIC_SHOW_META_FOOTER', true);
