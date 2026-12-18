# Factory

Factory turns a GitHub issue into a working application and a pull request for
human review. n8n refines the idea and checks approval. A Python runner starts
Codex in an isolated container and runs tests independently before publishing.
A human approves every build and merges every result.

Factory reached the advanced level of the project, which builds on Basic B. See
[what each level required and where it is](docs/ARCHITECTURE.md#basic-a-basic-b-and-advanced).

![Factory architecture](docs/architecture.svg)

## Hand-in

| Deliverable | Where |
| --- | --- |
| n8n workflows | [`n8n/workflows/`](n8n/workflows/), described in [n8n in detail](#n8n-in-detail) |
| Runner | [`runner/`](runner/), see [runner/README.md](runner/README.md) |
| Architecture diagram | Above, and [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) |
| Specification template | [examples/factory/specification-template.md](examples/factory/specification-template.md) |
| Prompt for the AI step in n8n | [examples/factory/refinement-prompt.md](examples/factory/refinement-prompt.md) |
| Five tasks with issues and pull requests | [Built by Factory](#built-by-factory) and the [task register](docs/EVIDENCE.md) |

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
| Build | n8n sends the approved task to the [runner](runner/README.md) over HTTP, and Codex builds it in a container. Basic A, where you start Codex by hand, exists as workflow 02 but was not used for the tasks. | Only a verified human label event releases work. |
| Review | The runner runs acceptance tests and opens browser applications in Chromium. n8n posts the evidence on a PR. | A human reviews and merges or closes the issue. |

## n8n in detail

n8n is the orchestrator. It holds no build logic of its own: every workflow polls
GitHub or the runner on a schedule, decides what may happen next, and writes a label
or a comment. The six exports are in [`n8n/workflows/`](n8n/workflows/) and are all
saved as inactive. Setup, credentials and recovery are in [n8n/README.md](n8n/README.md).

| Workflow | Used in | Trigger | Nodes | Labels it sets |
| --- | --- | --- | ---: | --- |
| [01 Refine issues](n8n/workflows/01-refine-issues.json) | A and B | every 5 min | 32 | `Refining`, `Ready for approval` |
| [02 Manual dispatch](n8n/workflows/02-manual-dispatch.json) | A | every 1 min | 9 | `Building` |
| [03 Track PR and issue](n8n/workflows/03-track-pr-and-issue.json) | A and B | every 5 min | 16 | `Your QA`, `Done` |
| [04 Runner dispatch](n8n/workflows/basic-b/04-runner-dispatch.json) | B | every 1 min | 14 | `Building` |
| [05 Collect runner results](n8n/workflows/basic-b/05-collect-runner-results.json) | B | every 1 min | 40 | `Waiting for you`, `Stuck`, `Your QA`, `Flagged` |
| [06 Advisory PR review](n8n/workflows/basic-b/06-review-pull-requests.json) | B, optional | every 5 min | 27 | none, it only comments |

Basic A runs 01, 02 and 03. Basic B runs 01, 03, 04 and 05, with 06 as an option.
Never activate 02 and 04 together.

### 01 Refine issues: the AI step

1. **Get Ideas issues** and **Keep human Ideas issues**: read open `Ideas` issues and
   keep the oldest one written by `FACTORY_GITHUB_AUTHOR`. Issues by anyone else are ignored.
2. **Reserve first refinement**: in one-task mode the runner must grant a reservation
   before any label changes.
3. **Set Refining**.
4. **Find public issue sources** → **Select public issue URLs** → **Fetch public issue
   sources** → **Check public issue links**: up to four rounds of source research with the
   [research prompt](examples/factory/research-prompt.md). The model proposes data
   addresses, n8n calls at most five per round without credentials, and failed addresses
   go back for correction. Only `https://` addresses with a public host name are fetched:
   no IP addresses, ports, logins, keys or internal names. Redirects are off, and each
   request stops after eight seconds. A self-contained idea, such as a game, skips this.
5. **Refine with one bounded AI step**: one call to the OpenAI Responses API with the
   [refinement prompt](examples/factory/refinement-prompt.md) as instructions, the
   issue, the research notes and the tested responses as input. Model
   `FACTORY_REFINEMENT_MODEL` (`gpt-4.1-mini`), strict JSON schema output with three
   fields (`specification_markdown`, `blocking_questions`, `advice`), at most 4,000
   output tokens, `store: false`, a 90-second timeout and no automatic retry.
6. **Validate refinement output**: rejects anything that does not follow the six template
   headings and the acceptance-criteria rules.
7. **Post refined spec and questions**, then **Set Ready for approval**.

A second path does the same for a human comment on a `Ready for approval` issue:
**Poll recent issue comments** → **Deduplicate human discussion comments** → **Return
discussion to Refining** → **Refine human discussion** → **Post revised spec** → **Return
discussion to Ready for approval**. It is off while `FACTORY_FIRST_TASK_ONLY=1`; then the
human edits the specification comment instead.

### 02 Manual dispatch (Basic A)

Reads `Approved` issues, keeps those by the configured human, and reads the label events.
**Verify human Approved event** checks that the configured human applied the label. A
comment or another account never counts. It then sets `Building` and posts a handoff
comment, so the human starts the coding agent by hand on `issue-N`. One manual build runs
at a time.

### 03 Track PR and issue

Matches open pull requests from `issue-N` branches to their issue and sets `Your QA`.
A merged or closed PR, or a closed issue, sets `Done`. In one-task mode
(`FACTORY_FIRST_TASK_ONLY=1`) it only touches the issue the runner has reserved
(**Read authorized issue**). It never merges.

### 04 Runner dispatch (Basic B)

1. **Get Approved issues**, **Get approval label events**, **Verify configured human
   approval**: the same actor check as 02.
2. **Get task and question comments**, **Build idempotent task or answer request**: a new
   task, or a resume with the human's answer after a question. The request carries an
   `Idempotency-Key`, so a retried poll never starts a second build.
3. **Submit or resume authenticated runner task**: `POST /v1/tasks` or
   `POST /v1/tasks/{run}/resume` on the runner at `host.docker.internal:8787`, with a
   bearer token.
4. **Set Building after runner accepts** and **Record runner acceptance** with the run ID.
   **Refresh approved issue** rereads the issue first, so a label changed in the meantime wins.

### 05 Collect runner results (Basic B)

Polls `GET /v1/results?pending=1` every minute and handles three outcomes:

| Result | What 05 does |
| --- | --- |
| `question` | Posts the question with instructions to answer and reapply `Approved`, sets `Waiting for you` |
| `stuck` | Posts the reason and the actual logs, sets `Stuck` and reads the label back to confirm it |
| `done` | Opens a PR from `issue-N` with the runner's real test output, or reuses the open one, rereads the issue, sets `Your QA` and posts the summary. Changes to tests or `.github/` add `Flagged` and a warning |

Each result is acknowledged to the runner (`POST /v1/results/ack`) only after GitHub
shows it. Before posting, 05 checks for its own earlier comment, so an interrupted
poll never posts twice.

### 06 Advisory PR review (optional)

For each open Factory PR in `Your QA`, 06 asks the runner on port 8788 to prepare the
evidence for the exact tested commit (**Preview tested head**), skips commits it has
already reviewed, and reserves the commit. **Review with structured output** sends the
diff, acceptance criteria, human comments and browser screenshots to the review model
(`FACTORY_REVIEW_MODEL`, now `gpt-5.4-mini` in [runner/models.py](runner/models.py)), a
different model from the current coding model. Task 3 used `gpt-5.4-mini` for both,
see the [models per task](docs/EVIDENCE.md). The runner validates and
formats the answer (**Validate and format advisory**). 06 rechecks that the issue is
still in QA and the PR head is unchanged, posts the advice as a comment and records a
receipt. It never approves or merges. See [docs/REVIEW.md](docs/REVIEW.md).

### Credentials and settings

Credentials live only in n8n, never in the exports:

| Credential | Used for |
| --- | --- |
| GitHub App | Reading issues and PRs, labels, comments, opening PRs |
| OpenAI header auth | The AI step, source research and the review |
| Runner bearer token (8787) | 01, 03, 04 and 05 calls to the runner |
| Review bearer token (8788) | 06 calls to the runner |

Non-secret settings come from `.env` through `docker-compose.yml`:
`FACTORY_GITHUB_OWNER`, `FACTORY_GITHUB_REPO`, `FACTORY_GITHUB_AUTHOR`,
`FACTORY_GITHUB_BOT`, `FACTORY_BASE_BRANCH`, `FACTORY_FIRST_TASK_ONLY`,
`FACTORY_REFINEMENT_MODEL` and `FACTORY_REVIEW_MODEL`. See [.env.example](.env.example).

### Rules every workflow follows

- Exports are saved inactive. The human reviews and imports them, and activates the schedules.
- Only issues by the configured human enter the pipeline.
- `Approved` counts only when the GitHub label event shows the configured human as the actor.
- Issues and the agent's output are treated as untrusted data.
- Before a label change, the workflow rereads the issue, so a newer human change is kept.
- No workflow merges a pull request.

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
2. Configure the [runner](runner/README.md) and use workflows 01, 03, 04 and 05,
   as the five tasks did. Workflow 06 adds the optional [AI review](docs/REVIEW.md).
   Without the runner, Basic A uses 01, 02 and 03 and you start Codex by hand.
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

What Codex may do without you:

- Change files in its own `issue-N` worktree and run commands inside its container.
- Call the coding model through the gateway, up to 60 requests a task.

What it cannot do:

- Reach the network. The container runs with `--network=none` as an unprivileged
  user with a read-only root filesystem.
- See the API key or a GitHub token. The gateway holds the key, and only the
  runner pushes with the GitHub App.
- Push, open a PR, change labels, approve or merge. The runner pushes, n8n opens
  the PR, and only you apply `Approved` and merge.
- Run longer than 30 minutes, or claim it is done without proof. The runner checks
  for a change and runs the tests itself.

The workflow exports are inactive. Review each export before importing it into
n8n. n8n reaches the runner on the host at `host.docker.internal`, with a bearer
token, and both listen only on this PC.
