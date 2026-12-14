import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from runner.store import TaskStore


ROOT = Path(__file__).resolve().parents[1]


class PersistenceTests(unittest.TestCase):
    @unittest.skipUnless(shutil.which("docker"), "Docker Compose required")
    def test_n8n_uses_existing_volume_across_checkouts(self):
        # Render only. Never read local settings, start n8n or log the config.
        env = {k: v for k, v in os.environ.items()
               if not k.startswith(("COMPOSE_", "FACTORY_"))}
        with tempfile.TemporaryDirectory() as folder:
            empty = Path(folder) / "empty"
            empty.touch()
            for project in (None, "another-checkout"):
                command = ["docker", "compose", "--env-file", str(empty)]
                if project:
                    command.extend(["-p", project])
                rendered = subprocess.run(
                    command + ["config", "--format", "json"], cwd=ROOT, env=env,
                    capture_output=True, check=True, timeout=30,
                )
                config = json.loads(rendered.stdout)
                self.assertEqual(config["name"], project or "factory")
                mount, = [v for v in config["services"]["n8n"]["volumes"]
                          if v["target"] == "/home/node/.n8n"]
                self.assertEqual(mount["type"], "volume")
                self.assertFalse(mount.get("read_only", False))
                volume = config["volumes"][mount["source"]]
                self.assertEqual(volume["name"], "factory_factory_n8n_data")
                self.assertTrue(volume["external"])

    def test_collector_receipts_survive_restart_and_resume(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "runner.sqlite3"
            store = TaskStore(path)
            task = dict(task_id="owner/repo#1", run_id="run", repository="owner/repo",
                        issue_number=1, issue_author="owner", title="Example",
                        specification="Offline fixture", approval_event_id="41")
            store.submit(task, "delivery")
            store.claim_next()
            question = store.mark_question("run", "q", "Which file?")
            restarted = TaskStore(path)
            self.assertEqual(restarted.pending_result()[0]["result"], question["result"])
            restarted.acknowledge("run", question["updated_at"])
            self.assertEqual(TaskStore(path).pending_result(), [])
            restarted.resume("run", "q", "README.md", "42", "43")
            resumed = TaskStore(path)
            self.assertEqual(resumed.get("run")["answers"][0]["comment_id"], "42")
            resumed.claim_next()
            result = resumed.finish("run", "done", {"status": "done"})
            resumed.acknowledge("run", question["updated_at"])
            self.assertEqual(TaskStore(path).pending_result()[0]["result"], result["result"])
            resumed.acknowledge("run", result["updated_at"])
            self.assertEqual(TaskStore(path).pending_result(), [])
