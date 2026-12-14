import unittest
from pathlib import Path
from unittest.mock import patch
from runner.worker import TaskWorker, WorkerConfig


class AppIdentityTests(unittest.TestCase):
    def setUp(self):
        self.worker = TaskWorker(None, WorkerConfig(
            Path("."), Path("."), repository="Munkeflunke/Factory"))

    @patch("runner.worker.subprocess.run")
    def test_no_personal_fallback(self, run):
        run.return_value.returncode = 1
        with patch.dict("os.environ", {"GITHUB_TOKEN": "fixture"}):
            with self.assertRaises(RuntimeError):
                self.worker._publication_token()
        self.assertNotIn("GITHUB_TOKEN", run.call_args.kwargs["env"])

    @patch("runner.worker.subprocess.run")
    def test_reject_other_repository_and_main_before_auth(self, run):
        with self.assertRaises(RuntimeError):
            self.worker._push(Path("."), "main")
        other = TaskWorker(None, WorkerConfig(Path("."), Path("."), repository="other/Factory"))
        with self.assertRaises(RuntimeError):
            other._publication_token()
        run.assert_not_called()
