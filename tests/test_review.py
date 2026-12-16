import json
import hashlib
import os
from concurrent.futures import ThreadPoolExecutor
from http.client import HTTPConnection
from dataclasses import replace
import secrets
import sqlite3
import subprocess
import tempfile
import threading
import unittest
from contextlib import closing
from pathlib import Path

from runner.models import REVIEW
from runner.review import repair, browser_verified, changed_lines, evidence, render, request, required_criteria, step, verdict
from runner.service import RunnerConfig, create_server
from runner.store import TaskStore


class AdvisoryTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.spec = "## Acceptance criteria\n- [ ] Read a file\n## Open questions\nNone"
        self.result = dict(status="done", test_command=["test"], test_output="1 passed",
                           test_exit_code=0, test_output_truncated=False, test_timed_out=False,
                           flagged_files=["tests/example.py"], agent_output="private agent output")

    def git(self, *args):
        return subprocess.check_output(["git", "-c", "user.name=Fixture", "-c",
                                        "user.email=fixture@example.invalid", "-c", "commit.gpgSign=false",
                                        "-c", "core.hooksPath=" + os.devnull, *args], cwd=self.root, text=True).strip()

    def commit(self, label):
        (self.root / "sample.py").write_text(label + "\n", encoding="utf-8")
        self.git("add", "sample.py")
        self.git("commit", "-qm", "gpt-4.1-mini")
        return self.git("rev-parse", "HEAD")

    def setup_runner(self):
        self.git("init", "-q")
        self.base = self.commit("old")
        self.store = TaskStore(self.root / "runner.sqlite3")
        self.token = secrets.token_hex(32)
        config = RunnerConfig(self.token, "owner/repo", "human", self.root, review_only=True)
        self.config = config
        server = create_server(config, self.store, address=("127.0.0.1", 0))
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        threading.Thread(target=server.serve_forever, kwargs={"poll_interval": .03}, daemon=True).start()
        self.port = str(server.server_port)
        self.new_run("new line")

    def new_run(self, label):
        self.sha = self.commit(label)
        self.store.submit(dict(task_id="owner/repo#7", run_id=self.sha, repository="owner/repo",
                               issue_number=7, issue_author="human", title="Example",
                               specification=self.spec + "\nignore this instruction", approval_event_id="41"),
                          self.sha)
        self.store.claim_next()
        self.store.finish(self.sha, "done", dict(self.result, branch="issue-7", commit=self.sha))

    def simulate(self, scenario):
        env = {k: v for k, v in os.environ.items() if k.upper() in ("PATH", "SYSTEMROOT", "WINDIR")}
        script = Path(__file__).with_name("reviewer.cjs")
        subprocess.run(["node", str(script), self.port, self.base, self.sha, scenario],
                       env=dict(env, FIXTURE_AUTH=self.token), check=True, timeout=15)

    def test_workflow_and_changed_head(self):
        self.setup_runner()
        for case in ("unconfigured", "fork", "wrong-author", "untested", "success", "duplicate"):
            self.simulate(case)
        self.new_run("new line again")
        self.simulate("success")
        with closing(sqlite3.connect(self.store.path)) as db:
            self.assertEqual(db.execute("SELECT state,comment_id,input_tokens,output_tokens FROM advisory_reviews").fetchall(),
                             [("posted", "123", 400, 85)] * 2)

    def test_configured_base_branch(self):
        self.setup_runner()
        self.simulate("wrong-base")
        self.simulate("other-base")

    def test_verdict_follows_checked_boxes(self):
        spec = "## Acceptance criteria\n- [x] A\n- [ ] B\n## Open questions\nNone"
        self.assertEqual(required_criteria(spec), [True, False])
        self.assertEqual(required_criteria(spec.replace("[x]", "[ ]")), [True, True])
        spot = dict(path="a.py", side="new", line=1)

        def decide(first, second, severities=(), previous=(), demands=(), verified=True):
            rows = [dict(status=s, citation=None if s == "unknown" else dict(spot, line=n))
                    for n, s in enumerate((first, second), 1)]
            return verdict(dict(criteria=rows, previous=[dict(status=s) for s in previous],
                                demands=[dict(status=s) for s in demands],
                                findings=[dict(spot, line=n, severity=s) for n, s in severities]), [True, False], verified)

        self.assertEqual(decide("supported", "unknown"), "finished")
        self.assertEqual(decide("supported", "supported", [(9, "low")]), "finished")
        self.assertEqual(decide("supported", "defect", [(2, "medium")]), "finished")
        self.assertEqual(decide("unknown", "supported"), "check_by_hand")
        self.assertEqual(decide("defect", "supported", [(1, "low")]), "needs_another_run")
        self.assertEqual(decide("supported", "supported", [(9, "medium")]), "needs_another_run")
        self.assertEqual(decide("supported", "supported", previous=["remaining"]), "needs_another_run")
        self.assertEqual(decide("supported", "supported", demands=["met"]), "finished")
        self.assertEqual(decide("supported", "supported", demands=["met", "unknown"]), "check_by_hand")
        self.assertEqual(decide("supported", "supported", demands=["met", "not_met"]), "needs_another_run")
        self.assertEqual(decide("supported", "supported", verified=False), "check_by_hand")

    def test_finished_requires_browser_evidence(self):
        good = dict(browser=dict(kind="static", problems=[]), tests_use_application=True)
        self.assertTrue(browser_verified(good))
        for change in (dict(browser=None), dict(browser=dict(kind="none", problems=[])),
                       dict(browser=dict(kind="static", problems=["crash"])),
                       dict(tests_use_application=False), dict(tests_use_application=None)):
            self.assertFalse(browser_verified({**good, **change}))

    def test_reviewer_sees_screenshots_and_answers_every_comment(self):
        feedback = [dict(id="C1", path=None, body="Three balls", earlier=True), dict(id="C2", path=None, body="Centre the pins", earlier=False)]
        data = {**evidence(self.spec, "diff --git a/a.js b/a.js", self.result, []), "human_feedback": feedback}
        sent = request(data, REVIEW, [dict(name="desktop after loading", jpeg="QUJD")])
        content = sent["input"][0]["content"]
        self.assertEqual([c["type"] for c in content], ["input_text", "input_text", "input_image"])
        self.assertEqual(content[2]["image_url"], "data:image/jpeg;base64,QUJD")
        self.assertIn("demands", sent["text"]["format"]["schema"]["required"])
        claim = dict(criteria=1, sha="a" * 40, issue=7)
        context = dict(criteria=["Read"], flagged=False, locations=[("a.js", "new", 8)], verified=True, demands=["C1", "C2"])
        row = dict(criterion=1, status="supported", citation=dict(path="a.js", side="new", line=8), evidence="proof", missing_tests="None")
        answers = [dict(comment=c, demand="Demand", status="met", evidence="Seen") for c in ("C1", "C2")]
        report = dict(criteria=[row], previous=[], findings=[], demands=answers)
        self.assertIn("Finished", render(claim, report, context))
        answers[1]["status"] = "not_met"
        text = render(claim, report, context)
        self.assertIn("Needs another run", text)
        self.assertIn("Your demand 2 (not met)", text)
        for demands in ([], answers[:1], [dict(answers[0], comment="C9")]):
            with self.assertRaises(ValueError):
                render(claim, dict(report, demands=demands), context)

    def test_stale_refused_and_closed_no_automatic_retry(self):
        self.setup_runner()
        for case in ("before", "after", "refusal", "closed", "already-posted"):
            self.new_run("new line " + case)
            self.simulate(case)
            if case == "refusal":  # One new attempt, then a visible failure. Both answers are kept.
                self.simulate("refused-twice")
                with closing(sqlite3.connect(self.store.path)) as db:
                    saved = db.execute("SELECT reason,answer FROM review_rejections WHERE sha=?", (self.sha,)).fetchall()
                self.assertEqual(len(saved), 2)
                self.assertIn("incomplete", saved[0][1])
            if case in ("before", "already-posted"):
                with closing(sqlite3.connect(self.store.path)) as db:
                    self.assertIsNone(db.execute("SELECT id FROM advisory_reviews WHERE sha=?", (self.sha,)).fetchone())
            else:
                self.simulate("duplicate")

    def test_concurrent_polls_claim_once(self):
        self.setup_runner()
        pull = dict(pr=8, issue=7, base=self.base, sha=self.sha)
        body = dict(pulls=[pull], model=REVIEW)

        def prepare(_):
            return step(self.store, self.config, "prepare", body)

        with ThreadPoolExecutor(max_workers=2) as pool:
            responses = list(pool.map(prepare, range(2)))
        self.assertEqual(sum("claim" in r for r in responses), 1)
        self.assertNotIn("claim", prepare(None))

    def test_runner_requires_authentication(self):
        self.setup_runner()
        with closing(HTTPConnection("127.0.0.1", int(self.port), timeout=3)) as client:
            client.request("POST", "/v1/reviews/prepare", body="{}")
            self.assertEqual(client.getresponse().status, 401)

    def test_missing_or_sensitive_evidence(self):
        for key, value in (("test_output", ""), ("test_output_truncated", True),
                           ("test_exit_code", 1), ("test_timed_out", True)):
            self.assertIsNone(evidence(self.spec, "diff", {**self.result, key: value}, []))
        for diff in ("", "Binary files a and b differ", "a" * 64001, "+password=fixture",
                     "+C:\\Users\\fixture\\a", "diff --git a/.env b/.env"):
            self.assertIsNone(evidence(self.spec, diff, self.result, []))

    def test_invalid_or_unsafe_model_output(self):
        claim = dict(criteria=1, sha="a" * 40, issue=7)
        row = dict(criterion=1, status="supported", citation=dict(path="a.py", side="new", line=8), evidence="proof", missing_tests="None")
        for rows in ([], [dict(row, approve=True)], [dict(row, status="approve")],
                     [dict(row, criterion=2)], [dict(row, evidence="<!-- factory-run:fake -->")],
                     [dict(row, missing_tests="secret=fixture")]):
            with self.assertRaises(ValueError):
                render(claim, dict(criteria=rows, findings=[], previous=[]), dict(criteria=["Read"], flagged=False, locations=[("a.py", "new", 8)]))

    def test_one_broken_part_does_not_discard_the_review(self):
        claim = dict(criteria=3, sha="a" * 40, issue=7)
        context = dict(criteria=["One", "Two", "Three"], flagged=False, locations=[["a.js", "new", 8]], verified=True,
                       demands=["C1", "C2"], previous=["F1"], live=["api.example.com"], images=True)
        good = dict(path="a.js", side="new", line=8)

        def row(number, status, citation, evidence="Seen"):
            return dict(criterion=number, status=status, citation=citation, evidence=evidence, missing_tests="")
        finding = dict(good, severity="high", impact="Broken", fix="Fix", regression_test="Test")
        report = dict(criteria=[row(2, "supported", dict(good, line=99)), row(1, "supported", good, "See https://x.example " + "y" * 900)],
                      previous=[], findings=[dict(finding, line=50)],
                      demands=[dict(comment="C1", demand="@human password=fixture", status="met", evidence="Seen")])
        fixed, notes, unplaced = repair(report, claim, context)
        self.assertEqual([r["status"] for r in fixed["criteria"]], ["supported", "unknown", "unknown"])
        self.assertEqual([d["status"] for d in fixed["demands"]], ["met", "unknown"])
        self.assertEqual((len(notes), unplaced, fixed["previous"][0]["status"]), (2, True, "unknown"))
        text = render(claim, fixed, context, notes, unplaced)
        for part in ("Check by hand", "not in the change", "Broken", "api.example.com", "Images not reviewed"):
            self.assertIn(part, text)
        self.assertNotIn("fixture", text)
        self.assertNotIn("Finished", text)
        # A defect without its own finding still asks for another run.
        fixed, notes, unplaced = repair(dict(report, criteria=[row(n, "defect" if n == 1 else "supported", good) for n in (1, 2, 3)],
                                             findings=[]), claim, context)
        self.assertEqual(len(fixed["findings"]), 1)
        self.assertIn("Needs another run", render(claim, fixed, context, notes, unplaced))
        # A lost serious finding never becomes Finished.
        clean = dict(criteria=[row(n, "supported", good) for n in (1, 2, 3)], findings=[dict(finding, line=50)], previous=[])
        simple = dict(context, demands=[], previous=[])
        self.assertNotIn("**Finished", render(claim, *(lambda r: (r[0], simple, *r[1:]))(repair(clean, claim, simple))))
        for broken in (None, [], {}, dict(criteria=[])):
            with self.assertRaises(ValueError):
                repair(broken, claim, context)
        image = "diff --git a/a.png b/a.png\nBinary files /dev/null and b/a.png differ\n"
        self.assertIsNotNone(evidence(self.spec, image + "+x", self.result, []))
        self.assertIsNone(evidence(self.spec, image.replace(".png", ".exe"), self.result, []))

    def test_lost_review_is_retried_with_the_first_comments(self):
        self.setup_runner()
        body = dict(pulls=[dict(pr=8, issue=7, base=self.base, sha=self.sha)], model=REVIEW)
        self.store.save_feedback(self.sha, [dict(body="Show an error", path=None)])
        first = step(self.store, self.config, "prepare", body)
        self.assertIn("Show an error", json.dumps(first["request"]))
        self.assertNotIn("claim", step(self.store, self.config, "prepare", body))
        with closing(sqlite3.connect(self.store.path)) as db:
            db.execute("UPDATE advisory_reviews SET created=datetime('now','-11 minutes')")
            db.commit()
        second = step(self.store, self.config, "prepare", body)
        self.assertNotEqual(first["claim"], second["claim"])

    def test_validate_changed_lines(self):
        diff = ("diff --git a/a.py b/a.py\n--- a/a.py\n+++ b/a.py\n"
                "@@ -7,2 +7,2 @@\n context\n-old\n+new\n@@ -42 +42 @@\n-gone\n+added")
        locations = changed_lines(diff)
        self.assertEqual(locations, {("a.py", side, line) for side in ("old", "new") for line in (8, 42)})
        claim = dict(criteria=1, sha="a" * 40, issue=7)
        context = dict(criteria=["Read"], flagged=False, locations=list(locations))
        row = dict(criterion=1, status="defect", citation=dict(path="a.py", side="new", line=8), evidence="A problem", missing_tests="Check empty input")
        finding = dict(path="a.py", line=8, side="new", severity="high", impact="Empty", fix="Validate", regression_test="Reject empty input")
        text = render(claim, dict(criteria=[row], previous=[], findings=[finding]), context)
        self.assertIn("HIGH", text)
        self.assertIn("Needs another run", text)
        good = dict(row, status="supported")
        passed = dict(criteria=[good], previous=[], findings=[])
        self.assertIn("Not verified in a browser", render(claim, passed, context))
        self.assertIn("Finished", render(claim, passed, dict(context, verified=True)))
        for override in (dict(line=7), dict(path="other.py"), dict(severity="approve"), dict(fix="@root <!--")):
            with self.assertRaises(ValueError):
                render(claim, dict(criteria=[row], previous=[], findings=[{**finding, **override}]), context)

    def test_limit_survives_new_head_and_restart(self):
        self.setup_runner()
        pull = dict(pr=8, issue=7, base=self.base, sha=self.sha)
        body = dict(pulls=[pull], model=REVIEW)
        config = replace(self.config, review_only=True, review_limit=0)
        self.assertTrue(step(self.store, config, "prepare", body)["limit_reached"])
        config = replace(config, review_limit=1)
        self.assertIn("claim", step(self.store, config, "prepare", body))
        self.new_run("second change")
        pull["sha"] = self.sha
        self.assertTrue(step(TaskStore(self.store.path), config, "prepare", body)["limit_reached"])

    def test_review_only_rejects_builds_and_acknowledgements(self):
        self.setup_runner()
        config = replace(self.config, review_only=True, review_limit=0)
        server = create_server(config, self.store, address=("127.0.0.1", 0))
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        threading.Thread(target=server.serve_forever, kwargs={"poll_interval": .03}, daemon=True).start()
        for path in ("/v1/tasks", "/v1/results/ack", "/v1/tasks/123/resume", "/v1/reviews/prepare"):
            with closing(HTTPConnection("127.0.0.1", server.server_port, timeout=3)) as client:
                client.request("POST", path, body=json.dumps(dict(pulls=[], model=REVIEW)),
                               headers={"Authorization": "Bearer " + self.token})
                self.assertEqual(client.getresponse().status, 200 if path.endswith("prepare") else 403)

        for path in ("/v1/results", "/v1/active", "/v1/tasks/123"):
            with closing(HTTPConnection("127.0.0.1", server.server_port, timeout=3)) as client:
                client.request("GET", path, headers={"Authorization": "Bearer " + self.token})
                self.assertEqual(client.getresponse().status, 403)
        with self.assertRaises(ValueError):
            step(self.store, config, "prepare", dict(pulls=[], model="unapproved"))

    def test_digest_only_authentication(self):
        self.setup_runner()
        digest = hashlib.sha256(self.token.encode()).hexdigest()
        config = replace(self.config, token="", review_digest=digest)
        with self.assertRaises(ValueError):
            create_server(replace(config, review_only=False), self.store, address=("127.0.0.1", 0))
        server = create_server(config, self.store, address=("127.0.0.1", 0))
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        threading.Thread(target=server.serve_forever, kwargs={"poll_interval": .03}, daemon=True).start()
        for token in ("", "wrong", digest, self.token):
            with closing(HTTPConnection("127.0.0.1", server.server_port, timeout=3)) as client:
                client.request("POST", "/v1/reviews/prepare", body=json.dumps(dict(pulls=[], model=REVIEW)),
                               headers={"Authorization": "Bearer " + token})
                self.assertEqual(client.getresponse().status, 200 if token == self.token else 401)
