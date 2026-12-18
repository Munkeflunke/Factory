# Live task register

**5 of 5 required live tasks recorded.** Four were delivered and one was rejected in human QA.

Add one entry per real issue. Keep retries and revisions with the original
task. Record unsuccessful attempts as well as successful ones.

| Task | Issue | PR and tested commit | Outcome | Elapsed time | Questions | Failures and retries | Human interventions |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | [#2 Two-player chess](https://github.com/Munkeflunke/Factory/issues/2) | [#3](https://github.com/Munkeflunke/Factory/pull/3), `5d852ea` | Merged into `factory-builds`, Done | 39 min | 0 | 0 failures, 1 revision | Specification answers, one correction request |
| 2 | [#4 Skomar](https://github.com/Munkeflunke/Factory/issues/4) | [#5](https://github.com/Munkeflunke/Factory/pull/5), `9fc710c` | Rejected, PR closed without merging | 14 h 9 min, including the night | 0 | 0 reported failures, 5 revisions | Specification answers, five correction requests |
| 3 | [#6 Hourglass timer](https://github.com/Munkeflunke/Factory/issues/6) | [#7](https://github.com/Munkeflunke/Factory/pull/7), `c032555` | Merged into `factory-builds`, Done | 41 min | 0 | 0 failures, 2 revisions | Two correction requests |
| 4 | [#8 Pokédex](https://github.com/Munkeflunke/Factory/issues/8) | [#9](https://github.com/Munkeflunke/Factory/pull/9), `88fe9dc` | Merged into `factory-builds`, Done | 42 min | 0 | 1 failure, 1 retry | Specification edits and answers, one comment after Stuck |
| 5 | [#10 Artmap](https://github.com/Munkeflunke/Factory/issues/10) | [#11](https://github.com/Munkeflunke/Factory/pull/11), `dba4fcc` | Merged into `factory-builds`, Done | 40 min | 0 | 0 failures, 1 revision | Specification corrected before approval, one correction request |

Models used per task. The coding model changed to `gpt-6.2-sol` on 16 December
2026 at 15:25, after task 3 was merged:

| Step | Tasks 1–2 | Task 3 | Tasks 4–5 |
| --- | --- | --- | --- |
| Refine | `gpt-4.1-mini` | `gpt-4.1-mini` | `gpt-4.1-mini` |
| Codex | `gpt-5.4-mini` | `gpt-5.4-mini`, high thinking | `gpt-6.2-sol`, medium thinking |
| Review | `gpt-4.1-mini` | `gpt-5.4-mini` | `gpt-5.4-mini` |

What the five tasks did not exercise:

- All five used Basic B. The manual dispatch in Basic A (workflow 02) has no
  recorded live task.
- Codex never asked a question, so `Waiting for you` is covered by tests only. The
  30-minute limit was never reached either.
- The setup ran with `FACTORY_FIRST_TASK_ONLY=1`. In that mode a comment on `Ready
  for approval` does not start a new refinement, so that step was not used live.

Notes on task 1 (issue #2), 15 December 2026:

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

Notes on task 2 (issue #4), 15 and 16 December 2026:

- Six builds took between 61 and 106 seconds each. Every one passed its own tests.
- The AI review marked `c9bfcc3`, `99c37d4` and `9fc710c` as Finished. The human
  sent the first two back and rejected the last. `99c37d4` crashed on load and
  showed an empty table. In `9fc710c` a pin fell before the first shot, fallen
  pins stayed down, direct hits scored for the wrong player and the game locked
  when the red ball was pocketed.
- Codex had no way to run JavaScript. Its container held only Python, so its tests
  searched the source text or checked their own constants.
- Each correction round sent only the newest comments. The game rules from earlier
  rounds were missing from the last build, and the specification never named them.
- The reviewer saw only text and graded the original criteria, not later demands.
- An AI assistant examined the last two builds and wrote the final correction
  comment from the owner's account at the owner's direction.
- The four posted AI reviews used 73,687 input and 4,821 output tokens. Coding
  usage and total cost are unknown.

Changes made after task 2 (issue #4), 16 December 2026:

| Cause | Change |
| --- | --- |
| Codex could not run the application | Chromium and Playwright in its container |
| Tests that never used the application | The runner disables the browser code and requires the tests to fail |
| Crashes reached human QA | The runner opens the application itself and rejects errors and empty pages |
| Earlier demands were lost | All human comments go to Codex and the reviewer in every round |
| A small review model | Review moved from `gpt-4.1-mini` to `gpt-5.4-mini` in task 3, and coding kept `gpt-5.4-mini` with high thinking. Coding moved to `gpt-6.2-sol` from task 4. The runner records token use |
| The reviewer was blind | It receives screenshots and answers each demand. Finished needs browser proof |

As a local check, the new runner checks rejected both `99c37d4` and `9fc710c` and
accepted the chess application. Task 3 (issue #6) was the first live task to use them. They cannot
prove that rules, scoring or animation are right.

Notes on task 3 (issue #6), 16 December 2026:

- Runs `21d82cbd`, `0a0f02c2` and `051fcb43`. The first live task with the real
  browser check and with screenshots in the review.
- The AI review marked the first build `f2d1a7a` as Finished. The human found that
  resuming after a pause restarted the timer, the time covered the glass and the
  sand hung in the air.
- The second build fixed the timer but not the sand. Its review said Check by hand.
  The human saw that the test looked at one element only and required a test that
  fails on that version.
- The human merged the third build `c032555` two and a half minutes after it
  arrived. It has no AI verdict. The reviewer had answered, but the runner rejected
  the answer with error 400 at 15:21, about a minute before the merge. Neither the
  answer nor the reason was saved. An earlier version of this note wrongly said
  that the review had not run.
- Coding used 3,315,048 input tokens, 3,064,192 of them cached, and 73,992 output
  tokens, about $0.75. The two reviews used 33,774 input and 10,804 output tokens,
  about $0.07. Refinement usage is unknown.

Notes on task 4 (issue #8), 16 December 2026:

- Run `ead2acef`. The first live task with refinement that calls public APIs and
  the first full build with `gpt-6.2-sol`. The human named the API and its addresses
  in the issue, so it does not show that refinement finds a source by itself.
- The first build took 4 min 21 s and ended as Stuck. Codex had no internet and its
  instructions told it to report stuck when a requirement could not be verified. A
  human comment said that live data would be checked in QA. The retry continued from
  the saved work and took about 3 minutes.
- The first AI review was lost. The runner rejected the answer without saving it or
  the reason. After a fix to Factory the review ran again and said Check by hand,
  with no findings.
- A check of all 151 entries against the live API after the review found every
  Emerald sprite and description, but 13 entries with one stat and 5 entries with a
  type from newer games. Pikachu shows Defense 40 instead of 30, and Clefairy shows
  Fairy instead of Normal. The specification contained the same mistake, so neither
  the tests nor the AI review caught it. The human accepted this and merged.
- Coding used 1,048,893 input tokens, 963,801 of them cached, and 21,901 output
  tokens, about $0.53. The posted review used 34,217 input and 5,009 output tokens,
  about $0.05. Usage of the lost review and of refinement is unknown.
- An AI assistant drafted the issue text and checked the result against the live API
  at the owner's direction.
- The application moved to `application/pokedex` after the merge.

Notes on task 5 (issue #10), 16 December 2026:

- Runs `62fc1acf` and `6a8ebec1`. From Building to a PR ready for QA took about
  7 minutes and 5 minutes. No build got stuck.
- The issue named no API. Refinement found the Metropolitan Museum API by itself and
  its calls answered 200, but that API only covers the museum's own collection, so it
  could not supply works from other museums. This was caught before approval. The
  specification was changed to the Wikipedia API and Natural Earth map data, after
  trying both. An answer of 200 does not show that a source fits the task.
- The AI review of the first version `62cfdbf` said Finished with no findings. It also
  warned that live data was not tested. A check of all 33 artworks with live data then
  found 3 without an image, because Codex had no internet and had written article
  titles that do not exist. One correction request fixed them.
- The final version `dba4fcc` passed 9 tests, and a new live check showed an image,
  licence and source link for all 33 artworks.
- **The final version got no AI review.** Its diff was 65,845 bytes and the limit is
  64,000. The runner skipped it and wrote only a general error in the n8n log, not on
  the PR. The human knew this and merged after QA. The limit and the missing message
  on the PR are known faults in Factory and have not been fixed.
- An AI assistant tested the sources, corrected the specification, checked the live
  images and wrote the correction request from the owner's account at the owner's
  direction. The owner approved each build and merged.
- Coding used 1,043,345 input tokens, 967,182 of them cached, and 26,609 output
  tokens, about $0.55. The one review used 29,889 input and 6,262 output tokens, about
  $0.05. Refinement usage is unknown.

Refinement can read public sources since 16 December 2026. Local paid tests before
the rollout showed that `gpt-4.1-mini` refuses a site filter, puts links in the
criteria and skips the search unless it is required. All three were corrected. The
first version only accepted addresses from one example API. It was replaced the same
day by a general one, tried with short prompts about weather, currency, earthquakes,
books, countries, recipes and games. Electricity prices ended without a working source
because the API refused further calls (429). Task 4 (issue #8) was the first live use.

The last Skomar build `9fc710c` was copied unchanged to `application/skomar` on
16 December 2026 to keep it with the other results. It is still a rejected build
and PR #5 was never merged. The hourglass moved to `application/hourglass`.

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
The tag was not used in the five tasks, so the command reports 0 interventions.
The table above lists the real ones.

The completion metric requires a matching issue branch into main or
factory-builds, a merge by
the configured human and the Done label. Duration runs from issue creation
to Done. First pass means one build start and no failure. Verify human
review and test evidence manually before marking a task reviewed.
A closed issue alone cannot count as a successful delivery.
