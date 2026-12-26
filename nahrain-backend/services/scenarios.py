"""File-backed scenario storage. Scenarios are user-saved slider snapshots.

Stored as a JSON list at `data/scenarios.json`. Each scenario carries an id, a
human name, the simulator params that produced it, and a timestamp. Lookups
and mutations go through an in-memory copy with a single-writer lock so
concurrent WebSocket clients can't corrupt the file.
"""
import json
import logging
import threading
import time
import uuid
from typing import Any, Optional

from config import DATA_DIR

logger = logging.getLogger(__name__)

SCENARIOS_PATH = DATA_DIR / "scenarios.json"


class ScenarioStore:
    _instance = None

    def __new__(cls):
        if cls._instance is None:
            inst = super().__new__(cls)
            inst._lock = threading.Lock()
            inst._scenarios: list[dict[str, Any]] = []
            inst._loaded = False
            cls._instance = inst
        return cls._instance

    def _load_if_needed(self) -> None:
        if self._loaded:
            return
        with self._lock:
            if self._loaded:
                return
            if SCENARIOS_PATH.exists():
                try:
                    raw = json.loads(SCENARIOS_PATH.read_text(encoding="utf-8"))
                    self._scenarios = raw.get("scenarios", []) if isinstance(raw, dict) else raw
                except (json.JSONDecodeError, OSError) as e:
                    logger.warning("Could not parse scenarios.json: %s", e)
                    self._scenarios = []
            else:
                self._scenarios = []
            self._loaded = True

    def _flush(self) -> None:
        try:
            SCENARIOS_PATH.write_text(
                json.dumps({"scenarios": self._scenarios}, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
        except OSError as e:
            logger.error("Failed to write scenarios.json: %s", e)

    def list(self) -> list[dict[str, Any]]:
        self._load_if_needed()
        with self._lock:
            return list(self._scenarios)

    def get(self, scenario_id: str) -> Optional[dict[str, Any]]:
        self._load_if_needed()
        with self._lock:
            return next((s for s in self._scenarios if s["id"] == scenario_id), None)

    def create(
        self,
        name: str,
        params: dict[str, Any],
        summary: Optional[dict[str, Any]] = None,
        consequences: Optional[dict[str, Any]] = None,
    ) -> dict[str, Any]:
        self._load_if_needed()
        scenario = {
            "id": uuid.uuid4().hex[:12],
            "name": name.strip() or "سيناريو",
            "params": params,
            "summary": summary or {},
            "consequences_headline": (
                (consequences or {}).get("headline_ar") if consequences else None
            ),
            "created_at": time.time(),
        }
        with self._lock:
            self._scenarios.insert(0, scenario)
            self._flush()
        return scenario

    def delete(self, scenario_id: str) -> bool:
        self._load_if_needed()
        with self._lock:
            before = len(self._scenarios)
            self._scenarios = [s for s in self._scenarios if s["id"] != scenario_id]
            removed = len(self._scenarios) != before
            if removed:
                self._flush()
            return removed


scenario_store = ScenarioStore()
