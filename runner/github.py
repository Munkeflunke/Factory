"""Read-only, paginated GitHub API calls for the configured repository."""
from datetime import datetime
from http.client import HTTPSConnection
import hashlib
import os
from pathlib import Path
import subprocess
import json
from urllib.parse import urlencode


def review_access(repository):
    """Use a separate, repository-scoped read grant for live Factory decisions."""
    if repository.casefold() != "munkeflunke/factory":
        return None
    helper = Path(__file__).resolve().with_name("github-app.cjs")
    env = {k: os.environ[k] for k in ("PATH", "SYSTEMROOT", "WINDIR", "LOCALAPPDATA", "USERPROFILE",
                                     "TEMP", "TMP", "APPDATA") if k in os.environ}
    result = subprocess.run(["node", str(helper), "--runner-pipe", "--read-only"],
                            cwd=helper.parent, env=env, capture_output=True, timeout=30)
    if result.returncode or not result.stdout:
        raise RuntimeError("Factory GitHub App read grant failed")
    return result.stdout.decode("ascii")


def pages(path, repository, token=None):
    headers = {"Cache-Control": "no-cache", "User-Agent": "Factory-evaluation", "Accept": "application/vnd.github+json"}
    if token:
        headers["Authorization"] = "Bearer " + token
    for page in range(1, 1001):
        conn = HTTPSConnection("api.github.com", timeout=20)
        try:
            separator = "&" if "?" in path else "?"
            conn.request("GET", f"/repos/{repository}/{path}{separator}per_page=100&page={page}", headers=headers)
            response = conn.getresponse()
            if response.status != 200:
                raise RuntimeError(f"GitHub returned HTTP {response.status} for {path}")
            data = json.load(response)
            if isinstance(data, dict):
                yield data
                return
            yield from data
            if 'rel="next"' not in response.getheader("Link", ""):
                return
        finally:
            conn.close()
    raise RuntimeError("Too many GitHub pages to report reliably")


FACTORY_STATES = {"Ideas", "Refining", "Ready for approval", "Approved", "Building",
                  "Waiting for you", "Stuck", "Your QA", "Done"}
FACTORY_BOT = "munkeflunke-factory-agent[bot]"


def failure_delivery(payload, run):
    """Read the real issue and bind a failure to one approval and one result version."""
    repository, number = payload["repository"], payload["issue_number"]
    token = review_access(repository)
    path = f"issues/{number}"
    events = list(pages(path + "/events", repository, token))
    issue = next(pages(path, repository, token))
    if (issue.get("number") != number or issue.get("pull_request")
            or issue.get("user", {}).get("login") != payload["issue_author"]
            or run["task_id"].casefold() != f"{repository}#{number}".casefold()):
        raise RuntimeError("Failure does not match the issue")
    if issue["state"] == "closed":
        return {"action": "superseded", "reason": "closed"}
    approvals = [e for e in events if e["event"] == "labeled" and e["label"]["name"] == "Approved"]
    original = next((e for e in approvals if str(e["id"]) == payload["approval_event_id"]), None)
    if not original or (original.get("actor") or {}).get("login") != payload["issue_author"]:
        raise RuntimeError("Cannot verify the original human approval")
    if approvals[-1] != original:
        if (approvals[-1].get("actor") or {}).get("login") != payload["issue_author"]:
            raise RuntimeError("Untrusted later approval")
        return {"action": "superseded", "reason": "new human approval"}
    labels = [label["name"] for label in issue["labels"] if label["name"] in FACTORY_STATES]
    later = events[events.index(original) + 1:]
    changes = [e for e in later if e["event"] == "labeled" and e["label"]["name"] in FACTORY_STATES]
    if any(e["event"] == "closed" for e in later):
        return {"action": "superseded", "reason": "issue previously closed"}
    if len(labels) != 1 or labels[0] not in ("Approved", "Building", "Stuck"):
        raise RuntimeError("Preserve changed issue state")
    state = labels[0]
    if state == "Approved":
        if changes or any(e["event"] == "unlabeled" and e["label"]["name"] == "Approved" for e in later):
            raise RuntimeError("Approval history and labels disagree")
    elif not changes or changes[-1]["label"]["name"] != state:
        raise RuntimeError("Wait for GitHub event history")
    elif state == "Building" and (changes[-1].get("actor") or {}).get("login") != FACTORY_BOT:
        raise RuntimeError("Building was not applied by Factory")
    marker = f"<!-- factory-stuck:{run['run_id']}:{run['updated_at']} -->"
    found = False
    if state == "Stuck":
        # Before versioned markers, a bot comment contained a run ID only.
        # A retry reuses that ID, so accept legacy evidence only after this result.
        for comment in pages(path + "/comments", repository, token):
            if (comment.get("user") or {}).get("login") != FACTORY_BOT:
                continue
            body = (comment.get("body") or "").replace("\r\n", "\n")
            if body.startswith(marker) or (
                    body.startswith("## Factory runner stuck\n")
                    and f"Run: {run['run_id']}" in body.splitlines()
                    and datetime.fromisoformat(comment["created_at"]) >= datetime.fromisoformat(run["updated_at"])):
                found = True
                break
    return {"action": "delivered" if found else "publish", "state": state,
            "number": number, "marker": marker, "issue_updated_at": issue["updated_at"]}


