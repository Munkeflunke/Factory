import json
import sqlite3
import subprocess
import tempfile
import unittest
from contextlib import closing
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from runner.models import REVIEW
from runner.github import reviewed_feedback
from runner.review import step
from runner.service import RunnerConfig
from runner.store import Conflict, TaskStore
from runner.worker import CommandResult, TaskWorker, WorkerConfig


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
            return step(self.store, self.config, "prepare", dict(pulls=[self.pull], model=REVIEW))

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
        with patch("runner.github.pages", side_effect=[[self.event], [self.pr], [], [item], [], []]):
            return reviewed_feedback(dict(self.second, review_fix=self.store.fix_for_run("second")), self.head)

    def test_preview_in_review_receipt(self):
        image = "![Desktop](https://raw.githubusercontent.com/example/desktop.jpg)"
        with patch("runner.review.with_preview", side_effect=lambda store, row, text: text + "\n\n" + image):
            self.post()
        self.submit()
        self.assertIn(image, self.comment)
        self.assertEqual(self.verify(), [])
        with self.assertRaises(RuntimeError):
            self.verify(body=self.comment.replace(image, ""))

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

    def test_rounds_continue_until_the_human_stops(self):
        self.config = replace(self.config, review_limit=None, launch_limit=0)
        self.post()
        heads = [self.head]
        for number, letter in enumerate("cdef", 2):
            run = dict(self.task, run_id=f"run{number}", approval_event_id=str(50 + number))
            key = f"approved:{50 + number}"
            head, fix, after = self.store.correction_context(run, key, repeat=True)
            self.assertEqual((head, fix["findings"][0]["id"]), (heads[-1], "F1"))
            self.assertEqual(after, "41" if number == 2 else str(49 + number))
            with self.assertRaises(Conflict):  # The same approval never starts a second build.
                self.store.correction_context(dict(run, approval_event_id=after), "replay", repeat=True)
            self.store.submit(run, key, first_only=True, allow_fix=True, verified=fix, repeat_fix=True)
            self.store.claim_next()
            heads.append(letter * 40)
            self.store.finish(run["run_id"], "done", dict(self.result, commit=heads[-1], revision_pr=8))
            self.pull["sha"] = heads[-1]
            self.report["previous"] = [dict(id="F1", status="remaining", evidence="Still missing")]
            self.post()
            self.assertIn("Send these fixes", self.comment)

    def test_every_round_receives_all_human_feedback(self):
        events = [dict(self.event, id=n, created_at=f"2026-12-14T20:{n}:00Z") for n in (10, 20)]
        comments = [dict(body=text, html_url="u", user={"login": "human"}, created_at=f"2026-12-14T20:{minute}:00Z")
                    for text, minute in (("handled", "05"), ("new", "15"), ("too late", "25"))]
        issue = [dict(comments[0], body="on the issue", created_at="2026-12-14T20:12:00Z"),
                 dict(comments[0], body="before the first build", created_at="2026-12-14T20:01:00Z"),
                 dict(comments[0], body="stranger", user={"login": "other"}, created_at="2026-12-14T20:12:00Z")]
        payload = dict(self.task, approval_event_id="20")
        with patch("runner.github.pages", side_effect=[events, [self.pr], issue, comments, [], []]):
            feedback = reviewed_feedback(payload, self.head, after="10")
        self.assertEqual([(f["body"], f.get("earlier", False)) for f in feedback],
                         [("handled", True), ("on the issue", False), ("new", False)])
        with patch("runner.github.pages", side_effect=[events, [self.pr], [], comments[:1], [], []]):
            with self.assertRaises(RuntimeError):  # Nothing new to fix.
                reviewed_feedback(payload, self.head, after="10")
        with patch("runner.github.pages", side_effect=[events, [], issue]):  # First build got stuck, no PR yet.
            self.assertEqual([f["body"] for f in reviewed_feedback(payload, self.head)], ["on the issue"])

    def test_failed_correction_can_be_retried_with_more_explanation(self):
        root = self.config.repository_path
        space = root / "space"
        space.mkdir()

        def git(*args):
            return subprocess.check_output(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *args],
                                           cwd=space, text=True, stderr=subprocess.DEVNULL).strip()
        git("init", "-q", "-b", "main")
        git("commit", "-q", "--allow-empty", "-m", "base")
        git("checkout", "-q", "-b", "issue-7")
        app = space / "application/issue-7-example"
        app.mkdir(parents=True)
        (app / "app.py").write_text("1")
        git("add", ".")
        git("commit", "-qm", "reviewed")
        reviewed = git("rev-parse", "HEAD")
        with closing(sqlite3.connect(self.store.path)) as db:
            db.execute("UPDATE runs SET result=?", (json.dumps(dict(self.result, commit=reviewed)),))
            db.commit()
        worker = TaskWorker(self.store, WorkerConfig(space, root / "work"))
        edits, exits, pushed, feedback = iter("23"), iter((1, 0)), [], [["first"]]
        worker._prepare_workspace = lambda payload: space
        worker._application_folder = lambda payload: "application/issue-7-example"

        def codex(workspace, run_id, payload):
            self.seen = payload["feedback"]
            self.failure = payload["previous_failure"]
            (app / "app.py").write_text(next(edits))
            return dict(status="done", summary="Fixed"), "", CommandResult(0, "", False, False)
        worker._codex = codex
        worker._acceptance = lambda *_: CommandResult(next(exits, 0), "Ran 1 test in 1s\n\nOK", False, False)
        worker._browser_check = lambda *_: dict(kind="static", problems=[], failed_requests=[], screenshots=[])
        worker._tests_use_application = lambda *_: True
        worker._push = lambda workspace, branch: pushed.append(git("rev-parse", "HEAD"))
        worker._regression_proven = lambda workspace, previous, payload: self.assertEqual(previous, reviewed)
        verified = dict(pr=8, sha=reviewed, base="b" * 40, findings=[], human=True, feedback=["first"], after="41")
        self.store.submit(self.second, "fix", first_only=True, allow_fix=True, verified=verified, repeat_fix=True)
        with patch("runner.worker.reviewed_feedback", side_effect=lambda payload, head, **_: (
                self.assertEqual(head, reviewed), feedback[-1])[1]):
            worker._execute("second", self.store.claim_next()["payload"])
            self.assertEqual((self.store.get("second")["status"], pushed), ("stuck", []))
            feedback.append(["first", "more detail"])
            self.assertTrue(self.store.continues_stuck(dict(self.second, approval_event_id="43"), "approved:43"))
            self.store.retry(dict(self.second, approval_event_id="43"))
            worker._execute("second", self.store.claim_next()["payload"])
        self.assertEqual(self.store.get("second")["status"], "done", self.store.get("second"))
        self.assertEqual((self.seen, len(pushed)), (["first", "more detail"], 1))
        self.assertIn("Independent acceptance failed", self.failure)
        self.assertEqual(self.store.fix_for_run("second")["feedback"], ["first", "more detail"])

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
        with patch("runner.github.pages", side_effect=[[self.event], [], []]), self.assertRaises(RuntimeError):
            reviewed_feedback(dict(self.second, review_fix=self.store.fix_for_run("second")), self.head)
        self.pr["head"]["sha"] = "d" * 40
        with self.assertRaises(RuntimeError):
            self.verify()
        self.pr["head"]["sha"] = self.head
        self.event["actor"]["login"] = "other"
        with self.assertRaises(RuntimeError):
            self.verify()
