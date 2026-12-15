"""Inspect one run locally without loading settings or printing task content."""
import argparse
import json
import sqlite3
from contextlib import closing
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("database", type=Path)
    parser.add_argument("run_id")
    args = parser.parse_args()
    with closing(sqlite3.connect(args.database.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        rows = db.execute("""
            SELECT f.id, f.created_at, r.task_id, f.trace
            FROM file_traces f JOIN runs r USING(run_id)
            WHERE f.run_id=? ORDER BY f.id
        """, (args.run_id,))
        found = False
        for number, created, task, raw in rows:
            found = True
            trace = json.loads(raw)
            print(f"{created} {task} trace #{number} (partial coverage)")
            for kind, path in trace["events"]:
                source = "CLI report" if kind.startswith("cat_") else "inotify"
                print(f"  {source} {kind} {path}")
            if trace["gaps"]:
                print("  Additional gaps or filtered entries")
        if not found:
            print("No retained trace for this run. File access is unknown.")


if __name__ == "__main__":
    main()
