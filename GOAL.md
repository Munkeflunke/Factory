# Factory requirements

Factory coordinates an existing coding agent through GitHub Issues, n8n
and a small Python runner. The same repository holds the workflow exports,
runner, task template, refinement prompt and a separate application folder.

## GitHub state machine

Labels are the task states, with exact spelling:

`Ideas` → `Refining` → `Ready for approval` → `Approved` → `Building` → (`Waiting for you` → `Approved`)* → (`Stuck` → `Approved`)* → `Your QA` → `Done`.

- The configured human creates an `Ideas` issue. n8n polls the single repository on a schedule and accepts only issues by the configured human author.
- n8n changes `Ideas` to `Refining`, uses one bounded AI refinement step with the fixed template, comments the specification and questions, and sets `Ready for approval`.
- A human comment on `Ready for approval` requests refinement again. A comment never authorizes a build.
- Only the configured human may apply `Approved`. Verify the actor on the label event before dispatch; reject other actors and never infer approval from text.
- Basic A: the workflow marks the approved issue `Building`; the human starts the agent manually on branch `issue-N`, handles questions in the agent session, and opens the PR by hand.
- Basic B: n8n submits the task to the runner over authenticated HTTP. The runner admits one task at a time, preserves run IDs and answers, and starts the installed coding agent noninteractively on `issue-N`.
- Basic B question results are posted to the issue and set `Waiting for you`. The human answers in a comment and reapplies `Approved` to resume the same run. The answer and comment ID survive retries.
- A failed run or a run exceeding 30 minutes becomes `Stuck`. Only a human retry through `Approved` or issue closure drops it.
- A PR moves the issue to `Your QA`. Merging the PR or closing the issue moves it to `Done`. No workflow merges code.

## Basic B runner contract

- Authenticated asynchronous HTTP submission and status/results polling for n8n; no callback requirement.
- Durable issue/run IDs, idempotent submissions and resumes, a persistent question/answer history, and one active build.
- Validate repository identity and configured human author at the trusted boundary. Use `issue-N` for the working branch.
- Limit agent execution to 30 minutes and bound output. Return an explicit `done`, `question`, or `stuck` result with a useful reason and actual logs.
- Execute the configured acceptance tests independently after the agent exits. Record command, exit code, and actual output. Do not trust the agent's completion claim.
- Keep GitHub write credentials in trusted orchestration (runner/n8n) and strip them from the coding-agent process. The agent cannot push, open or merge PRs.
- Keep PR review and merge under human control.

## Safety and evidence

- When n8n runs in Docker, reach the host runner through `host.docker.internal`; configure binding, firewall, and bearer authentication deliberately. Do not expose a local observer service publicly.
- Keep workflow JSON inactive until the human reviews and imports it. Never silently activate a schedule.
- Run at least five real, non-fixture tasks through the factory and record issue/PR links, outcomes, questions, failures, retries, interventions, and timings.
- Offline tests and simulated model steps validate engineering behavior only. Count only live tasks toward the five-task target.

## Out of scope

- Building a coding agent, a custom multi-agent runtime, an observer dashboard, memory/vector database, or unrelated integrations.
- Automatic approval, automatic merge, concurrent agents, or unbounded host execution.
