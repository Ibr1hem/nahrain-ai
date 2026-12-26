"""WeatherAPI.com integration with per-governorate caching.

Fetches `current.json` for each governorate's centroid in parallel, caches the
response for `WEATHER_CACHE_TTL_SECONDS`, and normalises the payload into a
compact shape the mobile map can render.
"""
import asyncio
import logging
import time
from typing import Any, Optional

import httpx

from config import (
    WEATHER_API_BASE,
    WEATHER_API_KEY,
    WEATHER_CACHE_TTL_SECONDS,
    RAINFALL_REFERENCE_MM_PER_DAY,
)
from services.data_loader import data_loader

logger = logging.getLogger(__name__)


# Mapping WeatherAPI condition codes / text into a small UI vocabulary the
# map overlay knows how to animate.
def classify_condition(code: int, is_day: int, precip_mm: float, wind_kph: float) -> str:
    # Storm / thunder family (200–399).
    if 1087 <= code <= 1117 or 1273 <= code <= 1282:
        return "storm"
    # Snow / sleet (1066, 1114–1117, 1210–1237, 1255–1264).
    if code in (1066, 1114, 1117) or 1210 <= code <= 1237 or 1255 <= code <= 1264:
        return "snow"
    # Rain / drizzle.
    if 1063 <= code <= 1201 or 1240 <= code <= 1252:
        return "rain"
    # Fog / mist.
    if code in (1030, 1135, 1147):
        return "fog"
    # High wind even when clear.
    if wind_kph >= 40:
        return "wind"
    # Cloud cover.
    if code in (1003, 1006, 1009):
        return "cloud"
    # Sunny / clear.
    return "sun" if is_day else "clear"


def intensity_from_precip(precip_mm: float) -> str:
    if precip_mm >= 7.5:
        return "heavy"
    if precip_mm >= 2.5:
        return "moderate"
    if precip_mm > 0.1:
        return "light"
    return "none"


def _safe_error(e: Exception) -> str:
    """Describe a failed request without its URL, which contains the API key."""
    if isinstance(e, httpx.HTTPStatusError):
        return f"weather provider returned HTTP {e.response.status_code}"
    return f"weather request failed ({type(e).__name__})"


NOT_CONFIGURED = "WEATHER_API_KEY is not set"


