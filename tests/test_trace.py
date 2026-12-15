import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from runner.isolation.trace_files import Trace, unpack
from runner.store import TaskStore


class TraceTests(unittest.TestCase):
    def test_command_metadata_only(self):
        trace = Trace()
        for command in ("cat nope.py", "/bin/bash -lc 'cat /workspace/example.py'",
                        "cat .env", "cat ../escape", "cat /home/user/path",
                        "cat secrets.txt", "cat file && echo hidden"):
            trace.command(json.dumps({"type": "item.completed", "item": {
                "type": "command_execution", "command": command, "exit_code": 1,
                "aggregated_output": "private text"}}))
        self.assertEqual(trace.record(), {"gaps": True, "events": [
            ["cat_failed", "nope.py"], ["cat_failed", "example.py"]]})

    def test_host_validation_and_limits(self):
        events = [["claim", "x"], ["access", "../x"], ["access", "C:/Users/me"],
                  ["access", "a.key"], ["access", ".git/config"]]
        events += [["modify", str(i)] for i in range(150)]
        final, trace = unpack(json.dumps(dict(final="ok", events=events, gaps=False)))
        self.assertEqual(final, "ok")
        self.assertTrue(trace["gaps"])
        self.assertEqual(trace["events"], [["modify", str(i)] for i in range(128)])
        self.assertEqual(unpack("broken"), ("", {"events": [], "gaps": True}))

    def test_private_history_survives_restart_and_is_bounded(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "runner.sqlite3"
            store = TaskStore(path)
            store.submit(dict(task_id="owner/repo#1", run_id="run", repository="owner/repo",
                              issue_number=1, issue_author="owner", title="Example",
                              specification="Fixture", approval_event_id="41"), "delivery")
            with closing(sqlite3.connect(path)) as db, db:
                db.executemany("INSERT INTO file_traces(run_id,created_at,trace) VALUES ('run','t',?)",
                               [("{}",)] * 200)
            store.record_trace("run", {"events": [["access", "sample.py"]], "gaps": False})
            self.assertNotIn("sample.py", json.dumps(TaskStore(path).get("run")))
            with closing(sqlite3.connect(path)) as db:
                self.assertEqual(db.execute("SELECT COUNT(*) FROM file_traces").fetchone()[0], 200)
                self.assertIn("sample.py", db.execute("SELECT trace FROM file_traces ORDER BY id DESC").fetchone()[0])
