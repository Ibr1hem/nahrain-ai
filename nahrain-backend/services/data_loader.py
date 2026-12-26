"""Load all JSON data files at startup into memory."""
import json
import logging
from typing import Any, Optional
from config import DATA_DIR

logger = logging.getLogger(__name__)


class DataLoader:
    """Singleton in-memory store for all reference data."""

    _instance = None

    def __new__(cls):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
            cls._instance._loaded = False
        return cls._instance

    def load_all(self) -> None:
        if self._loaded:
            return
        logger.info("Loading data files...")

        self.dams_raw = self._load("dams.json")
        self.rivers_raw = self._load("rivers.json")
        self.governorates_raw = self._load("governorates.json")
        self.lakes_raw = self._load("lakes_and_marshes.json")
        self.water_sources_raw = self._load("water_sources.json")
        self.geojson_raw = self._load("iraq_governorates_full.geojson")

        # Build lookup indexes
        self.dams_by_id = {d["id"]: d for d in self.dams_raw.get("dams", [])}
        self.rivers_by_id = {r["id"]: r for r in self.rivers_raw.get("rivers", [])}
        self.governorates_by_id = {
            g["id"]: g for g in self.governorates_raw.get("governorates", [])
        }
        self.lakes_by_id = {l["id"]: l for l in self.lakes_raw.get("lakes", [])}
        self.marshes_by_id = {m["id"]: m for m in self.lakes_raw.get("marshes", [])}

        self._loaded = True
        logger.info(
            "Loaded %d dams, %d rivers, %d governorates, %d lakes, %d marshes",
            len(self.dams_by_id),
            len(self.rivers_by_id),
            len(self.governorates_by_id),
            len(self.lakes_by_id),
            len(self.marshes_by_id),
        )

    def _load(self, filename: str) -> dict[str, Any]:
        path = DATA_DIR / filename
        if not path.exists():
            logger.warning("Data file missing: %s", path)
            return {}
        with path.open("r", encoding="utf-8") as f:
            return json.load(f)

    # Lookup helpers

    def get_dam(self, dam_id: str) -> Optional[dict[str, Any]]:
        return self.dams_by_id.get(dam_id)

    def get_river(self, river_id: str) -> Optional[dict[str, Any]]:
        return self.rivers_by_id.get(river_id)

    def get_governorate(self, gov_id: str) -> Optional[dict[str, Any]]:
        return self.governorates_by_id.get(gov_id)

    def get_lake(self, lake_id: str) -> Optional[dict[str, Any]]:
        return self.lakes_by_id.get(lake_id)

    def dams_by_river(self, river_id: str) -> list[dict[str, Any]]:
        target = river_id.lower()
        result = []
        for d in self.dams_by_id.values():
            river_field = (d.get("river") or "").lower()
            if river_field == target or target in river_field:
                result.append(d)
        return result

    def dams_by_governorate(self, gov_id: str) -> list[dict[str, Any]]:
        gov = self.get_governorate(gov_id)
        if not gov:
            return []
        ids = gov.get("dams_in_governorate", [])
        return [self.dams_by_id[i] for i in ids if i in self.dams_by_id]


data_loader = DataLoader()
