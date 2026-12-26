// Canonical Iraq map data module.
// Combines polygons (iraq.json) with rich water data (governorates.json) and projects
// dams, lakes, marshes and rivers into the shared SVG viewBox so everything aligns.
import polygonSrc from './iraq.json';
import govSrc from './governorates.json';
import damsSrc from './dams.json';
import lakesMarshesSrc from './lakes_and_marshes.json';
import riversSrc from './rivers.json';

export const VIEWBOX = { w: 360, h: 440 };

// --- Bounding box derived from every polygon point ---
let MIN_LAT = Infinity,
  MAX_LAT = -Infinity,
  MIN_LNG = Infinity,
  MAX_LNG = -Infinity;
for (const g of polygonSrc.governorates) {
  for (const poly of g.polygons) {
    for (const p of poly) {
      if (p.latitude < MIN_LAT) MIN_LAT = p.latitude;
      if (p.latitude > MAX_LAT) MAX_LAT = p.latitude;
      if (p.longitude < MIN_LNG) MIN_LNG = p.longitude;
      if (p.longitude > MAX_LNG) MAX_LNG = p.longitude;
    }
  }
}

const MID_LAT = (MIN_LAT + MAX_LAT) / 2;
const COS_MID = Math.cos((MID_LAT * Math.PI) / 180);

const SPAN_LNG = (MAX_LNG - MIN_LNG) * COS_MID;
const SPAN_LAT = MAX_LAT - MIN_LAT;
const PADDING = 14;
const FIT_W = VIEWBOX.w - PADDING * 2;
const FIT_H = VIEWBOX.h - PADDING * 2;
const SCALE = Math.min(FIT_W / SPAN_LNG, FIT_H / SPAN_LAT);

const PROJ_W = SPAN_LNG * SCALE;
const PROJ_H = SPAN_LAT * SCALE;
const OFFSET_X = (VIEWBOX.w - PROJ_W) / 2;
const OFFSET_Y = (VIEWBOX.h - PROJ_H) / 2;

// Project geographic (lat, lng) into SVG pixel space.
export function project(lat, lng) {
  const x = OFFSET_X + (lng - MIN_LNG) * COS_MID * SCALE;
  const y = OFFSET_Y + (MAX_LAT - lat) * SCALE;
  return [x, y];
}

// Convert 1 km on the ground to approximate SVG units (using mid-lat scale).
const KM_TO_SVG = SCALE / 111; // 1 deg lat ≈ 111 km

const STATUS_TO_RISK = { safe: 'safe', warning: 'medium', danger: 'high' };
const CRITICAL_IDS = new Set(['basra']);

// --- Governorates: merge polygons + rich water data ---
const govDataById = new Map(govSrc.governorates.map((g) => [g.id, g]));

function buildSubPath(poly) {
  let out = '';
  for (let i = 0; i < poly.length; i++) {
    const [x, y] = project(poly[i].latitude, poly[i].longitude);
    out += (i === 0 ? 'M' : 'L') + x.toFixed(1) + ',' + y.toFixed(1);
  }
  return out + 'Z';
}

export const GOVERNORATES = polygonSrc.governorates.map((g) => {
  const enriched = govDataById.get(g.id);
  const path = g.polygons.map(buildSubPath).join(' ');
  // Prefer the governorates.json centroid since it's curated; fall back to polygon centroid.
  const c = enriched?.centroid;
  const [cx, cy] = project(c ? c.lat : g.centroid.latitude, c ? c.lng : g.centroid.longitude);
  const status = enriched?.status || g.status || 'safe';
  const baseRisk = STATUS_TO_RISK[status] || 'safe';
  const risk = CRITICAL_IDS.has(g.id) ? 'critical' : baseRisk;

  // Normalise the fields screens consume. Keep keys that match the old shape
  // (supply_mcm_year, demand_mcm_year, deficit_mcm_year, water_quality_index)
  // so existing screens don't have to change.
  const data = enriched
    ? {
        population: enriched.population_estimate,
        region: enriched.region,
        main_water_sources: enriched.main_water_sources,
        upstream_downstream: enriched.upstream_downstream,
        dams_in_governorate: enriched.dams_in_governorate,
        demand_mcm_year: enriched.estimated_demand_mcm_year,
        supply_mcm_year: enriched.estimated_supply_mcm_year,
        deficit_mcm_year: enriched.estimated_deficit_mcm_year,
        water_quality_index: enriched.water_quality_index_0_100,
        salinity_risk: enriched.salinity_risk,
        main_risks: enriched.main_risks,
        sector_demand_percent: enriched.sector_demand_percent,
        status,
        days_to_risk: enriched.days_to_risk_estimated ?? null,
      }
    : g.data || {};

  return {
    id: g.id,
    name: enriched?.name_ar || g.name_ar,
    nameEn: enriched?.name_en || g.name_en,
    status,
    risk,
    cx,
    cy,
    path,
    data,
  };
});

