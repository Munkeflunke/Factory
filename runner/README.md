# Basic B runner setup

The runner is trusted host software. It checks out worktrees under its configured
workspace root, starts the isolated Codex container, runs the independent
acceptance command, then pushes the issue branch and reports the result. It
never merges a pull request. Treat issue text, comments, and model output as
untrusted data.

## One Factory runner

Use one command from the Factory checkout for the bounded Basic B deployment.
Set the two PowerShell variables to the private root and model settings file.
For one authorized build and one review, run

```powershell
python -m runner serve $root --model-settings $settings --enable-build --review-limit 1
```

This one process starts one coding worker, opens the existing runner database
and binds two loopback ports. Port 8787 handles intake, build status and
collection. Port 8788 handles advisory reviews. Keep their distinct credential
bindings in n8n. The root must contain checkout/, data/, workspaces/,
basic-b.sha256 and review06.sha256. The runner checks both verifiers and
binds both ports before starting the worker. If either bind fails, resolve
the port conflict before retrying. Do not start the standalone listeners or
another runner against the same database.

Restart the combined process after Windows restarts. Keep the existing data
directory so reservations and receipts survive. Omit `--enable-build` for
intake without agent launches. The review limit defaults to zero. See
[review limits and optional corrections](../docs/REVIEW.md) before changing
either budget. The environment-based instructions below describe the
standalone Basic B configuration.

## Issue scope

With `--until-done`, used by the `factory` command, there is no issue limit. Deleted
and finished issues never block a new one. The limits below apply without it.

The combined runner accepts one issue by default. With explicit authorization
for multiple issues, set `--issue-limit N` (1 through 5) and keep the bounded
workflow setting enabled. This is a cumulative allowance in the existing
database. Each distinct reserved issue has its own build and review limits.
Without `--until-done`, an optional correction applies once per issue. A waiting
question occupies the single coding slot. The runner refreshes the tracking ref for its base branch
before work so new branches include previously merged changes. It never
resets a local branch. Do not remove the database to renew an allowance.

## Commands

Run these from the repository root as `.\factory <command>`. After
`.\factory install` and a new terminal, `factory <command>` works anywhere.

| Command | Effect |
| --- | --- |
| `start` | Start n8n and the runner |
| `restart` | Update workflows 01, 05 and 06, then restart n8n and the runner |
| `stop` | Stop both. Refused while a build is running |
| `status` | Show what is running and the latest builds |
| `check` | Test the setup without changing it |
| `logs` | Show the latest runner log |

Starting the runner authorizes paid launches within the limits at the top of
`runner/factory.ps1`.

## Dispatch and workspace protection

The bounded runner waits for the Factory GitHub App to apply Building after
the exact human approval event. It reads both the open issue and its event
history with a separate repository-specific read grant for Issues and Pull
Requests. The coding container receives neither grant. A missing handoff
stops the launch. The runner rechecks the transition before publication. If dispatch stops after
submission, the same idempotency key returns the existing result. Check the
issue label history, pending receipt and latest workflow execution before
authorizing a retry.

Every issue is limited to its own folder in `application/` by default. The isolated agent sees
only that subtree of the checkout, and the runner rejects other edits before
launch and commit. To let one issue change Factory itself, start the runner
with `--factory-issue N`.

On a failed launch, inspect the recorded exit code, number of model requests,
last gateway status and any CLI failure category. These counters do not
establish billing. The gateway emits only bounded status metadata. No
provider response body or raw CLI error stream is copied into the issue.

## Failed run delivery

A failed run stays pending until the collector can verify its GitHub
delivery. Dispatch leaves a failed replay to workflow 05. For the original
human approval, 05 can move either Approved or Building to Stuck. It
preserves unrelated labels, reads back the issue and then posts evidence.
The comment includes a marker for that run ID and result timestamp. If
posting or acknowledgement is interrupted, the next poll checks for that
bot comment before posting. The runner verifies the issue state and
matching comment before recording a delivery receipt.

Closing the issue or applying a later human approval supersedes an older
pending failure. The runner records that reason separately in delivery_audit.
An ambiguous event history or conflicting state leaves delivery pending.
Check the issue history and collector executions if the runner shows a
failure and GitHub does not. Do not clear the database or re-run Codex
to repair delivery. GitHub reads and label writes are separate requests,
so simultaneous edits can still race. Acknowledgement confirms delivery
at that point in time. Later human label changes are preserved.

## Where deliveries collect

Issue branches start from `--base-branch` and their PRs target it (default
main). To review deliveries before they reach main, create a branch such as `factory-builds` from
main on GitHub, start the runner with `--base-branch factory-builds` and set
`FACTORY_BASE_BRANCH=factory-builds` for n8n. The branch holds the project files
with each delivery in its own `application/` folder beside them. Workflow 05 refuses to open a PR
when the two settings differ. Merge one PR before approving an issue that
builds on it.

