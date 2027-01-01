# Local development

## QA-05 release and recovery rehearsal

Run from the repository root on Linux or Ubuntu WSL, with Git, Bash, OpenSSL, Docker and a clean checkout. Use a disposable Docker host. The build downloads dependencies. Both rehearsals run in internal networks with synthetic accounts, no published ports, no live broker and no model keys. Only the generated containers, temporary dump and test files are removed at exit. The local QA images remain.

```bash
set -euo pipefail
# Prepare the Python 3.13 + uv base on a new host. Only committed inputs enter the build.
git archive HEAD:src/backend Dockerfile.workers pyproject.toml uv.lock app |
  docker build -f Dockerfile.workers -t itoh-wf05-smoke-worker:latest -
bash src/backend/qa05-build.sh
bash src/backend/qa05.sh
bash src/backend/qa05.sh restore
```

The December rehearsal reused the cached worker base d8402e201570 and installed frozen dependencies into a clean /qa environment. Record the resolved image digest and source SHA for each run. Rebuild after any commit. The image contains test tools and is only for rehearsal.

### Release operator checklist

1. Identify the approved artifact, one migration operator, the compatible previous build and a readable coherent recovery point before upgrading an existing system. Hold traffic, workers and Beat. For a blank database there is no previous release to roll back to.
2. Run `python -m app.migrate --artifact-sha <commit>` once. Verify advisory lock, starting revision and committed target 0049_ticket_order. The test suite covers the 0048_assignment_refusal upgrade, lock contention and transactional DDL failure. On failure inspect revision and partial external changes. Resume an older version only after confirming clean rollback and compatibility. Otherwise quarantine and restore or approve a forward fix.
3. For a fresh instance use the authorized first Admin procedure below. QA feeds random disposable input through a pipe, which produces a getpass warning. On real installations use a protected terminal and approved blocklist. Use a postgresql:// DSN for readiness. Require live and ready HTTP 200, one worker pong and refusal of a second Beat lock. Verify disable and re-enable with current approval scope using test_automation_policies in its own database schema.
4. Treat a failed assertion, checksum mismatch, stale image or timeout as a stop. Retain sanitized output. Investigate before repeating. No automated downgrade, traffic switch or provider calls.

### Recovery operator checklist

1. Freeze writes and stop consumers. Record the incident, declaration, backup ID, private object versions and independent ledger of successful or uncertain effects. The harness creates a quiescent custom pg_dump and private archive, hashes both and removes the source containers. Never use this fixture for real data.
2. Restore into a new PostgreSQL instance with new credentials, empty Redis and private storage. Check the absence of a default route and blocked HTTPS/SMTP probes before restore. Validate both hashes and use pg_restore in one transaction. Do not import broker messages.
3. With ingress closed, verify readiness, ticket SLA snapshots and clocks, file bytes, owner access and unrelated-user denial, leases, audit, event identities, notification, command and provider receipts. Compare timestamps and IDs against independent records. Quarantine unknown or post-backup effects until operators reconcile with the provider. Never infer failure from a missing receipt.
4. Only after reconciliation start one scoped worker and one locked Beat. Check drain to zero, no failed deliveries, unchanged completed effects and no duplicate notification or model reservation. Leave external effects blocked. Record declaration delay separately. Measure RPO from the coherent point to the incident and RTO from declaration through validated readiness.

### A13 handover