class WeatherService:
    """Singleton wrapper that talks to WeatherAPI.com with TTL caching."""

    _instance = None

    def __new__(cls):
        if cls._instance is None:
            inst = super().__new__(cls)
            inst._cache: dict[str, tuple[float, dict[str, Any]]] = {}
            inst._last_full_fetch: float = 0.0
            inst._last_full_payload: Optional[dict[str, Any]] = None
            cls._instance = inst
        return cls._instance

    def _cache_get(self, key: str) -> Optional[dict[str, Any]]:
        entry = self._cache.get(key)
        if entry is None:
            return None
        expires, value = entry
        if time.time() > expires:
            self._cache.pop(key, None)
            return None
        return value

    def _cache_set(self, key: str, value: dict[str, Any]) -> None:
        self._cache[key] = (time.time() + WEATHER_CACHE_TTL_SECONDS, value)

    async def _fetch_current(
        self, client: httpx.AsyncClient, gov_id: str, lat: float, lng: float
    ) -> dict[str, Any]:
        cached = self._cache_get(f"current:{gov_id}")
        if cached:
            return cached
        if not WEATHER_API_KEY:
            return {"governorate_id": gov_id, "error": NOT_CONFIGURED, "available": False}
        try:
            r = await client.get(
                f"{WEATHER_API_BASE}/current.json",
                params={"key": WEATHER_API_KEY, "q": f"{lat},{lng}"},
                timeout=8.0,
            )
            r.raise_for_status()
            data = r.json()
        except (httpx.HTTPError, ValueError) as e:
            logger.warning("Weather fetch failed for %s: %s", gov_id, _safe_error(e))
            return {"governorate_id": gov_id, "error": _safe_error(e), "available": False}

        cur = data.get("current", {}) or {}
        condition = cur.get("condition", {}) or {}
        code = int(condition.get("code", 0))
        is_day = int(cur.get("is_day", 1))
        precip_mm = float(cur.get("precip_mm", 0.0))
        wind_kph = float(cur.get("wind_kph", 0.0))

        normalised = {
            "governorate_id": gov_id,
            "available": True,
            "temp_c": float(cur.get("temp_c", 0.0)),
            "feels_like_c": float(cur.get("feelslike_c", 0.0)),
            "humidity": int(cur.get("humidity", 0)),
            "precip_mm": precip_mm,
            "wind_kph": wind_kph,
            "wind_dir": cur.get("wind_dir", ""),
            "cloud_pct": int(cur.get("cloud", 0)),
            "uv": float(cur.get("uv", 0.0)),
            "is_day": bool(is_day),
            "condition_code": code,
            "condition_text": condition.get("text", ""),
            "icon_url": ("https:" + condition.get("icon", "")) if condition.get("icon") else None,
            "category": classify_condition(code, is_day, precip_mm, wind_kph),
            "intensity": intensity_from_precip(precip_mm),
            "lat": lat,
            "lng": lng,
            "fetched_at": time.time(),
        }
        self._cache_set(f"current:{gov_id}", normalised)
        return normalised

    async def fetch_all(self) -> dict[str, Any]:
        """Fetch current weather for every governorate. Hits the cache when fresh."""
        # Re-use the last full payload if it's still inside the TTL window.
        if (
            self._last_full_payload is not None
            and (time.time() - self._last_full_fetch) < WEATHER_CACHE_TTL_SECONDS
        ):
            return self._last_full_payload

        govs = data_loader.governorates_by_id
        async with httpx.AsyncClient(headers={"User-Agent": "NahrainAI/1.0"}) as client:
            tasks = [
                self._fetch_current(client, gid, g["centroid"]["lat"], g["centroid"]["lng"])
                for gid, g in govs.items()
            ]
            results = await asyncio.gather(*tasks, return_exceptions=False)

        by_id = {r["governorate_id"]: r for r in results}
        summary = _summarise(results)
        payload = {
            "fetched_at": time.time(),
            "summary": summary,
            "by_governorate": by_id,
        }
        self._last_full_payload = payload
        self._last_full_fetch = time.time()
        return payload

    async def fetch_governorate(self, gov_id: str) -> Optional[dict[str, Any]]:
        gov = data_loader.get_governorate(gov_id)
        if gov is None:
            return None
        async with httpx.AsyncClient(headers={"User-Agent": "NahrainAI/1.0"}) as client:
            return await self._fetch_current(
                client, gov_id, gov["centroid"]["lat"], gov["centroid"]["lng"]
            )

    async def fetch_forecast(self, gov_id: str, days: int = 3) -> Optional[dict[str, Any]]:
        gov = data_loader.get_governorate(gov_id)
        if gov is None:
            return None
        days = max(1, min(7, days))
        cache_key = f"forecast:{gov_id}:{days}"
        cached = self._cache_get(cache_key)
        if cached:
            return cached
        if not WEATHER_API_KEY:
            return {"governorate_id": gov_id, "error": NOT_CONFIGURED, "available": False}
        lat = gov["centroid"]["lat"]
        lng = gov["centroid"]["lng"]
        async with httpx.AsyncClient(headers={"User-Agent": "NahrainAI/1.0"}) as client:
            try:
                r = await client.get(
                    f"{WEATHER_API_BASE}/forecast.json",
                    params={
                        "key": WEATHER_API_KEY,
                        "q": f"{lat},{lng}",
                        "days": days,
                        "aqi": "no",
                        "alerts": "yes",
                    },
                    timeout=10.0,
                )
                r.raise_for_status()
                data = r.json()
            except (httpx.HTTPError, ValueError) as e:
                logger.warning("Forecast fetch failed for %s: %s", gov_id, _safe_error(e))
                return {"governorate_id": gov_id, "error": _safe_error(e), "available": False}

        forecast_days = []
        for day in (data.get("forecast", {}) or {}).get("forecastday", []):
            d = day.get("day", {}) or {}
            forecast_days.append(
                {
                    "date": day.get("date"),
                    "max_temp_c": d.get("maxtemp_c"),
                    "min_temp_c": d.get("mintemp_c"),
                    "total_precip_mm": d.get("totalprecip_mm"),
                    "avg_humidity": d.get("avghumidity"),
                    "max_wind_kph": d.get("maxwind_kph"),
                    "condition_text": (d.get("condition") or {}).get("text"),
                    "chance_of_rain": d.get("daily_chance_of_rain"),
                    "chance_of_snow": d.get("daily_chance_of_snow"),
                }
            )

        normalised = {
            "governorate_id": gov_id,
            "available": True,
            "days": forecast_days,
            "alerts": (data.get("alerts") or {}).get("alert", []),
        }
        self._cache_set(cache_key, normalised)
        return normalised


def _summarise(results: list[dict[str, Any]]) -> dict[str, Any]:
    available = [r for r in results if r.get("available")]
    if not available:
        return {"available": 0, "national_rainfall_change_pct": 0.0}
    n = len(available)
    avg_temp = sum(r["temp_c"] for r in available) / n
    avg_precip = sum(r["precip_mm"] for r in available) / n
    max_wind = max(r["wind_kph"] for r in available)
    counts: dict[str, int] = {}
    for r in available:
        counts[r["category"]] = counts.get(r["category"], 0) + 1

    # Translate average precip (mm/h) into a daily mm estimate (* 24) then into
    # a % deviation from the dry-Iraq baseline.
    daily_estimate_mm = avg_precip * 24
    rainfall_change_pct = (
        (daily_estimate_mm - RAINFALL_REFERENCE_MM_PER_DAY)
        / max(0.5, RAINFALL_REFERENCE_MM_PER_DAY)
        * 100
    )
    rainfall_change_pct = max(-60.0, min(30.0, rainfall_change_pct))

    return {
        "available": n,
        "avg_temp_c": round(avg_temp, 1),
        "avg_precip_mm_hr": round(avg_precip, 2),
        "max_wind_kph": round(max_wind, 1),
        "category_counts": counts,
        "national_rainfall_change_pct": round(rainfall_change_pct, 1),
    }


def rainfall_change_pct_for_gov(gov_state: dict[str, Any]) -> float:
    """Convert a per-governorate weather snapshot into the simulator's
    `rainfall_change` parameter (% deviation from climatology, clamped)."""
    if not gov_state.get("available"):
        return 0.0
    precip = float(gov_state.get("precip_mm", 0.0)) * 24.0
    delta = (precip - RAINFALL_REFERENCE_MM_PER_DAY) / max(
        0.5, RAINFALL_REFERENCE_MM_PER_DAY
    ) * 100.0
    return max(-60.0, min(30.0, delta))


weather_service = WeatherService()
