# Live task register

**1 of 5 required live tasks recorded.**

Add one entry per real issue. Keep retries and revisions with the original
task. Record unsuccessful attempts as well as successful ones.

| Issue | PR and tested commit | Outcome | Elapsed time | Questions | Failures and retries | Human interventions |
| --- | --- | --- | --- | --- | --- | --- |
| [#2 Two-player chess](https://github.com/Munkeflunke/Factory/issues/2) | [#3](https://github.com/Munkeflunke/Factory/pull/3), `5d852ea` | Merged into `factory-builds`, Done | 39 min | 0 | 0 failures, 1 revision | Specification answers, one correction request |

Notes on #2, 15 December 2026:

- Runs `3f2f13c9` and `d3ef5fff`. The builds took 1 min 41 s and 1 min 12 s.
- The first build let the king castle through a square attacked by a pawn. Its
  own tests and the AI review both missed this. A separate check found it.
- The revision fixed the rule. Its new tests also passed on the old code, and
  the second AI review wrongly reported the fixed problem as still present.
- An AI assistant opened the issue, edited the specification, requested the
  correction and merged from the owner's account at the owner's direction. The
  owner applied the first approval and tried the result.
- The two AI reviews used 22,581 input and 1,613 output tokens. Coding usage
  and total cost are unknown.

An earlier chess attempt, issue #1, got stuck when Codex exited with code 1. That
issue was deleted, so it has no public record and is not counted.

Link to the approval event, independent test output and review in the issue
or PR. Include the run ID for Basic B. Record model usage and estimated
cost when available. Mark missing measurements as unknown.

Keep local checks and simulated integrations separate from live results.
Do not publish private logs, credentials or raw execution data.

## Measurement rules

Run `python -m runner.metrics` for current JSON from the public GitHub API.
Set GITHUB_TOKEN in the trusted environment for higher read limits.
Only issues by the configured author that entered Ideas are considered.
An attempt starts at Building after human approval. Each Waiting for you
counts one question and each Stuck counts one failure. Reapproval after
Stuck is a retry and reapproval after Your QA is a revision. Record manual
interventions as human issue comments beginning with `/intervention ` followed
by an explanation. This tag records an event and grants no permission.

The completion metric requires a matching issue branch into main or
factory-builds, a merge by
the configured human and the Done label. Duration runs from issue creation
to Done. First pass means one build start and no failure. Verify human
review and test evidence manually before marking a task reviewed.
A closed issue alone cannot count as a successful delivery.
