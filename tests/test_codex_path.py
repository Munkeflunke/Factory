"""Approval to result through the real HTTP runner. GitHub, push and the model are simulated."""
from hashlib import sha256
from http.client import HTTPConnection
import json
import os
from pathlib import Path
import subprocess
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

from runner import worker as worker_module
from runner.service import RunnerConfig, create_server
from runner.store import Conflict, TaskStore
from runner.review import request
from runner.models import CODING, EFFORT, REFINE, REVIEW, cost, usage
from runner.worker import TaskWorker, WorkerConfig, explain_gateway, token_usage

REPO = "Munkeflunke/Factory"
TOKEN = "t" * 40
IMAGE = worker_module.IMAGE


def task(event, number=2, **changes):
    run = f"{int(event):08d}-0000-4000-8000-{number:012d}"
    return {**dict(approval_event_id=str(event), task_id=f"{REPO}#{number}", run_id=run, repository=REPO,
                   issue_number=number, issue_author="Munkeflunke", title="Calculator",
                   specification="- [x] Add\n- [ ] Subtract"), **changes}


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.store = TaskStore(self.root / "runner.sqlite3")
        self.store.reserve_first_issue(REPO, 2, 5)

    def serve(self, launches, wake=None, issues=5):
        config = RunnerConfig("", REPO, "Munkeflunke", build_digest=sha256(TOKEN.encode()).hexdigest(),
                              enable_first_build=True, issue_limit=issues, launch_limit=launches)
        server = create_server(config, self.store, wake, ("127.0.0.1", 0))
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.port = server.server_port

    def post(self, path, body, key="k"):
        client = HTTPConnection("127.0.0.1", self.port, timeout=10)
        try:
            client.request("POST", path, json.dumps(body),
                           {"Authorization": "Bearer " + TOKEN, "Idempotency-Key": key})
            response = client.getresponse()
            return response.status, json.loads(response.read())
        finally:
            client.close()

    def approve(self, event, **changes):
        return self.post("/v1/tasks", task(event, **changes), f"approved:{event}")

    def make_stuck(self):
        run = self.store.claim_next()["run_id"]
        self.store.finish(run, "stuck", {"status": "stuck", "reason": "test"})


