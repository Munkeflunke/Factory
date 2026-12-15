# Factory

Factory turns a GitHub issue into a pull request for human review.
n8n refines the idea and checks approval. A Python runner starts Codex in
an isolated workspace and runs tests independently before publishing a branch.

[Architecture](docs/ARCHITECTURE.md) · [Walkthrough](docs/DEMO.md) · [Task register](docs/EVIDENCE.md) · [Project requirements](GOAL.md)

| Stage | What happens | Who decides |
| --- | --- | --- |
| Refine | n8n turns an idea into a [specification](examples/factory/specification-template.md) with the [refinement prompt](examples/factory/refinement-prompt.md). | The issue author discusses or approves it. |
| Build | Basic A uses a manual Codex session. Basic B dispatches to the [runner](runner/README.md) over HTTP. | Only a verified human label event releases work. |
| Review | The runner checks the branch and runs acceptance tests. n8n posts the evidence on a PR. | A human reviews and merges or closes the issue. |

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
3. Review the issue specification before applying `Approved`. Check the
   resulting PR and record the outcome in the [task register](docs/EVIDENCE.md).

The n8n editor uses <http://localhost:5680>. Check the
[external volume](n8n/README.md#start-locally) and any existing schedules
before starting the service.

## Labels

`Ideas`, `Refining`, `Ready for approval`, `Approved`, `Building`, `Waiting for you`, `Stuck`, `Your QA`, `Done`.

Only the configured human author may apply `Approved`, and the workflow must verify the actor on the GitHub label event. Comments do not approve work. Work runs one at a time on `issue-N`; no PR is merged automatically.

The additional `Flagged` label warns reviewers about changes to existing tests or `.github/`. It does not change the task state.

## Layout

```text
n8n/workflows/       Inactive, versioned n8n workflow exports
runner/              Authenticated async runner and Codex CLI adapter
examples/factory/    Fixed specification template and refinement prompt
docs/                Architecture, walkthrough and task register
tests/               Local contract and regression tests
```

Each application task adds code in its own folder under `application/`. The
default runner checks that folder's `tests/` independently of the Factory checks above.

## Safety and workflow review

The repository contains inactive workflow exports. Review each export before importing it into n8n. Keep credentials in n8n/runner trusted configuration and out of coding-agent processes. If n8n runs in Docker, it reaches the host runner using `host.docker.internal` with deliberate firewall and authentication controls.
