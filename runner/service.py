"""Bearer-authenticated asynchronous HTTP API used by n8n."""

from __future__ import annotations

import hmac
import json
import logging
import re
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Callable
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
    if len(config.token.encode("utf-8")) < 32:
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
            if not hmac.compare_digest(supplied.encode("utf-8"), config.token.encode("utf-8")):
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
            if parsed.path == "/v1/active":
                self._send(200, {"active": store.active_run()})
                return
            if parsed.path == "/v1/results":
                query = parse_qs(parsed.query)
                if query.get("pending") == ["1"]:
                    self._send(200, store.pending_result())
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
                if parsed.path == "/v1/results/ack":
                    if not RUN_ID.fullmatch(str(body.get("run_id", ""))) or not isinstance(body.get("updated_at"), str):
                        raise ValueError("A result receipt requires run_id and updated_at")
                    store.acknowledge(body["run_id"], body["updated_at"])
                    self._send(200, {"ok": True})
                    return
                if parsed.path == "/v1/tasks":
                    payload = validate_submission(body, config.repository, config.author)
                    key = self.headers.get("Idempotency-Key", "")
                    if not key or len(key) > 200:
                        raise ValueError("A valid Idempotency-Key header is required")
                    result = store.submit(payload, key)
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
                    result = store.resume(match.group(1), str(body["question_id"]), str(body["answer"]), str(body["comment_id"]), body["approval_event_id"])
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