class LabelTests(Base):
    def test_new_label_retries_until_allowance_is_used(self):
        self.serve(2)
        self.assertEqual(self.approve(10)[0], 202)
        self.make_stuck()
        self.assertEqual(self.approve(10)[1]["status"], "stuck")
        self.assertEqual(self.approve(11)[1]["status"], "queued")
        self.assertEqual(self.approve(11)[1]["status"], "queued")
        self.make_stuck()
        for replay in (10, 11):
            self.assertEqual(self.approve(replay)[1]["status"], "stuck")
        self.assertEqual(self.approve(12)[0], 409)
        self.assertIsNone(self.store.claim_next())

    def test_default_still_allows_one_launch(self):
        self.serve(1)
        self.approve(10)
        self.make_stuck()
        self.assertEqual(self.approve(11)[0], 409)

    def test_retry_keeps_the_approved_specification(self):
        self.serve(3)
        self.approve(10)
        self.make_stuck()
        self.assertEqual(self.approve(11, specification="swapped")[0], 409)

    def test_answer_and_label_resume_within_allowance(self):
        self.serve(2)
        self.approve(10)
        run = self.store.claim_next()["run_id"]
        self.store.mark_question(run, "q1", "Colour?")
        answer = dict(approval_event_id="11", question_id="q1", answer="Blue", comment_id="5",
                      answer_author="Munkeflunke")
        self.assertEqual(self.post(f"/v1/tasks/{run}/resume", answer)[1]["status"], "queued")
        self.store.claim_next()
        self.store.mark_question(run, "q2", "Size?")
        late = dict(answer, approval_event_id="12", question_id="q2", comment_id="6")
        self.assertEqual(self.post(f"/v1/tasks/{run}/resume", late)[0], 409)
        with self.assertRaises(Conflict):
            self.store.resume(run, "q2", "Big", "6", "12", limit=2)

    def test_each_issue_gets_its_own_folder(self):
        worker = TaskWorker(self.store, WorkerConfig(self.root, self.root / "work"))
        folder = lambda title, number=4: worker._application_folder(task(1, number, title=title))
        for title, expected in (("Snake game!", "issue-4-snake-game"), ("[Chess] add a timer", "chess"),
                                ("[../runner] x", "issue-4-runner-x"), ("[tests] x", "issue-4-tests-x"),
                                ("\u68cb", "issue-4-app")):
            self.assertEqual(folder(title), "application/" + expected)
        self.assertNotEqual(folder("Snake game", 4), folder("Snake game", 5))
        (self.root / "work/issue-4/application/issue-4-snake-game").mkdir(parents=True)
        self.assertEqual(folder("Renamed later"), "application/issue-4-snake-game")

    def test_changes_outside_the_folder_are_refused(self):
        worker = TaskWorker(self.store, WorkerConfig(self.root, self.root / "work"))
        space = self.root / "work" / "issue-4"
        (space / "application" / "chess").mkdir(parents=True)
        for args in (["init", "-q", "-b", "main"],
                     ["-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-q", "--allow-empty", "-m", "base"]):
            subprocess.run(["git", *args], cwd=space, check=True, capture_output=True)
        mine = worker._check_application_scope(space, task(1, 4, title="Snake"))
        (mine / "game.py").write_text("ok")
        worker._check_application_scope(space, task(1, 4, title="Snake"))
        (space / "application" / "chess" / "game.py").write_text("not mine")
        with self.assertRaises(RuntimeError):
            worker._check_application_scope(space, task(1, 4, title="Snake"))

    def test_no_round_limit_accepts_every_new_approval(self):
        self.serve(0)
        self.approve(10)
        for event in range(11, 18):
            self.make_stuck()
            self.assertEqual(self.approve(event)[1]["status"], "queued")
        run = self.store.claim_next()["run_id"]
        self.store.mark_question(run, "q1", "Colour?")
        answer = dict(approval_event_id="30", question_id="q1", answer="Blue", comment_id="5",
                      answer_author="Munkeflunke")
        self.assertEqual(self.post(f"/v1/tasks/{run}/resume", answer)[1]["status"], "queued")

    def test_old_issues_never_block_a_new_one(self):
        self.serve(0, issues=0)
        for number in range(3, 12):
            self.assertTrue(self.store.reserve_first_issue(REPO, number, 0))
        self.assertFalse(self.store.reserve_first_issue(REPO, 11, 0))  # Never refined twice.
        self.assertEqual(self.post("/v1/tasks", task(40, 11), "approved:40")[0], 202)
        self.make_stuck()
        self.assertEqual(self.post("/v1/tasks", task(41, 99), "approved:41")[0], 409)  # Never refined.

    def test_tokens_are_counted_and_priced(self):
        self.assertEqual(token_usage(["requested", "usage_10_4_1_5", "http_200", "usage_20_0_0_6", "usage_x"]),
                         [2, 30, 4, 1, 11])
        self.assertEqual(token_usage([]), [0] * 5)
        self.assertAlmostEqual(cost("gpt-6.2-astra", 1_000_000, 500_000, 100_000, 100_000), 8.4)
        self.assertIsNone(cost("unpriced", 1, 0, 0, 1))
        for model in (CODING, REVIEW, REFINE):
            self.assertIsNotNone(cost(model, 1, 0, 0, 1))

    def test_coding_and_review_reasoning(self):
        self.assertEqual((CODING, REVIEW, REFINE), ("gpt-6.2-sol", "gpt-5.4-mini", "gpt-4.1-mini"))
        self.assertEqual(EFFORT, "medium")
        sent = request(dict(criteria=["One"], diff=""), REVIEW)
        self.assertEqual(sent["model"], REVIEW)
        self.assertEqual(sent["reasoning"], {"effort": "medium"})
        flow = json.loads((Path(__file__).parents[1] / "n8n/workflows/01-refine-issues.json").read_text(encoding="utf-8"))
        bodies = [n["parameters"].get("jsonBody", "") for n in flow["nodes"]
                  if "api.openai.com" in n["parameters"].get("url", "")]
        self.assertEqual(len(bodies), 4)  # Research and refinement on both paths.
        self.assertFalse(any("reasoning:" in b for b in bodies))

    def test_reasons_name_the_cause(self):
        config = WorkerConfig(Path("."), Path("."), request_limit=7, max_output_tokens=2048)
        for events, text in (
                (["requested", "http_200", "budget_exhausted"], "more than the allowed 7 model requests"),
                (["requested", "http_200", "output_limit"], "2048 output token limit"),
                (["requested", "http_429", "code_insufficient_quota"], "HTTP 429, insufficient_quota"),
                ([], "never reached the model")):
            self.assertIn(text, explain_gateway(events, config))


