"""Local review-only listener. The bearer token stays in n8n."""
import argparse
from pathlib import Path

from .service import RunnerConfig, create_server
from .store import TaskStore


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--repository", required=True)
    parser.add_argument("--author", required=True)
    parser.add_argument("--limit", type=int, default=0)
    parser.add_argument("--allow-fix", action="store_true")
    args = parser.parse_args()
    root = args.root.resolve(strict=True)
    repo = (root / "checkout").resolve(strict=True)
    digest = (root / "review06.sha256").read_text(encoding="ascii").strip()
    if args.limit < 0 or not (repo / ".git").exists():
        parser.error("Expected a non-negative limit and trusted Git checkout")
    config = RunnerConfig("", args.repository, args.author, repo, args.limit, True, digest, offer_fix=args.allow_fix)
    store = TaskStore(root / "data" / "runner.sqlite3")
    with create_server(config, store, address=("127.0.0.1", 8788)) as server:
        server.serve_forever()


if __name__ == "__main__":
    main()
