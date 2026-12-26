"""Entity registry — load entities from data files and an optional overlay file.

The registry is the single source of truth for what governorates, rivers,
dams, lakes, and marshes exist. The normalizer (see normalizer.py) uses this
to resolve free-text mentions to canonical ids.
"""
import json
import logging
import threading
from pathlib import Path
from typing import Any, Optional

from config import BASE_DIR
from services.data_loader import data_loader

logger = logging.getLogger(__name__)

ENTITIES_OVERRIDE_PATH = BASE_DIR / "config" / "ai" / "entities.json"


class EntityRegistry:
    """In-memory entity index built from data files + overlay JSON."""

    _instance = None

    def __new__(cls):
        if cls._instance is None:
            inst = super().__new__(cls)
            inst._lock = threading.Lock()
            inst._loaded = False
            inst._entities: dict[str, dict[str, Any]] = {}  # (type, id) -> entity
            inst._by_type: dict[str, dict[str, dict[str, Any]]] = {}
            cls._instance = inst
        return cls._instance

    # ----- loading -----

    def load(self) -> None:
        with self._lock:
            if self._loaded:
                return
            data_loader.load_all()
            self._entities = {}
            self._by_type = {}

            for gid, gov in data_loader.governorates_by_id.items():
                self._add(
                    "governorate",
                    gid,
                    display_name=gov.get("name_en"),
                    aliases=self._dedup([gov.get("name_en"), gov.get("name_ar"), gid]),
                    metadata={
                        "name_ar": gov.get("name_ar"),
                        "region": gov.get("upstream_downstream"),
                        "main_water_sources": gov.get("main_water_sources"),
                    },
                )

            for rid, river in data_loader.rivers_by_id.items():
                self._add(
                    "river",
                    rid,
                    display_name=river.get("name_en") or rid.title(),
                    aliases=self._dedup([river.get("name_en"), river.get("name_ar"), rid]),
                    metadata={"name_ar": river.get("name_ar")},
                )

            for did, dam in data_loader.dams_by_id.items():
                self._add(
                    "dam",
                    did,
                    display_name=dam.get("name_en"),
                    aliases=self._dedup([dam.get("name_en"), dam.get("name_ar"), did]),
                    metadata={"name_ar": dam.get("name_ar"), "river": dam.get("river")},
                )

            for lid, lake in data_loader.lakes_by_id.items():
                self._add(
                    "lake",
                    lid,
                    display_name=lake.get("name_en") or lid.title(),
                    aliases=self._dedup([lake.get("name_en"), lake.get("name_ar"), lid]),
                    metadata={"name_ar": lake.get("name_ar")},
                )

            for mid, marsh in data_loader.marshes_by_id.items():
                self._add(
                    "marsh",
                    mid,
                    display_name=marsh.get("name_en") or mid.title(),
                    aliases=self._dedup([marsh.get("name_en"), marsh.get("name_ar"), mid]),
                    metadata={"name_ar": marsh.get("name_ar")},
                )

            self._apply_overlay()
            self._loaded = True
            logger.info(
                "Entity registry loaded: %d governorates, %d rivers, %d dams, %d lakes, %d marshes",
                len(self._by_type.get("governorate", {})),
                len(self._by_type.get("river", {})),
                len(self._by_type.get("dam", {})),
                len(self._by_type.get("lake", {})),
                len(self._by_type.get("marsh", {})),
            )

    @staticmethod
    def _dedup(values: list[Any]) -> list[str]:
        seen: set[str] = set()
        out: list[str] = []
        for v in values:
            if not v:
                continue
            s = str(v).strip()
            if not s or s in seen:
                continue
            seen.add(s)
            out.append(s)
        return out

    def _add(
        self,
        type_: str,
        id_: str,
        *,
        display_name: Optional[str],
        aliases: list[str],
        metadata: Optional[dict[str, Any]] = None,
    ) -> None:
        key = (type_, id_)
        existing = self._entities.get(key)
        if existing is None:
            existing = {
                "id": id_,
                "type": type_,
                "display_name": display_name or id_,
                "aliases": [],
                "metadata": metadata or {},
            }
            self._entities[key] = existing
            self._by_type.setdefault(type_, {})[id_] = existing
        # Merge aliases (case-insensitive).
        seen_norm = {a.lower() for a in existing["aliases"]}
        for a in aliases:
            if a.lower() not in seen_norm:
                existing["aliases"].append(a)
                seen_norm.add(a.lower())
        if metadata:
            existing["metadata"] = {**(existing.get("metadata") or {}), **metadata}
        if display_name and not existing.get("display_name"):
            existing["display_name"] = display_name

    def _apply_overlay(self) -> None:
        if not ENTITIES_OVERRIDE_PATH.exists():
            return
        try:
            raw = json.loads(ENTITIES_OVERRIDE_PATH.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as e:
            logger.warning("Failed to read entities overlay: %s", e)
            return
        for entry in raw.get("entities", []):
            id_ = entry.get("id")
            type_ = entry.get("type")
            if not (id_ and type_):
                continue
            self._add(
                type_,
                id_,
                display_name=entry.get("display_name"),
                aliases=entry.get("aliases") or [],
                metadata=entry.get("metadata"),
            )

    # ----- public access -----

    def get(self, type_: str, id_: str) -> Optional[dict[str, Any]]:
        if not self._loaded:
            self.load()
        return self._by_type.get(type_, {}).get(id_)

    def list_by_type(self, type_: str) -> list[dict[str, Any]]:
        if not self._loaded:
            self.load()
        return list(self._by_type.get(type_, {}).values())

    def types(self) -> list[str]:
        if not self._loaded:
            self.load()
        return sorted(self._by_type.keys())

    def aliases_for(self, type_: str, id_: str) -> list[str]:
        ent = self.get(type_, id_)
        return list(ent.get("aliases") or []) if ent else []

    def all_entities(self) -> list[dict[str, Any]]:
        if not self._loaded:
            self.load()
        return list(self._entities.values())

    def summary_for_prompt(self, *, examples_per_type: int = 3) -> list[dict[str, Any]]:
        """Compact summary safe to embed in the classifier prompt."""
        out = []
        for type_ in self.types():
            entries = self.list_by_type(type_)
            sample = entries[:examples_per_type]
            out.append({
                "type": type_,
                "count": len(entries),
                "ids": [e["id"] for e in entries],
                "alias_examples": [
                    {"id": e["id"], "aliases": e["aliases"][:4]} for e in sample
                ],
            })
        return out


entity_registry = EntityRegistry()
