# Advisory review and file evidence

## Workflow 06

[06-review-pull-requests.json](../n8n/workflows/basic-b/06-review-pull-requests.json)
is optional and exported inactive. It runs independently of collection and
does not block QA. Workflow 05 still posts independent test results and
Flagged warnings. Only a human decides how to act on a review.

1. Every five minutes, check the configured bot and review model. With an
   empty setting the workflow stops before calling GitHub. List open PRs
   against FACTORY_BASE_BRANCH. Match the same repository on both sides, a non-draft
   issue-N head and the bot's Factory PR marker. Require an open issue by
   the configured human with Your QA as its only Factory state.
2. The authenticated runner selects at most one matching latest done run.
   It verifies the tested commit, author and branch. It reads the stored
   specification, answers, flags, test command and actual output. It computes
   the three-dot diff between the PR base and head using local Git objects.
   It never fetches missing objects. Both commits must exist locally.
3. The runner previews eligibility without reserving a call. Workflow 06
   checks existing bot comment markers and reads the PR again. It asks the
   runner to revalidate and atomically reserve the repository, PR and tested
   head before inference. A new head
   requires new runner evidence. A base-only change does not cause a second
   paid call for the same head.
4. One [Responses request](https://developers.openai.com/api/docs/guides/structured-outputs/)
   uses a strict schema, no tools, storage disabled and at most 10,000 output
   tokens. It includes the screenshots and errors from the runner's
   [real browser check](../runner/README.md#real-browser-check). The model sees diff context only for changed files. Supplied
   paths do not establish which lines it used. It must distinguish unknown
   evidence from defects and address each acceptance checkbox in order.
5. The runner pairs each row with its original acceptance criterion. A part
   that breaks a rule does not discard the rest. It becomes unknown, the comment
   lists it under **Check these by hand**, and it can never lead to Finished. A supported or defective criterion
   must cite a numbered changed line. A defect also needs a finding at the
   cited location. Unknown criteria have no citation and count toward the
   uncertainty total. The reviewer must address every earlier finding by ID
   on a follow-up. The runner accepts up to eight findings with severity,
   impact and a suggested fix.
   A finding must cite an added or removed line in the local patch, with
   the correct file and side. Changed-line validation cannot establish that
   the model interpreted behavior correctly. Git-quoted paths that cannot
   be matched count as invalid lines. The comment repeats the Flagged warning
   when the runner detected sensitive changes. Text uses literal blocks.
   The workflow checks the issue and both PR SHAs again before posting a
   [PR conversation comment](https://docs.github.com/en/rest/issues/comments#create-an-issue-comment).
   The comment names the tested SHA because a last-moment push between the
   final read and write is possible. No merge, label, dispatch or approval
   request exists in this workflow.

The first review also receives the comments Codex got while the first version was
being built. The runner has no internet, so the comment names the hosts the
application tried to reach and asks the human to test live data. Image files are
named as not reviewed. Codex may report done when only a live service is
unverified, provided its tests use a saved sample of the real format.

The comment opens with one verdict: **Finished**, **Needs another run** or
**Check by hand**. The runner derives it from the validated rows, so the model
never states it. Checked criteria are required and unchecked ones optional.
With no box checked, all are required. A required defect, an unresolved earlier
finding, an unmet demand from your comments or a high or medium finding means
another run. A required criterion or demand the review cannot confirm means check
by hand. So does a result without proof from a real browser. The verdict starts nothing. The human
decides whether to merge or approve another run.

## Product preview in the PR comment

On the public Munkeflunke/Factory installation, the operator can enable
public screenshot publication by creating an empty `public-previews.enabled`
file beside `runner.sqlite3`. Remove it to stop future uploads. Images
remain in public Git history. Use only non-sensitive demo data.

During review the runner reads the tested commit's three saved Chromium
captures. It uses the repository GitHub App to create or fast-forward the
separate `factory-evidence` branch. Each review links to the evidence commit
under `pr-N/<tested-sha>/`. The desktop and phone views show initial load.
Expand the desktop interaction check to see the third capture. These views
do not establish that every feature works. The reviewer gets no credentials.

The upload runs after report validation and before the final PR recheck.
If the PR changes, an upload can remain even when the comment is withheld.
If upload fails or exceeds 14 seconds, the written review still goes ahead
with a warning. A nonvisual task has no gallery. The correction receipt
includes the exact posted Markdown, including image links.

## Continue until you are done

`factory start` uses `--until-done`: an issue has no round limit. Each round
needs your comment on the PR and then a new Approved label. You end it by
merging the PR or closing the issue. Codex and the reviewer receive all your
comments on the PR, and those on the issue after the first approval. Older ones
are marked earlier and still apply. A newer comment wins. Above 40,000 characters
the runner refuses the round instead of dropping a requirement. If a correction
gets stuck, add more explanation and apply Approved again. Codex continues from
its unpublished work. Every round is a paid build and a paid review.

Approve only after commenting, unless the review lists findings. An approval
with nothing to fix is refused by the runner and the issue stays in Approved.

Without `--until-done` the stricter rules below apply.

## One human-approved correction

The default first-task budget allows one build. The optional correction
requires separate authorization for a second launch and review. For that
deployment use the updated 05 collector and start the combined runner
with `--allow-fix --review-limit 2` alongside `--enable-build`. Keep the
same database.

1. In Your QA, read the numbered findings on the PR. Each identifies a
   changed line, the failure, a proposed correction and a regression test.
   You can also request changes when there are no findings or the reviewer
   is unavailable. Leave a substantive human PR comment before approval.
   A pending review receipt must be reconciled before using its findings.
2. To narrow the work, add a PR comment before approval, for example
   `Only address F1. Leave F2 for later.` These are instructions for Codex
   and are not a machine-enforced selection. Check the resulting diff.
3. Replace Your QA with Approved on the **issue**. Only a fresh label
   event from the configured human can start work. When using AI findings,
   approval must follow the posted review.
   Comments and reviewer output cannot authorize a build.
4. Before admission the runner checks GitHub approval history, the open
   Factory PR and tested head. When using AI findings it verifies the bot,
   comment ID, body hash and approval time. It saves the PR identity and
   eligible human feedback in the private database. The worker rechecks
   these and requires a clean checkout. It sends structured findings and
   human feedback to Codex as untrusted data. The runner checks the
   PR again before pushing and runs independent tests on the new commit.
5. The collector requires the same PR and new tested head. It cannot open
   a replacement PR on this path. The follow-up review receives the prior
   findings, approved feedback and the revised diff. There is no automatic
   third build or merge. Each question resume or stuck retry requires its
   own explicit launch authorization.

After a correction the runner also runs the new tests on the previous version.
If they pass there too, the review shows a weak regression test warning. The
reviewer receives the feedback marked as describing the previous version and
a separate diff of what the correction changed.

The private verified_revisions table retains the feedback snapshot for each
admitted correction. The private review_fixes table retains validated findings, a comment hash
and the linked run IDs for the lifetime of the runner database. An admitted
correction consumes the single available pass even if later checks fail.

## Configuration and recovery

Use [one Factory runner](../runner/README.md#one-factory-runner).
Both authenticated listeners share a process and database. Port 8788
accepts only POST requests under /v1/reviews for prepare, render and
receipt. The build endpoint on 8787 uses a separate credential and
cannot invoke review routes. Neither port binds to external interfaces.

In n8n bind the GitHub App to GitHub nodes and a dedicated HTTP Header Auth
credential to both prepare requests, render and receipt. Use a separate OpenAI Header Auth
credential for Review with structured output. Generate a high-entropy random
review bearer token. Keep the token in n8n and store only its lowercase
SHA-256 hex digest in review06.sha256 under the private runner root.
The digest covers the token alone without a prefix or newline. Protect
the verifier from modification. Never commit the private runner root.

Set FACTORY_REVIEW_MODEL to the REVIEW model in runner/models.py. `factory restart`
does this. The empty default stops polling.
For one authorized review, pass `--review-limit 1` to the combined runner.
The private root contains checkout/, data/runner.sqlite3 and both verifiers.

The review limit defaults to zero. The combined runner applies it per
issue and caps total reservations at issue limit times review limit in
the trusted runner database. A limit of one permits at
most one reservation in a fresh database. Stale and interrupted claims
count. Changing the database resets that protection. A reservation limit
does not fix a monetary price or prevent manual node replays. Never replay
a model or posting node in isolation. Restart the combined runner once after a host reboot. The workflow depends on successful runner evidence
from 04 and 05. With those schedules paused, 06 can poll existing PRs
but cannot produce new eligible tasks on its own.

Starting the existing service may resume other schedules.
Import, activation, real posting and paid calls each require authorization.
A manual execution can also spend money and post a comment.

The guard rejects 100 or more open PRs or comments on the fetched page.
Reviews require 1 to 12 checkboxes, at most 4,000 changed lines,
64,000 diff bytes, 16,000
output characters and a successful, complete test result. Binary diffs
and detected sensitive patterns stop review. Filtering is heuristic.
Use only repositories and test output suitable for the model and public
discussion. Execution saving is disabled in this export. Avoid pinning data.

Inspect the private runner database read-only after an interrupted execution.

```sql
SELECT pr, sha, run_id, created, state, model, input_tokens, output_tokens, comment_id
FROM advisory_reviews ORDER BY created DESC;

SELECT r.run_id, r.pr, c.diff_hash, c.rendered_at, c.posted_at, c.summary
FROM advisory_reviews AS r JOIN advisory_context AS c ON c.id = r.id
ORDER BY r.created DESC;
```

The private context table keeps criterion text, the changed lines supplied
in the diff, a hash of the patch, criterion status and
severity lists, and UTC rendering and posting times. These rows follow the
runner database lifetime. They do not prove a model read any particular
line. A claimed row means the review was reserved. It may have stopped before or
after inference. An answer that cannot be used at all is saved with its reason in
`review_rejections`, and the reason is logged. `factory start` then makes one new
attempt, also when no answer arrived within ten minutes. If that answer is
unusable too, the PR gets **AI review failed** with the reason. With a fixed
`--review-limit` there is no new attempt. A rendered row means the output passed validation. A posted
row includes a GitHub receipt. Missing usage is unknown. Check the PR for
the factory-advisory marker and verify provider usage before considering any
manual recovery. Never replay a paid or posting node in isolation. Reservations
survive restarts and are otherwise not cleared. Preserve the runner database.
A new tested head can proceed without clearing the previous reservation.

## Live acceptance

Check the public issue and PR against the private run and receipt. Confirm
that the human approval preceded launch, the tested commit equals the PR
head, and the published command and output match the runner. Compare each
criterion with the actual code and run the real application at its boundaries.
Check cited lines, uncertain cases and regressions yourself. Record missed
defects and false alarms separately. A missing comment, an interrupted
reservation or a green suite alone never establishes reviewer accuracy.
After rework, confirm the same PR, a new tested commit and one assessment
per earlier finding. Keep the final decision with the human.

## Development utilities

Run `python -m unittest tests.test_review` with Python, Git and Node.js.
The harness runs the exported JavaScript and request expressions against
a temporary Git repository and local runner. GitHub and OpenAI responses
are simulated. It does not import the workflow or verify n8n credentials.

### Disposable n8n check

The separate `tests/n8n-review.cjs` fixture runs inside a disposable
network-disabled n8n container. Mount the inactive export at /review.json
and the fixture at /fixture.cjs, both read-only. Use temporary storage for
the n8n home and /tmp. Never attach a saved n8n volume to this fixture.
It substitutes a manual trigger and loopback HTTP services, removing auth
from the temporary copy. It preserves workflow code, expressions and edges.
Use the same non-secret fixture settings as tests/reviewer.cjs with node
environment access enabled. With import approval, run the following inside
that disposable container.

```sh
node /fixture.cjs &
sleep 1
n8n import:workflow --input=/tmp/fixture.json
n8n execute --id=factory-advisory-review-basic-b
cat /tmp/passed
```

The pass marker requires two issue checks, two PR checks, one simulated
model call, one simulated comment and its receipt. This test exercises
the n8n engine. The Python suite separately exercises the real runner.

## Inspect a private file trace

Run from the checkout with the trusted runner database and run UUID.

```powershell
python -m runner.trace <path-to-runner.sqlite3> <run-uuid>
```

The runner records a UTC collection time, run link and up to 128 distinct
event/path pairs per returned launch. The newest 200 trace rows across all
runs survive restarts. Earlier rows are logically deleted. Protect the
database, journal and backups as private data. This limit applies only to
file traces. The HTTP result and PR receive no trace rows.

- Linux inotify access means a read was observed in the watched directory.
  Modify, create and remove describe filesystem events, including moves.
  Other processes can trigger events. They do not prove model comprehension.
- CLI reports cover simple single-path cat commands with an exit status.
  A failure indicates a reported attempt. It cannot establish why it failed.
  Commands, tool output, prompts and reasoning are discarded by the trace.
- Git changes describe final differences. They cannot establish which files
  were read. Reviewer inputs and runner tests are outside the agent watch.

Coverage is always partial. The watcher starts before Codex and drains on
exit. Hidden directories, new directories, more than 512 watched directories,
queue overflow, unsupported commands, memory-mapped reads and interrupted
launches can leave gaps. Event order across sources has no timeline meaning.
The host validates the event format and filters paths again. Only short
relative paths using a restricted character set are accepted. Sensitive
names are filtered heuristically. Filenames can still disclose private
information. The agent shares the container with the observer, so this is
diagnostic evidence only. Keep the trace private.

Run `python -m unittest tests.test_review tests.test_trace` for offline
coverage. Live model use, n8n integration and public summaries require
separate verification.