## One folder per application

The issue title picks the folder:

| Title | Folder |
| --- | --- |
| `Snake game` | `application/issue-4-snake-game/` (a new one for every issue) |
| `[chess] Add a timer` | `application/chess/` (created, or extended if it exists) |

Codex sees only that folder. The runner refuses changes to any other application.
Set the title before approval. Avoid tags such as `[bug]`, which also name a folder.

## Continuing a bounded task

With `--until-done`, used by the `factory` command, there is no launch or review
limit per issue. Every launch still needs a new human Approved label. The
limits below apply without it.

`--launch-limit N` sets how many coding launches one issue may use (default 1,
maximum 5). The first build, corrections, retries and resumes all count. Within
that allowance, a new human Approved label retries a stuck run or resumes an
answered question without a restart. One approval starts at most one launch.

When the allowance is used up, authorize one more launch explicitly. Use the same combined runner
configuration and database with `--continue-approval EVENT_ID`. Use the
numeric GitHub event ID of the new human Approved label on this issue.
For a question, post the answer before applying the label. For a stuck
run inspect the failure and worktree first. A retry preserves the prior
result in retry_history. Both paths reuse the run ID. The database records
the consumed approval so a replay cannot grant another coding launch.
Remove the option at the next restart. No review allowance is reset.

The default unittest command requires complete output, a positive test
count and a final OK without skips. A missing or truncated result stops
publication. These checks cannot prove the adequacy of the tests.

## Requirements

- Python 3.11+ (stdlib only), Git, and Docker Desktop with Linux x86-64 containers.
- A local clone of the configured Factory GitHub repository with `origin` set
  to that exact repository and the configured base branch available.
- An owner-controlled method for the runner's trusted push step to authenticate
  to GitHub. The GitHub token is passed only to that push process; never to
  Codex. Do not put credentials in the task prompt or exports.

## Configure and run (PowerShell)

Build the pinned CLI image from the repository root. Supply OPENAI_API_KEY
through private runner configuration. The gateway receives it on stdin.
The Windows setup uses Node.js 22 and Windows PowerShell for GitHub App
authentication. Store the PEM outside the repository as a current-user
DPAPI string via ConvertFrom-SecureString in
`%LOCALAPPDATA%\Factory\runner\github-app.dpapi`. The app and installation
IDs in github-app.cjs and commit identity in worker.py are specific to
Munkeflunke/Factory. A fresh Contents token is issued for each push.
Set the remaining variables in the trusted process environment.

```powershell
docker build -t factory-agent:0.177.4-usage runner/isolation
$env:FACTORY_RUNNER_TOKEN = '<random secret of at least 32 characters>'
$env:FACTORY_GITHUB_OWNER = '<owner>'
$env:FACTORY_GITHUB_REPO = '<repository>'
$env:FACTORY_GITHUB_AUTHOR = '<configured human login>'
$env:FACTORY_REPOSITORY_PATH = '<absolute path to trusted local clone>'
$env:FACTORY_RUNNER_BIND = '127.0.0.1'
$env:FACTORY_RUNNER_PORT = '8787'
$env:FACTORY_RUNNER_DATA_DIR = '<private writable directory outside agent worktrees>'
$env:FACTORY_RUNNER_WORKSPACES_DIR = '<private writable worktree directory>'
python -m runner
```

Use the default loopback bind and Docker Desktop host forwarding. Acceptance commands
run in the same image as Codex, with network disabled and a read-only
snapshot of the tracked files. The image contains Chromium and Python Playwright.

The optional acceptance override is a JSON string array.

```powershell
$env:FACTORY_AGENT_MODEL = 'gpt-6.2-sol'
$env:FACTORY_MODEL_REQUEST_LIMIT = '60'
$env:FACTORY_ACCEPTANCE_COMMAND = '["python","-m","unittest","discover","-s","application/tests","-v"]'
```

The agent timeout is capped at 30 minutes. Test timeout is independently
bounded. The agent's final response must contain exactly one `FACTORY_RESULT`
marker (`done`, `question`, or `stuck`) and its matching summary/question/reason.
A completed claim is accepted only after the runner independently detects
changes and runs the acceptance command. Questions and answers are stored in
the runner's SQLite state; the configured human must re-apply `Approved` after
an answer before dispatch resumes.

## Models and cost

[models.py](models.py) is the only place to change a model. `factory restart`
applies it to the runner and n8n.

| Step | Model | Thinking |
| --- | --- | --- |
| Refine | `gpt-4.1-mini` | None |
| Codex | `gpt-6.2-sol` | Medium |
| Review | `gpt-5.4-mini` | Medium |

