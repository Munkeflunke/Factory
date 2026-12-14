"""Read-only, paginated GitHub API calls for the configured repository."""
from datetime import datetime
from http.client import HTTPSConnection
import json
from urllib.parse import urlencode


def pages(path, repository, token=None):
    headers = {"User-Agent": "Factory-evaluation", "Accept": "application/vnd.github+json"}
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
            yield from json.load(response)
            if 'rel="next"' not in response.getheader("Link", ""):
                return
        finally:
            conn.close()
    raise RuntimeError("Too many GitHub pages to report reliably")


def reviewed_feedback(payload, head):
    """Include only feedback visible when the human approved this branch."""
    repository = payload["repository"]
    author = payload["issue_author"]
    number = payload["issue_number"]
    branch = f"issue-{number}"
    # This course repository is public. Read requests need no push credential.
    history = list(pages(f"issues/{number}/events", repository))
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
    query = urlencode({"head": repository.split("/")[0] + ":" + branch,
                       "state": "open", "base": "main"})
    pulls = list(pages("pulls?" + query, repository))
    if not pulls:
        return []
    if len(pulls) != 1 or pulls[0]["head"]["repo"]["full_name"] != repository:
        raise RuntimeError("Expected one matching pull request")
    pr = pulls[0]
    if pr["head"]["sha"] != head:
        raise RuntimeError("Update the local issue branch to the reviewed PR head before retrying")
    feedback = []
    pr_id = pr["number"]
    for route in [f"issues/{pr_id}/comments", f"pulls/{pr_id}/comments", f"pulls/{pr_id}/reviews"]:
        for item in pages(route, repository):
            stamp = item.get("updated_at") or item.get("submitted_at") or item.get("created_at")
            body = (item.get("body") or "").strip()
            if (not body or body.startswith(("**Flagged**", "<!-- factory-"))
                    or (item.get("user") or {}).get("login") != author
                    or not stamp or datetime.fromisoformat(stamp) > approved
                    or item.get("state") in {"DISMISSED", "PENDING"}):
                continue
            feedback.append({"comment": item["html_url"], "time": stamp,
                             "path": item.get("path"), "body": body})
    if not feedback or sum(len(c["body"]) for c in feedback) > 16000:
        raise RuntimeError("Review feedback is missing or exceeds 16000 characters")
    return sorted(feedback, key=lambda x: x["time"])
