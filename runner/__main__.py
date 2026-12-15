"""Start the local Factory Basic B runner."""

from __future__ import annotations

import logging
import sys

from .config import load_config
from .service import RunnerConfig, create_server
from .store import TaskStore
from .worker import TaskWorker, WorkerConfig


def main() -> None:
    if sys.argv[1:2] == ["serve"]:
        from .first_task import main as serve_factory
        serve_factory(sys.argv[2:], unified=True)
        return
    config = load_config()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    store = TaskStore(config.data_path / "runner.sqlite3")
    worker = TaskWorker(
        store,
        WorkerConfig(
            repository_path=config.repository_path,
            workspace_root=config.workspace_root,
            base_ref=config.base_ref,
            model_key=config.model_key,
            model=config.model,
            request_limit=config.request_limit,
            test_command=config.test_command,
            agent_timeout_seconds=config.agent_timeout_seconds,
            test_timeout_seconds=config.test_timeout_seconds,
            repository=config.repository,
            data_path=config.data_path,
        ),
    )
    server = create_server(
        RunnerConfig(config.token, config.repository, config.author),
        store,
        on_submit=worker.wake,
        address=(config.bind, config.port),
    )
    worker.start()
    logging.getLogger("factory.runner").info("runner listening on %s:%d", config.bind, config.port)
    try:
        server.serve_forever(poll_interval=0.5)
    except KeyboardInterrupt:
        pass
    finally:
        server.shutdown()
        server.server_close()
        worker.stop()


if __name__ == "__main__":
    main()
