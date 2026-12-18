# Factory

Factory turns a GitHub issue into a working application and a pull request for
human review. n8n refines the idea and checks approval. A Python runner starts
Codex in an isolated container and runs tests independently before publishing.
A human approves every build and merges every result.

## Built by Factory

| Task | Application | Result | Made from | Run it |
| --- | --- | --- | --- | --- |
| 1 | [Two-player chess](application/chess/) | Delivered | [Issue #2](https://github.com/Munkeflunke/Factory/issues/2), [PR #3](https://github.com/Munkeflunke/Factory/pull/3) | `python application/chess/app.py`, then open <http://127.0.0.1:8000> |
| 2 | [Skomar](application/skomar/) | Rejected in human QA, [known faults](docs/EVIDENCE.md) | [Issue #4](https://github.com/Munkeflunke/Factory/issues/4), [PR #5](https://github.com/Munkeflunke/Factory/pull/5) | Open `application/skomar/index.html` |
| 3 | [Hourglass timer](application/hourglass/) | Delivered | [Issue #6](https://github.com/Munkeflunke/Factory/issues/6), [PR #7](https://github.com/Munkeflunke/Factory/pull/7) | `python application/hourglass/app.py`, then open <http://127.0.0.1:8000> |
| 4 | [Pokédex](application/pokedex/) | Delivered, [small data differences](docs/EVIDENCE.md) | [Issue #8](https://github.com/Munkeflunke/Factory/issues/8), [PR #9](https://github.com/Munkeflunke/Factory/pull/9) | `python -m http.server 8000 --bind 127.0.0.1 --directory application/pokedex`, then open <http://127.0.0.1:8000>. Needs internet |
| 5 | [Artmap](application/artmap/) | Delivered | [Issue #10](https://github.com/Munkeflunke/Factory/issues/10), [PR #11](https://github.com/Munkeflunke/Factory/pull/11) | `python -m http.server 8000 --bind 127.0.0.1 --directory application/artmap`, then open <http://127.0.0.1:8000>. Needs internet |

Run one application at a time, because they share port 8000.

The tasks are numbered 1–5 here, but their GitHub issues are #2, #4, #6, #8 and #10.
GitHub numbers issues and pull requests in one shared sequence, so each pull request
takes the number after its issue. Issue #1 was an earlier chess attempt that got stuck
and was deleted, see the [task register](docs/EVIDENCE.md).

## How it works

[Architecture](docs/ARCHITECTURE.md) · [Walkthrough](docs/DEMO.md) · [Task register](docs/EVIDENCE.md) · [Project requirements](GOAL.md)

| Stage | What happens | Who decides |
| --- | --- | --- |
| Refine | n8n turns an idea into a [specification](examples/factory/specification-template.md) with the [refinement prompt](examples/factory/refinement-prompt.md). If the idea needs outside data, it [finds and calls public APIs](n8n/README.md#public-sources-in-workflow-01) and adds their response format. | The issue author corrects or approves it. |
| Build | Basic A uses a manual Codex session. Basic B dispatches to the [runner](runner/README.md) over HTTP. | Only a verified human label event releases work. |
| Review | The runner runs acceptance tests and opens browser applications in Chromium. n8n posts the evidence on a PR. | A human reviews and merges or closes the issue. |

## Check a local checkout

From the repository root, use Python 3.11 or later and Docker Compose.

```powershell
python -m unittest discover -s tests
docker compose config --quiet
```

These checks run without starting services, contacting GitHub or calling a
model. They cover workflow exports, runner safeguards and persistence.

## Run a task

1. Read the [first-run walkthrough](docs/DEMO.md) and configure the
   [n8n instance](n8n/README.md) for one repository and human author.
2. Start with Basic A using workflows 01, 02 and 03. For Basic B, configure
   the [runner](runner/README.md) and use 01, 03, 04 and 05 instead.
   Workflow 06 adds the optional [AI review](docs/REVIEW.md).
3. Review the issue specification before applying `Approved`. Check the
   resulting PR and record the outcome in the [task register](docs/EVIDENCE.md).

The n8n editor uses <http://localhost:5680>. Check the
[external volume](n8n/README.md#start-locally) and any existing schedules
before starting the service.

With this installation configured, the `factory` command runs it on Windows:

```powershell
.\factory start     # start n8n and the runner
.\factory status    # what is running and the latest builds
.\factory stop
```

See [all commands](runner/README.md#commands). Starting allows paid model calls.

## Branches

| Branch | Purpose |
| --- | --- |
| `main` | Factory itself and the finished applications |
| `factory-builds` | Pull requests from Factory are merged here first |
| `issue-N` | Temporary work for one issue |
| `factory-evidence` | Screenshots shown in the AI reviews. Do not delete it |

## Labels

`Ideas`, `Refining`, `Ready for approval`, `Approved`, `Building`, `Waiting for you`, `Stuck`, `Your QA`, `Done`.

| Label | Whose turn | Meaning |
| --- | --- | --- |
| `Ideas` | Human | A rough idea written by the configured human |
| `Refining` | Factory | The AI step rewrites the idea into a specification |
| `Ready for approval` | Human | Read the specification |
| `Approved` | Factory | Permission for one build. It does not mean the result is finished |
| `Building` | Factory | Codex works on the task in branch `issue-N` |
| `Waiting for you` | Human | Answer the question, then apply `Approved` |
| `Stuck` | Human | Read the reason, then apply `Approved` to retry |
| `Your QA` | Human | Try the result. Comment on the PR and apply `Approved` for changes, or merge it |
| `Done` | Nobody | The PR was merged or the issue closed |

Only the configured human author may apply `Approved`, and the workflow must verify the actor on the GitHub label event. Comments do not approve work. Work runs one at a time on `issue-N`; no PR is merged automatically.

The additional `Flagged` label warns reviewers about changes to existing tests or `.github/`. It does not change the task state.

## Layout

```text
application/         One folder per application built by Factory
n8n/workflows/       Inactive, versioned n8n workflow exports
runner/              Authenticated async runner and Codex CLI adapter
examples/factory/    Fixed specification template and the refinement and research prompts
docs/                Architecture, walkthrough and task register
tests/               Local contract and regression tests
```

Each application task adds code in its own folder under `application/`. The
default runner checks that folder's `tests/` independently of the Factory checks above.

## Safety and workflow review

The repository contains inactive workflow exports. Review each export before importing it into n8n. Keep credentials in n8n/runner trusted configuration and out of coding-agent processes. If n8n runs in Docker, it reaches the host runner using `host.docker.internal` with deliberate firewall and authentication controls.
