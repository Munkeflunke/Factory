# Factory architecture

![Factory architecture: you, GitHub, n8n, the runner with the Codex container, and OpenAI](architecture.svg)

The image is [architecture.svg](architecture.svg). It shows the factory as it ran
all five tasks: the advanced level, which builds on Basic B. Each workflow is
described in the [README](../README.md#n8n-in-detail). The models in the image are
the current ones. Tasks 1–3 were coded with `gpt-5.4-mini`, see the
[models per task](EVIDENCE.md).

## Responsibility boundaries

- **GitHub** is the durable task/review record: issue spec, label state, human answer comments, and PR review.
- **n8n** polls one repository, filters for the configured human issue author, runs the bounded refinement AI step with [public sources](../n8n/README.md#public-sources-in-workflow-01), applies state labels, verifies the human who applied `Approved`, dispatches Basic B tasks, collects results/questions, opens PRs, and tracks merge/closure. It never approves or merges.
- **Runner** authenticates n8n requests, admits one task, persists task/run/question/answer IDs, prepares the `issue-N` workspace, launches Codex noninteractively, enforces 30 minutes, independently runs the configured test command, opens browser applications in Chromium, pushes the task branch using trusted credentials, and returns a durable result. During review it can also publish [browser previews](REVIEW.md#product-preview-in-the-pr-comment) on a dedicated evidence branch.
- **Codex** receives the specification, human answers, all human PR feedback and any review findings, and can change files inside its bounded task workspace. The runner strips orchestration tokens from the subprocess environment. The container runs as UID 65534 with a read-only root filesystem, a writable issue worktree, private temporary storage, a read-only socket mount and no Docker socket. Chromium and Playwright let it run browser applications without internet access.
- **Human** alone authorizes `Approved`, reviews workflow JSON before import, reviews PRs, and decides merge or close.

## Basic A, Basic B and Advanced

The project brief has three levels. Factory went straight to the advanced level,
which includes Basic B. All five tasks ran this way. Workflow 02 for Basic A
exists, but no live task used it.

| Level | Requirement in the brief | Where it is |
| --- | --- | --- |
| Basic A | Labels as states, n8n polls on a schedule | Workflows 01 and 03, [labels](../README.md#labels) |
| Basic A | One AI step with your own prompt | 01 with the [refinement prompt](../examples/factory/refinement-prompt.md) and [template](../examples/factory/specification-template.md) |
| Basic A | You start the agent by hand | [02 Manual dispatch](../n8n/workflows/02-manual-dispatch.json), not used live |
| Basic B | A runner starts the agent, one task at a time, only your tasks | 04 and the [runner](../runner/README.md) |
| Basic B | Questions go to the issue, `Waiting for you` | 05, covered by tests only, Codex never asked |
| Basic B | The factory opens the PR, `Stuck` after a failure or 30 minutes | 05, task 4 went to `Stuck` once |
| Advanced | The runner checks for a change and runs the tests itself | Runner: no change or failing tests give `Stuck`, real test output in every PR |
| Beyond the brief | Proof that the tests test the application | Runner: opens browser applications in Chromium and reruns the tests with the browser code disabled, where they must fail |
| Advanced | `Flagged` when tests or `.github/` change | 05 |
| Advanced | The agent runs in a container with only the model, only the runner has the GitHub token | `--network=none`, the model through the gateway socket, the GitHub App in the runner |
| Extension | AI review with a different model | [06](../n8n/workflows/basic-b/06-review-pull-requests.json), a different model from coding in tasks 1, 2, 4 and 5. Task 3 used `gpt-5.4-mini` for both |
| Extension | Review comments back to the agent on the same branch | Runner, task 2 had five rounds |
| Extension | Metrics | [`python -m runner.metrics`](../runner/metrics.py) |
| Going further | Token use per task | Runner, recorded for every run |
| Not built | Neo4j memory, MCP tool for the agent | Future work |

In Basic A you would start Codex in your own terminal, answer its questions in
the session, and push and open the PR yourself. 02 only sets `Building` and posts
a handoff comment.

## Bounded deployment

The [combined runner](../runner/README.md#one-factory-runner) uses
a persistent reservation before refinement. It restricts dispatch and issue
tracking to the reserved issues. The same process checks the exact tested commit through a
review-only endpoint. Both endpoints share the database and one coding
worker. The `factory` command has no issue limit. Corrections, retries and
answers continue until the human merges or closes the issue. Each launch needs
a new human approval. See [continuing until done](REVIEW.md#continue-until-you-are-done).
The regular Basic B flow below describes the general protocol.

## Approval and answer rules

- Only issues authored by the configured human account enter the pipeline.
- An `Approved` label counts only when the GitHub label event actor equals the configured human. A comment or model output is never approval.
- A human comment on `Ready for approval` requests refinement; it does not approve. This is off while `FACTORY_FIRST_TASK_ONLY=1`, the default. The human then edits the specification comment instead.
- A `Waiting for you` task resumes only from a new answer comment by the configured human after the recorded question. Persist the comment ID and answer for idempotent retry.
- `Stuck` retries only after the human moves the task to `Approved`; closing drops the task.

## Logs and secrets

See [private file traces and optional workflow 06](REVIEW.md) for coverage and limitations.

Treat n8n execution history as sensitive. Retain issue and run IDs for evaluation and redact any private content before publication. Runner SQLite records transitions and bounded agent/test output. The pull request contains the human-readable summary and independent test result. The runner and n8n authenticate as the Factory GitHub App. The runner requests a repository-specific token for publication. The shared app also gives n8n authority to request Contents access. The Codex container receives neither the signing key nor an installation token.

When n8n runs in Docker, it contacts the host runner at `host.docker.internal`. Bind/firewall/auth settings must keep the service reachable only by the intended local orchestration path; do not expose an observer UI or runner publicly.

## Workflow exports

Keep the exports in `n8n/workflows/`. Basic A and Basic B dispatch are alternatives; do not run both dispatchers together. Leave exported workflows inactive. The user imports reviewed JSON and activates schedules manually.

## Why these boundaries matter

GitHub keeps decisions visible during review. A schedule works with a laptop
behind a firewall, at the cost of up to a poll interval per transition. The
runner returns HTTP 202 quickly so n8n does not hold a connection during
a long build. SQLite preserves a waiting question across restarts. One slot
makes retries easier to reason about but a waiting question also blocks the queue.

The runner tests an export of tracked files in a read-only, network-disabled
container. Existing test edits or deletions and any change under `.github/`
trigger PR review warnings. Detection uses paths and file names. For browser
applications the runner also opens the page in Chromium and reruns the tests with
the browser code disabled, see [the real browser check](../runner/README.md#real-browser-check).
This exposes crashes and tests that never use the application. It cannot
determine whether the tests cover every requested behavior. The Codex container uses Docker network mode `none`. Its loopback HTTP
adapter relays requests through a per-run Unix socket to a separate gateway.
The gateway only forwards the configured model to the OpenAI Responses
endpoint and bounds request count and output tokens. It holds the model key.
The runner removes both containers and the channel after each launch.

## Rework and measurement

Workflow 05 checks existing bot receipts before publishing evidence, then
rereads the issue before moving Building to Your QA. GitHub reads and writes
are separate requests so a last-moment label change can still race the write.
Workflow 06 is advisory. A human can request a correction on the same PR
even when the AI has no findings. See [review and recovery](REVIEW.md).

Leave the PR open and give the author feedback on GitHub. On a new human
approval the runner checks the PR head against the local branch and reads
the configured author's discussion, inline remarks and reviews up to the
approval time. The collector verifies the tested SHA and posts new results
on the same PR. Workflow 03 leaves runner-marked open PRs to the collector.
The read-only metrics command derives elapsed time and retry counts from
GitHub events. See [the measurement rules](EVIDENCE.md).
