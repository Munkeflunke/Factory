# Factory n8n

Factory owns a separate n8n instance. Its SQLite database, encryption key,
credentials, and workflow state live in the Docker volume
`factory_factory_n8n_data`; no credential files are mounted. Do not mount Factory's
`.env` into n8n.

## Start locally

Compose uses the project name `factory` and the existing external volume
`factory_factory_n8n_data` across checkouts. Check the volume first.

```powershell
docker volume inspect factory_factory_n8n_data --format '{{.Name}}'
```

For a **new installation only**, run `docker volume create factory_factory_n8n_data`
if the volume is missing. For an existing installation, stop here if the
check fails. Verify the Docker context and locate or restore the original
volume before starting. An empty volume starts a fresh instance.

Start from one checkout at a time. Starting an existing instance can resume
active schedules. Obtain approval for those schedules before starting it.
From the repository root, run

```powershell
docker compose up -d n8n
```

Open <http://localhost:5680> and create the local n8n owner account on first
start. The n8n UI and REST API share one TCP port. Docker binds that port to
`127.0.0.1`, making it reachable from this PC only. Set `FACTORY_N8N_PORT` in
`.env` if 5680 is occupied.

## Preserve and recover state

Use `docker compose stop n8n` to pause the instance. This Compose file
declares the volume [external](https://docs.docker.com/reference/compose-file/volumes/#external),
so Compose leaves it in place even during `down -v`. Older checkouts may
still manage the volume directly. Avoid `down -v` there and avoid pruning
unused volumes.

For a consistent backup, stop n8n and back up the entire
[`/home/node/.n8n` directory](https://docs.n8n.io/hosting/installation/docker/)
from the volume, including the SQLite files and encryption key. Keep the
backup encrypted outside the repository. Restore the complete directory
with its original ownership while n8n is stopped. Workflow exports alone
cannot recover credentials or execution history.

The runner stores its own SQLite database under `FACTORY_RUNNER_DATA_DIR`.
Preserve that directory separately so question history and collector
acknowledgements survive recovery.

## Credentials and workflow review

Configure these credentials in the Factory instance, never in exported JSON:

- A GitHub App API credential with access only to the Factory repository, for
  issue/PR reads, comments, label updates, and (Basic B collector) PR creation.
- An HTTP Header Auth credential for the OpenAI Responses request, with header
  `Authorization` and value `Bearer <your API key>`.
- Basic B dispatch/collector HTTP Header Auth for the runner, with header
  `Authorization` and value `Bearer <same runner token configured on the host>`.

The repository owner, repository name, configured human GitHub login, and
refinement model are non-secret Compose settings (`FACTORY_GITHUB_OWNER`,
`FACTORY_GITHUB_REPO`, `FACTORY_GITHUB_AUTHOR`, `FACTORY_REFINEMENT_MODEL`).
Set `FACTORY_GITHUB_BOT=munkeflunke-factory-agent[bot]` separately.
Keep the human login in `FACTORY_GITHUB_AUTHOR`. Bind the GitHub App
credential using its app ID, installation ID and private key in n8n.
After changing them, recreate the service with `docker compose up -d --force-recreate n8n`.
The public REST API uses an API key from this instance. Create it after signing
in under **Instance settings → n8n API**. For REST verification, set
`N8N_BASE_URL=http://127.0.0.1:5680` and load `N8N_API_KEY` from private
configuration. Send it as `X-N8N-API-KEY` to `GET /api/v1/workflows` to check
access and find existing workflow names. See
[n8n API authentication](https://docs.n8n.io/api/authentication/).

Imports are deliberately not performed here. Review each export first, import
through the local UI, and keep it inactive while checking credentials and a
manual execution. Basic A and Basic B dispatchers are alternatives; never
activate both. The issue author must apply `Approved`; comments do not approve.
Review every PR; no workflow merges it.

## Optional workflow 06

[Advisory PR review](../docs/REVIEW.md) is a separate inactive Basic B
workflow. FACTORY_REVIEW_MODEL defaults to empty. Review the credential
bindings, evidence limits and duplicate handling before enabling it.

## First live task and refinement failures

The one-task deployment defaults to `FACTORY_FIRST_TASK_ONLY=1`. Only set it to
`0` for a separately authorized unrestricted refinement or Basic A setup.
Use the same
non-secret Compose configuration on every recreation. Bind the dedicated
Basic B Header Auth credential to the trusted runner routes on 8787 in
01, 03, 04 and 05. Workflow 06 uses a separate review credential on 8788.
See [runner setup](../runner/README.md). Leave manual dispatcher 02 inactive.

01 selects the oldest eligible Ideas issue by the configured human and
requires a durable runner reservation before changing labels. The initial
model request runs once, even when the label API returns multiple items.
Both refinement paths use a 90-second model timeout and no automatic retries.
Responses must pass the template and structured output checks. In one-task
mode further discussion does not invoke another model call.

If a request or validation fails, inspect the issue and the execution.
A reservation survives failure. Do not clear the database or replay an
individual node. Reconcile any published comments and provider usage
before authorizing further work. Only the configured human can replace
`Ready for approval` with `Approved`. Keep unrelated labels. A comment
alone never starts coding. 03 limits its writes to the reserved issue
and 04 checks the runner's build permission. One new human authorization
is required for any further paid launch, including question resumes.

## Public sources in workflow 01

The initial and discussion paths select at most four distinct public HTTPS
links from the issue or discussion. The HTTP Request nodes named Fetch public
issue sources and Fetch public discussion sources must have **no credential**.
They accept specific PokéAPI routes and PNG files in the PokeAPI sprites
repository. Redirects are off. Requests time out after six seconds. The
following Code node discards responses above 524288 characters and extracts
short field samples or checks the PNG signature. Empty URL lists skip HTTP.
An unavailable source is marked unverified. The agent never downloads a
dataset into the coding container.

The two Responses requests allow one hosted web search per refinement. The
search is required when the issue mentions an API, endpoint, library, dataset
or documentation and no link could be checked. It costs a small fee and about
8,000 input tokens. `gpt-4.1-mini` cannot limit a search to chosen sites, so it
covers the whole web, and the issue text itself can become the search query.
Keep private details out of issues. The comment separates links that answered
(GET 200) from web pages that were only read. Check them before approval.

To fetch from another API, add its exact path pattern to both URL selectors.
Keep them strict: n8n can reach the host runner, so never allow any address.
Links inside acceptance criteria lose their `https://`, because the review
refuses criteria with links. `factory restart` updates this workflow.
The existing first-task switch still controls discussion refinements.
No new runner endpoint, credentials or schedules are needed.

## Basic B runner network

Connect from Docker Desktop via `host.docker.internal` to the loopback runner.
Set `FACTORY_GITHUB_BOT` to the GitHub login used by the n8n credential when
it differs from the configured human. The dispatcher reads Factory
specification and question markers only from that account.

This Compose project manages only the Factory instance.

## Workflow review checklist

- Basic A uses 01, 02 and 03. Basic B uses 01, 03, 04 and 05. Every JSON
  export is inactive. Review the credential bindings again after each import.
- Give the issue exactly one Factory state. Other labels are preserved.
  Intake processes one idea and one discussion at most per poll. A discussion
  includes the last marked specification and later comments from the author.
- The collector needs issue label and comment access on PRs. Review and
  provision `Flagged` separately from the nine state labels. Check the
  [GitHub label API](https://docs.github.com/en/rest/issues/labels#add-labels-to-an-issue).
- Keep the live demo small. Polls cover one page. If the approval history
  or task comment page fills up, dispatch stops for manual investigation.
  A pending result for a closed task also requires reconciliation.