[Release evidence](../../docs/implementation/evidence/QA-05.01/result.log) • [Recovery evidence](../../docs/implementation/evidence/QA-05.02/result.log) • [Reproduction](../../docs/implementation/evidence/QA-05.03/result.log) • [D-40](../../docs/decisions/design-decisions.md#d-40-release-isolated-recovery-pre-0402)

The pilot restored two tickets and one PDF on a single Docker host. RPO 0.895 s against 24 h and RTO 37.177 s against 4 h met both pilot targets. Detection to declaration took 3 ms in automation. No committed fixture was lost. Reproduction on dacc362 measured 1.010 s RPO, 37.298 s RTO and 4 ms declaration delay. These timings exclude host procurement and image download.

Operations primary owns release, backups, restore, broker and SLA monitoring. A backup operator handles escalation. The service maintainer investigates migration or application faults. The PO decides traffic switch and business failover. Production still requires named operators, escalation channel and hours, acknowledged alert drill, approved infrastructure and cost, separate key custody, encrypted off-host backups, 14 daily points, monthly rehearsal, production objectives and explicit deployment and egress approval. The local exercise uses temporary synthetic archives and does not attest to those controls.

Use Python 3.13.15 and uv. From this directory:

```sh
uv sync --frozen --python 3.13.15
docker compose up -d --wait postgres
```

Compose publishes PostgreSQL to loopback on port 55432. Its credentials are for local development only. Verify PostgreSQL with `docker compose exec postgres psql -U itoh -d itoh -c "select version()"`. Stop the services with `docker compose down`. The named volume retains local data.

On Windows with Docker inside WSL2, run Compose from the Linux distribution against the mounted checkout. For example, from PowerShell use `wsl -d Ubuntu-24.04 -- docker compose -f /mnt/d/IT-Operation-Hub/src/backend/compose.yaml up -d --wait postgres`.

Set `ITOH_DATABASE_DSN` in the terminal that starts Uvicorn. In PowerShell, use the local Compose credentials:

If Windows connections time out after the WSL command exits, keep Compose running in a WSL terminal throughout development and testing. From the mounted checkout's `src/backend` directory, run `docker compose up postgres` in that terminal. Check that `docker compose ps` shows `127.0.0.1:55432->5432/tcp`. If a stale container reports healthy without that mapping, recreate the local container with `docker compose up -d --force-recreate --wait postgres`, then run `docker compose up postgres` in the persistent terminal. Recreation preserves the named volume. Run `Test-NetConnection 127.0.0.1 -Port 55432` to confirm the port is reachable from Windows, then verify a PostgreSQL query before running tests.

```powershell
$env:ITOH_DATABASE_DSN = 'postgresql://itoh:local-development-only@127.0.0.1:55432/itoh'
uv run --frozen uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Check `GET /api/v1/health/live` and `GET /api/v1/health/ready` on port 8000. Liveness reports that the process responds. Readiness requires a successful PostgreSQL query and returns HTTP 503 if configuration is missing or the database is unavailable. Responses contain only the status.

Run backend checks from this directory:

For the [real-session browser checks](../frontend/README.md#real-cookie-session-integration-int-0101), run the two suites sequentially in separate harness invocations. The Admin suite changes seeded accounts. Each invocation creates a fresh PostgreSQL schema so the auth suite starts with its expected accounts and passwords.

```powershell
.venv/Scripts/python.exe tests/real_auth_browser.py e2e/real-admin.spec.ts
.venv/Scripts/python.exe tests/real_auth_browser.py e2e/real-auth.spec.ts
```

```sh
uv run --frozen ruff check .
uv run --frozen mypy app tests
uv run --frozen python -m pytest
uv build --no-build-isolation
```

Future Celery workers and the single Beat scheduler run on Linux. Windows development can use WSL2 or Linux containers. This scaffold starts PostgreSQL and the API. Worker and broker setup belongs to its owning task.

## Foundation migrations

With the local database running and `ITOH_DATABASE_DSN` set to a PostgreSQL URL, run `uv run --frozen alembic upgrade head` from this directory. Inspect the active revision with `uv run --frozen alembic current`. The first revision creates audit, event and delivery tables. Account and ticket schemas belong to their domain tasks.

The second revision adds the confirmed-command ledger. Use `run_idempotent` as the top-level command transaction, passing normalized, validated input without passwords or other secrets. Supply authorization for the requested command and its exact result on replay. Only the request digest and result reference are retained. Same actor, operation, key and input replay the confirmed reference. A different input raises `IdempotencyConflict`. Exact wire headers and ledger retention remain with the corresponding service contracts.

`bump_expected_version` uses a conditional update on the authorized row inside the caller transaction. Treat `VersionConflict` as a stale-write conflict, roll back the command and ask the caller to review current data. API status mapping belongs to the consuming route.

Create one `Database` from an application-owned engine. Use `database.session()` for an isolated request or job that only reads, and `database.transaction()` at the top-level write boundary. Each call opens and closes its own synchronous Session. Downstream writes take that Session and leave commit/rollback to the caller. Inject a timezone-aware clock where deterministic timestamps are needed.

For database tests, set `ITOH_TEST_DATABASE_URL` to a disposable PostgreSQL database whose user can create schemas, then run `uv run --frozen python -m pytest`. Tests create and remove isolated schemas. Without that variable the PostgreSQL tests are reported as skipped.

The existing frontend lives in `../frontend`. Run `pnpm install --frozen-lockfile` there, then `pnpm dev` in a separate terminal. For real cookie-session testing, use the [INT-01.01 frontend setup](../frontend/README.md#real-cookie-session-integration-int-0101).

## Account login (FND-04.01)

Apply migrations before enabling auth. Set ITOH_AUTH_ORIGINS to comma-separated exact
HTTPS origins and ITOH_DATABASE_DSN to the intended PostgreSQL URL. To test local
HTTP, bind Uvicorn to loopback and set ITOH_AUTH_INSECURE_DEV=1 with the local
HTTP origin. With auth unconfigured, its endpoints return 503.

GET /api/v1/auth/csrf?purpose=login issues a ten-minute pre-session even if
a previous session cookie is present. Send its response token as X-CSRF-Token
with the same-origin POST /api/v1/auth/login request and preserve browser cookies.
The server rotates the pre-session on login. Temporary credentials yield
PASSWORD_CHANGE_REQUIRED with a restricted session cookie.

GET /api/v1/auth/me reads the active account and current role from PostgreSQL.
With a live session cookie, GET /api/v1/auth/csrf returns its session-bound token.
Send that token and an allowed Origin to POST /api/v1/auth/logout. The API
revokes the server session and expires the cookie before returning 204. Role
and membership assertions from the client grant no access. Call
revoke_account_sessions inside the same transaction as password or access
changes. The scope-bearing membership schema and team policies belong to
FND-05. Read-only session requests do not renew the idle timeout. Password changes use the authenticated session and the same Origin/CSRF checks.

The one-time first Admin command is python -m app.modules.auth.bootstrap with
--authorization, --email, --display-name and --blocklist. Run from an authorized
operator shell with an approved blocklist. It prompts for the password and records
the authorization reference in audit. Run real bootstrap only when the password
change workflow and approved credential handover are available.

For the production Nginx profile, keep the FastAPI listener private, replace
incoming forwarding headers at the edge, and allowlist only the Nginx peer for
forwarded headers. Start the POST /api/v1/auth/login edge limit at 120 requests
per minute per IP and use HTTP 429 for edge throttling. The app enforces its
own PostgreSQL per-identity budget independently of client-supplied IP headers.
Schedule deletion of expired pre-sessions and old login budget records through
the deployment/operations maintenance process.

## Organization references (FND-05)

Admin operations under /api/v1/departments and /api/v1/teams use the active
server session. Mutations require an allowed Origin, a session CSRF header and
Idempotency-Key. PATCH and membership changes use expectedVersion and a reason.
Department names are normalized and unique across active and retained rows.
Department identifiers and internal codes remain stable; use active=true in
the Admin list for new account choices. The own_department lookup exposes
only the current account's own active department.

Select an active intake team with PATCH /api/v1/teams/{id} and intake=true.
The first selection is explicit. Subsequent selections atomically swap the
intake, and the PostgreSQL partial unique index enforces at most one selection.
Membership updates use the team version and only permit active IT accounts.
Removal and deactivation of active teams return HANDOVER_REQUIRED until
the FND-17 handover service owns that transaction. Effective team IDs are
computed from current eligible memberships by team_scope.effective_team_ids.
Requester lookups expose only the active intake or their own department.
Ticket categories use /api/v1/categories for Admin management and the
active-only ticket_categories lookup for request forms. Inactive categories
retain their stable ID, code and name. Integrated UI verification belongs
to INT-01 and the ticket integration tasks.

## Default SLA policy (FND-08.02)

The migration seeds version 1 from BR-09. Admin reads the current policy
through GET /api/v1/sla/policy and publishes the complete positive P1-P4
table through PATCH with expectedVersion, reason, session CSRF, Origin and
Idempotency-Key. PostgreSQL rejects updates and deletes to prior revisions.
Ticket creation should call snapshot_policy in its own transaction and
persist the captured version and all four budgets. Changing defaults
does not modify a previously captured snapshot.

## Password rotation (FND-07.02)

Enable POST /api/v1/auth/password with ITOH_PASSWORD_BLOCKLIST pointing to a
nonempty UTF-8 file of disallowed passwords, one per line. Missing or empty
configuration leaves password changes unavailable. Use the existing session
CSRF token, allowed Origin and Idempotency-Key. Successful rotation returns
204, revokes all sessions and clears the current cookie. A retry with a
revoked cookie returns 401. Passwords and request digests for this command
are kept out of the idempotency ledger and audit.

Restricted temporary sessions issued before revision 0008 lack the consumed
verifier. An authorized operator must replace the temporary credential through
the approved recovery process before that user can complete rotation.

## Verified account provisioning (FND-06.01)

POST /api/v1/users requires an active Admin session, an allowed Origin,
session CSRF, Idempotency-Key, an active department and an existing
server-recorded verification_id. Links to a ticket or approval supplied
by a client do not create verification. This leaf supplies no public
writer for verification records. The eventual trusted producer must
bind the verified source to the normalized email, department and role.
Until it is integrated, the live path denies requests without evidence.

Default role is REQUESTER. Initial setup evidence is limited to initial
Requester accounts; first-Admin setup remains the authorized CLI. IT roles
require separately recorded approval. Use ITOH_PASSWORD_BLOCKLIST as for
password rotation. The create transaction stores an Argon2id verifier and
24-hour expiry, consumes the evidence and writes a redacted audit record.
Nothing sends email or hands over a password. The response is the scoped
account view. The idempotency digest excludes the password; replay checks
the still-valid temporary verifier. Real approval authority and credential
handover remain operational decisions and integration work.

The FND-06.02 response returns an allowlisted account projection only.
Validation errors do not echo submitted values. Audit records carry safe
verification and optional approval references, with no credential or
personnel text, and commit atomically with account creation. The backend suppresses SQLAlchemy parameter
logging. Staff hand over
initial credentials through the separately approved enterprise channel;
ticket comments, notifications and automated email do not perform
credential handover. INT-01 will wire the existing secure Admin form.

## Text ticket intake (FND-09)

POST /api/v1/tickets requires a live session, approved Origin, session CSRF
and Idempotency-Key. Send title, description, type, category_id, impact,
urgency and optional validated workflow_context. The server derives requester,
active intake team, BR-03 priority and sequence code. Asset and file inputs
are deferred to their later service tasks, as are DEMO employee references.

The transaction persists the ticket, immutable full SLA snapshot and policy
version, zero initial usage and clock facts, redacted audit, ticket.created
event and durable routing/notification intent alongside the retry result.
No broker call runs in the request transaction. An authorized replay with
the same request returns the existing ticket; changed content conflicts.

### Linux worker development runtime

Run these commands from this directory on Linux or in WSL with Docker Compose.

```sh
docker compose -f compose.workers.yaml up -d --build
docker compose -f compose.workers.yaml exec redis redis-cli ping
docker compose -f compose.workers.yaml exec worker celery -A app.workers.runtime inspect active_queues
docker compose -f compose.workers.yaml exec beat sh -c 'flock -n /state/beat.lock true; test "$?" -eq 1'
docker compose -f compose.workers.yaml down
```

Expect Redis to answer PONG and the worker to report the ai, sla and index queues.
The lock probe succeeds when the running Beat holds its project volume lock.
Redis stays on the Compose network. Business handlers and delivery schedules
are introduced by their owning tasks.

To inspect worker health and outbox lag, run `python -m app.workers.health`
with development `ITOH_DATABASE_DSN` and `ITOH_REDIS_URL`.
The command prints database and broker readiness, pending and dead counts, and
age in seconds of the oldest pending event. It returns nonzero if either dependency
is unavailable. Core API readiness still depends on PostgreSQL.

Consumers register explicit purpose-to-queue bindings through `bind_delivery`.
The supplied handler stages its database effects and returns a safe result inside
the delivery transaction. Version-aware projections must compare source versions.
External side effects need a separate durable intent and downstream idempotency.
Unregistered purposes stay pending for their owning modules.

To register the affected-work consumer, set `ITOH_DATABASE_DSN` to the
development PostgreSQL database reachable from the Linux workers before starting
`compose.workers.yaml`. Beat dispatches committed operational events to the
worker. Re-evaluation uses the existing policy and assignment commands. The
consumer records deduplicated exception-review and deadline-reminder intents for
the owning downstream modules to pick up. A priority change requests review,
and only a versioned SLA-risk fact can request a deadline reminder.

### Automation run provenance and recovery

Use the current IT Manager or Admin session to list and read
`/api/v1/automation/runs` and `/api/v1/automation/runs/{id}`.
List totals and linked actions are scoped to the current actor. Processing an
outbox event is reported as `Processed`. Only a committed action is shown as
`Succeeded`. Review and approval records expose decision and execution separately.

Send `POST /api/v1/automation/runs/{id}/retry` with the current
`expectedVersion`, the normal CSRF and idempotency headers, and optionally
`mode`. Default `RETRY` schedules one bounded redrive for an eligible dead-letter
run. `RE_EVALUATE` queues a new review from the changed source version.
Both return 202 for the queued request. Delivery state can be checked via GET.

Run the acceptance fixture using `python -m pytest -q tests/test_automation_runs.py`
with `ITOH_TEST_DATABASE_URL` configured for a disposable PostgreSQL instance.
It seeds scoped run data, checks visibility and redaction, then covers redrive,
re-evaluation, replay, and mid-session access loss.

### Internal provider execution and quota

Server-side callers supply a synthetic, scoped `ProviderInput` and a transport
to `execute_provider_call`. This package does not configure a live transport.
One verified free-tier quota window supplies the shared request and token
ceilings for its approved model IDs. Use a ceiling conservative enough for all
quota dimensions covered by the window. Paid or unverified profiles are refused.

Each intent has up to two separately reserved attempts. Only timeout or
temporary unavailability allows a second attempt of the same request and
profile. Missing metering or in-flight cancellation retains the reservation
within the current window. The database transaction closes before the provider
wait and no raw request or response is saved in the quota tables.

Run `python -m pytest -q tests/test_provider_budget.py` with a disposable
PostgreSQL DSN in `ITOH_TEST_DATABASE_URL`. The transport in these tests uses
synthetic replies. Live Gemini model, account, region, quotas, token limits and
data-use eligibility need separate verification under D-48.

### Authorized in-app notifications (OPS-04)

Apply migration `0040_notifications` before restarting API and workers. With
`ITOH_DATABASE_DSN` configured, the outbox dispatcher routes ticket assignment,
comment/state and task assignment notifications to the `sla` queue. The existing
60-second SLA sweep also drains up to 500 pending SLA recipient intents per run;
remaining intents stay durable for later sweeps. No email delivery is configured.

Notifications retain an opaque source key, recipient, target and read timestamp,
never comment text or ticket titles. Unique source/recipient keys and transactional
outbox receipts protect against duplicate delivery. SLA intent checkpoints commit
with their notification effect. Current authorization is checked at delivery and
again on every list/read response. Automated assignment treats the policy as the
executor; a human grantor who is also assigned still receives the assignment.

- `GET /api/v1/notifications?page=1&page_size=20`: authenticated recipient's own
  page, total and unread count. There is no recipient impersonation parameter.
- `POST /api/v1/notifications/{id}/read`: no body; normal session, Origin,
  X-CSRF-Token and Idempotency-Key headers. Repeating the action preserves the first
  read timestamp. Foreign and nonexistent IDs both return 404.
- Both responses use `Cache-Control: no-store`. Revoked target access returns
  `type=unavailable`, a generic summary and a null resource reference, including
  idempotency replay. Referenced resources enforce their own authorization.

Run `python -m pytest -q tests/test_notifications.py tests/test_notification_delivery.py` with
`ITOH_TEST_DATABASE_URL` and `ITOH_TEST_REDIS_URL` pointing to disposable local
services. Tests create and remove isolated PostgreSQL schemas and use a unique
Redis key prefix. They do not provision persistent DEMO logins. Browser wiring and
integrated acceptance remain with INT-02/INT-06.

### Private attachment API (OPS-05)

Apply migration 0041 before enabling the file endpoints. Set
`ITOH_PRIVATE_ATTACHMENT_ROOT` on the API to an absolute, private directory
outside any web root. The API and the reconciliation worker must use the same
private volume. For S3, inject an `S3Storage` using a configured client and a
bucket with Block Public Access. Run `attachments.service.reconcile` against
that same store in the deployment scheduler. The built-in Celery schedule
is enabled for local storage when the worker and Beat have the root set.

Create a ticket or comment with its normal idempotency key and retain its ID.
Send POST /api/v1/tickets/{id}/attachments with a distinct Idempotency-Key,
current session and CSRF headers. The JSON body has a files array, each item
containing filename, media_type and content_base64. Supply comment_id in the
query for a file owned by a public comment or internal note. Send all files in
one batch. A failed upload leaves the existing text available. Retry the
upload on that same parent and with the same key and bytes to recover the
same outcome if the original response was lost. The API journals object
keys before writing and only exposes files after the batch commits. Failed
operations clean up immediately when possible and expired unbound records
are retried by reconciliation.

GET /api/v1/tickets/{id}/attachments with the same optional comment_id lists
the corresponding audience. GET /api/v1/attachments/{id}/download rechecks
access and returns a private non-cacheable attachment response. Attachment
IDs are opaque UUIDs. Object paths and public links are never returned.

The local API test uses a private temporary directory. The S3 contract test
uses an injected client fixture. A deployed S3 bucket and browser integration
are separate environment checks.


### Knowledge publication and live access (OPS-06)

Apply migration 0042 before using the knowledge endpoints. Existing published
sources remain searchable through live ACL. The separate index state starts as
NotIndexed until an index operation is requested.

- GET /api/v1/knowledge/{id}/editorial shows version history to a currently
  granted author or publisher. ACL details require a current access grant.
- POST /api/v1/knowledge/{id}/retire requires a live publish grant, expected
  revision, reason and normal command headers. Retirement removes the article
  from reader search, counts and citation lookup immediately.
- Publish, ACL updates on published content and retirement persist
  knowledge.index_lifecycle outbox intents. Intent metadata identifies the
  article revision and active version without source text or reader identities.
  OPS-07 owns consumption, embeddings and vector writes. It must check the
  index revision and current publication using record_index_outcome in the
  transaction that persists version-bound results.
- Search and citation results expose publication state, separate index state,
  published version and an authorized resource reference. The citation
  endpoint always rechecks reader ACL. INT-05 owns browser wiring.


### Version-bound knowledge vectors (OPS-07)

Use the pinned pgvector PostgreSQL image in compose.yaml. Migration 0043
requires the vector extension in the public schema. If the migration role
cannot install extensions, have the database operator install it first.
Changing the image does not require deleting an existing PostgreSQL 18 volume.

The pilot uses 768 dimensions, parser revision 1, paragraph-aware windows
of at most 512 UTF-8 bytes and overlap of at most 64 bytes. This conservative
byte bound is not a provider tokenizer. The source/version, chunk ordinal,
character offsets, digest, model and parser/index revision are stored. A
different model or preprocessing profile must not be mixed into old results.

The default worker does not configure an embedding provider. In the approved
synthetic environment, construct an EmbeddingProfile with an explicit source
allowlist, a verified shared quota window, matching limits, and an injected
transport. Register it with delivery_consumers(database, clock,
embedding=profile) and bind_delivery on both dispatch and worker entry
points before enabling the index queue. The shared provider executor meters
background and assistant embedding requests. No live model ID is selected by
this implementation. Verify the exact free project, model, quota and data-use
approval before adding a live transport.

The outbox handler indexes only the current Published revision, saves
completed chunks under deterministic keys and activates a manifest only
after it is complete. Transport retries are bounded and unknown usage stays
reserved. Older vectors cannot qualify for search after ACL changes,
replacement publication or retirement. Existing pre-OPS-06 publications that
lack an index intent remain NotIndexed until an authorized lifecycle change
requests indexing. No bulk backfill is started automatically.

Use search_index or generate_from_index in the approved service integration.
They require current ACL and a matching active index before query embedding,
filter eligible sources in SQL before ranking and recheck source rights before
returning a generated answer. The public citation endpoint rechecks current
permissions. Missing eligible evidence returns insufficient_evidence. The
existing keyword-only path retains its prior behavior. INT-05 owns app wiring.


### Private assistant pilot (OPS-08)

Apply migration 0044. The interactive assistant defaults to off. Conversation
create, read and delete and native domain APIs remain usable while generation
is off. Automation policies and SLA workers have independent switches.

- GET/POST /api/v1/assistant/conversations lists or opens the caller's own chats.
  PUBLIC and ticket-bound INTERNAL are separate. INTERNAL requires current
  internal ticket rights on every read and turn. DELETE hides the owner's chat
  immediately. The hourly worker purges deleted bodies and messages older than
  30 days under the approved synthetic pilot. Confirmed business records and
  audit rows are separate. Production retention is a separate decision.
- POST /api/v1/assistant/conversations/{id}/messages accepts a 200-character
  question, expectedVersion, session/CSRF and Idempotency-Key. The private
  reservation commits before the provider wait. An identical replay never
  dispatches another request while its receipt exists. Use the conversation
  read to refresh its version. No action cards are produced at this layer.
- GET /api/v1/assistant/conversations/{id}/messages rechecks current owner,
  ticket scope, all referenced KB revisions and ACL. PUBLIC only uses KB
  published for the Requester audience and still checks the current reader.
  The service returns a generic result when evidence is revoked or unavailable.
  It trusts no citation supplied by clients and exposes no provider credentials.
- GET/PATCH /api/v1/admin/assistant exposes safe status to Admin and changes
  only the interactive switch. To enable in a synthetic environment inject a
  server-owned AssistantProfile into create_app with explicitly approved DEMO
  accounts, indexed source IDs, the verified Free quota window and metered
  embedding/generation transports. The switch alone never configures a provider
  or broadens data eligibility. Use the same shared quota window for both modes.
- Render assistant text as text. The backend rejects detected credential
  patterns, external URLs and markup before forwarding prompts or displaying
  results. No external link/image retrieval or executable output is supported.
  INT-05 owns browser wiring and clearing UI state on session changes;
  API responses use no-store and all tenant checks are server-side.


### Scoped reads and cited guidance (OPS-09)

Send POST /api/v1/assistant/conversations/{id}/messages with the existing
expectedVersion and command headers. Ordinary questions use the approved
Published KB generation path when the pilot is available. For a selected
record, add lookup with exactly two fields: kind (ticket or asset) and id
(UUID). Scoped status lookups use the existing domain read rules and work
without a model. No natural-language tool execution is enabled.

Lookup answers return only the record code, current status and a reference
to its existing protected API. If the chat is ticket-bound, ticket lookup is
limited to that same ticket. Unknown and out-of-scope IDs return the same
insufficient-evidence payload. Replay and history project current facts from
the protected record; the turn does not store a detached copy of those facts.
A prior denied lookup stays denied. Team or asset assignment revocation hides
the result and link. SQL, URLs, tool names and mutation arguments cannot be
specified through the lookup object.

Guidance uses authorized current versions and declines results with fabricated
citations, ranking payloads or plans. Source excerpts do not become tool or
policy instructions. INT-05 owns wiring selected records and browser behavior.


### Ticket assistance and reply handoff (OPS-10)

For a ticket-bound assistant conversation, POST a message with ticket_action
set to summary or reply_draft. The server builds context from the ticket and
bounded recent comments for that conversation's audience. PUBLIC includes
public comments only. INTERNAL and reply drafting require live internal
ticket rights. The server-owned synthetic AssistantProfile must explicitly
allowlist the ticket in demo_ticket_ids. No arbitrary ticket data is sent
to a provider from the default configuration.

The result is private, with a domain-version citation. Generation creates
no comment, response-clock event or status change. History checks that the
same audience, ticket and context remain current. The source receipt stores
a digest and version, not a second copy of the source text.

POST /api/v1/assistant/conversations/{id}/draft-handoff with turn_id,
visibility and composer_text. An existing editor value or mismatched audience
returns 409. The response is a preview, with expected_composer_text set to
the empty string. Before inserting, the client must compare current composer
text and audience with the response so a change made while waiting is never
overwritten. The user can edit before sending. Final submission uses the
existing ticket comments API and its native validation, permission checks,
idempotency and SLA effects. INT-05 owns browser wiring for this contract.


### Confirmed conversational ticket creation (OPS-11)

Apply migration 0045 before using the ticket preview endpoints. An owner
uses a standalone PUBLIC conversation. Creating or editing a preview
validates the native intake, current asset eligibility and every attachment
without creating a ticket, SLA, domain event or private object.

- POST /api/v1/assistant/ticket-drafts creates a preview from conversation_id,
  ticket and optional files. PATCH /api/v1/assistant/ticket-drafts/{id}
  takes expectedVersion, ticket and optional files. The owner gets the
  normalized ticket fields, derived priority/team, file manifest and a
  server-generated 15-minute preview digest. A saved edit invalidates the
  previous version and digest.
- POST /api/v1/assistant/ticket-drafts/{id}/confirm takes expectedVersion,
  preview_digest, confirmed=true and the same file batch. File items use
  filename, media_type and content_base64. Confirmed commands use the
  existing ticket service and atomically persist the ticket and attachment
  ownership in PostgreSQL. Existing private-storage reconciliation handles
  partial object writes. POST/PATCH require session, Origin, CSRF and
  Idempotency-Key.
- After an uncertain response, first use GET
  /api/v1/assistant/ticket-drafts/{id}/outcome from the same account. This
  returns the saved native ticket even after preview expiry or chat deletion.
  A matching retry cannot create another ticket. Quiesce retry on conflict
  and present a refreshed preview when the prior inputs are stale.
- The chat-retention job removes unconfirmed expired or cancelled previews.
  Confirmed rows retain a small receipt and the ticket ID, with the preview
  text and raw file metadata cleared. INT-05 owns the browser confirmation
  and recovery UX. No model invocation is needed for these commands.


### Confirmed ticket action cards (OPS-12)

Apply migration 0046. The trusted registry accepts reply, note, wait,
resolve, accept, reopen and cancel in a ticket-bound chat. The server
chooses the native command and audience. It rejects unregistered actions,
arbitrary endpoints and attempts to use an internal draft in a public chat.

- POST /api/v1/assistant/ticket-actions prepares a preview from conversation_id,
  kind, ticket_version and the applicable text/reason. A draft_turn_id can
  bind an existing same-chat reply draft. PATCH /api/v1/assistant/ticket-actions/{id}
  edits the content with the expected preview version and issues a new digest.
- POST /api/v1/assistant/ticket-actions/{id}/confirm requires confirmed=true,
  expectedVersion and preview_digest. Writes use the normal session, Origin,
  CSRF and Idempotency-Key headers. Confirmation checks current role, ticket
  state/version, audience, draft provenance and the 15-minute expiration
  window. The original requester rule and Pending reply behavior remain in
  the native ticket service.
- GET /api/v1/assistant/ticket-actions/{id}/outcome recovers an already
  committed effect from the same account with current ticket access. The
  receipt identifies the comment or ticket effect, plus current ticket
  status/version. It is separate from the private chat body. Failed or stale
  confirmations do not commit partial effects.

Preview and edit are read-only for the ticket. Preserve the user's local
text when refreshing a stale card. INT-05 owns that browser interaction.


### Confirmed specialist task action cards (OPS-13)

Apply migration 0047. In a private internal conversation bound to the task's
ticket, the current assignee, IT Manager or Admin can prepare and explicitly
confirm one of: start, block, progress, result or done.

- POST /api/v1/assistant/task-actions takes the conversation, task, action and
  current task version. PATCH /api/v1/assistant/task-actions/{id} takes the
  expected card version plus the revised task version and fields. These
  operations do not update native task progress.
- POST /api/v1/assistant/task-actions/{id}/confirm requires confirmed=true,
  expectedVersion and preview_digest. The 15-minute card and exact edits are
  checked against current permissions, effective plan and native task rules.
  Done requires an explicit human result and remaining_minutes=0 on the card.
  Allocation increases belong in the native planning workflow.
- GET /api/v1/assistant/task-actions/{id}/outcome returns a typed receipt for
  the committed task version, ticket, status, remaining minutes and result.
  After an uncertain response, read the receipt before retrying. A matching
  retry cannot advance the task twice. Current performer and internal ticket
  access are still required. Expired unconfirmed cards are cleaned up with
  chat retention.

Writes require the normal session, Origin, CSRF and Idempotency-Key headers.
For unsupported actions such as assignment, refer authorized users to the
native work-management workflow. For forbidden actions, deny without exposing
task data. Browser handoff, editor recovery and receipt rendering belong to
INT-05.


### Trusted management forms (OPS-14)

POST /api/v1/assistant/management-forms accepts exactly an intent key and
requires the current management session. It returns no-store form metadata
with a stable form key, destination, render mode and a server-owned native
operation identifier when available. Resolving a form does not read or
change its target. The trusted renderer lets the user select the target
and obtain the current version through the native screen or API.

| Intent | Native operation after user confirmation |
| --- | --- |
| ticket.assign | assignTicket |
| task.assign | assignTask |
| task.lock | lockTaskAssignment |
| approval.decide | decideApproval |
| asset.create / asset.edit | createPlanningInventoryAsset / updateAsset |
| asset.assignment / asset.return / asset.transition | assignAsset / returnAsset / transitionAsset |
| admin.user_create / admin.user_update | createUser / updateUser through an Admin-only secure handoff |

Use the existing native request, Origin, CSRF, idempotency and version
contracts. The approval response reports its decision separately from
execution. The form resolver has no write dispatch route, and a native
operation response is the source of committed outcomes. The form renderer
must select the native command from its reviewed bindings, without using
model-provided URLs, command bodies or actors.

Policy edits, workforce absences, knowledge management, assignment
compensation and account handover route users to their existing native
areas without a command binding. Manager sessions cannot resolve Admin
account forms. No prefill, credentials, provisioning proof, target role,
account fields or confirmation are accepted by the assistant form resolver.
Enter provisioning values only in the secure Users form and submit directly
to the D-29 native API. OPS-15.02 wires the workspace forms and INT-05 verifies
the integrated browser behavior.


### Independent AI Workspace (OPS-15)

The workspace can poll `GET /api/v1/assistant/workspace/activity` without a
conversation or a running model. Technician reads use the native assigned
task scope. Management reads reuse task, automation run and approval
authorization. A Requester may pass `ticket_id` for their own public status
and record version. Requester activity has no internal run, task, approval
or count fields. All reads are private and non-cacheable.

`GET /api/v1/assistant/workspace/runs/{id}` provides a scoped management run,
ordered progress steps and linked exception details. The details include the
native before/after impact, proposed time slots, decision and execution
states, source versions and links to the task and ticket. Use the native task
and ticket detail APIs for current scheduling, lock, skill and SLA context.

| Workspace surface | Existing or added contract |
| --- | --- |
| Suggestions and conversation | Keep suggestions immediately above the conversation. Send via the private conversation messages API and display the scoped result/citations. |
| Ticket forms | Use the ticket draft and action preview/confirm/outcome APIs. |
| Specialist progress forms | Use the task action card APIs. |
| Management forms | Resolve stable native form bindings through OPS-14 and submit directly through the original domain API. |
| Run and exception details | Poll aggregate activity and read the scoped run detail for the selected run. |

Queued work has future effects. A persisted proposal and approval decision
are distinct from the committed native effect. An effect without attributable
evidence remains unknown even when evaluation finished. Monitoring also stays
unknown after a committed effect until an applicable monitoring source is
available. Polling and closing a private chat do not modify automation.
INT-05 owns the real browser adapter, keyboard/mobile checks and visual
verification. No migration is required.


### Requester and Technician dashboards (OPS-16)

- `GET /api/v1/dashboards/requester` exposes MET11 and MET12 for the current
  Requester. Pending requests carry `REPLY`; Resolved requests carry
  `ACCEPT` and `REOPEN`. The asset section uses current unended assignments
  and retains devices under repair while their assignment is current.
- `GET /api/v1/dashboards/technician` exposes MET13, MET14 and the two SLA
  pressure lists for the Technician's current active teams. SLA pressure
  uses native ticket clocks at `as_of`, counts each ticket once, and gives
  a currently breached clock precedence over risk. Completed first-response
  clocks are excluded. Assigned tasks use current effective plans, including
  reviewed carryover, and exclude finished work.
- Each section returns `items`, `total`, `page` and `page_size`. Use the
  same section and its page parameter for drill-down. Requester parameters
  are `request_page` and `asset_page`. Technician parameters are
  `assigned_page`, `unclaimed_page`, `risk_page`, `breach_page` and
  `task_page`. Counts and lists in a response share a PostgreSQL snapshot.
  Separate requests refresh the scope and values. Both endpoints return
  `Cache-Control: no-store`. A successful zero count is an empty state.
  Auth, validation and unavailable errors return the standard error envelope.
- INT-06 owns browser wiring, including loading, refresh/error presentation
  and drill-down navigation. No migration is required.


### Management reports (OPS-17)

`GET /api/v1/reports?metric_id=MET01` is available to IT Manager and Admin.
The response returns a current `as_of`, filters, the source population
total and a page from that population. It uses current scope and one
PostgreSQL snapshot per request. Reuse the same inputs for drill-downs
and refresh counts if the source has changed between requests.

| Metrics | Source and filters |
| --- | --- |
| MET01–04 | Current unfinished queue across all creation dates. Current SLA uses unfinished clocks and gives overdue precedence. |
| MET05–06 | Created-ticket cohort, current state/priority/team groups and local creation days, including zero-count days. |
| MET07–08 | Latest persisted resolution through the query timestamp, including tickets reopened afterwards. MET08 uses active intervals through that resolution. It returns a separate measured sample count and a null mean for zero samples. |
| MET09 | Current unfinished-ticket counts grouped by assignee, including an explicit unassigned group. Counts include active, Pending and current overdue subsets. |
| MET10 | Non-retired warranty due dates from local today through day 30 inclusive. Expired and missing dates have separate counts and pages. |
| MET15 | Created-ticket cohort with at least one persisted breach, independent of current SLA label. |

`from_date` and `to_date` define an inclusive range of up to 31 local dates
for cohorts. The response translates those dates to a half-open
`Asia/Ho_Chi_Minh` interval. Current queue and warranty reports do not
use cohort dates. Ticket drill-down supports current `team_id`, `state`,
`priority` and `assignee` filters. Use `day` on MET06 or MET07,
`assignee=unassigned` for the workload bucket, or
`warranty_bucket=EXPIRING|EXPIRED|UNKNOWN` for MET10. Warranty supports a
current team filter and carries no asset serials. Fields for unrelated
ticket metrics are not included in the warranty response.

The API returns private non-cacheable responses and does not invoke AI.
INT-06 owns the live reports UI. Render a dash for a null active mean.
No migration is required.


### Coordination and provider usage reports (OPS-18)

- `GET /api/v1/reports/coordination?metric_id=MET16` accepts MET16–MET21.
  Admin reads active teams. IT Manager reads their current effective teams.
  Current tasks include reviewed carryover in an effective plan. Risk lists
  count a task once and include all evidenced reasons. Capacity uses daily
  calendars, overlapping absence union and live allocation slots. Unknown
  capacity and unallocated effort remain explicit.
- Draft plans, current pending approvals, decision states and execution
  states are separate. MET20 uses committed assignment effects, executed
  approval events and redacted terminal refusal facts. A replay uses the
  same intent. A later committed effect supersedes its refusal. Previously
  unrecorded failures cannot be reconstructed. Alembic revision
  `0048_assignment_refusal` adds the refusal source before worker startup.
- MET21 measures intake to the first fully assigned effective plan from
  activation and assignment events. It gives sample and censored counts,
  median and nearest-rank p95. Missing assignment or activation evidence
  remains censored.
- `GET /api/v1/reports/usage` returns Admin-only MET22 data by reservation
  date, quota window, mode, operation and requested/observed model. Each
  ledger attempt contributes its actual charge, kept reservation or
  unknown held quota. Provider wait is the recorded latency for the
  attempt. Verified free cost reports the stored zero with its sample
  count. No estimate is supplied without a pricing source. The ledger has
  no reliable run/team linkage, billed invoice or cached/reasoning token
  fields. Use period aggregates and keep those values unknown.

Both endpoints use session authorization, private no-store responses,
and a single PostgreSQL snapshot for counts and rows. Period filters use
inclusive local dates, as in OPS-17. INT-06 owns the browser integration.


### Assistant report explanations (OPS-19)

Send an authenticated, CSRF-protected message to
`POST /api/v1/assistant/conversations/{id}/messages` with the next
`expectedVersion`, the normal `Idempotency-Key` header, and an optional
`report_filters` object. Example body:

```json
{
  "content": "What is the mean resolution?",
  "expectedVersion": 1,
  "report_filters": {"from_date": "2026-12-04", "to_date": "2026-12-04"}
}
```

Use a private, general conversation and choose one intent. MET01-MET10,
MET15-MET21, and MET22 are supported. The assistant uses the same authorized
native report queries and returns their summary fields, filters, window and
as-of timestamp with a citation linking to the native rows. IT Managers
see their current scope. Only Admin may request shared-ledger MET22.
Personal metrics MET11-MET14 remain in the role dashboards.

The report turn stores the intent and filters. History and idempotent
replays reapply authorization and project fresh facts. Unknown values stay
null. The normal provider path is opt-in via a trusted synthetic-only
profile on an isolated synthetic database. A configured provider can select
one verified highlight. If unavailable or the highlight fails validation,
the assistant renders the native facts directly. Neither path accepts SQL
or derives new metric values. INT-05 and INT-06 own the connected browser
flow. No migration is required.


### Integrated ticket lifecycle (INT-02)

In real mode, the frontend uses the same-origin backend for `/tickets`,
`/lookups`, `/attachments` and `/notifications`. The ticket-scoped
`GET /api/v1/tickets/{id}/assignment-options` returns current active team
and eligible member IDs and names for IT Manager and Admin. Submission
still checks current eligibility and expected version transactionally.

For local development, provide `ITOH_PRIVATE_ATTACHMENT_ROOT` as an
absolute directory outside any public web root. The API can also be
started with an injected private storage implementation. Downloads use
current ticket or comment authorization. The integration harness supplies
isolated local storage and a fresh PostgreSQL schema automatically.

```powershell
.venv/Scripts/python.exe tests/real_auth_browser.py e2e/real-ticket.spec.ts
```

The harness generates a temporary DEMO password and uses the
`requester@integration.invalid`, `technician@integration.invalid` and
`it_manager@integration.invalid` accounts. It disposes its test data
and storage on exit.

## QA-01 reproducible verification

The CI workflow `.github/workflows/verification.yml` uses fresh checkout/frozen uv and pnpm installs, strict application and test/harness mypy, full Ruff and pytest, production frontend lint/types/unit/build and native browser tests. All180 application and test/harness files are checked by strict mypy; Celery/Kombu dev stubs supply library types, and no strict rule is disabled. Starlette TestClient uses the supported httpx2 dev dependency; no deprecation filter hides its old httpx warning.

Every implemented runtime operation is checked by `docs/api/check_runtime_contract.py`; the existing generated-client slice has its own `--check`. Migration runs are explicit operator/CI commands, never API/worker startup side effects. QA-01.02 adds empty/prior-schema and transactional-failure recovery checks; release/deployment remains QA-05.

### Single-runner migration and release compatibility

Run `uv run --frozen python -m app.migrate --artifact-sha <exact-40-character-Git-SHA>` with `ITOH_DATABASE_DSN` set by the operator. It acquires a PostgreSQL session advisory lock for the database/schema, records UTC times, before/after Alembic revisions and artifact SHA as JSON, and upgrades once in a transaction. Exit2 means another runner owns the lock; exit1 means migration failed. API/worker/Beat startup never migrates.

Before release, verify the environment, reviewed backup/restore availability and matching frontend/API/worker artifacts; stop incompatible traffic/consumers and designate one upgrader. Production backups/traffic changes are QA-05 scope and were not performed by QA-01.

On failure, keep new traffic/workers stopped. Inspect actual Alembic revision and DDL/data state. Only after verifying clean transactional rollback and old-artifact compatibility may the operator return to the old deployment or apply a reviewed forward fix. Partial/nontransactional/unknown state requires quarantine and the approved coherent restore/forward-fix plan; never blindly retry or downgrade. Tests inject transactional DDL failure, verify the prior revision and absence of partial DDL, then explicitly perform the forward retry.

Compatibility evidence is bounded: all48 revisions on an empty isolated schema, prior47 to48 with retained account/department data, current API CSRF before/after and actual worker SLA/notification task after upgrade. Full PostgreSQL/Redis regression and native production frontend browser checks complement those cases. This does not certify every historical binary against every schema or authorize zero-downtime deployment; incompatible future migrations need their own release plan.

The release wheel bundles Alembic configuration and all48 migration revisions under app/_release. The installed-wheel test runs outside the source checkout against an isolated PostgreSQL schema, reusing frozen third-party dependencies and asserting the imported app comes from the installed wheel. This complements checkout-based migration checks; no production upgrade is implied.

## Phase E backend verification

Revision `0049_ticket_order` adds `ix_ticket_order` on
`ticket(created_at DESC, id)` for stable queue pagination. The migration
uses a transactional index build. Schedule it while writes are paused,
since PostgreSQL can block writers during the build. Downgrading to 0048
drops only this index. The application does not migrate on HTTP requests.

### Code ownership

- `app/modules/organization/http.py` registers the domain routes in their
  original order. Keep session validation, CSRF, idempotent commands and
  snapshot reads in `organization/routing.py`. Add endpoints to the relevant
  `organization/routes/` module. Keep lookups and schemas separate.
- `app/modules/sla/queries.py` evaluates pressure on unfinished tickets in
  PostgreSQL. Update both the SQL expression and `sla/projection.py` when
  changing threshold semantics. Dashboard groups may overlap. Each has
  its own count, offset and deterministic newest-first ordering.
- `app/modules/reports/tickets.py` aggregates cohort, daily and workload
  data in PostgreSQL under a repeatable-read snapshot. MET08 reconstructs
  clock history in batches of 250. Capacity uses two calendar queries
  per batch of up to 1,000 account IDs, with per-person version checks.

### Operational signals

The middleware emits an `http_request` JSON event through
`uvicorn.error.itoh`. Match its `request_id` to the `X-Request-ID` response
header and to response bodies that expose a request ID. The server assigns
this ID. An unhandled exception before response start can lack the header.
The route is a template. `db_queries` and `db_ms` count successful cursor
executions and their cumulative duration, excluding result decoding and pool wait.
The event excludes SQL text, query parameters, cookies and request bodies.
Configure access logs separately.

Follow `request_id` to `outbox_staged`, then match `event_id` and
`correlation_id` to `outbox_attempt` in worker logs. Staging precedes commit
and an attempt can roll back. Check durable effects before concluding
delivery succeeded. A stale failure at or after lease expiry is ignored.
The dispatcher can reclaim expired work. Successful delivery clears the
previous failure code. Check pending count, oldest age, dead deliveries
and broker readiness with `python -m app.workers.health`.

Celery enables the application telemetry logger at INFO after configuring
the worker. Unrelated loggers keep their configured levels. Restart the
worker after deployment to load this change.
Collect INFO messages from the API and workers. For a bounded window
of trusted JSON messages, run the following in PowerShell.

```powershell
Get-Content -LiteralPath .\telemetry.log -Tail 10000 | python -m app.infrastructure.telemetry_summary --p95-ms 500
```

The summary groups HTTP P95, SQL execution P95, query counts and failures
by route template. Provider events report status, latency, known token
totals and missing usage separately. They do not include prompts, output
or prices. Exit 1 indicates a route above the supplied threshold, an
incomplete response or HTTP 5xx. Exit 2 indicates no usable events or
invalid CLI options. The threshold applies to every route in the input.
Select a window and routes appropriate for the operation being monitored.

### Reproduce the checks

From `src/backend`, use the locked dev environment and disposable
PostgreSQL and Redis services via `ITOH_TEST_DATABASE_URL` and
`ITOH_TEST_REDIS_URL`. Keep these separate from application data.

- `python -m pytest -q` runs regression tests. Linux also runs the
  worker kill after commit and before Redis acknowledgement.
- `python -m pytest -q tests/test_ai_quality.py tests/test_phase_e.py tests/test_phase_e_integration.py tests/test_telemetry_summary.py`
  checks offline routing, provider handling, candidate order, SQL parity,
  query counts and telemetry. The pilot cases evaluate product guidance
  and routing to approved questions. They do not measure the quality
  of live model responses.
- `python -m tests.test_sla_pressure` compares the CPU cost of the full
  projection and the pressure helper over 10,000 calls.
- `python -m pytest -qs tests/phase_e_load.py` seeds 10,000 tickets by
  default. Set `ITOH_LOAD_TICKETS=100000` for the larger run. This opt-in
  benchmark captures the MET01 statement and compares five PostgreSQL
  plans per condition. It rolls back a test downgrade before starting
  the HTTP measurements. After 300 loopback reads across four roles,
  50 concurrent clients create tickets, add comments to one ticket and
  read lists. Each mutation is replayed with its original key. The test
  checks committed row counts in the disposable schema and records P95
  pool acquisition (including pre-ping) and cursor times for the read phase.
  See [Phase E evidence](../../docs/implementation/05-acceptance.md#phase-e-verification).

## Phase F assistant surfaces

[Surface builders](app/modules/assistant/surfaces.py) derive response layouts
from authorized turns and workspace runs. Use the [API checks](../../docs/api/README.md#phase-f-surface-contract)
after changes. Run pytest against a disposable PostgreSQL database for
test_assistant_surfaces.py, test_assistant_workspace.py and test_private_assistant.py.
The tests use controlled transports and require no Gemini credentials.
