"""Read the public Factory board. No writes or inference requests."""
from __future__ import annotations

import json
import os
from collections import Counter
from datetime import datetime
from .github import pages as github_pages

OWNER = os.getenv("FACTORY_GITHUB_OWNER") or "Munkeflunke"
AUTHOR = os.getenv("FACTORY_GITHUB_AUTHOR") or OWNER
REPO = OWNER + "/" + (os.getenv("FACTORY_GITHUB_REPO") or "Factory")
BASES = {"main", "factory-builds", os.getenv("FACTORY_BASE_BRANCH") or "main"}
BOARD = "https://github.com/" + REPO


def pages(path):
    return github_pages(path, REPO, os.getenv("GITHUB_TOKEN"))


def human(user):
    return (user or {}).get("login", "").casefold() == AUTHOR.casefold()


def seconds(start, end):
    return int((datetime.fromisoformat(end) - datetime.fromisoformat(start)).total_seconds())


def measure(issue, pulls):
    number = issue["number"]
    events = list(pages(f"issues/{number}/events"))
    changes = [e for e in events if e["event"] == "labeled"]
    if not any(e["label"]["name"] == "Ideas" for e in changes):
        return None
    counts = Counter()
    approved = False
    state = None
    done = None
    for event in changes:
        label = event["label"]["name"]
        if label == "Approved" and human(event.get("actor")):
            counts["approvals"] += 1
            if state == "Stuck":
                counts["retries"] += 1
            if state == "Your QA":
                counts["revisions"] += 1
            approved = True
        elif label == "Building" and approved:
            counts["starts"] += 1
            approved = False
        elif label == "Waiting for you":
            counts["questions"] += 1
        elif label == "Stuck":
            counts["failures"] += 1
        elif label == "Done":
            done = event["created_at"]
        if label in ("Stuck", "Building", "Waiting for you", "Your QA", "Done", "Approved"):
            state = label

    comments = list(pages(f"issues/{number}/comments"))
    interventions = [c["html_url"] for c in comments if human(c["user"])
                     and (c.get("body") or "").strip().lower().startswith("/intervention ")]
    matching = [pr for pr in pulls if pr["head"]["ref"] == f"issue-{number}"
                and (pr["head"]["repo"] or {}).get("full_name") == REPO
                and pr["base"]["ref"] in BASES]
    merged = next((pr for pr in matching if pr["merged_at"] and human(
        next((e.get("actor") for e in pages(f"issues/{pr['number']}/events")
              if e["event"] == "merged"), None))), None)
    finished = bool(merged and done and state == "Done" and counts["starts"]
                    and any(l["name"] == "Done" for l in issue["labels"]))
    return {
        "issue": issue["html_url"], "pull_requests": [p["html_url"] for p in matching],
        "human_merged_and_done": finished,
        "elapsed_seconds": seconds(issue["created_at"], done) if finished else None,
        "first_pass": finished and counts["starts"] == 1 and not counts["failures"],
        **{key: counts[key] for key in ("starts", "approvals", "questions", "failures", "retries", "revisions")},
        "interventions": interventions,
    }


def report():
    pulls = list(pages("pulls?state=all"))
    tasks = []
    for issue in pages("issues?state=all&sort=created&direction=asc"):
        if "pull_request" not in issue and human(issue["user"]):
            result = measure(issue, pulls)
            if result:
                tasks.append(result)
    return {
        "repository": BOARD,
        "attempted": sum(bool(t["starts"]) for t in tasks),
        "human_merged_and_done": sum(t["human_merged_and_done"] for t in tasks),
        "first_pass": sum(t["first_pass"] for t in tasks),
        "tasks_with_failures": sum(bool(t["failures"]) for t in tasks),
        "interventions": sum(len(t["interventions"]) for t in tasks),
        **{key: sum(t[key] for t in tasks) for key in ("questions", "failures", "retries", "revisions")},
        "tasks": tasks,
    }


if __name__ == "__main__":
    print(json.dumps(report(), indent=2))
