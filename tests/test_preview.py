import subprocess
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from runner.review import with_preview
from runner.store import TaskStore


class PreviewTests(unittest.TestCase):
    def test_publisher(self):
        subprocess.run(["node", str(Path(__file__).with_name("preview.cjs"))], check=True)

    def test_opt_in_and_commit_pinning(self):
        with TemporaryDirectory() as folder, patch("runner.review.subprocess.run") as run:
            store = TaskStore(Path(folder) / "db")
            row = dict(repo="munkeflunke/factory", state="claimed", sha="a"*40, pr=42)
            comment = "\n\n".join(["<!-- marker -->", "Verdict", "Summary", "AI review",
                                    "Commit", "Tests", "Findings"])
            store.save_screenshots(row["sha"], [dict(jpeg="fixture")] * 3)
            self.assertEqual(comment, with_preview(store, row, comment))
            (Path(folder) / "public-previews.enabled").touch()
            for other in (dict(state="posted"), dict(repo="other/project"), dict(sha="c"*40)):
                self.assertEqual(comment, with_preview(store, dict(row, **other), comment))
            run.assert_not_called()
            run.return_value.stdout = b"b"*40
            text = with_preview(store, row, comment)
            self.assertTrue(text.startswith("<!-- marker -->\n\nVerdict"))
            self.assertLess(text.index("Product preview"), text.index("Findings"))
            self.assertEqual(text.count("b"*40 + "/pr-42/" + "a"*40 + "/"), 3)
            self.assertNotIn("fixture", text)
            run.side_effect = subprocess.TimeoutExpired("node", 14)
            fallback = with_preview(store, row, comment)
            self.assertIn("Preview unavailable", fallback)
            self.assertTrue(fallback.endswith("Findings"))
