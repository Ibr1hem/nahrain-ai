"""SQLite-backed store for AI conversations, messages, and expert knowledge.

Single sqlite file at `data/ai.sqlite3`. Stdlib only — no new dependency.
All access is gated by a single thread-lock; fine for the current request volume.
"""
import json
import logging
import sqlite3
import threading
import time
import uuid
from typing import Any, Optional

from config import DATA_DIR

logger = logging.getLogger(__name__)

DB_PATH = DATA_DIR / "ai.sqlite3"

_SCHEMA = """
CREATE TABLE IF NOT EXISTS ai_conversations (
    id           TEXT PRIMARY KEY,
    title        TEXT,
    created_at   REAL NOT NULL,
    updated_at   REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS ai_messages (
    id              TEXT PRIMARY KEY,
    conversation_id TEXT NOT NULL REFERENCES ai_conversations(id) ON DELETE CASCADE,
    role            TEXT NOT NULL CHECK (role IN ('user', 'assistant', 'system')),
    content         TEXT NOT NULL,
    model           TEXT,
    fallback_used   INTEGER DEFAULT 0,
    latency_ms      REAL,
    classification  TEXT,
    tool_calls      TEXT,
    created_at      REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_messages_conv_created
    ON ai_messages(conversation_id, created_at);

CREATE TABLE IF NOT EXISTS ai_metrics (
    id                      TEXT PRIMARY KEY,
    conversation_id         TEXT,
    message_id              TEXT,
    request_at              REAL NOT NULL,
    intent                  TEXT,
    language                TEXT,
    classifier_source       TEXT,
    classifier_confidence   REAL,
    model                   TEXT,
    fallback_used           INTEGER DEFAULT 0,
    latency_ms              REAL,
    tool_count              INTEGER DEFAULT 0,
    simulation_count        INTEGER DEFAULT 0,
    prediction_count        INTEGER DEFAULT 0,
    is_scenario             INTEGER DEFAULT 0,
    live_data_used          INTEGER DEFAULT 0,
    expert_knowledge_used   INTEGER DEFAULT 0,
    rejected_count          INTEGER DEFAULT 0,
    error                   TEXT
);
CREATE INDEX IF NOT EXISTS idx_metrics_request_at ON ai_metrics(request_at);
CREATE INDEX IF NOT EXISTS idx_metrics_intent ON ai_metrics(intent);

CREATE TABLE IF NOT EXISTS expert_knowledge (
    id                       TEXT PRIMARY KEY,
    title                    TEXT,
    content                  TEXT NOT NULL,
    summary                  TEXT,
    tags                     TEXT,
    source_type              TEXT,
    expert_id                TEXT,
    related_river            TEXT,
    related_dam              TEXT,
    related_governorate      TEXT,
    related_topic            TEXT,
    status                   TEXT NOT NULL CHECK (status IN ('pending', 'approved', 'rejected')),
    confidence_level         REAL,
    created_at               REAL NOT NULL,
    updated_at               REAL NOT NULL,
    approved_by              TEXT,
    approved_at              REAL
);
CREATE INDEX IF NOT EXISTS idx_expert_status ON expert_knowledge(status);
CREATE INDEX IF NOT EXISTS idx_expert_gov ON expert_knowledge(related_governorate);
CREATE INDEX IF NOT EXISTS idx_expert_river ON expert_knowledge(related_river);

CREATE TABLE IF NOT EXISTS experts (
    id              TEXT PRIMARY KEY,
    username        TEXT UNIQUE NOT NULL,
    name            TEXT NOT NULL,
    role            TEXT,
    password_hash   TEXT NOT NULL,
    token           TEXT,
    active          INTEGER DEFAULT 1,
    created_at      REAL NOT NULL,
    last_login_at   REAL
);
CREATE INDEX IF NOT EXISTS idx_experts_token ON experts(token);
CREATE INDEX IF NOT EXISTS idx_experts_username ON experts(username);
"""