// --- Dams ---
export const DAMS = damsSrc.dams.map((d) => {
  const [x, y] = project(d.coordinates.lat, d.coordinates.lng);
  return {
    id: d.id,
    name: d.name_ar,
    nameEn: d.name_en,
    river: d.river_ar,
    governorate: d.governorate_ar,
    capacityBcm: d.total_capacity_bcm,
    liveStorageBcm: d.live_storage_bcm,
    currentStorageBcm: d.current_storage_bcm_estimated,
    fill: d.fill_percentage_estimated ?? null,
    heightM: d.height_m,
    yearCompleted: d.year_completed,
    hydropowerMw: d.hydropower_mw,
    purpose: d.purpose,
    status: d.status,
    downstream: d.downstream_governorates,
    risks: d.known_risks,
    x,
    y,
  };
});

// --- Lakes ---
function lakeRadius(area) {
  // surface_area_km2 → SVG units (rough); fall back to a default if unknown.
  if (!area) return 6;
  const km = Math.sqrt(area / Math.PI);
  return Math.min(14, Math.max(4, km * KM_TO_SVG));
}

export const LAKES = lakesMarshesSrc.lakes.map((l) => {
  const [x, y] = project(l.coordinates.lat, l.coordinates.lng);
  return {
    id: l.id,
    name: l.name_ar,
    nameEn: l.name_en,
    type: l.type,
    governorates: l.governorates_ar || l.governorates,
    surfaceAreaKm2: l.surface_area_km2,
    capacityBcm: l.max_capacity_bcm,
    yearCompleted: l.year_completed,
    purpose: l.purpose,
    waterQuality: l.water_quality,
    x,
    y,
    r: lakeRadius(l.surface_area_km2),
  };
});

// --- Marshes ---
export const MARSHES = lakesMarshesSrc.marshes.map((m) => {
  const [x, y] = project(m.coordinates.lat, m.coordinates.lng);
  return {
    id: m.id,
    name: m.name_ar,
    nameEn: m.name_en,
    type: m.type,
    governorate: m.governorate_ar,
    fedBy: m.fed_by,
    status: m.status,
    unesco: m.unesco_world_heritage,
    x,
    y,
    rx: 16,
    ry: 9,
  };
});

// --- Rivers ---
// rivers.json only carries entry/mouth for the two main rivers, but the geometry
// is easy enough to approximate by routing through known cities. These city
// coordinates are real lat/lng; we project them the same way as everything else.
const RIVER_PATHS = {
  tigris: [
    [37.0667, 42.35], // Faysh Khabur entry
    [36.34, 43.13], // Mosul
    [35.4, 43.5], // Hawija area
    [34.59, 43.68], // Tikrit / Samarra
    [33.31, 44.36], // Baghdad
    [32.51, 45.83], // Kut
    [31.84, 47.15], // Amarah
    [31.0167, 47.4333], // Qurna confluence
  ],
  euphrates: [
    [34.3833, 41.0167], // Husaybah entry
    [34.13, 42.38], // Haditha
    [33.43, 43.31], // Ramadi
    [33.35, 43.78], // Fallujah
    [32.49, 44.42], // Hillah
    [31.32, 45.28], // Samawah
    [31.04, 46.27], // Nasiriyah
    [31.0167, 47.4333], // Qurna confluence
  ],
  shatt_al_arab: [
    [31.0167, 47.4333], // Qurna
    [30.51, 47.78], // Basra
    [29.97, 48.45], // Faw / Gulf
  ],
};

function buildRiverPath(points) {
  const projected = points.map(([lat, lng]) => project(lat, lng));
  // Quadratic smoothing — bend each segment slightly toward the midpoint of its neighbors.
  let d = `M${projected[0][0].toFixed(1)},${projected[0][1].toFixed(1)}`;
  for (let i = 1; i < projected.length; i++) {
    const [x, y] = projected[i];
    if (i < projected.length - 1) {
      const [nx, ny] = projected[i + 1];
      const mx = (x + nx) / 2;
      const my = (y + ny) / 2;
      d += ` Q${x.toFixed(1)},${y.toFixed(1)} ${mx.toFixed(1)},${my.toFixed(1)}`;
    } else {
      d += ` L${x.toFixed(1)},${y.toFixed(1)}`;
    }
  }
  return d;
}

export const RIVERS = riversSrc.rivers
  .filter((r) => RIVER_PATHS[r.id])
  .map((r) => ({
    id: r.id,
    name: r.name_ar,
    nameEn: r.name_en,
    type: r.type,
    lengthKm: r.length_in_iraq_km || r.total_length_km,
    annualFlowBcm: r.annual_flow_at_entry_bcm,
    path: buildRiverPath(RIVER_PATHS[r.id]),
  }));

// --- Colors ---
export function riskColor(r) {
  switch (r) {
    case 'safe':
    case 'low':
      return '#10B981';
    case 'medium':
      return '#F59E0B';
    case 'high':
      return '#EF4444';
    case 'critical':
      return '#B91C1C';
    default:
      return '#94A3B8';
  }
}

export function riskFill(r) {
  switch (r) {
    case 'safe':
      return 'rgba(16, 185, 129, 0.18)';
    case 'medium':
      return 'rgba(245, 158, 11, 0.20)';
    case 'high':
      return 'rgba(239, 68, 68, 0.22)';
    case 'critical':
      return 'rgba(185, 28, 28, 0.30)';
    default:
      return 'rgba(148, 163, 184, 0.15)';
  }
}

// Convenience: looking up a gov by id from anywhere.
export const GOV_BY_ID = new Map(GOVERNORATES.map((g) => [g.id, g]));
