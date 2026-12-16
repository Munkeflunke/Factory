"""Validated environment configuration for the trusted runner service."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path

from .models import CODING


def _command(name: str, default: list[str]) -> tuple[str, ...]:
    raw = os.environ.get(name)
    if not raw:
        return tuple(default)
    try:
        value = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ValueError(f"{name} must be a JSON string array") from exc
    if not isinstance(value, list) or not value or not all(isinstance(part, str) and part for part in value):
        raise ValueError(f"{name} must be a non-empty JSON string array")
    return tuple(value)


def _integer(name: str, default: int, maximum: int) -> int:
    try:
        value = int(os.environ.get(name, str(default)))
    except ValueError as exc:
        raise ValueError(f"{name} must be an integer") from exc
    if not 1 <= value <= maximum:
        raise ValueError(f"{name} must be between 1 and {maximum}")
    return value


@dataclass(frozen=True)
class AppConfig:
    token: str
    repository: str
    author: str
    repository_path: Path
    data_path: Path
    workspace_root: Path
    base_ref: str
    model_key: str
    model: str
    request_limit: int
    test_command: tuple[str, ...]
    agent_timeout_seconds: int
    test_timeout_seconds: int
    bind: str
    port: int


def load_config() -> AppConfig:
    token = os.environ.get("FACTORY_RUNNER_TOKEN", "")
    if len(token.encode("utf-8")) < 32:
        raise ValueError("FACTORY_RUNNER_TOKEN must contain at least 32 characters")
    owner = os.environ.get("FACTORY_GITHUB_OWNER", "")
    repo = os.environ.get("FACTORY_GITHUB_REPO", "")
    repository = f"{owner}/{repo}"
    if not owner or not repo or any(part in owner + repo for part in " /\\?#"):
        raise ValueError("FACTORY_GITHUB_OWNER and FACTORY_GITHUB_REPO must be valid GitHub names")
    author = os.environ.get("FACTORY_GITHUB_AUTHOR", "")
    if not author:
        raise ValueError("FACTORY_GITHUB_AUTHOR is required")
    repo_path_raw = os.environ.get("FACTORY_REPOSITORY_PATH", "")
    if not repo_path_raw:
        raise ValueError("FACTORY_REPOSITORY_PATH is required")
    repository_path = Path(repo_path_raw).expanduser().resolve()
    if not repository_path.is_dir():
        raise ValueError("FACTORY_REPOSITORY_PATH must be an existing directory")
    data_path = Path(os.environ.get("FACTORY_RUNNER_DATA_DIR", "runner/data")).expanduser().resolve()
    workspace_root = Path(os.environ.get("FACTORY_RUNNER_WORKSPACES_DIR", str(data_path / "workspaces"))).expanduser().resolve()
    base_ref = os.environ.get("FACTORY_BASE_REF", "main")
    if not base_ref or base_ref.startswith("-"):
        raise ValueError("FACTORY_BASE_REF is invalid")
    return AppConfig(
        token=token,
        repository=repository,
        author=author,
        repository_path=repository_path,
        data_path=data_path,
        workspace_root=workspace_root,
        base_ref=base_ref,
        model_key=os.environ.get("OPENAI_API_KEY", ""),
        model=os.environ.get("FACTORY_AGENT_MODEL", CODING),
        request_limit=_integer("FACTORY_MODEL_REQUEST_LIMIT", 60, 100),
        test_command=_command("FACTORY_ACCEPTANCE_COMMAND", ["python", "-m", "unittest", "discover", "-s", "application/tests", "-v"]),
        agent_timeout_seconds=_integer("FACTORY_AGENT_TIMEOUT_SECONDS", 1800, 1800),
        test_timeout_seconds=_integer("FACTORY_TEST_TIMEOUT_SECONDS", 600, 1800),
        bind=os.environ.get("FACTORY_RUNNER_BIND", "127.0.0.1"),
        port=_integer("FACTORY_RUNNER_PORT", 8787, 65535),
    )
