"""Bearer-authenticated asynchronous HTTP API used by n8n."""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
import subprocess
import re
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Callable
from pathlib import Path
from .github import failure_delivery, reviewed_feedback
from .models import REFINE
from .review import step
from urllib.parse import parse_qs, urlsplit

from .store import Busy, Conflict, TaskStore


MAX_BODY_BYTES = 64 * 1024
RUN_ID = re.compile(r"(?i)[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}")
logger = logging.getLogger("factory.runner.http")


class ValidationError(Exception):
    """The trusted orchestration payload violates runner policy."""


@dataclass(frozen=True)
class RunnerConfig:
    token: str
    repository: str
    author: str
    repository_path: Path | None = None
    review_limit: int | None = None
    review_only: bool = False
    review_digest: str | None = None
    build_digest: str | None = None
    enable_first_build: bool = False
    offer_fix: bool = False
    continuation: str | None = None
    issue_limit: int = 1  # 0 accepts any number of issues.
    launch_limit: int = 1  # 0 lets the human continue until they merge. Every launch needs a new approval.
    base_branch: str = "main"


def verified_failure(store, config, row):
    payload = store.payload(row["run_id"])
    if (payload["repository"].casefold() != config.repository.casefold()
            or payload["issue_author"] != config.author):
        raise Conflict("Failure outside configured repository or author")
    try:
        return failure_delivery(payload, row)
    except (RuntimeError, ValueError, OSError, KeyError, subprocess.SubprocessError) as exc:
        raise Conflict("GitHub failure delivery could not be verified. Result retained.") from exc


def admit_task(store, config, payload, key):
    if not config.build_digest:
        return store.submit(payload, key)
    if payload["issue_number"] not in store.authorized_issues(config.repository, config.issue_limit):
        raise Conflict("Outside authorized issue scope")
    if config.continuation == payload["approval_event_id"]:
        return store.retry(payload)
    if config.launch_limit != 1 and store.continues_stuck(payload, key):
        return store.retry(payload, config.launch_limit or None)
    verified = None
    if config.offer_fix:
        candidate = store.correction_context(payload, key, repeat=config.launch_limit == 0)
        if candidate:
            head, fix, after = candidate
            try:
                if fix:
                    feedback = reviewed_feedback(dict(payload, review_fix=fix), head, base=config.base_branch, after=after)
                    verified = dict(fix, feedback=feedback, after=after)
                else:
                    verified = dict(reviewed_feedback(payload, head, human_request=True, base=config.base_branch,
                                                      after=after), after=after)
            except (RuntimeError, OSError, KeyError, ValueError) as exc:
                raise Conflict("Could not verify the current PR, feedback and approval") from exc
    return store.submit(payload, key, first_only=True, allow_fix=config.offer_fix, verified=verified,
                        issue_limit=config.issue_limit, repeat_fix=config.launch_limit == 0)


def validate_submission(payload: dict, repository: str, author: str) -> dict:
    if not isinstance(payload, dict):
        raise ValidationError("Task body must be a JSON object")
    required = {"approval_event_id", "task_id", "run_id", "repository", "issue_number", "issue_author", "title", "specification"}
    if set(payload) != required:
        missing = sorted(required - set(payload))
        extra = sorted(set(payload) - required)
        raise ValidationError(f"Task fields invalid (missing={missing}, extra={extra})")
    if any(not isinstance(payload[k], str) for k in required - {"issue_number"}):
        raise ValidationError("All task fields except issue_number must be strings")
    if not re.fullmatch(r"[1-9][0-9]{0,20}", payload["approval_event_id"]):
        raise ValidationError("Approval event ID required")
    number = payload["issue_number"]
    if isinstance(number, bool) or not isinstance(number, int) or number < 1:
        raise ValidationError("issue_number must be a positive integer")
    if str(payload["repository"]).casefold() != repository.casefold():
        raise ValidationError("Repository is not configured for this runner")
    if str(payload["issue_author"]).casefold() != author.casefold():
        raise ValidationError("Issue author is not configured for this runner")
    expected_task_id = f"{repository}#{number}"
    if payload["task_id"].casefold() != expected_task_id.casefold():
        raise ValidationError("task_id must identify the configured repository and issue number")
    if not RUN_ID.fullmatch(str(payload["run_id"])):
        raise ValidationError("run_id must be a UUID")
    for field, limit in (("title", 256), ("specification", 50_000)):
        value = payload[field]
        if not isinstance(value, str) or not value.strip() or len(value) > limit:
            raise ValidationError(f"{field} must be a non-empty string of at most {limit} characters")
    return payload


