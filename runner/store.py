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
                CREATE TABLE IF NOT EXISTS review_fixes (
                    review_id TEXT PRIMARY KEY, run_id TEXT NOT NULL UNIQUE REFERENCES runs(run_id),
                    findings TEXT NOT NULL, comment_hash TEXT NOT NULL,
                    fix_run_id TEXT UNIQUE REFERENCES runs(run_id)
                );
                CREATE TABLE IF NOT EXISTS run_feedback (run_id TEXT PRIMARY KEY, feedback TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS verified_revisions (
                    run_id TEXT PRIMARY KEY REFERENCES runs(run_id), context TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS retry_history (
                    approval TEXT PRIMARY KEY, run_id TEXT NOT NULL REFERENCES runs(run_id),
                    updated_at TEXT NOT NULL, result TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS continuations (
                    approval TEXT PRIMARY KEY, run_id TEXT NOT NULL REFERENCES runs(run_id)
                );
                CREATE TABLE IF NOT EXISTS refinement_claims (
                    repository TEXT PRIMARY KEY COLLATE NOCASE,
                    issue_number INTEGER NOT NULL,
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS issue_claims (
                    repository TEXT NOT NULL COLLATE NOCASE,
                    issue_number INTEGER NOT NULL,
                    created_at TEXT NOT NULL,
                    PRIMARY KEY(repository, issue_number)
                );
                INSERT OR IGNORE INTO issue_claims SELECT * FROM refinement_claims;
                CREATE TABLE IF NOT EXISTS file_traces (
                    id INTEGER PRIMARY KEY,
                    run_id TEXT NOT NULL REFERENCES runs(run_id),
                    created_at TEXT NOT NULL,
                    trace TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS model_usage (
                    id INTEGER PRIMARY KEY, run_id TEXT NOT NULL REFERENCES runs(run_id),
                    created_at TEXT NOT NULL, model TEXT NOT NULL, replies INTEGER NOT NULL,
                    input_tokens INTEGER NOT NULL, cached_tokens INTEGER NOT NULL,
                    written_tokens INTEGER NOT NULL, output_tokens INTEGER NOT NULL
                );
                CREATE TABLE IF NOT EXISTS delivery_audit (
                    run_id TEXT NOT NULL REFERENCES runs(run_id), updated_at TEXT NOT NULL,
                    outcome TEXT NOT NULL, verified_at TEXT NOT NULL,
                    PRIMARY KEY (run_id, updated_at)
                );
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

    def record_usage(self, run_id: str, model: str, counts: list[int]) -> None:
        """One row per coding launch, including launches that failed."""
        with closing(self._connect()) as db:
            db.execute("INSERT INTO model_usage(run_id,created_at,model,replies,input_tokens,cached_tokens,"
                       "written_tokens,output_tokens) VALUES (?,?,?,?,?,?,?,?)", (run_id, _now(), model, *counts))
            db.commit()

    def record_trace(self, run_id: str, trace: dict) -> None:
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("INSERT INTO file_traces(run_id,created_at,trace) VALUES (?,?,?)",
                       (run_id, _now(), _canonical(trace)))
            db.execute("DELETE FROM file_traces WHERE id NOT IN "
                       "(SELECT id FROM file_traces ORDER BY id DESC LIMIT 200)")
            db.commit()

    def save_screenshots(self, commit: str, screenshots: list) -> None:
        """Keep the runner's own browser evidence beside the database, never in an API result."""
        folder = self.path.parent / "screenshots"
        folder.mkdir(exist_ok=True)
        (folder / f"{commit}.json").write_text(json.dumps(screenshots), encoding="utf-8")

    def save_feedback(self, run_id: str, feedback: list) -> None:
        """The human comments Codex received, so the first review sees the same text."""
        with closing(self._connect()) as db:
            db.execute("INSERT OR REPLACE INTO run_feedback VALUES (?,?)", (run_id, _canonical(feedback)))

    def feedback(self, run_id: str) -> list:
        with closing(self._connect()) as db:
            row = db.execute("SELECT feedback FROM run_feedback WHERE run_id=?", (run_id,)).fetchone()
            return json.loads(row["feedback"]) if row else []

    def screenshots(self, commit: str) -> list:
        try:
            return json.loads((self.path.parent / "screenshots" / f"{commit}.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return []

    def last_failure(self, run_id: str) -> str:
        """The reason the previous attempt of this run was rejected, or an empty string."""
        with closing(self._connect()) as db:
            row = db.execute("SELECT result FROM retry_history WHERE run_id=? ORDER BY rowid DESC LIMIT 1",
                             (run_id,)).fetchone()
            return str(json.loads(row["result"]).get("reason", ""))[:2000] if row and row["result"] else ""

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

    def reserve_first_issue(self, repository: str, number: int, limit=1) -> bool:
        """Refine each issue once. A limit of 0 accepts any number of issues."""
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            count = db.execute("SELECT COUNT(*) FROM issue_claims WHERE repository=?", (repository,)).fetchone()[0]
            if limit and count >= limit:
                db.rollback()
                return False
            now = _now()
            reserved = db.execute("INSERT OR IGNORE INTO issue_claims VALUES (?,?,?)",
                                  (repository, number, now)).rowcount
            if count == 0:
                db.execute("INSERT OR IGNORE INTO refinement_claims VALUES (?,?,?)", (repository, number, now))
            db.commit()
            return bool(reserved)

    def authorized_issues(self, repository, limit):
        with closing(self._connect()) as db:
            return [r[0] for r in db.execute("SELECT issue_number FROM issue_claims WHERE repository=? "
                                             "ORDER BY rowid LIMIT ?", (repository, limit or -1))]

    def first_issue(self, repository: str) -> int | None:
        with closing(self._connect()) as db:
            row = db.execute("SELECT issue_number FROM refinement_claims WHERE repository=?",
                             (repository,)).fetchone()
            return row[0] if row else None

    def fix_for_run(self, run_id: str) -> dict | None:
        with closing(self._connect()) as db:
            verified = db.execute("SELECT context FROM verified_revisions WHERE run_id=?", (run_id,)).fetchone()
            if verified:
                return json.loads(verified["context"])
            link = db.execute("SELECT * FROM review_fixes WHERE fix_run_id=?", (run_id,)).fetchone()
            if not link:
                return None
            review = db.execute("SELECT pr, sha, base, comment_id FROM advisory_reviews "
                                "WHERE id=? AND state='posted'", (link["review_id"],)).fetchone()
            if not review:
                raise Conflict("Review receipt missing")
            return dict(review, findings=json.loads(link["findings"]), comment_hash=link["comment_hash"])

    def correction_context(self, payload, key, repeat=False):
        """Freeze the latest tested identity before any network reads."""
        with closing(self._connect()) as db:
            if db.execute("SELECT 1 FROM runs WHERE idempotency_key=?", (key,)).fetchone():
                return None
            runs = db.execute("SELECT * FROM runs WHERE task_id=? COLLATE NOCASE ORDER BY rowid DESC LIMIT 2",
                              (payload["task_id"],)).fetchall()
            if not runs:
                return None
            if (len(runs) != 1 and not repeat) or runs[0]["status"] != "done":
                raise Conflict("Expected a completed task with a correction available")
            first = runs[0]
            original = json.loads(first["payload"])
            if (any(original[k] != payload[k] for k in ("task_id", "issue_author", "specification"))
                    or original["approval_event_id"] == payload["approval_event_id"]):
                raise Conflict("Expected fresh approval for the original specification")
            head = json.loads(first["result"])["commit"]
            link = db.execute("SELECT * FROM review_fixes WHERE run_id=?", (first["run_id"],)).fetchone()
            if not link:
                return head, None, original["approval_event_id"]
            row = db.execute("SELECT pr, sha, base, comment_id FROM advisory_reviews "
                             "WHERE id=? AND run_id=? AND sha=? AND state='posted'",
                             (link["review_id"], first["run_id"], head)).fetchone()
            if not row:
                raise Conflict("Reconcile pending review receipt before correction")
            return (head, dict(row, comment_hash=link["comment_hash"], findings=json.loads(link["findings"])),
                    original["approval_event_id"])

    def continued(self, run_id) -> bool:
        """True when a later human approval retried or resumed this run."""
        with closing(self._connect()) as db:
            return bool(db.execute("SELECT 1 FROM continuations WHERE run_id=?", (run_id,)).fetchone())

    def refresh_feedback(self, run_id, fix, feedback):
        """Record the feedback a newer approval covers, so the next review sees the same text."""
        with closing(self._connect()) as db:
            db.execute("INSERT OR REPLACE INTO verified_revisions VALUES (?,?)",
                       (run_id, _canonical(dict(fix, feedback=feedback))))

    @staticmethod
    def _launches(db, task_id) -> int:
        """Every first build, correction, retry and resume of one task."""
        return db.execute("SELECT (SELECT COUNT(*) FROM runs WHERE task_id=:t COLLATE NOCASE) + "
                          "(SELECT COUNT(*) FROM continuations c JOIN runs r ON r.run_id=c.run_id "
                          "WHERE r.task_id=:t COLLATE NOCASE)", {"t": task_id}).fetchone()[0]

    def continues_stuck(self, payload, key) -> bool:
        """True for a fresh approval of a stuck task, or a replay of one already accepted."""
        with closing(self._connect()) as db:
            # A replay of a first submission keeps its own idempotent answer.
            if db.execute("SELECT 1 FROM runs WHERE idempotency_key=?", (key,)).fetchone():
                return False
            row = db.execute("SELECT * FROM runs WHERE task_id=? COLLATE NOCASE ORDER BY rowid DESC LIMIT 1",
                             (payload["task_id"],)).fetchone()
            if not row:
                return False
            event = payload["approval_event_id"]
            if db.execute("SELECT 1 FROM continuations WHERE approval=? AND run_id=?",
                          (event, row["run_id"])).fetchone():
                return True
            return row["status"] == "stuck" and json.loads(row["payload"])["approval_event_id"] != event

    def retry(self, payload, limit=None):
        """Requeue the same stuck run once per explicitly authorized approval."""
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT * FROM runs WHERE task_id=? COLLATE NOCASE ORDER BY rowid DESC LIMIT 1",
                             (payload["task_id"],)).fetchone()
            if not row:
                raise Conflict("No task to retry")
            original = json.loads(row["payload"])
            event = payload["approval_event_id"]
            if any(original[k] != payload[k] for k in ("task_id", "issue_author", "repository",
                                                       "issue_number", "specification")):
                raise Conflict("Retry must match original task")
            if db.execute("SELECT 1 FROM continuations WHERE approval=? AND run_id=?",
                          (event, row["run_id"])).fetchone():
                db.rollback()
                return self.get(row["run_id"])
            if (row["status"] != "stuck" or original["approval_event_id"] == event
                    or db.execute("SELECT 1 FROM runs WHERE status IN ('queued','running','waiting')").fetchone()):
                raise Conflict("Expected a stuck task and fresh approval")
            if limit is not None and self._launches(db, payload["task_id"]) >= limit:
                raise Conflict("Launch allowance for this issue is used up")
            db.execute("INSERT INTO retry_history VALUES (?,?,?,?)",
                       (event, row["run_id"], row["updated_at"], row["result"]))
            original["approval_event_id"] = event
            db.execute("INSERT INTO continuations VALUES (?,?)", (event, row["run_id"]))
            db.execute("UPDATE runs SET status='queued',payload=?,result=NULL,updated_at=? WHERE run_id=?",
                       (_canonical(original), _now(), row["run_id"]))
            db.commit()
            return self.get(row["run_id"])

    def submit(self, payload: dict[str, Any], idempotency_key: str, *, first_only=False, allow_fix=False, verified=None, issue_limit=1, repeat_fix=False) -> dict[str, Any]:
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
            fix = None
            if first_only:
                authorized = db.execute("SELECT issue_number FROM issue_claims WHERE repository=? "
                                        "ORDER BY rowid LIMIT ?", (payload["repository"], issue_limit or -1))
                if payload["issue_number"] not in {row[0] for row in authorized}:
                    raise Conflict("Outside the authorized issues")
                prior = db.execute("SELECT * FROM runs WHERE task_id=? COLLATE NOCASE ORDER BY rowid DESC LIMIT 2",
                                   (payload["task_id"],)).fetchall()
                if prior:
                    if not allow_fix or (len(prior) != 1 and not repeat_fix) or prior[0]["status"] != "done":
                        raise Conflict("Build allowance already used")
                    original = json.loads(prior[0]["payload"])
                    if (any(original[k] != payload[k] for k in ("task_id", "issue_author", "specification"))
                            or original["approval_event_id"] == payload["approval_event_id"]):
                        raise Conflict("Fix requires the same task and a new approval")
                    fix = db.execute("SELECT * FROM review_fixes WHERE run_id=? AND fix_run_id IS NULL",
                                     (prior[0]["run_id"],)).fetchone()
                    if not verified or verified["sha"] != json.loads(prior[0]["result"])["commit"]:
                        raise Conflict("Correction requires verified GitHub feedback")
                    if verified.get("human"):
                        if fix or not allow_fix:
                            raise Conflict("Review changed during approval")
                    elif not fix or verified["comment_hash"] != fix["comment_hash"] or not db.execute(
                            "SELECT 1 FROM advisory_reviews WHERE id=? AND run_id=? AND sha=? "
                            "AND state='posted' AND comment_id IS NOT NULL",
                            (fix["review_id"], prior[0]["run_id"], json.loads(prior[0]["result"])["commit"])
                    ).fetchone():
                        raise Conflict("No posted findings for the tested commit")
            if db.execute("SELECT 1 FROM runs WHERE status IN ('queued','running','waiting') LIMIT 1").fetchone():
                raise Busy("The runner already has an active task")
            db.execute(
                "INSERT INTO runs(run_id,task_id,idempotency_key,payload_hash,payload,status,created_at,updated_at) VALUES(?,?,?,?,?,'queued',?,?)",
                (str(payload["run_id"]), str(payload["task_id"]), idempotency_key, digest, normalized, now, now),
            )
            if verified:
                db.execute("INSERT INTO verified_revisions VALUES (?,?)", (payload["run_id"], _canonical(verified)))
            if fix:
                db.execute("UPDATE review_fixes SET fix_run_id=? WHERE review_id=?",
                           (payload["run_id"], fix["review_id"]))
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

    def resume(self, run_id: str, question_id: str, answer: str, comment_id: str, approval_event_id: str, limit=None) -> dict[str, Any]:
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
            row = db.execute("SELECT status,question_id,payload,task_id FROM runs WHERE run_id=?", (run_id,)).fetchone()
            if not row:
                raise KeyError(run_id)
            if row["status"] != "waiting" or row["question_id"] != question_id:
                raise Conflict("Answer does not match the current waiting question")
            if limit is not None and self._launches(db, row["task_id"]) >= limit:
                raise Conflict("Launch allowance for this issue is used up")
            now = _now()
            db.execute("INSERT INTO messages(run_id,kind,message_id,question_id,text,created_at) VALUES(?,'answer',?,?,?,?)", (run_id, comment_id, question_id, answer, now))
            payload = json.loads(row["payload"])
            if payload["approval_event_id"] == approval_event_id:
                raise Conflict("A new human approval is required for an answer")
            if db.execute("SELECT 1 FROM continuations WHERE approval=?", (approval_event_id,)).fetchone():
                raise Conflict("Approval already consumed")
            db.execute("INSERT INTO continuations VALUES (?,?)", (approval_event_id, run_id))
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

    def acknowledge(self, run_id: str, updated_at: str, outcome: str = "delivered") -> None:
        # A late receipt for a question must never hide a newer result.
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            inserted = db.execute(
                "INSERT OR IGNORE INTO result_receipts(run_id,updated_at) "
                "SELECT run_id,updated_at FROM runs WHERE run_id=? AND updated_at=? "
                "AND result IS NOT NULL", (run_id, updated_at),
            )
            if inserted.rowcount:
                db.execute("INSERT INTO delivery_audit VALUES (?,?,?,?)", (run_id, updated_at, outcome, _now()))
            elif not db.execute("SELECT 1 FROM result_receipts WHERE run_id=? AND updated_at=?",
                                (run_id, updated_at)).fetchone():
                raise Conflict("Result changed before receipt")
            db.commit()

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
