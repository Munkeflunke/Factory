"""Serve the first authorized Basic B task from the private runner directory."""
import argparse
from contextlib import contextmanager
import selectors
from http.client import HTTPSConnection
import json
import logging
import re
from pathlib import Path

from .models import CODING, REFINE, REVIEW
from .service import RunnerConfig, create_server
from .store import TaskStore
from .worker import TaskWorker, WorkerConfig

REPOSITORY = "Munkeflunke/Factory"
AUTHOR = "Munkeflunke"


def model_key(settings):
    """Use only the model setting. Never source shell commands or import other settings."""
    values = [line.partition("=")[2].strip().strip("'\"")
              for line in settings.read_text(encoding="utf-8-sig").splitlines()
              if line.startswith("OPENAI_API_KEY=")]
    if len(values) != 1 or not values[0] or not values[0].isascii() or any(
            c.isspace() or not c.isprintable() for c in values[0]):
        raise ValueError("Missing or invalid model configuration")
    return values[0]


def check_models(key):
    for model in sorted({CODING, REVIEW, REFINE}):
        connection = HTTPSConnection("api.openai.com", timeout=15)
        try:
            connection.request("GET", "/v1/models/" + model, headers={"Authorization": "Bearer " + key})
            response = connection.getresponse()
            if response.status != 200 or json.load(response).get("id") != model:
                raise RuntimeError(f"Model metadata check failed for {model} (HTTP {response.status})")
            print(f"{model} metadata verified")
        finally:
            connection.close()


@contextmanager
def factory_servers(root, store, worker, *, enable_build, review_limit, allow_fix,
                    build_port=8787, review_port=8788, continuation=None, issue_limit=1,
                    launch_limit=1, base_branch="main", until_done=False):
    """Bind both loopback endpoints before admitting work or recovering a run."""
    if not 1 <= issue_limit <= 5:
        raise ValueError("Invalid issue allowance")
    if not 1 <= launch_limit <= 5:
        raise ValueError("Invalid launch allowance")
    if until_done:
        if not allow_fix or not enable_build:
            raise ValueError("Continuing until done requires build and correction permission")
        launch_limit = issue_limit = 0
    elif review_limit not in (0, 1, 2) or (review_limit == 2) != allow_fix:
        raise ValueError("A second review requires exactly one authorized correction")
    if allow_fix and not enable_build:
        raise ValueError("A correction requires build permission")
    if not (root / "checkout" / ".git").exists():
        raise ValueError("Expected the trusted checkout under the runner root")
    build_digest = (root / "basic-b.sha256").read_text(encoding="ascii").strip()
    review_digest = (root / "review06.sha256").read_text(encoding="ascii").strip()
    if build_digest == review_digest:
        raise ValueError("Build and review credentials must be distinct")
    build = RunnerConfig("", REPOSITORY, AUTHOR, build_digest=build_digest,
                         enable_first_build=enable_build, offer_fix=allow_fix, continuation=continuation,
                         issue_limit=issue_limit, launch_limit=launch_limit,
                         base_branch=base_branch)
    review = RunnerConfig("", REPOSITORY, AUTHOR, repository_path=root / "checkout",
                          review_only=True, review_digest=review_digest,
                          review_limit=None if until_done else review_limit * issue_limit,
                          offer_fix=allow_fix, issue_limit=issue_limit, launch_limit=launch_limit)
    with create_server(build, store, worker.wake, ("127.0.0.1", build_port)) as tasks:
        with create_server(review, store, address=("127.0.0.1", review_port)) as reviews:
            if enable_build:
                worker.start()
            try:
                yield tasks, reviews
            finally:
                if enable_build:
                    worker.stop()


def serve(servers, stop=None):
    """Multiplex both HTTP listeners. Each accepted request has its own handler."""
    with selectors.DefaultSelector() as selector:
        for server in servers:
            selector.register(server, selectors.EVENT_READ)
        while stop is None or not stop.is_set():
            for event, _ in selector.select(timeout=0.25):
                event.fileobj.handle_request()


