# Basic B runner setup

The runner is trusted host software. It checks out worktrees under its configured
workspace root, starts the isolated Codex container, runs the independent
acceptance command, then pushes the issue branch and reports the result. It
never merges a pull request. Treat issue text, comments, and model output as
untrusted data.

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
docker build -t factory-agent:0.177.4 runner/isolation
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
run inside the pinned Python container with network disabled and a read-only
snapshot of the tracked files. The agent build also fetches the pinned acceptance base image.

The optional acceptance override is a JSON string array.

```powershell
$env:FACTORY_AGENT_MODEL = 'gpt-5.4-mini'
$env:FACTORY_MODEL_REQUEST_LIMIT = '12'
$env:FACTORY_ACCEPTANCE_COMMAND = '["python","-m","unittest","discover","-s","application/tests","-v"]'
```

The agent timeout is capped at 30 minutes. Test timeout is independently
bounded. The agent's final response must contain exactly one `FACTORY_RESULT`
marker (`done`, `question`, or `stuck`) and its matching summary/question/reason.
A completed claim is accepted only after the runner independently detects
changes and runs the acceptance command. Questions and answers are stored in
the runner's SQLite state; the configured human must re-apply `Approved` after
an answer before dispatch resumes.

## Before a live task

For a new repository, use a fresh clone and separate runner data and
worktree directories, even if the repository name is unchanged. Issue
numbers can repeat. Verify that the GitHub App installation selects the
intended repository before enabling dispatch.

Update the trusted clone's local `main` to the reviewed remote commit before
each new issue. The runner uses a local base and reuses an existing issue
worktree on retry. Inspect leftover changes before a retry. The runner creates
a local commit before testing. A failed check can leave an unpublished commit.

The default command discovers Python tests under `application/tests`. Include
runnable tests in the first application task. The Factory checks under
`tests/` are separate. Configure a different acceptance command if needed.
Inspect the command, output and diff together. A suite written by the same
agent can miss the intended requirement even when it passes.

## Limits and revisions

The default allowance is 12 model requests per launch and 4096 output
tokens per request. Set an approved limit before enabling dispatch. This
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
