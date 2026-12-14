"""SQLite-backed run state with idempotent submission and question answers."""

from __future__ import annotations

import hashlib
import json
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


class Conflict(Exception):
    """The request conflicts with an existing run state."""


class Busy(Exception):
    """Another task already occupies the single-run slot."""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _canonical(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


class TaskStore:
    ACTIVE = ("queued", "running", "waiting")
    TERMINAL = ("done", "question", "stuck")

    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(self._connect()) as db:
            db.executescript(
                """
                CREATE TABLE IF NOT EXISTS runs (
                    run_id TEXT PRIMARY KEY,
                    task_id TEXT NOT NULL,
                    idempotency_key TEXT NOT NULL UNIQUE,
                    payload_hash TEXT NOT NULL,
                    payload TEXT NOT NULL,
                    status TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    question_id TEXT,
                    question TEXT,
                    result TEXT
                );
                CREATE INDEX IF NOT EXISTS runs_status_created ON runs(status, created_at);
                CREATE TABLE IF NOT EXISTS result_receipts (
                    run_id TEXT NOT NULL REFERENCES runs(run_id),
                    updated_at TEXT NOT NULL,
                    PRIMARY KEY (run_id, updated_at)
                );
                CREATE TABLE IF NOT EXISTS messages (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    run_id TEXT NOT NULL REFERENCES runs(run_id),
                    kind TEXT NOT NULL CHECK(kind IN ('question', 'answer')),
                    message_id TEXT NOT NULL,
                    question_id TEXT NOT NULL,
                    text TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    UNIQUE(run_id, kind, message_id)
                );
                """
            )

    def _connect(self) -> sqlite3.Connection:
        db = sqlite3.connect(self.path, timeout=30, isolation_level=None)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("PRAGMA journal_mode=WAL")
        return db

    @staticmethod
    def _serialize(row: sqlite3.Row, messages: list[sqlite3.Row] | None = None) -> dict[str, Any]:
        history = messages or []
        return {
            "run_id": row["run_id"],
            "task_id": row["task_id"],
            "status": row["status"],
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
            "question_id": row["question_id"],
            "question": row["question"],
            "questions": [dict(message_id=m["message_id"], text=m["text"]) for m in history if m["kind"] == "question"],
            "answers": [dict(comment_id=m["message_id"], question_id=m["question_id"], answer=m["text"]) for m in history if m["kind"] == "answer"],
            "result": json.loads(row["result"]) if row["result"] else None,
        }

    def submit(self, payload: dict[str, Any], idempotency_key: str) -> dict[str, Any]:
        if not isinstance(payload, dict) or not idempotency_key:
            raise ValueError("A JSON task and Idempotency-Key are required")
        for field in ("task_id", "run_id", "repository", "issue_number", "issue_author", "title", "specification"):
            if field not in payload or payload[field] in (None, ""):
                raise ValueError(f"Missing required field: {field}")
        if not isinstance(payload["issue_number"], int) or payload["issue_number"] < 1:
            raise ValueError("issue_number must be a positive integer")
        normalized = _canonical(payload)
        digest = hashlib.sha256(normalized.encode("utf-8")).hexdigest()
        now = _now()
        db = self._connect()
        try:
            db.execute("BEGIN IMMEDIATE")
            existing = db.execute("SELECT * FROM runs WHERE idempotency_key=?", (idempotency_key,)).fetchone()
            if existing:
                if existing["payload_hash"] != digest:
                    raise Conflict("Idempotency-Key was already used with different task data")
                db.commit()
                return self.get(existing["run_id"])
            if db.execute("SELECT 1 FROM runs WHERE status IN ('queued','running','waiting') LIMIT 1").fetchone():
                raise Busy("The runner already has an active task")
            db.execute(
                "INSERT INTO runs(run_id,task_id,idempotency_key,payload_hash,payload,status,created_at,updated_at) VALUES(?,?,?,?,?,'queued',?,?)",
                (str(payload["run_id"]), str(payload["task_id"]), idempotency_key, digest, normalized, now, now),
            )
            db.commit()
            return self.get(str(payload["run_id"]))
        except sqlite3.IntegrityError as exc:
            db.rollback()
            raise Conflict("run_id already exists") from exc
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()

    def claim_next(self) -> dict[str, Any] | None:
        db = self._connect()
        try:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT * FROM runs WHERE status='queued' ORDER BY created_at LIMIT 1").fetchone()
            if not row:
                db.commit()
                return None
            db.execute("UPDATE runs SET status='running',updated_at=? WHERE run_id=?", (_now(), row["run_id"]))
            db.commit()
            return {**self.get(row["run_id"]), "payload": json.loads(row["payload"])}
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()

    def mark_question(self, run_id: str, question_id: str, question: str) -> dict[str, Any]:
        if not question_id or not question.strip():
            raise ValueError("A question ID and non-empty question are required")
        db = self._connect()
        try:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT status FROM runs WHERE run_id=?", (run_id,)).fetchone()
            if not row:
                raise KeyError(run_id)
            if row["status"] != "running":
                raise Conflict("Only a running task can ask a question")
            now = _now()
            result = _canonical({"status": "question", "question_id": question_id, "question": question.strip()})
            db.execute("UPDATE runs SET status='waiting',question_id=?,question=?,result=?,updated_at=? WHERE run_id=?", (question_id, question.strip(), result, now, run_id))
            db.execute("INSERT INTO messages(run_id,kind,message_id,question_id,text,created_at) VALUES(?,'question',?,?,?,?)", (run_id, question_id, question_id, question.strip(), now))
            db.commit()
            return self.get(run_id)
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()

    def resume(self, run_id: str, question_id: str, answer: str, comment_id: str, approval_event_id: str) -> dict[str, Any]:
        answer = answer.strip()
        if not answer or not comment_id:
            raise ValueError("A non-empty answer and comment ID are required")
        db = self._connect()
        try:
            db.execute("BEGIN IMMEDIATE")
            duplicate = db.execute("SELECT * FROM messages WHERE run_id=? AND kind='answer' AND message_id=?", (run_id, comment_id)).fetchone()
            if duplicate:
                if duplicate["question_id"] != question_id or duplicate["text"] != answer:
                    raise Conflict("Comment ID was already used with different answer data")
                db.commit()
                return self.get(run_id)
            row = db.execute("SELECT status,question_id,payload FROM runs WHERE run_id=?", (run_id,)).fetchone()
            if not row:
                raise KeyError(run_id)
            if row["status"] != "waiting" or row["question_id"] != question_id:
                raise Conflict("Answer does not match the current waiting question")
            now = _now()
            db.execute("INSERT INTO messages(run_id,kind,message_id,question_id,text,created_at) VALUES(?,'answer',?,?,?,?)", (run_id, comment_id, question_id, answer, now))
            payload = json.loads(row["payload"])
            if payload["approval_event_id"] == approval_event_id:
                raise Conflict("A new human approval is required for an answer")
            payload["approval_event_id"] = approval_event_id
            db.execute("UPDATE runs SET status='queued',result=NULL,updated_at=?,payload=? WHERE run_id=?",
                       (now, _canonical(payload), run_id))
            db.commit()
            return self.get(run_id)
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()

    def finish(self, run_id: str, status: str, result: dict[str, Any]) -> dict[str, Any]:
        if status not in {"done", "question", "stuck"}:
            raise ValueError("Result status must be done, question, or stuck")
        db = self._connect()
        try:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT status FROM runs WHERE run_id=?", (run_id,)).fetchone()
            if not row:
                raise KeyError(run_id)
            if row["status"] != "running":
                raise Conflict("Only a running task can finish")
            db.execute("UPDATE runs SET status=?,result=?,updated_at=? WHERE run_id=?", (status, _canonical(result), _now(), run_id))
            db.commit()
            return self.get(run_id)
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()

    def get(self, run_id: str) -> dict[str, Any]:
        with closing(self._connect()) as db:
            row = db.execute("SELECT * FROM runs WHERE run_id=?", (run_id,)).fetchone()
            if not row:
                raise KeyError(run_id)
            messages = db.execute("SELECT * FROM messages WHERE run_id=? ORDER BY id", (run_id,)).fetchall()
            return self._serialize(row, messages)

    def payload(self, run_id: str) -> dict[str, Any]:
        with closing(self._connect()) as db:
            row = db.execute("SELECT payload FROM runs WHERE run_id=?", (run_id,)).fetchone()
            if not row:
                raise KeyError(run_id)
            return json.loads(row["payload"])

    def active_run(self) -> dict[str, Any] | None:
        """Return just the routing information needed by the dispatcher."""
        with closing(self._connect()) as db:
            row = db.execute(
                "SELECT run_id, task_id, status, question_id FROM runs "
                "WHERE status IN ('queued', 'running', 'waiting') LIMIT 1"
            ).fetchone()
            return dict(row) if row else None

    def pending_result(self) -> list[dict[str, Any]]:
        with closing(self._connect()) as db:
            row = db.execute(
                "SELECT r.* FROM runs AS r WHERE r.result IS NOT NULL AND NOT EXISTS "
                "(SELECT 1 FROM result_receipts AS ack WHERE ack.run_id=r.run_id "
                "AND ack.updated_at=r.updated_at) ORDER BY r.updated_at, r.run_id LIMIT 1"
            ).fetchone()
            return [self._serialize(row)] if row else []

    def acknowledge(self, run_id: str, updated_at: str) -> None:
        # A late receipt for a question must never hide a newer result.
        with closing(self._connect()) as db:
            db.execute(
                "INSERT OR IGNORE INTO result_receipts(run_id,updated_at) "
                "SELECT run_id,updated_at FROM runs WHERE run_id=? AND updated_at=? "
                "AND result IS NOT NULL", (run_id, updated_at),
            )

    def results_since(self, since: str = "", limit: int = 100) -> list[dict[str, Any]]:
        limit = max(1, min(int(limit), 100))
        with closing(self._connect()) as db:
            rows = db.execute(
                "SELECT * FROM runs WHERE result IS NOT NULL AND updated_at>? ORDER BY updated_at LIMIT ?",
                (since, limit),
            ).fetchall()
            results = []
            for row in rows:
                messages = db.execute("SELECT * FROM messages WHERE run_id=? ORDER BY id", (row["run_id"],)).fetchall()
                results.append(self._serialize(row, messages))
            return results

    def recover_interrupted(self) -> None:
        with closing(self._connect()) as db:
            db.execute(
                "UPDATE runs SET status='stuck',result=?,updated_at=? WHERE status='running'",
                (_canonical({"status": "stuck", "reason": "Runner restarted during execution; human retry required."}), _now()),
            )