def main(argv=None, *, unified=False):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--model-settings", type=Path)
    parser.add_argument("--verify-models", action="store_true")
    parser.add_argument("--enable-build", action="store_true")
    parser.add_argument("--allow-fix", action="store_true")
    parser.add_argument("--factory-issue", type=int, action="append", default=[],
                        help="Let this issue edit Factory itself. Every other issue is limited to its own folder in application/.")
    parser.add_argument("--base-branch", default="main",
                        help="Existing GitHub branch that issue branches start from and PRs target")
    parser.add_argument("--request-limit", type=int, default=60, choices=range(1, 101), metavar="1-100",
                        help="Model requests allowed in one coding launch")
    parser.add_argument("--max-output-tokens", type=int, default=32768, choices=range(1024, 65537),
                        metavar="1024-65536", help="Output tokens allowed in one model reply")
    if unified:
        parser.add_argument("--issue-limit", type=int, default=1, choices=range(1, 6))
        parser.add_argument("--launch-limit", type=int, default=1, choices=range(1, 6),
                            help="Coding launches per issue. Each needs its own fresh human approval")
        parser.add_argument("--until-done", action="store_true",
                            help="No issue or round limit. Each build still needs a new human Approved label")
        parser.add_argument("--continue-approval", help="One GitHub approval event ID for a resume or stuck retry")
        parser.add_argument("--review-limit", type=int, default=0, choices=(0, 1, 2))
    args = parser.parse_args(argv)
    if unified and args.continue_approval and (not args.enable_build or not args.continue_approval.isdecimal()):
        parser.error("Continuation requires --enable-build and a numeric approval event ID")
    if (not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,99}", args.base_branch)
            or re.fullmatch(r"issue-\d+", args.base_branch)):
        parser.error("Invalid base branch")
    root = args.root.resolve(strict=True)
    key = ""
    if args.enable_build or args.verify_models:
        if not args.model_settings or not args.model_settings.is_file():
            parser.error("Provide private model configuration outside the checkout")
        if args.model_settings.resolve().is_relative_to(root / "checkout"):
            parser.error("Private settings cannot be in the coding checkout")
        key = model_key(args.model_settings)
    if args.verify_models:
        check_models(key)
        return
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    store = TaskStore(root / "data" / "runner.sqlite3")
    worker = TaskWorker(store, WorkerConfig(repository_path=root / "checkout", workspace_root=root / "workspaces",
                                           data_path=root / "data", repository=REPOSITORY, model=CODING,
                                           base_ref="refs/remotes/origin/" + args.base_branch, require_building=True,
                                           factory_issues=tuple(args.factory_issue),
                                           model_key=key, request_limit=args.request_limit,
                                           max_output_tokens=args.max_output_tokens, agent_timeout_seconds=1800))
    if unified:
        with factory_servers(root, store, worker, enable_build=args.enable_build,
                             review_limit=args.review_limit, allow_fix=args.allow_fix,
                             continuation=args.continue_approval, issue_limit=args.issue_limit,
                             launch_limit=args.launch_limit, until_done=args.until_done,
                             base_branch=args.base_branch) as servers:
            logging.info("Factory runner ready on loopback ports 8787 and 8788")
            try:
                serve(servers)
            except KeyboardInterrupt:
                pass
        return
    digest = (root / "basic-b.sha256").read_text(encoding="ascii").strip()
    config = RunnerConfig("", REPOSITORY, AUTHOR, build_digest=digest, enable_first_build=args.enable_build,
                          offer_fix=args.allow_fix, base_branch=args.base_branch)
    with create_server(config, store, on_submit=worker.wake) as server:
        if args.enable_build:
            worker.start()
        try:
            server.serve_forever()
        finally:
            if args.enable_build:
                worker.stop()


if __name__ == "__main__":
    main()
