"""Per-session conversation memory with disk persistence.

Each session keeps the last N turns and an `active_entity` so follow-up
questions like "ماذا عن الجودة؟" can be resolved to the previous subject.
"""
import json
import logging
import threading
import time
import uuid
from typing import Any, Optional

from config import DATA_DIR

logger = logging.getLogger(__name__)

SESSIONS_PATH = DATA_DIR / "expert_sessions.json"
MAX_TURNS = 20


class SessionStore:
    _instance = None

    def __new__(cls):
        if cls._instance is None:
            inst = super().__new__(cls)
            inst._lock = threading.Lock()
            inst._sessions: dict[str, dict[str, Any]] = {}
            inst._loaded = False
            cls._instance = inst
        return cls._instance

    def _ensure_loaded(self) -> None:
        if self._loaded:
            return
        with self._lock:
            if self._loaded:
                return
            if SESSIONS_PATH.exists():
                try:
                    self._sessions = json.loads(SESSIONS_PATH.read_text(encoding="utf-8"))
                except (json.JSONDecodeError, OSError) as e:
                    logger.warning("Could not load expert sessions: %s", e)
                    self._sessions = {}
            self._loaded = True

    def _flush(self) -> None:
        try:
            SESSIONS_PATH.write_text(
                json.dumps(self._sessions, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
        except OSError as e:
            logger.error("Could not write expert sessions: %s", e)

    def get_or_create(self, session_id: Optional[str]) -> dict[str, Any]:
        self._ensure_loaded()
        with self._lock:
            if session_id and session_id in self._sessions:
                return self._sessions[session_id]
            sid = session_id or uuid.uuid4().hex[:16]
            session = {
                "id": sid,
                "created_at": time.time(),
                "updated_at": time.time(),
                "turns": [],
                "active_entity": None,
            }
            self._sessions[sid] = session
            return session

    def append_turn(
        self,
        session_id: str,
        user_text: str,
        intent: str,
        entities: dict[str, list[str]],
        response: dict[str, Any],
    ) -> dict[str, Any]:
        self._ensure_loaded()
        with self._lock:
            session = self._sessions.get(session_id)
            if not session:
                return {}
            turn = {
                "id": uuid.uuid4().hex[:12],
                "ts": time.time(),
                "user_text": user_text,
                "intent": intent,
                "entities": entities,
                "response": response,
            }
            session["turns"].append(turn)
            session["turns"] = session["turns"][-MAX_TURNS:]
            session["updated_at"] = time.time()
            # Track active entity for follow-up resolution.
            for kind in ("governorate", "dam", "river"):
                ids = entities.get(kind) or []
                if ids:
                    session["active_entity"] = {"kind": kind, "id": ids[0]}
                    break
            self._flush()
            return turn

    def list(self) -> list[dict[str, Any]]:
        self._ensure_loaded()
        with self._lock:
            return sorted(self._sessions.values(), key=lambda s: -s["updated_at"])

    def get(self, session_id: str) -> Optional[dict[str, Any]]:
        self._ensure_loaded()
        with self._lock:
            return self._sessions.get(session_id)

    def delete(self, session_id: str) -> bool:
        self._ensure_loaded()
        with self._lock:
            existed = session_id in self._sessions
            self._sessions.pop(session_id, None)
            if existed:
                self._flush()
            return existed


session_store = SessionStore()
