"""Verify the single Factory process without connecting to external services."""
from contextlib import closing
from hashlib import sha256
from http.client import HTTPConnection
import json
from pathlib import Path
import secrets
import socket
import tempfile
import threading
import unittest
from unittest.mock import Mock

from runner.models import REFINE, REVIEW
from runner.first_task import AUTHOR, REPOSITORY, factory_servers, serve
from runner.store import TaskStore


class UnifiedRunnerTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root / "checkout" / ".git").mkdir(parents=True)
        self.store = TaskStore(self.root / "data" / "runner.sqlite3")
        self.worker = Mock()
        self.build = secrets.token_hex(32)
        self.review = secrets.token_hex(32)
        for name, value in (("basic-b", self.build), ("review06", self.review)):
            (self.root / (name + ".sha256")).write_text(sha256(value.encode()).hexdigest(), encoding="ascii")

    def servers(self, **overrides):
        options = dict(enable_build=True, review_limit=1, allow_fix=False, build_port=0, review_port=0)
        return factory_servers(self.root, self.store, self.worker, **{**options, **overrides})

    def call(self, server, token, route, body=None):
        with closing(HTTPConnection("127.0.0.1", server.server_port, timeout=3)) as client:
            client.request("GET" if body is None else "POST", "/v1/" + route,
                           body=json.dumps(body) if body is not None else None,
                           headers={"Authorization": "Bearer " + token})
            response = client.getresponse()
            return response.status, json.loads(response.read())

    def test_one_worker_and_separate_permissions(self):
        with self.servers() as servers:
            builds, reviews = servers
            stop = threading.Event()
            thread = threading.Thread(target=serve, args=(servers, stop), daemon=True)
            thread.start()
            try:
                self.worker.start.assert_called_once_with()
                data = dict(number=4, author=AUTHOR, repository=REPOSITORY, model=REFINE)
                review = dict(pulls=[], model=REVIEW)
                self.assertEqual(self.call(builds, self.review, "active")[0], 401)
                self.assertEqual(self.call(reviews, self.build, "reviews/prepare", review)[0], 401)
                self.assertEqual(self.call(reviews, self.review, "tasks", data)[0], 403)
                self.assertEqual(self.call(reviews, self.review, "results")[0], 403)
                self.assertEqual(self.call(builds, self.build, "reviews/prepare", review)[0], 404)
                self.assertEqual(self.call(builds, self.build, "refinements/first", data),
                                 (200, {"reserved": True}))
                self.assertEqual(self.call(reviews, self.review, "reviews/prepare", review),
                                 (200, {"skipped": []}))
                self.assertEqual(self.call(builds, self.build, "active")[1]["issue"], 4)
                self.assertEqual(self.call(builds, self.build, "results?pending=1"), (200, []))
                self.assertFalse(self.call(builds, self.build, "refinements/first", data)[1]["reserved"])
            finally:
                stop.set()
                thread.join(timeout=3)
            self.assertFalse(thread.is_alive())
        self.worker.stop.assert_called_once_with()
        self.assertEqual(TaskStore(self.store.path).first_issue(REPOSITORY), 4)

    def test_no_partial_start_or_limit_increase(self):
        with socket.socket() as occupied:
            occupied.bind(("127.0.0.1", 0))
            occupied.listen()
            with self.assertRaises(OSError), self.servers(review_port=occupied.getsockname()[1]):
                self.fail("Started without the review endpoint")
        for options in (dict(review_limit=2), dict(allow_fix=True), dict(review_limit=3),
                        dict(until_done=True), dict(until_done=True, allow_fix=True, enable_build=False)):
            with self.assertRaises(ValueError), self.servers(**options):
                self.fail("Accepted inconsistent budget")
        (self.root / "review06.sha256").write_text(sha256(self.build.encode()).hexdigest())
        with self.assertRaises(ValueError), self.servers():
            self.fail("Shared credentials accepted")
        self.worker.start.assert_not_called()
        (self.root / "review06.sha256").write_text(sha256(self.review.encode()).hexdigest())
        with self.servers(until_done=True, allow_fix=True):
            self.worker.start.assert_called_once_with()