def building_confirmed(payload, token):
    """Gate paid work on the actual bot transition for this human approval."""
    path = f"issues/{payload['issue_number']}/events"
    repository = payload["repository"]
    issue = next(pages(f"issues/{payload['issue_number']}", repository, token))
    if (issue.get("state") != "open" or issue.get("pull_request")
            or issue.get("number") != payload["issue_number"]
            or issue.get("user", {}).get("login") != payload["issue_author"]):
        raise RuntimeError("Issue closed or identity changed")
    current = {label["name"] for label in issue["labels"]} & FACTORY_STATES
    if current == {"Approved"}:
        return False
    if current != {"Building"}:
        raise RuntimeError("Current issue state is not Building")
    events = list(pages(path, repository, token))
    labels = [e for e in events if e.get("event") == "labeled"
              and e.get("label", {}).get("name") == "Approved"]
    if not labels or str(labels[-1]["id"]) != payload["approval_event_id"] or (
            labels[-1].get("actor") or {}).get("login") != payload["issue_author"]:
        raise RuntimeError("Approval changed before the build handoff")
    later = events[events.index(labels[-1]) + 1:]
    if any(e["event"] == "closed" or (e["event"] == "labeled" and
            e["label"]["name"] in {"Stuck", "Done", "Waiting for you", "Your QA", "Ideas",
                                    "Refining", "Ready for approval"}) for e in later):
        raise RuntimeError("Issue left the approved build flow")
    building = [e for e in later if e["event"] in ("labeled", "unlabeled")
                and e["label"]["name"] == "Building"]
    if not building:
        return False
    last = building[-1]
    if last["event"] != "labeled" or (last.get("actor") or {}).get("login") != "munkeflunke-factory-agent[bot]":
        raise RuntimeError("Expected the Factory bot to apply Building")
    return True