def create_server(
    config: RunnerConfig,
    store: TaskStore,
    on_submit: Callable[[], None] | None = None,
    address: tuple[str, int] = ("127.0.0.1", 8787),
) -> ThreadingHTTPServer:
    if config.build_digest is not None:
        if config.review_only or config.review_digest or config.token or not re.fullmatch("[a-f0-9]{64}", config.build_digest):
            raise ValueError("Invalid Basic B verifier")
    elif config.review_digest is not None:
        if not config.review_only or config.token or not re.fullmatch("[a-f0-9]{64}", config.review_digest):
            raise ValueError("Invalid review-only verifier")
    elif len(config.token.encode("utf-8")) < 32:
        raise ValueError("FACTORY_RUNNER_TOKEN must contain at least 32 characters")
    if not config.repository or "/" not in config.repository:
        raise ValueError("FACTORY_GITHUB_OWNER and FACTORY_GITHUB_REPO must be configured")
    if not config.author:
        raise ValueError("FACTORY_GITHUB_AUTHOR must be configured")

    class Handler(BaseHTTPRequestHandler):
        server_version = "FactoryRunner/1"

        def log_message(self, fmt: str, *args: object) -> None:
            logger.info("client=%s %s", self.client_address[0], fmt % args)

        def _send(self, status: int, value: dict | list) -> None:
            data = json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(data)

        def _authorized(self) -> bool:
            header = self.headers.get("Authorization", "")
            supplied = header[7:] if header.startswith("Bearer ") else ""
            verifier = config.review_digest or config.build_digest
            if verifier is not None:
                digest = hashlib.sha256(supplied.encode("utf-8")).hexdigest()
                valid = bool(supplied) and hmac.compare_digest(digest, verifier)
            else:
                valid = hmac.compare_digest(supplied.encode("utf-8"), config.token.encode("utf-8"))
            if not valid:
                self._send(401, {"error": "unauthorized"})
                return False
            return True

        def _body(self) -> dict:
            raw_length = self.headers.get("Content-Length")
            if not raw_length:
                raise ValueError("Content-Length is required")
            length = int(raw_length)
            if length < 1 or length > MAX_BODY_BYTES:
                raise ValueError("Request body size is invalid")
            value = json.loads(self.rfile.read(length))
            if not isinstance(value, dict):
                raise ValueError("Request body must be a JSON object")
            return value

        def do_GET(self) -> None:
            if not self._authorized():
                return
            parsed = urlsplit(self.path)
            if config.review_only:
                self._send(403, {"error": "Runner is in review-only mode"})
                return
            if parsed.path == "/v1/active":
                status = {"active": store.active_run()}
                if config.build_digest:
                    status.update(issue=store.first_issue(config.repository),
                                  issues=store.authorized_issues(config.repository, config.issue_limit),
                                  build_enabled=config.enable_first_build)
                self._send(200, status)
                return
            if parsed.path == "/v1/results":
                query = parse_qs(parsed.query)
                if query.get("pending") == ["1"]:
                    pending = store.pending_result()
                    if pending and pending[0]["status"] == "stuck":
                        try:
                            pending[0]["delivery"] = verified_failure(store, config, pending[0])
                        except Conflict as exc:
                            self._send(409, {"error": str(exc)})
                            return
                    self._send(200, pending)
                    return
                since = query.get("since", [""])[0]
                self._send(200, store.results_since(since))
                return
            match = re.fullmatch(r"/v1/tasks/([0-9a-fA-F-]{36})", parsed.path)
            if not match:
                self._send(404, {"error": "not found"})
                return
            try:
                self._send(200, store.get(match.group(1)))
            except KeyError:
                self._send(404, {"error": "run not found"})

        def do_POST(self) -> None:
            if not self._authorized():
                return
            parsed = urlsplit(self.path)
            try:
                body = self._body()
                review = re.fullmatch(r"/v1/reviews/(prepare|render|receipt)", parsed.path)
                if review and config.review_only:
                    self._send(200, step(store, config, review.group(1), body))
                    return
                if config.review_only:
                    self._send(403, {"error": "Runner is in review-only mode"})
                    return
                if parsed.path == "/v1/refinements/first" and config.build_digest:
                    number = body.get("number")
                    if (type(number) is not int or not 1 <= number <= 2**53 - 1
                            or body.get("repository") != config.repository or body.get("author") != config.author
                            or body.get("model") != REFINE):
                        raise ValidationError("Invalid refinement scope")
                    self._send(200, {"reserved": store.reserve_first_issue(config.repository, number, config.issue_limit)})
                    return
                if config.build_digest and (not config.enable_first_build or
                        (parsed.path.endswith("/resume") and
                         config.launch_limit == 1 and
                         (not config.continuation or config.continuation != body.get("approval_event_id")))):
                    raise ValidationError("No build or resume authorized")
                if parsed.path == "/v1/results/ack":
                    if not RUN_ID.fullmatch(str(body.get("run_id", ""))) or not isinstance(body.get("updated_at"), str):
                        raise ValueError("A result receipt requires run_id and updated_at")
                    row = store.get(body["run_id"])
                    if row["updated_at"] != body["updated_at"] or not row["result"]:
                        raise Conflict("Result changed during collection")
                    outcome = "delivered"
                    if row["status"] == "stuck":
                        delivery = verified_failure(store, config, row)
                        if delivery["action"] not in ("delivered", "superseded"):
                            raise Conflict("Stuck label and matching failure comment not confirmed")
                        outcome = delivery.get("reason", "delivered")
                    store.acknowledge(body["run_id"], body["updated_at"], outcome)
                    self._send(200, {"ok": True})
                    return
                if parsed.path == "/v1/tasks":
                    payload = validate_submission(body, config.repository, config.author)
                    key = self.headers.get("Idempotency-Key", "")
                    if not key or len(key) > 200:
                        raise ValueError("A valid Idempotency-Key header is required")
                    result = admit_task(store, config, payload, key)
                    if on_submit:
                        on_submit()
                    self._send(202, result)
                    return
                match = re.fullmatch(r"/v1/tasks/([0-9a-fA-F-]{36})/resume", parsed.path)
                if match:
                    required = {"approval_event_id", "question_id", "answer", "comment_id", "answer_author"}
                    if set(body) != required or any(not isinstance(v, str) or not v.strip() for v in body.values()):
                        raise ValueError("Resume body requires question_id, answer, comment_id, and answer_author")
                    if str(body["answer_author"]).casefold() != config.author.casefold():
                        raise ValidationError("Answer author is not configured for this runner")
                    if not re.fullmatch(r"[1-9][0-9]{0,20}", body["approval_event_id"]):
                        raise ValidationError("Approval event ID required")
                    if config.build_digest:
                        task = store.payload(match.group(1))
                        if (task["repository"] != config.repository or task["issue_author"] != config.author
                                or task["issue_number"] not in store.authorized_issues(config.repository, config.issue_limit)):
                            raise ValidationError("Resume outside authorized issue")
                    result = store.resume(match.group(1), str(body["question_id"]), str(body["answer"]), str(body["comment_id"]), body["approval_event_id"],
                                          None if not config.build_digest or config.continuation == body["approval_event_id"]
                                          else config.launch_limit or None)
                    if on_submit:
                        on_submit()
                    self._send(202, result)
                    return
                self._send(404, {"error": "not found"})
            except Busy as exc:
                self._send(409, {"error": str(exc)})
            except Conflict as exc:
                self._send(409, {"error": str(exc)})
            except ValidationError as exc:
                self._send(403, {"error": str(exc)})
            except (ValueError, json.JSONDecodeError) as exc:
                self._send(400, {"error": str(exc)})
            except KeyError:
                self._send(404, {"error": "run not found"})

    return ThreadingHTTPServer(address, Handler)
