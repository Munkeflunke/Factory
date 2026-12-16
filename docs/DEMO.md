# First-run walkthrough

## Prepare the repository

1. Verify the repository owner, name, default branch and GitHub App access.
   Configure the human author separately from the bot account.
2. Set up the [task labels](../README.md#labels). Review the
   [n8n configuration](../n8n/README.md) and credential bindings.
   If an instance already exists, check its saved workflows before starting it.
3. Choose one dispatcher. Basic A uses 01, 02 and 03. Basic B uses 01, 03,
   04 and 05 and requires the [runner](../runner/README.md). Keep exports
   inactive. Obtain approval before importing workflows, starting schedules
   or incurring model costs.

## Follow one task

1. The configured human opens an issue with `Ideas`. For the first application
   task, include a behavior that can be checked in a separate process and
   ask for runnable tests. Write every rule of a game or calculation in the issue.
2. Compare the refinement comment with the [template](../examples/factory/specification-template.md)
   and [prompt](../examples/factory/refinement-prompt.md). At `Ready for approval`,
   edit the specification comment or apply `Approved` when satisfied. A comment only
   starts a new refinement when [one-task mode](../n8n/README.md#first-live-task-and-refinement-failures)
   is off. Check that
   each important rule is its own acceptance criterion. The reviewer grades that list.
3. At `Building`, follow the selected dispatcher. For Basic A, run the agent
   manually on `issue-N`, answer questions, run tests and open the PR with
   the actual results. For Basic B, trace the runner ID on the issue.
   Answer questions on the issue and reapply `Approved` to resume. Inspect
   any `Stuck` result before deciding whether to retry.
4. At `Your QA`, compare the PR head with the tested commit. Read the diff,
   inspect any `Flagged` or `Not verified in a browser` warning. Run the
   application and try a case beyond the supplied tests, even if the AI review
   says Finished.
   Record the outcome before deciding whether to request changes or merge.
5. Check the final label and link the evidence in the
   [task register](EVIDENCE.md). Distinguish a closed issue from a merged PR.
