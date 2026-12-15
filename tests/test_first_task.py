"""Exercise the authenticated one-task gate without a model or worker."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import hashlib
from http.client import HTTPConnection
import json
from pathlib import Path
import secrets
import tempfile
import threading
import unittest
import uuid

from runner.service import RunnerConfig, create_server
from runner.store import TaskStore


class FirstTaskTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.store = TaskStore(Path(folder.name) / "runner.sqlite3")
        self.token = secrets.token_hex(32)
        self.request = dict(repository="owner/repo", number=4, author="human", model="gpt-4.1-mini")
        self.task = dict(repository="owner/repo", issue_number=4, issue_author="human",
                         task_id="owner/repo#4", run_id=str(uuid.uuid4()), title="First",
                         specification="Fixture", approval_event_id="123")

    def start(self, enabled):
        digest = hashlib.sha256(self.token.encode()).hexdigest()
        config = RunnerConfig("", "owner/repo", "human", build_digest=digest, enable_first_build=enabled)
        server = create_server(config, self.store, address=("127.0.0.1", 0))
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        threading.Thread(target=server.serve_forever, kwargs={"poll_interval": .03}, daemon=True).start()
        self.port = server.server_port

    def send(self, path, body=None, key="delivery", valid=True):
        headers = {"Idempotency-Key": key}
        if valid:
            headers["Authorization"] = "Bearer " + self.token
        with closing(HTTPConnection("127.0.0.1", self.port, timeout=5)) as client:
            client.request("POST" if body else "GET", "/v1/" + path,
                           body=json.dumps(body) if body else None, headers=headers)
            response = client.getresponse()
            return response.status, json.loads(response.read())

    def test_isolated_scope(self):
        self.start(False)
        self.assertEqual(self.send("active", valid=False)[0], 401)
        self.assertFalse(self.send("active")[1]["build_enabled"])
        self.assertEqual(self.send("tasks", self.task)[0], 403)
        for override in (dict(author="other"), dict(model="other"), dict(repository="other/repo")):
            self.assertEqual(self.send("refinements/first", {**self.request, **override})[0], 403)
        self.assertIsNone(self.store.first_issue("owner/repo"))

    def test_concurrent_reservations_and_replay(self):
        self.start(True)
        self.assertEqual(self.send("tasks", self.task)[0], 409)
        with ThreadPoolExecutor(max_workers=2) as pool:
            replies = list(pool.map(lambda _: self.send("refinements/first", self.request), range(2)))
        self.assertEqual(sum(body["reserved"] for _, body in replies), 1)
        self.assertEqual(TaskStore(self.store.path).first_issue("owner/repo"), 4)
        self.assertEqual(self.send("active")[1]["issue"], 4)
        self.assertEqual(self.send("tasks", dict(self.task, issue_number=5, task_id="owner/repo#5"))[0], 409)
        self.assertEqual(self.send("tasks", self.task)[0], 202)
        self.assertEqual(self.send("tasks", self.task)[0], 202)
        claimed = self.store.claim_next()
        self.store.finish(claimed["run_id"], "stuck", {"status": "stuck"})
        self.assertEqual(self.send("tasks", dict(self.task, run_id=str(uuid.uuid4())), key="retry")[0], 409)
        self.assertEqual(self.send("tasks/" + claimed["run_id"] + "/resume", {"approval_event_id": "234"})[0], 403)
        self.assertIsNone(self.store.claim_next())