class AIStore:
    _instance = None

    def __new__(cls):
        if cls._instance is None:
            inst = super().__new__(cls)
            inst._lock = threading.Lock()
            inst._conn: Optional[sqlite3.Connection] = None
            cls._instance = inst
        return cls._instance

    def connect(self) -> sqlite3.Connection:
        if self._conn is None:
            DB_PATH.parent.mkdir(parents=True, exist_ok=True)
            conn = sqlite3.connect(
                DB_PATH, check_same_thread=False, isolation_level=None
            )
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA journal_mode = WAL")
            conn.execute("PRAGMA foreign_keys = ON")
            conn.executescript(_SCHEMA)
            self._conn = conn
            logger.info("AI store ready at %s", DB_PATH)
        return self._conn

    # ----- conversations -----

    def create_conversation(self, title: Optional[str] = None) -> dict[str, Any]:
        conv_id = uuid.uuid4().hex[:16]
        now = time.time()
        with self._lock:
            conn = self.connect()
            conn.execute(
                "INSERT INTO ai_conversations(id, title, created_at, updated_at) VALUES (?,?,?,?)",
                (conv_id, title, now, now),
            )
        return {"id": conv_id, "title": title, "created_at": now, "updated_at": now}

    def get_conversation(self, conv_id: str) -> Optional[dict[str, Any]]:
        with self._lock:
            conn = self.connect()
            row = conn.execute(
                "SELECT * FROM ai_conversations WHERE id = ?", (conv_id,)
            ).fetchone()
        return dict(row) if row else None

    def list_conversations(self, limit: int = 50) -> list[dict[str, Any]]:
        with self._lock:
            conn = self.connect()
            rows = conn.execute(
                "SELECT * FROM ai_conversations ORDER BY updated_at DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [dict(r) for r in rows]

    def delete_conversation(self, conv_id: str) -> bool:
        with self._lock:
            conn = self.connect()
            cur = conn.execute("DELETE FROM ai_conversations WHERE id = ?", (conv_id,))
        return cur.rowcount > 0

    # ----- messages -----

    def append_message(
        self,
        conversation_id: str,
        role: str,
        content: str,
        *,
        model: Optional[str] = None,
        fallback_used: bool = False,
        latency_ms: Optional[float] = None,
        classification: Optional[dict[str, Any]] = None,
        tool_calls: Optional[list[dict[str, Any]]] = None,
    ) -> dict[str, Any]:
        msg_id = uuid.uuid4().hex[:16]
        now = time.time()
        with self._lock:
            conn = self.connect()
            conn.execute(
                """
                INSERT INTO ai_messages(
                    id, conversation_id, role, content,
                    model, fallback_used, latency_ms,
                    classification, tool_calls, created_at
                ) VALUES (?,?,?,?,?,?,?,?,?,?)
                """,
                (
                    msg_id,
                    conversation_id,
                    role,
                    content,
                    model,
                    1 if fallback_used else 0,
                    latency_ms,
                    json.dumps(classification, ensure_ascii=False) if classification else None,
                    json.dumps(tool_calls, ensure_ascii=False, default=str) if tool_calls else None,
                    now,
                ),
            )
            conn.execute(
                "UPDATE ai_conversations SET updated_at = ? WHERE id = ?",
                (now, conversation_id),
            )
        return {
            "id": msg_id,
            "conversation_id": conversation_id,
            "role": role,
            "content": content,
            "model": model,
            "fallback_used": fallback_used,
            "latency_ms": latency_ms,
            "created_at": now,
        }

    def get_history(
        self, conversation_id: str, *, limit: int = 20, roles: tuple[str, ...] = ("user", "assistant")
    ) -> list[dict[str, Any]]:
        placeholders = ",".join("?" * len(roles))
        with self._lock:
            conn = self.connect()
            rows = conn.execute(
                f"""
                SELECT role, content, model, fallback_used, latency_ms, created_at
                FROM ai_messages
                WHERE conversation_id = ? AND role IN ({placeholders})
                ORDER BY created_at ASC
                LIMIT ?
                """,
                (conversation_id, *roles, limit),
            ).fetchall()
        return [dict(r) for r in rows]

    # ----- analytics -----

    def record_metric(
        self,
        *,
        conversation_id: Optional[str],
        message_id: Optional[str],
        intent: Optional[str],
        language: Optional[str],
        classifier_source: Optional[str],
        classifier_confidence: Optional[float],
        model: Optional[str],
        fallback_used: bool,
        latency_ms: Optional[float],
        tool_count: int,
        simulation_count: int,
        prediction_count: int,
        is_scenario: bool,
        live_data_used: bool,
        expert_knowledge_used: bool,
        rejected_count: int,
        error: Optional[str] = None,
    ) -> str:
        mid = uuid.uuid4().hex[:16]
        with self._lock:
            conn = self.connect()
            conn.execute(
                """
                INSERT INTO ai_metrics(
                    id, conversation_id, message_id, request_at,
                    intent, language, classifier_source, classifier_confidence,
                    model, fallback_used, latency_ms,
                    tool_count, simulation_count, prediction_count,
                    is_scenario, live_data_used, expert_knowledge_used,
                    rejected_count, error
                ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                """,
                (
                    mid, conversation_id, message_id, time.time(),
                    intent, language, classifier_source, classifier_confidence,
                    model, 1 if fallback_used else 0, latency_ms,
                    tool_count, simulation_count, prediction_count,
                    1 if is_scenario else 0,
                    1 if live_data_used else 0,
                    1 if expert_knowledge_used else 0,
                    rejected_count, error,
                ),
            )
        return mid

    def metrics_recent(self, limit: int = 50) -> list[dict[str, Any]]:
        with self._lock:
            conn = self.connect()
            rows = conn.execute(
                "SELECT * FROM ai_metrics ORDER BY request_at DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [dict(r) for r in rows]

    def metrics_summary(
        self, *, since: Optional[float] = None
    ) -> dict[str, Any]:
        """Aggregate stats: counts, intent dist, fallback rate, latency percentiles."""
        where = ""
        args: list[Any] = []
        if since:
            where = "WHERE request_at >= ?"
            args.append(since)
        with self._lock:
            conn = self.connect()
            total_row = conn.execute(
                f"SELECT COUNT(*) AS n FROM ai_metrics {where}", args
            ).fetchone()
            total = (total_row["n"] if total_row else 0) or 0

            intent_rows = conn.execute(
                f"""
                SELECT intent, COUNT(*) AS n FROM ai_metrics {where}
                GROUP BY intent ORDER BY n DESC
                """,
                args,
            ).fetchall()
            model_rows = conn.execute(
                f"""
                SELECT model, COUNT(*) AS n FROM ai_metrics {where}
                GROUP BY model ORDER BY n DESC
                """,
                args,
            ).fetchall()
            lang_rows = conn.execute(
                f"""
                SELECT language, COUNT(*) AS n FROM ai_metrics {where}
                GROUP BY language ORDER BY n DESC
                """,
                args,
            ).fetchall()
            flags = conn.execute(
                f"""
                SELECT
                    SUM(fallback_used) AS fallback_used,
                    SUM(is_scenario) AS is_scenario,
                    SUM(live_data_used) AS live_data_used,
                    SUM(expert_knowledge_used) AS expert_knowledge_used,
                    SUM(rejected_count) AS rejected_total,
                    AVG(tool_count) AS avg_tool_count,
                    AVG(simulation_count) AS avg_sim_count,
                    AVG(prediction_count) AS avg_pred_count,
                    AVG(classifier_confidence) AS avg_classifier_confidence
                FROM ai_metrics {where}
                """,
                args,
            ).fetchone()
            errors = conn.execute(
                f"""
                SELECT COUNT(*) AS n FROM ai_metrics
                {('WHERE error IS NOT NULL AND ' + where[6:]) if where else 'WHERE error IS NOT NULL'}
                """,
                args,
            ).fetchone()
            latencies = [
                row["latency_ms"]
                for row in conn.execute(
                    f"SELECT latency_ms FROM ai_metrics {where} ORDER BY latency_ms",
                    args,
                ).fetchall()
                if row["latency_ms"] is not None
            ]

        def _pct(p: float) -> Optional[float]:
            if not latencies:
                return None
            idx = max(0, min(len(latencies) - 1, int(round(p * (len(latencies) - 1)))))
            return latencies[idx]

        return {
            "total_requests": total,
            "error_count": (errors["n"] if errors else 0) or 0,
            "fallback_used": int(flags["fallback_used"] or 0) if flags else 0,
            "scenario_count": int(flags["is_scenario"] or 0) if flags else 0,
            "live_data_count": int(flags["live_data_used"] or 0) if flags else 0,
            "expert_knowledge_count": int(flags["expert_knowledge_used"] or 0) if flags else 0,
            "rejected_total": int(flags["rejected_total"] or 0) if flags else 0,
            "avg_tool_count": round(float(flags["avg_tool_count"] or 0), 2) if flags else 0,
            "avg_simulation_count": round(float(flags["avg_sim_count"] or 0), 2) if flags else 0,
            "avg_prediction_count": round(float(flags["avg_pred_count"] or 0), 2) if flags else 0,
            "avg_classifier_confidence": round(float(flags["avg_classifier_confidence"] or 0), 3) if flags else 0,
            "latency_ms": {
                "p50": _pct(0.5),
                "p90": _pct(0.9),
                "p95": _pct(0.95),
                "p99": _pct(0.99),
                "min": latencies[0] if latencies else None,
                "max": latencies[-1] if latencies else None,
                "samples": len(latencies),
            },
            "by_intent": [{"intent": r["intent"], "count": r["n"]} for r in intent_rows],
            "by_model": [{"model": r["model"], "count": r["n"]} for r in model_rows],
            "by_language": [{"language": r["language"], "count": r["n"]} for r in lang_rows],
        }

    # ----- expert knowledge -----

    def save_pending_expert_knowledge(
        self,
        *,
        content: str,
        title: Optional[str] = None,
        summary: Optional[str] = None,
        tags: Optional[list[str]] = None,
        source_type: Optional[str] = "chat_capture",
        expert_id: Optional[str] = None,
        related_river: Optional[str] = None,
        related_dam: Optional[str] = None,
        related_governorate: Optional[str] = None,
        related_topic: Optional[str] = None,
        confidence_level: Optional[float] = None,
    ) -> dict[str, Any]:
        ek_id = uuid.uuid4().hex[:16]
        now = time.time()
        with self._lock:
            conn = self.connect()
            # De-dupe: if the same insight was already captured (and not rejected),
            # return the existing entry instead of creating a duplicate. Catches
            # both repeat captures and the orchestrator proposing the tool twice.
            existing = conn.execute(
                "SELECT id, status FROM expert_knowledge "
                "WHERE TRIM(content) = TRIM(?) AND status != 'rejected' "
                "ORDER BY created_at DESC LIMIT 1",
                (content,),
            ).fetchone()
            if existing:
                return {
                    "id": existing["id"],
                    "status": existing["status"],
                    "created_at": now,
                    "duplicate": True,
                }
            conn.execute(
                """
                INSERT INTO expert_knowledge(
                    id, title, content, summary, tags, source_type, expert_id,
                    related_river, related_dam, related_governorate, related_topic,
                    status, confidence_level, created_at, updated_at
                ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                """,
                (
                    ek_id,
                    title,
                    content,
                    summary,
                    json.dumps(tags or [], ensure_ascii=False),
                    source_type,
                    expert_id,
                    related_river,
                    related_dam,
                    related_governorate,
                    related_topic,
                    "pending",
                    confidence_level,
                    now,
                    now,
                ),
            )
        return {"id": ek_id, "status": "pending", "created_at": now, "duplicate": False}

    def search_approved_expert_knowledge(
        self,
        query: Optional[str],
        *,
        related_governorate: Optional[str] = None,
        related_river: Optional[str] = None,
        related_topic: Optional[str] = None,
        limit: int = 5,
    ) -> list[dict[str, Any]]:
        def _run(use_query: bool):
            wheres = ["status = 'approved'"]
            args: list[Any] = []
            if use_query and query:
                wheres.append("(content LIKE ? OR title LIKE ? OR summary LIKE ?)")
                like = f"%{query}%"
                args.extend([like, like, like])
            if related_governorate:
                wheres.append("related_governorate = ?")
                args.append(related_governorate)
            if related_river:
                wheres.append("related_river = ?")
                args.append(related_river)
            if related_topic:
                wheres.append("related_topic = ?")
                args.append(related_topic)
            args.append(limit)
            sql = f"""
                SELECT id, title, content, summary, tags, related_river, related_dam,
                       related_governorate, related_topic, confidence_level, approved_at
                FROM expert_knowledge
                WHERE {' AND '.join(wheres)}
                ORDER BY updated_at DESC
                LIMIT ?
            """
            with self._lock:
                conn = self.connect()
                return conn.execute(sql, args).fetchall()

        rows = _run(use_query=True)
        # Fallback: the query term is often an English topic ("salinity") while the
        # note is Arabic ("ملوحة"), so a LIKE match fails even when the entity
        # filters point at the right note. Trust the entity filters in that case.
        if not rows and query and (related_governorate or related_river or related_topic):
            rows = _run(use_query=False)
        out: list[dict[str, Any]] = []
        for r in rows:
            d = dict(r)
            try:
                d["tags"] = json.loads(d.get("tags") or "[]")
            except json.JSONDecodeError:
                d["tags"] = []
            out.append(d)
        return out

    def get_expert_knowledge(self, ek_id: str) -> Optional[dict[str, Any]]:
        with self._lock:
            conn = self.connect()
            row = conn.execute(
                "SELECT * FROM expert_knowledge WHERE id = ?", (ek_id,)
            ).fetchone()
        if not row:
            return None
        d = dict(row)
        try:
            d["tags"] = json.loads(d.get("tags") or "[]")
        except json.JSONDecodeError:
            d["tags"] = []
        return d

    def list_expert_knowledge(
        self, *, status: Optional[str] = None, limit: int = 100
    ) -> list[dict[str, Any]]:
        wheres = []
        args: list[Any] = []
        if status:
            wheres.append("status = ?")
            args.append(status)
        args.append(limit)
        where_sql = ("WHERE " + " AND ".join(wheres)) if wheres else ""
        with self._lock:
            conn = self.connect()
            rows = conn.execute(
                f"""
                SELECT id, title, content, summary, status, expert_id,
                       related_governorate, related_river, related_topic,
                       created_at, updated_at, approved_by, approved_at
                FROM expert_knowledge
                {where_sql}
                ORDER BY updated_at DESC
                LIMIT ?
                """,
                args,
            ).fetchall()
        return [dict(r) for r in rows]

    def list_pending_expert_knowledge(self, limit: int = 100) -> list[dict[str, Any]]:
        with self._lock:
            conn = self.connect()
            rows = conn.execute(
                """
                SELECT id, title, content, summary, expert_id, related_governorate,
                       related_river, related_topic, created_at
                FROM expert_knowledge
                WHERE status = 'pending'
                ORDER BY created_at DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
        return [dict(r) for r in rows]

    def set_expert_knowledge_status(
        self,
        ek_id: str,
        status: str,
        *,
        approved_by: Optional[str] = None,
    ) -> Optional[dict[str, Any]]:
        if status not in {"pending", "approved", "rejected"}:
            return None
        now = time.time()
        approved_at = now if status == "approved" else None
        with self._lock:
            conn = self.connect()
            cur = conn.execute(
                """
                UPDATE expert_knowledge
                SET status = ?, updated_at = ?, approved_by = ?, approved_at = ?
                WHERE id = ?
                """,
                (status, now, approved_by, approved_at, ek_id),
            )
            if cur.rowcount == 0:
                return None
            row = conn.execute(
                "SELECT id, status, updated_at, approved_at, approved_by FROM expert_knowledge WHERE id = ?",
                (ek_id,),
            ).fetchone()
        return dict(row) if row else None

    # ----- experts (auth) -----

    def create_expert(
        self,
        *,
        username: str,
        name: str,
        password_hash: str,
        role: Optional[str] = None,
    ) -> dict[str, Any]:
        expert_id = uuid.uuid4().hex[:16]
        now = time.time()
        with self._lock:
            conn = self.connect()
            conn.execute(
                """
                INSERT INTO experts(id, username, name, role, password_hash, created_at)
                VALUES (?,?,?,?,?,?)
                """,
                (expert_id, username, name, role, password_hash, now),
            )
        return {"id": expert_id, "username": username, "name": name, "role": role}

    def get_expert_by_username(self, username: str) -> Optional[dict[str, Any]]:
        with self._lock:
            conn = self.connect()
            row = conn.execute(
                "SELECT * FROM experts WHERE username = ? AND active = 1", (username,)
            ).fetchone()
        return dict(row) if row else None

    def get_expert_by_id(self, expert_id: str) -> Optional[dict[str, Any]]:
        with self._lock:
            conn = self.connect()
            row = conn.execute(
                "SELECT * FROM experts WHERE id = ?", (expert_id,)
            ).fetchone()
        return dict(row) if row else None

    def get_expert_by_token(self, token: str) -> Optional[dict[str, Any]]:
        if not token:
            return None
        with self._lock:
            conn = self.connect()
            row = conn.execute(
                "SELECT * FROM experts WHERE token = ? AND active = 1", (token,)
            ).fetchone()
        return dict(row) if row else None

    def set_expert_token(self, expert_id: str, token: Optional[str]) -> None:
        now = time.time()
        with self._lock:
            conn = self.connect()
            conn.execute(
                "UPDATE experts SET token = ?, last_login_at = ? WHERE id = ?",
                (token, now, expert_id),
            )

    def list_experts(self) -> list[dict[str, Any]]:
        with self._lock:
            conn = self.connect()
            rows = conn.execute(
                "SELECT id, username, name, role, active, created_at, last_login_at "
                "FROM experts ORDER BY created_at ASC"
            ).fetchall()
        return [dict(r) for r in rows]

    def count_experts(self) -> int:
        with self._lock:
            conn = self.connect()
            row = conn.execute("SELECT COUNT(*) AS n FROM experts").fetchone()
        return int(row["n"]) if row else 0


ai_store = AIStore()
