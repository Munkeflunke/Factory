# Live task register

**0 of 5 required live tasks recorded.**

Add one entry per real issue. Keep retries and revisions with the original
task. Record unsuccessful attempts as well as successful ones.

| Issue | PR and tested commit | Outcome | Elapsed time | Questions | Failures and retries | Human interventions |
| --- | --- | --- | --- | --- | --- | --- |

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

The completion metric requires a matching issue branch into main, a merge by
the configured human and the Done label. Duration runs from issue creation
to Done. First pass means one build start and no failure. Verify human
review and test evidence manually before marking a task reviewed.
A closed issue alone cannot count as a successful delivery.