This is the current setting. The five tasks used these models:

| Step | Tasks 1–2 | Task 3 | Tasks 4–5 |
| --- | --- | --- | --- |
| Refine | `gpt-4.1-mini` | `gpt-4.1-mini` | `gpt-4.1-mini` |
| Codex | `gpt-5.4-mini` | `gpt-5.4-mini`, high thinking | `gpt-6.2-sol`, medium thinking |
| Review | `gpt-4.1-mini` | `gpt-5.4-mini` | `gpt-5.4-mini` |

Retries use the configured model until the operator changes it.

The gateway records the token counts of every model reply, including failed
builds. `factory status` shows them per issue with an estimated cost. The prices
are copied from OpenAI and can go out of date. Refinement is not counted. Builds
before 16 December 2026 have no Codex numbers.

There is no spending cap. A build stops after 60 model requests or 30 minutes.
Set a budget in the OpenAI account to limit cost. Before switching Codex to
another model, run one small paid task: newer models can need extra programs in
the image.

## Before a live task

For a new repository, use a fresh clone and separate runner data and
worktree directories, even if the repository name is unchanged. Issue
numbers can repeat. Verify that the GitHub App installation selects the
intended repository before enabling dispatch.

Update the trusted clone's local `main` to the reviewed remote commit before
each new issue. The runner uses a local base and reuses an existing issue
worktree on retry. Inspect leftover changes before a retry. The runner creates
a local commit before testing. A failed check can leave an unpublished commit.

The default command discovers Python tests in the `tests` folder of the issue's
application. Every application task must include runnable tests. The Factory checks under
`tests/` are separate. Configure a different acceptance command if needed.
Inspect the command, output and diff together. A suite written by the same
agent can miss the intended requirement even when it passes.

## Real browser check

A browser application has `index.html` in its folder, or an `app.py` that serves
http://127.0.0.1:8000. After the tests pass, the runner does two things Codex cannot change:

1. It opens the application in Chromium at desktop and phone size, clicks and drags,
   and takes three screenshots. A script error, empty page or empty canvas stops delivery.
2. It disables every script in a copy and reruns the tests. If they still pass, they
   never used the application, and delivery stops.

The reason is posted on the issue. A new Approved label sends it to Codex with your comments.
The second check needs `.js` files or scripts in `.html` files. Without them, or without a
browser page, the result is delivered but the review cannot say Finished. Screenshots are
stored in `data/screenshots`. These checks cannot prove that rules or scoring are right.

## Limits and revisions

The default allowance is 60 model requests per launch and 16384 output tokens
per request (`--request-limit`, `--max-output-tokens`). Codex stops with exit
code 1 when either is exceeded, and the stuck reason names the limit. The
gateway repeats a request up to three times after HTTP 429 or a 5xx reply. Set an approved limit before enabling dispatch. This
bounds requests, not cost in currency. A question and its resume are separate
launches. Each has a maximum duration of 30 minutes.

The agent shares the issue worktree and a read-only mount of a Unix socket.
Docker gives it no network interface except loopback. A separate gateway
accepts Responses requests only for the configured model. The Codex sandbox
inside the container permits writing its mounted worktree. No host user
profile, repository credentials or Docker socket is mounted.

For rework, keep the PR open, post feedback using the configured human
account, then replace Your QA with Approved. The runner reads PR discussion,
inline comments and review text available by the approval time. The existing
branch must match the reviewed head. Resolve a mismatch before retrying.
The collector posts the tested commit and result on the same PR.

## Standalone first-task runner

Use `python -m runner.first_task <private-root>` for one-task intake on
127.0.0.1 port 8787. The private root contains checkout, data and workspaces.
Keep a random high-entropy bearer token in the n8n Basic B Header Auth
credential. Store only its SHA-256 hex digest in basic-b.sha256 in the
private root. This is separate from the review verifier and port 8788.
Use this listener instead of starting another runner on port 8787.

The default mode allows one refinement reservation and no coding. After
explicit build and publication authorization add `--enable-build` and
`--model-settings <private-file>`. Use a trusted private file containing
the model setting outside the repository. The command reads only the
OPENAI_API_KEY setting. The optional `--verify-models` flag performs
model metadata checks and exits without inference.

The first-task deployment is pinned to Munkeflunke/Factory and its human
author. Pair it with FACTORY_FIRST_TASK_ONLY=1 and the bounded n8n exports.
Keep data/runner.sqlite3 across restarts. A single issue reservation and
a single admitted run protect the configured scope. An interruption, failure
or question does not grant another launch. Codex uses the model in
[models.py](#models-and-cost), at most 60 requests and 30 minutes by default. The request limit is not a spending cap.
Only a verified issue branch can be pushed. The human reviews and merges.