def reviewed_feedback(payload, head, *, human_request=False, base="main", after=None):
    """Return every human comment visible when the human approved this branch, oldest first.

    Comments from before the approval named by after were already sent once. They are marked
    earlier and still apply. Issue comments count once the first build has been approved.
    """
    repository = payload["repository"]
    author = payload["issue_author"]
    number = payload["issue_number"]
    branch = f"issue-{number}"
    token = review_access(repository)
    history = list(pages(f"issues/{number}/events", repository, token))
    approvals = [i for i, event in enumerate(history)
                 if event.get("event") == "labeled" and event.get("label", {}).get("name") == "Approved"]
    if not approvals:
        raise RuntimeError("Missing approval history")
    index = approvals[-1]
    event = history[index]
    if ((event.get("actor") or {}).get("login") != author
            or str(event["id"]) != payload["approval_event_id"]):
        raise RuntimeError("Approval has changed since dispatch")
    # The dispatcher replaces Approved with Building after HTTP 202.
    # Either state is valid during that handover, a cancellation is not.
    later = history[index+1:]
    if any(e["event"] == "closed" or
           (e["event"] == "labeled" and e["label"]["name"] in
            {"Done", "Stuck", "Ideas", "Waiting for you", "Your QA", "Refining", "Ready for approval"})
           for e in later):
        raise RuntimeError("Task left the approved build state")
    if (any(e["event"] == "unlabeled" and e["label"]["name"] == "Approved" for e in later)
            and not any(e["event"] == "labeled" and e["label"]["name"] == "Building" for e in later)):
        raise RuntimeError("Approval withdrawn before building")
    approved = datetime.fromisoformat(event["created_at"])
    handled = next((datetime.fromisoformat(history[i]["created_at"]) for i in approvals
                    if str(history[i]["id"]) == after), None)
    query = urlencode({"head": repository.split("/")[0] + ":" + branch,
                       "state": "open", "base": base})
    pulls = list(pages("pulls?" + query, repository, token))
    fix = payload.get("review_fix")
    first = datetime.fromisoformat(history[approvals[0]]["created_at"])
    discussion = [c for c in pages(f"issues/{number}/comments", repository, token)
                  if datetime.fromisoformat(c["created_at"]) > first]
    if not pulls:
        if fix or human_request:
            raise RuntimeError("The reviewed PR is no longer open")
        return _human_comments([discussion], author, approved, handled)
    if len(pulls) != 1 or pulls[0]["head"]["repo"]["full_name"] != repository:
        raise RuntimeError("Expected one matching pull request")
    pr = pulls[0]
    if pr["head"]["sha"] != head:
        raise RuntimeError("Update the local issue branch to the reviewed PR head before retrying")
    pr_id = pr["number"]
    if human_request:
        if (pr.get("user", {}).get("login") != "munkeflunke-factory-agent[bot]"
                or not (pr.get("body") or "").startswith("<!-- factory-runner-pr -->")):
            raise RuntimeError("Expected a Factory PR")
        fix = dict(pr=pr_id, sha=head, base=pr["base"]["sha"], findings=[], human=True)
    if fix and (pr_id != fix["pr"] or head != fix["sha"] or pr.get("draft")
                or pr["base"]["sha"] != fix["base"] or pr["head"]["ref"] != branch
                or pr["base"]["ref"] != base or pr["base"]["repo"]["full_name"] != repository):
        raise RuntimeError("The reviewed PR, branch or base changed")
    comments = list(pages(f"issues/{pr_id}/comments", repository, token))
    if fix and not fix.get("human"):
        comment = next((c for c in comments if str(c["id"]) == fix["comment_id"]), None)
        if (not comment or (comment.get("user") or {}).get("login") != "munkeflunke-factory-agent[bot]"
                or hashlib.sha256(comment["body"].replace("\r\n", "\n").encode()).hexdigest() != fix["comment_hash"]):
            raise RuntimeError("Review comment is missing or changed")
        posted = datetime.fromisoformat(comment["created_at"])
        if posted >= approved or datetime.fromisoformat(comment["updated_at"]) > approved:
            raise RuntimeError("A fresh human approval after this review is required")
    feedback = _human_comments((comments, pages(f"pulls/{pr_id}/comments", repository, token),
                                pages(f"pulls/{pr_id}/reviews", repository, token), discussion),
                               author, approved, handled)
    if (not fix or fix.get("human")) and all(c.get("earlier") for c in feedback):
        raise RuntimeError("Review feedback is missing")
    if human_request:
        return dict(fix, feedback=feedback)
    return feedback


def _human_comments(sources, author, approved, handled):
    feedback = []
    for items in sources:
        for item in items:
            stamp = item.get("updated_at") or item.get("submitted_at") or item.get("created_at")
            body = (item.get("body") or "").strip()
            if (not body or body.startswith(("**Flagged**", "<!-- factory-"))
                    or (item.get("user") or {}).get("login") != author
                    or not stamp or datetime.fromisoformat(stamp) > approved
                    or item.get("state") in {"DISMISSED", "PENDING"}):
                continue
            entry = {"comment": item["html_url"], "time": stamp, "path": item.get("path"), "body": body}
            if handled and datetime.fromisoformat(stamp) <= handled:
                entry["earlier"] = True
            feedback.append(entry)
    # Refuse instead of dropping a requirement silently.
    if sum(len(c["body"]) for c in feedback) > 40000:
        raise RuntimeError("Review feedback exceeds 40000 characters")
    return sorted(feedback, key=lambda x: x["time"])
