import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from runner.github import reviewed_feedback
from runner.review import step
from runner.service import RunnerConfig
from runner.store import Conflict, TaskStore
from runner.worker import TaskWorker, WorkerConfig


class FixPassTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        root = Path(directory.name)
        self.store = TaskStore(root / "test.sqlite3")
        self.config = RunnerConfig("", "owner/repo", "human", root, 2, True, offer_fix=True)
        self.task = dict(task_id="owner/repo#7", run_id="first", repository="owner/repo",
                         issue_number=7, issue_author="human", title="Example",
                         specification="## Acceptance criteria\n- [ ] Reject empty input\n## Open questions\nNone",
                         approval_event_id="41")
        self.second = dict(self.task, run_id="second", approval_event_id="42")
        self.store.reserve_first_issue("owner/repo", 7)
        self.store.submit(self.task, "initial", first_only=True)
        self.store.claim_next()
        self.head = "a" * 40
        self.result = dict(status="done", branch="issue-7", commit=self.head, test_command=["test"],
                           test_exit_code=0, test_output="1 passed", test_output_truncated=False, test_timed_out=False)
        self.store.finish("first", "done", self.result)
        self.pull = dict(issue=7, pr=8, sha=self.head, base="b" * 40)
        self.finding = dict(path="file.py", side="new", line=1, severity="medium",
                            impact="Empty string passes", fix="Reject empty string",
                            regression_test="Expect ValueError for empty input")
        self.report = dict(previous=[], criteria=[dict(criterion=1, citation=dict(path="file.py", side="new", line=1), status="defect", evidence="Missing check",
                                          missing_tests="Check empty string")], findings=[self.finding])
        self.repo = dict(full_name="owner/repo")
        self.pr = dict(number=8, head=dict(repo=self.repo, sha=self.head, ref="issue-7"),
                       base=dict(repo=self.repo, sha=self.pull["base"], ref="main"))
        self.event = dict(id=42, event="labeled", label={"name": "Approved"},
                          actor={"login": "human"}, created_at="2026-12-14T20:10:00Z")

    def prepare(self):
        diff = "diff --git a/file.py b/file.py\n--- a/file.py\n+++ b/file.py\n@@ -1 +1 @@\n-old\n+new"
        with patch("runner.review.local_diff", return_value=diff):
            return step(self.store, self.config, "prepare", dict(pulls=[self.pull], model="gpt-4.1-mini"))

    def post(self, receipt=True):
        self.claim = self.prepare()["claim"]
        self.comment = step(self.store, self.config, "render",
                            dict(claim=self.claim, report=self.report))["comment"]
        if receipt:
            step(self.store, self.config, "receipt", dict(claim=self.claim, comment_id=123))

    def submit(self):
        context = self.store.correction_context(self.second, "fix")
        return self.store.submit(self.second, "fix", first_only=True, allow_fix=True,
                                 verified=context[1] if context else None)

    def verify(self, **changes):
        item = dict(body=self.comment, id=123, user={"login": "munkeflunke-factory-agent[bot]"},
                    created_at="2026-12-14T20:00:00Z", updated_at="2026-12-14T20:00:00Z")
        item.update(changes)
        with patch("runner.github.pages", side_effect=[[self.event], [self.pr], [item], [], []]):
            return reviewed_feedback(dict(self.second, review_fix=self.store.fix_for_run("second")), self.head)

    def test_receipt_approval_and_single_fix_limit(self):
        self.post(receipt=False)
        with self.assertRaises(Conflict):
            self.submit()
        step(self.store, self.config, "receipt", dict(claim=self.claim, comment_id=123))
        self.assertIn("F1 | MEDIUM", self.comment)
        self.assertIn(self.finding["regression_test"], self.comment)
        for override in (dict(approval_event_id="41"), dict(specification="swapped")):
            with self.assertRaises(Conflict):
                self.store.submit({**self.second, **override}, "fix", first_only=True, allow_fix=True)
        with self.assertRaises(Conflict):
            self.store.submit(self.second, "fix", first_only=True)
        self.submit()
        self.assertEqual(self.submit()["run_id"], "second")
        self.assertEqual(self.verify(), [])
        link = TaskStore(self.store.path).fix_for_run("second")
        self.assertEqual(link["findings"], [dict(self.finding, id="F1")])
        worker = TaskWorker(self.store, WorkerConfig(repository_path=self.config.repository_path,
                                                    workspace_root=self.config.repository_path))
        prompt = worker._prompt(dict(self.second, review_fix=link), "second")
        self.assertIn(self.finding["fix"], prompt)
        self.assertNotIn(link["comment_hash"], prompt)
        self.store.claim_next()
        self.pull["sha"] = "c" * 40
        self.store.finish("second", "done", dict(self.result, commit=self.pull["sha"], revision_pr=8,
                                                  regression_proven=False))
        next_review = self.prepare()
        sent = json.loads(next_review["request"]["input"])
        self.assertEqual(sent["previous_findings"], link["findings"])
        self.assertIn("+new", sent["revision_diff"])
        self.assertIs(sent["regression_proven"], False)
        self.assertIn("describe the PREVIOUS version", next_review["request"]["instructions"])
        self.report["previous"] = [dict(id="F1", status="remaining", evidence="Still missing")]
        text = step(self.store, self.config, "render", dict(claim=next_review["claim"], report=self.report))
        self.assertNotIn("Send these fixes", text["comment"])
        self.assertIn("Weak regression tests", text["comment"])
        self.assertNotIn("Weak regression tests", self.comment)
        with self.assertRaises(Conflict):
            self.store.submit(dict(self.second, run_id="third", approval_event_id="43"),
                              "third", first_only=True, allow_fix=True)

    def test_no_fix_for_empty_findings(self):
        self.report["criteria"][0].update(status="unknown", citation=None)
        self.report["findings"] = []
        self.post()
        with self.assertRaises(Conflict):
            self.submit()

    def test_stale_review_or_untrusted_approval_fails(self):
        self.post()
        self.submit()
        for change in (dict(body="edited"), dict(id=5), dict(user={"login": "other"}),
                       dict(created_at="2026-12-14T20:20:00Z"), dict(updated_at="2026-12-14T20:20:00Z")):
            with self.assertRaises(RuntimeError):
                self.verify(**change)
        with patch("runner.github.pages", side_effect=[[self.event], []]), self.assertRaises(RuntimeError):
            reviewed_feedback(dict(self.second, review_fix=self.store.fix_for_run("second")), self.head)
        self.pr["head"]["sha"] = "d" * 40
        with self.assertRaises(RuntimeError):
            self.verify()
        self.pr["head"]["sha"] = self.head
        self.event["actor"]["login"] = "other"
        with self.assertRaises(RuntimeError):
            self.verify()
