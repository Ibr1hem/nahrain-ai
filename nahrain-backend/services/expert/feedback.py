"""Expert feedback / corrections store.

Two kinds of feedback:

  * `rating` — thumbs up/down on a specific turn (id is the response message id).
  * `correction` — free-text from a human expert that the system should weave
    into future answers for the same (intent, entity) signature.

Both persist to `data/expert_feedback.json`. The generator's `apply_corrections`
hook reads the corrections that match the current question's signature.
"""
import json
import logging
import threading
import time
import uuid
from typing import Any, Optional

from config import DATA_DIR

logger = logging.getLogger(__name__)

FEEDBACK_PATH = DATA_DIR / "expert_feedback.json"


def signature_for(intent: str, entities: dict[str, list[str]]) -> str:
    """Make a deterministic key for the (intent, primary entity) pair."""
    primary = ""
    for kind in ("dam", "governorate", "river", "country"):
        ids = entities.get(kind) or []
        if ids:
            primary = f"{kind}:{ids[0]}"
            break
    return f"{intent}|{primary}"


class FeedbackStore:
    _instance = None

    def __new__(cls):
        if cls._instance is None:
            inst = super().__new__(cls)
            inst._lock = threading.Lock()
            inst._ratings: list[dict[str, Any]] = []
            inst._corrections: list[dict[str, Any]] = []
            inst._loaded = False
            cls._instance = inst
        return cls._instance

    def _ensure_loaded(self) -> None:
        if self._loaded:
            return
        with self._lock:
            if self._loaded:
                return
            if FEEDBACK_PATH.exists():
                try:
                    data = json.loads(FEEDBACK_PATH.read_text(encoding="utf-8"))
                    self._ratings = data.get("ratings", [])
                    self._corrections = data.get("corrections", [])
                except (json.JSONDecodeError, OSError) as e:
                    logger.warning("Could not load expert feedback: %s", e)
            self._loaded = True

    def _flush(self) -> None:
        try:
            FEEDBACK_PATH.write_text(
                json.dumps(
                    {"ratings": self._ratings, "corrections": self._corrections},
                    ensure_ascii=False,
                    indent=2,
                ),
                encoding="utf-8",
            )
        except OSError as e:
            logger.error("Could not write expert feedback: %s", e)

    def add_rating(self, turn_id: str, value: str, author: Optional[str] = None) -> dict[str, Any]:
        """value is 'up' or 'down'."""
        self._ensure_loaded()
        entry = {
            "id": uuid.uuid4().hex[:10],
            "turn_id": turn_id,
            "value": value,
            "author": author,
            "ts": time.time(),
        }
        with self._lock:
            self._ratings.append(entry)
            self._flush()
        return entry

    def add_correction(
        self,
        turn_id: Optional[str],
        signature: str,
        correction: str,
        author: Optional[str] = None,
    ) -> dict[str, Any]:
        self._ensure_loaded()
        entry = {
            "id": uuid.uuid4().hex[:10],
            "turn_id": turn_id,
            "signature": signature,
            "correction": correction.strip(),
            "author": author or "خبير",
            "ts": time.time(),
            "uses": 0,
        }
        with self._lock:
            self._corrections.insert(0, entry)
            self._flush()
        return entry

    def corrections_for(self, intent: str, entities: dict[str, list[str]]) -> list[dict[str, Any]]:
        self._ensure_loaded()
        sig = signature_for(intent, entities)
        # Also match correction signatures that target the intent only
        # (when no entity was originally specified by the corrector).
        intent_only = f"{intent}|"
        out = []
        with self._lock:
            for c in self._corrections:
                if c["signature"] == sig or c["signature"] == intent_only:
                    out.append(c)
            # Bump uses counter.
            for c in out:
                c["uses"] = (c.get("uses") or 0) + 1
            if out:
                self._flush()
        return out

    def list_corrections(self) -> list[dict[str, Any]]:
        self._ensure_loaded()
        with self._lock:
            return list(self._corrections)

    def list_ratings(self) -> list[dict[str, Any]]:
        self._ensure_loaded()
        with self._lock:
            return list(self._ratings)

    def delete_correction(self, correction_id: str) -> bool:
        self._ensure_loaded()
        with self._lock:
            before = len(self._corrections)
            self._corrections = [c for c in self._corrections if c["id"] != correction_id]
            removed = len(self._corrections) != before
            if removed:
                self._flush()
            return removed


feedback_store = FeedbackStore()
