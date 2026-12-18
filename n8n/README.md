# Factory n8n

How to run, configure and recover Factory's n8n instance. What each workflow
does is described in [n8n in detail](../README.md#n8n-in-detail).

| | |
| --- | --- |
| Address | <http://localhost:5680>, bound to `127.0.0.1` (change with `FACTORY_N8N_PORT`) |
| State | Docker volume `factory_factory_n8n_data`: database, encryption key, credentials |
| Workflows | [`workflows/`](workflows/), all exported inactive |
| Basic A | 01, 02, 03 |
| Basic B | 01, 03, 04, 05, and optionally 06 |

Never activate 02 and 04 together. Do not mount Factory's `.env` into n8n.

## Start locally

1. Check that the volume exists:

   ```powershell
   docker volume inspect factory_factory_n8n_data --format '{{.Name}}'
   ```

   Only for a new installation, create it with
   `docker volume create factory_factory_n8n_data`. If an existing installation
   cannot find it, stop and find the original volume: an empty volume starts a
   fresh instance.

2. Start n8n from the repository root:

   ```powershell
   docker compose up -d n8n
   ```

   Starting an existing instance resumes its active schedules, which can make
   paid model calls.

3. Open <http://localhost:5680> and create the owner account on first start.

## Credentials

Credentials live only in n8n, never in the exported JSON.

| Credential | Type | Used by |
| --- | --- | --- |
| GitHub App, Factory repository only | GitHub App API (app ID, installation ID, private key) | all workflows |
| OpenAI | HTTP Header Auth, `Authorization: Bearer <API key>` | 01, 06 |
| Runner | HTTP Header Auth, `Authorization: Bearer <runner token>` on port 8787 | 01, 03, 04, 05 |
| Review | HTTP Header Auth, separate token on port 8788 | 06 |

The non-secret settings come from `.env` through `docker-compose.yml`, see
[.env.example](../.env.example):

| Setting | Meaning |
| --- | --- |
| `FACTORY_GITHUB_OWNER`, `FACTORY_GITHUB_REPO` | The one repository Factory works in |
| `FACTORY_GITHUB_AUTHOR` | The human. Only their issues and `Approved` labels count |
| `FACTORY_GITHUB_BOT` | The GitHub App login, e.g. `munkeflunke-factory-agent[bot]`. Specification and question comments are only trusted from it |
| `FACTORY_REFINEMENT_MODEL` | Model for the AI step in 01 |
| `FACTORY_REVIEW_MODEL` | Model for 06, empty by default |
| `FACTORY_FIRST_TASK_ONLY` | `1` (default) limits 01 and 03 to the issue the runner has reserved |
| `FACTORY_BASE_BRANCH` | Branch PRs target |

After changing a setting, run `docker compose up -d --force-recreate n8n`.
n8n reaches the runner on the host at `host.docker.internal`.

## Import and activate

Nothing imports workflows automatically.

1. Read the JSON export.
2. Import it in the n8n UI and keep it inactive.
3. Bind the credentials above and run it once manually.
4. Activate the schedule.

Create the nine state labels and `Flagged` in the repository first. To check
access from a script, create an API key under **Instance settings → n8n API**
and send it as `X-N8N-API-KEY` to `GET /api/v1/workflows`, see
[n8n API authentication](https://docs.n8n.io/api/authentication/).

## Public sources in workflow 01

Before writing the specification, 01 looks for public data the application can
use. Nothing in the workflow names a specific API. It runs up to four rounds:

1. **Find public sources** asks the model for addresses with the
   [research prompt](../examples/factory/research-prompt.md). Later rounds may
   search the web. A self-contained idea, such as a game, stops here.
2. **Select public URLs** adds links from the issue and checks every address.
3. **Fetch public sources** calls at most five per round, without credentials.
4. **Check public links** shortens each response to its format. Failed
   addresses go back to step 1.

Because n8n can reach the host runner, only `https://` addresses with a public
host name are fetched: no IP addresses, ports, logins, internal names or keys in
the query. Redirects are off, certificates are verified, and each request stops
after eight seconds.

The specification ends with **Tested sources**, or **No working source found**.
Sources that need a key are not supported. Words from the issue can end up in a
web search, so keep private details out of issues.

## First live task and refinement failures

With `FACTORY_FIRST_TASK_ONLY=1`, 01 takes the oldest `Ideas` issue by the
human, but only after the runner grants a reservation. The model is called
once, with a 90-second timeout and no retry. A comment on the specification
does not trigger another model call; edit the specification comment instead.

If the request or validation fails:

- Read the issue and the n8n execution.
- Do not clear the runner database or replay a single node. The reservation
  survives the failure.
- Check what was posted and what the provider charged before allowing more work.

Every paid launch, including a resume after a question, needs a new `Approved`
from the human.

## Preserve and recover state

- Pause with `docker compose stop n8n`. The volume is declared
  [external](https://docs.docker.com/reference/compose-file/volumes/#external),
  so even `down -v` keeps it. Never prune volumes.
- Back up the whole `/home/node/.n8n` directory with n8n stopped, encrypted and
  outside the repository. Workflow exports alone cannot restore credentials or
  history.
- Back up the runner's `FACTORY_RUNNER_DATA_DIR` too, so questions and
  acknowledgements survive.

## Limits

- Each poll reads one page from GitHub. If an issue's label history or comments
  fill a page, dispatch stops for a human to look.
- An issue has exactly one Factory state label. Other labels are kept.
- A pending result for a closed issue must be cleared by hand.