@unittest.skipUnless(os.environ.get("FACTORY_DOCKER_TESTS") == "1", "Set FACTORY_DOCKER_TESTS=1")
class DockerTests(Base):
    def start(self, plan, launches=1, **limits):
        repo = self.root / "repo"
        repo.mkdir()
        (repo / "AGENTS.md").write_text("Factory rules\n")
        for args in (["init", "-q", "-b", "main"], ["add", "."],
                     ["-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-qm", "base"],
                     ["remote", "add", "origin", f"https://github.com/{REPO}.git"]):
            subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True)
        self.plan = plan
        real = subprocess.Popen
        fake = Path(__file__).with_name("fake_gateway.py").resolve()

        def popen(command, *args, **kwargs):
            if command[:2] == ["docker", "run"] and "gateway" in command:
                i = command.index(IMAGE)
                setting = json.dumps(dict(self.plan, max_output=config.max_output_tokens))
                command = [*command[:i], "--network=none", "-e", "FAKE_PLAN=" + setting, "--mount",
                           f"type=bind,source={fake},target=/fake.py,readonly", "--entrypoint", "python",
                           IMAGE, "/fake.py", *command[i + 1:]]
            return real(command, *args, **kwargs)

        class Patched:
            Popen = staticmethod(popen)

            def __getattr__(self, name):
                return getattr(subprocess, name)

        config = WorkerConfig(repo, self.root / "work", model_key="not-a-key", repository=REPO,
                              data_path=self.root / "data", agent_timeout_seconds=120, **limits)
        self.worker = TaskWorker(self.store, config)
        self.pushed = []
        self.worker._publication_token = lambda: "unused"
        self.worker._push = lambda workspace, branch: self.pushed.append(branch)
        for item in (patch.object(worker_module, "subprocess", Patched()),
                     patch.object(worker_module, "reviewed_feedback", return_value=[])):
            item.start()
            self.addCleanup(item.stop)
        self.worker.start()
        self.addCleanup(self.worker.stop)
        self.serve(launches, self.worker.wake)

    def finished(self, event, **changes):
        status, run = self.approve(event, **changes)
        self.assertEqual(status, 202, run)
        deadline = time.time() + 180
        while time.time() < deadline:
            state = self.store.get(run["run_id"])
            if state["status"] in ("done", "stuck"):
                return state["result"]
            time.sleep(0.3)
        raise AssertionError("Run did not finish")

    def test_build_larger_than_the_old_limit(self):
        self.start({"finish": 30})
        result = self.finished(20)
        self.assertEqual(result["status"], "done", result)
        self.assertEqual((result["test_exit_code"], self.pushed), (0, ["issue-2"]))
        self.assertIn("Ran 1 test", result["test_output"])
        use = list(usage(self.store.path))
        self.assertIn("3,000 in (1,200 cached) | 210 out | about $0.0058", use[0])
        folder = "application/issue-2-calculator"
        self.assertEqual(result["test_command"][5], folder + "/tests")
        seen = (self.root / "work" / "issue-2" / folder / "visible.txt").read_text().split()
        self.assertEqual(seen, ["application", "issue-2-calculator"])

    def test_named_folder_leaves_other_applications_alone(self):
        self.start({"finish": 3})
        repo = self.root / "repo"
        for name in ("chess", "snake"):
            (repo / "application" / name).mkdir(parents=True)
            (repo / "application" / name / "keep.txt").write_text(name)
        for args in (["add", "."], ["commit", "-qm", "two applications"]):
            subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *args],
                           cwd=repo, check=True, capture_output=True)
        result = self.finished(20, title="[Chess] Add a timer")
        self.assertEqual(result["status"], "done", result)
        self.assertEqual(result["test_command"][5], "application/chess/tests")
        seen = (self.root / "work" / "issue-2" / "application/chess/visible.txt").read_text().split()
        self.assertEqual(seen, ["application", "chess"])
        changed = subprocess.check_output(["git", "diff", "--name-only", "main", "issue-2"], cwd=repo, text=True)
        self.assertTrue(changed.split())
        self.assertTrue(all(p.startswith("application/chess/") for p in changed.split()), changed)
        self.assertNotIn("keep.txt", changed)

    def test_regression_tests_must_fail_on_the_previous_version(self):
        self.start({"finish": 3})
        payload = task(20, title="[calc] Fix")
        repo = self.root / "repo"
        tests = repo / "application/calc/tests"
        tests.mkdir(parents=True)

        def commit(value, check):
            (repo / "application/calc/calc.py").write_text(f"VALUE = {value}\n")
            (tests / "test_calc.py").write_text(
                "import sys, unittest\nsys.path.insert(0, __file__.rsplit('/', 2)[0])\nimport calc\n"
                f"class T(unittest.TestCase):\n    def test_value(self):\n        self.assertTrue({check})\n")
            for args in (["add", "."], ["commit", "-qm", "step"]):
                subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *args],
                               cwd=repo, check=True, capture_output=True)
            return subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=repo, text=True).strip()

        old = commit(1, "calc.VALUE")
        commit(2, "calc.VALUE")
        self.assertIs(self.worker._regression_proven(repo, old, payload), False)
        commit(2, "calc.VALUE == 2")
        self.assertIs(self.worker._regression_proven(repo, old, payload), True)

    def test_real_browser_rejects_crashes_and_fake_tests(self):
        worker = TaskWorker(self.store, WorkerConfig(self.root, self.root / "work"))
        payload = task(20, title="[demo] Counter")
        app = self.root / "copy/application/demo"
        (app / "tests").mkdir(parents=True)
        page = "<!doctype html><button id=b>0</button><script src=app.js></script>"
        working = "const b = document.getElementById('b');\nb.onclick = () => { b.textContent = Number(b.textContent) + 1; };\n"
        head = "import pathlib, unittest\nAPP = pathlib.Path(__file__).resolve().parents[1]\nclass T(unittest.TestCase):\n    def test_count(self):\n"
        fake = head + "        self.assertIn('textContent', (APP / 'app.js').read_text())\n"
        real = head + ("        from playwright.sync_api import sync_playwright\n"
                       "        with sync_playwright() as p:\n"
                       "            page = p.chromium.launch().new_page()\n"
                       "            page.goto((APP / 'index.html').as_uri())\n"
                       "            page.click('#b')\n"
                       "            self.assertEqual(page.inner_text('#b'), '1')\n")

        def build(script, tests):
            (app / "index.html").write_text(page)
            (app / "app.js").write_text(script)
            (app / "tests/test_app.py").write_text(tests)
            copy = self.root / "copy"
            return (worker._acceptance(copy, worker._test_command(payload)).exit_code,
                    worker._browser_check(copy, payload), worker._tests_use_application(copy, payload))

        code, browser, used = build(working, real)
        self.assertEqual((code, browser["kind"], browser["problems"], used), (0, "static", [], True), browser["problems"])
        self.assertEqual(len(browser["screenshots"]), 3)
        self.assertEqual((app / "app.js").read_text(), working)
        code, browser, used = build(working, fake)
        self.assertEqual((code, browser["problems"], used), (0, [], False))
        code, browser, used = build("let state = null;\nstate.textContent = 1;\n", fake)
        self.assertEqual((code, used), (0, False))
        self.assertIn("Cannot set properties of null", browser["problems"][0])

    def test_deliveries_collect_on_the_base_branch(self):
        self.start({"finish": 3}, base_ref="refs/remotes/origin/factory-builds")
        repo = self.root / "repo"
        for args in (["checkout", "-qb", "collected"], ["commit", "-q", "--allow-empty", "-m", "earlier delivery"],
                     ["update-ref", "refs/remotes/origin/factory-builds", "HEAD"], ["checkout", "-q", "main"]):
            subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *args],
                           cwd=repo, check=True, capture_output=True)
        real, fetched = self.worker._git, []

        def git(*args, **kwargs):
            if "fetch" in args:
                fetched.append(args[-1])
                return None
            return real(*args, **kwargs)

        self.worker._git = git
        result = self.finished(20)
        self.assertEqual((result["status"], result["base_branch"]), ("done", "factory-builds"), result)
        self.assertEqual(fetched, ["refs/heads/factory-builds:refs/remotes/origin/factory-builds"])
        log = subprocess.check_output(["git", "log", "--format=%s", "issue-2"], cwd=repo, text=True)
        self.assertIn("earlier delivery", log)

    def test_short_outage_is_retried(self):
        self.start({"finish": 8, "status": {"3": 429, "4": 503}})
        self.assertEqual(self.finished(20)["status"], "done")

    def test_failures_are_explained_and_a_label_retries(self):
        self.start({"finish": 30}, launches=3, request_limit=5)
        first = self.finished(20)
        self.assertEqual(first["agent_exit_code"], 1)
        self.assertIn("more than the allowed 5 model requests", first["reason"])
        self.plan = {"cut_off": 3}
        self.assertIn("output token limit", self.finished(21)["reason"])
        self.plan = {"finish": 4}
        self.assertEqual(self.finished(22)["status"], "done")
        self.assertEqual(self.pushed, ["issue-2"])

    def test_lasting_outage_names_the_code_only(self):
        self.start({"status": {str(n): 429 for n in range(1, 20)}})
        reason = self.finished(20)["reason"]
        self.assertIn("HTTP 429, rate_limit_exceeded", reason)
        self.assertNotIn("private detail", reason)


if __name__ == "__main__":
    unittest.main()
