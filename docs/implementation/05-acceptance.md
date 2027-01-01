---
id: itoh-implementation-05-acceptance
title: "M5 — Acceptance and operational handover"
type: planning
domain: development
module: delivery
tags: [implementation, backlog, traceability]
priority: 1
status: planned
owner: PO
approval: needs-review
updated: 2026-12-21
authority: derived
purpose: "Summarize group scope, completion criteria, child tasks and handoff."
---

# M5 — Acceptance and operational handover

**QA-05 • EPIC_DONE** — PO đã nghiệm thu 3/3 task **DONE** ngày 12/12/2026. A13 đạt trong diễn tập cô lập. [Nghiệm thu](workflow/task-history.md#qa05-po-acceptance). Phase D chờ merge QA-05.




Phase D/M5 groups collect actual integrated quality, acceptance and recovery evidence after the named integration outputs. Failed/unavailable checks remain open; designs or mock success do not establish application acceptance.

These are group/epic summaries. Each heading names the group goal. Implementation context, file boundaries, detailed checks and handoff evidence live in the linked task files. The [task workflow](workflow/task-workflow.md) defines the shared completion rule: every child and group criterion must pass, including any external integration closure. [Execution board](workflow/execution-board.md) owns task status/owner; [package registry](README.md#4-task-tracker) owns epic state. QA-01 evidence is recorded in its technical handoff (review); other QA groups remain **NOT RUN**.

<a id="qa-01"></a>

## QA-01 — Complete CI, contracts and reproducible release checks

**Scope:** Clean full-stack CI/contracts and migration/release compatibility evidence.

**Trace:** NFR14, NFR17; A13 (build).

**Completion criteria**

1. Frozen dependencies, lint/type/build, meaningful unit/integration/browser suites run on clean environment.
2. Export runtime OpenAPI and verify reviewed contract/generated TypeScript drift, including all implemented operations/projections.
3. Validate empty/upgrade migrations and frontend/API/worker compatibility; persist artifact/version/command evidence.

**Child tasks:** [QA-01.01](tasks/QA-01.01.md), [QA-01.02](tasks/QA-01.02.md).

**Handoff:** Verified outputs feed [QA-02](05-acceptance.md#qa-02), [QA-03](05-acceptance.md#qa-03) through the exact leaf dependencies. [Criterion owners and closure](package-task-coverage.md#qa-01).

**Technical handoff 2026-12-11:** QA-01.01/.02 review, Parent EPIC_IN_PROGRESS, PO pending. Hosted CI48612407434 success on source43f14fd;strict180 app+tests,Linux backend168/0skip/no warnings,frontend137/native14;installed-wheel migration6 cases verified. Earlier typing/warning/CI gaps resolved. [Latest FINAL REPORT](workflow/task-history.md#task-qa-01-01-attempt-03). No QA-02 started.

**PO acceptance 2026-12-11:** QA-01.01/.02 **DONE**, Parent **EPIC_DONE**; all three criteria verified and accepted. [Acceptance and delivery](workflow/task-history.md#qa01-po-acceptance). Parent [PR #97](https://github.com/congminh1705/IT-Operation-Hub/pull/97) open; acceptance25b786d pushed. Later QA/release remains separate.

<a id="qa-02"></a>

## QA-02 — Verify integrated authorization and failure recovery

**Scope:** Integrated access, concurrency/outage and manual-core continuity evidence.

**Trace:** AC-X01–03, AC-X06, AC-X08–10; NFR01–06, NFR18–25; A5–A10.

**Completion criteria**

1. Direct API cross-role/team/ID/session/CSRF tests cover counts/files/notes/chats/KB/history/actions, including revocation mid-call.
2. Inject two-worker races, stale approvals, broker loss, postcommit crash, invalid model output and provider outage; no duplicate effects/overbooking/partial commits.
3. Core forms/SLA/manual work remain usable during AI failure; record defects with reproducible evidence.

**Child tasks:** [QA-02.01](tasks/QA-02.01.md), [QA-02.02](tasks/QA-02.02.md), [QA-02.03](tasks/QA-02.03.md).

**Handoff:** Verified outputs feed [QA-04](05-acceptance.md#qa-04) through the exact leaf dependencies. [Criterion owners and closure](package-task-coverage.md#qa-02).

**Technical handoff2026-12-11:** QA-02.01/.02/.03 review,Parent EPIC_IN_PROGRESS,PO pending. Hosted regression169 pass,strict181 and native14;targeted authorization,concurrency,combined-outage and task-specific browser proofs retained. [FINAL REPORT](workflow/task-history.md#task-qa-02-03-attempt-02). No later QA Parent started.

**PO acceptance2026-12-11:** QA-02.01/.02/.03 **DONE**,Parent **EPIC_DONE**. [Acceptance/delivery](workflow/task-history.md#qa02-po-acceptance). All mapped criteria accepted;[Parent PR #98](https://github.com/congminh1705/IT-Operation-Hub/pull/98) open,not merged;acceptance f32f906 pushed. Later QA gates remain separate.

<a id="qa-03"></a>

## QA-03 — Verify responsive accessibility and measured performance

**Scope:** Responsive accessibility, resilient interaction and measured performance evidence.

**Trace:** AC-X02–07, AC-X10; NFR07–12, NFR16, NFR26.

**Completion criteria**

1. Exercise main role flows at 320/390/768/1440, 200% zoom, keyboard/focus/reduced motion; board/DAG alternatives preserve tasks.
2. Check login states, safe drafts/conflicts, active-tab polling/cache switch and workspace no-approval behavior.
3. Measure agreed environment/data/load and p95/scan lag, separate provisional targets from actual results; no static-image accessibility claim.

**Child tasks:** [QA-03.01](tasks/QA-03.01.md), [QA-03.02](tasks/QA-03.02.md), [QA-03.03](tasks/QA-03.03.md).

**Handoff:** Verified outputs feed [QA-04](05-acceptance.md#qa-04) through the exact leaf dependencies. [Criterion owners and closure](package-task-coverage.md#qa-03).

**PO acceptance2026-12-12:** QA-03.01/.02/.03 **DONE**,Parent **EPIC_DONE**.[Acceptance/delivery](workflow/task-history.md#qa03-po-acceptance).All owned criteria accepted with documented measurement/certification boundaries;[Parent PR #99](https://github.com/congminh1705/IT-Operation-Hub/pull/99) open,not merged;acceptance a5a9ecb pushed.No QA-04 started.

<a id="qa-04"></a>

## QA-04 — Run complete MVP journeys and real-model acceptance

**Scope:** Complete native/live-model journeys and reconciled MVP acceptance results.

**Trace:** AC01–47, AC-X01–10, AC-OPS01–12, AC-AI01–08; A1–A12.

**Completion criteria**

1. Run requester→IT→requester acceptance, D-29 account request/provisioning, assets, workforce/absence/approval, KB and confirmed assistant actions.
2. Cover TC-OPS01–12/TC-AI01–18 including actual RAG/assistant behavior and persisted real-model effects; reuse valid AI-08 evidence without unnecessary paid reruns.
3. Record every AC/gate as pass/fail/not-run with commit/environment/evidence; keep D-39 aggregate budget across milestones and report unavailable live validation instead of claiming A11.

**Child tasks:** [QA-04.01](tasks/QA-04.01.md), [QA-04.02](tasks/QA-04.02.md), [QA-04.03](tasks/QA-04.03.md).

**Handoff:** Verified outputs feed [QA-05](05-acceptance.md#qa-05) through the exact leaf dependencies. [Criterion owners and closure](package-task-coverage.md#qa-04).

PO đã nghiệm thu QA-04 ngày 12/12/2026. QA-04.01, QA-04.02 và QA-04.03 **DONE**. Parent **EPIC_DONE**.  [Nghiệm thu](workflow/task-history.md#qa04-po-acceptance). [PR #100](https://github.com/congminh1705/IT-Operation-Hub/pull/100) đã merge vào main tại 8f6911e. Commit nghiệm thu 0be485f đã push và xác minh trên GitHub.

<a id="qa-05"></a>

## QA-05 — Rehearse release, backup/restore and finish handover

**Scope:** Controlled release, isolated restore rehearsal and operations handover.

**Trace:** A13; AC-X08, AC-X09; NFR04, NFR21, NFR24.

**Completion criteria**

1. Document clean setup, authorized bootstrap, one migration runner, controlled startup/health and policy pause/resume on target-like isolated environment.
2. Restore PostgreSQL/private files consistently with workers/egress blocked; verify references, SLA snapshots, outbox/dedup and usage so successful actions are not replayed.
3. Record measured RPO/RTO versus agreed targets, release/recovery owners and remaining production decisions; final handover includes actual results, not a deployment claim.

**Child tasks:** [QA-05.01](tasks/QA-05.01.md), [QA-05.02](tasks/QA-05.02.md), [QA-05.03](tasks/QA-05.03.md).

**Handoff:** Deliver measured release/recovery evidence and runbooks to the project owner. Keep unresolved production decisions visible; deployment requires its own authorization. [Criterion owners and closure](package-task-coverage.md#qa-05).

## Phase E verification

This report covers the local working tree based on main at 698ab628.
It records engineering checks separately from product acceptance. See
[reproduction instructions](../../src/backend/README.md#phase-e-backend-verification).

### Scope and checks

| Work | Evidence | Boundary |
| --- | --- | --- |
| E-C01 | PostgreSQL classifies unfinished tickets and returns the four independently paged technician lists. SQL matched the full SLA projection across 96 combinations plus the seed. | Exact counts still evaluate all scoped unfinished rows. |
| E-C02 | Daily, cohort and workload aggregation runs in PostgreSQL. MET21 reads activations, task membership and assignment history in batches. All 18 management report paths kept their statement counts when the fixture grew from 1 to 100 tickets with plans. | A separate approval fixture now covers shared-policy batches. See the follow-up below. |
| E-C03 | Model and migration both declare ix_ticket_order on created_at DESC and id. The test ran a 0049 to 0048 downgrade in a transaction and verified index restoration after rollback. | A real upgrade needs a maintenance window. |
| E-C04 | Request IDs match error responses, structured logs report database timings and provider outcomes, and the outbox event ID links staging to delivery attempts. Tests check safe fields, missing usage and summary alerts. | Requires log collection in deployment. No external alerts were sent. |
| E-C05 | Thirteen domain registrars share one RouteContext. The sorted OpenAPI document has 107 paths and retained SHA-256 a986b9388ec77c4c0befa71e4f5cae1f4068effa83ae8810fe42a30a86ec056c. | Runtime response headers and error messages are also covered by targeted tests. |
| E-C06 | Offline tests include 36 synthetic prompt variants, a context-dependent follow-up, five provider outcomes, 120 candidate permutations and three invalid evidence sets. | These cases test routing, grounding constraints and validation. The separate pilot below covers one live generation. |
| E-C07 | Disposable PostgreSQL, real Uvicorn loopback HTTP, 50 distinct authenticated sessions across four roles, six reads per session. | Excludes login time, reverse proxy, writes and third-party services. |
| E-C08 | Final Windows run passed 236 tests in 191.43 seconds. The Linux-only worker crash test passed separately with one durable effect after Redis redelivery. Ruff, strict mypy on 214 files, TypeScript and all 143 frontend unit tests passed. | The load benchmark is opt-in and was run separately at both sizes. Production deployment and live model evaluation remain outside these checks. |

### Mixed HTTP run

P95 in milliseconds, nearest rank. Each population used a separate run.
Each seed copies the same open ticket into a single team. Requester
sessions do not own the seed. Counts represent requests per population.

| Operation | Requests | 10,000 tickets | 100,000 tickets |
| --- | ---: | ---: | ---: |
| Requester dashboard | 24 | 323.4 | 528.0 |
| Technician dashboard | 26 | 367.2 | 978.0 |
| Notifications | 50 | 319.3 | 521.2 |
| MET01 | 26 | 319.0 | 514.6 |
| MET02 | 24 | 314.1 | 522.8 |
| MET03 | 24 | 338.9 | 627.6 |
| MET06 | 26 | 335.6 | 582.1 |
| Ticket list | 100 | 316.3 | 534.2 |

All 600 reads returned HTTP 200. Both dashboard paths stayed below the
proposed 2,000 ms target. At 100,000 tickets the general 500 ms read
target was missed. Repeat under representative traffic before rollout.
The highest latencies were in technician and SLA reads. Profile pool
wait and query execution separately before changing concurrency settings.

### MET01 diagnostics

| Measurement | 10,000 tickets | 100,000 tickets |
| --- | ---: | ---: |
| Median database execution with index, ms | 2.500 | 15.014 |
| Median database execution without index, ms | 5.202 | 32.155 |
| Shared buffer hits with / without index | 872 / 1,620 | 7,816 / 15,584 |
| In-process P95 with 5 threads, ms | 82.2 | 154.2 |
| In-process P95 with 50 threads, ms | 486.9 | 1,554.5 |

The database figures use five EXPLAIN ANALYZE runs per condition on the
first page. The in-process test uses a single Admin session, 100 reads
per concurrency level and the first ten pages. It measures a different
workload from the mixed HTTP run. Neither result predicts production capacity.


### Follow-up verification on 21 December 2026

The measurements above are the earlier baseline. The following run adds
pool and SQL timings, then a separate mixed read/write phase. The
new report validation and management scope changes preserve the public
API. IT Manager ticket and warranty summaries use ORGANIZATION.
Coordination uses VISIBLE_TEAMS for IT Managers. MET22 keeps its
shared provider ledger scope. A team filter still narrows the selected
report data.

The follow-up Windows regression passed 237 tests in 205.95 seconds.
One Linux-only SIGKILL case was skipped. Its earlier pass predates these
changes. Ruff and strict mypy passed and the OpenAPI digest was unchanged.

#### Approval and worker checks

- MET19 reads visibility, snapshot versions, carryovers and workforce
  versions in batches. MET20 loads override references together. The
  regression expands one approved and one pending proposal by 99 of
  each. SQL counts remain unchanged for this population. The test
  checks totals, superseded decisions and revoked team membership.
  Distinct live policy grants still require separate authority checks.
- A subprocess runs Celery logging setup at WARNING and checks that
  the application telemetry event passes while an unrelated INFO
  message stays suppressed. The change takes effect on worker restart.

#### Concurrent local measurements

Each size uses 50 independent sessions. The first phase makes 300
loopback reads. SQL timings cover 1,328 individual cursor executions.
Pool timings cover 300 acquisitions including connection validation.
The second phase starts 25 reads, 12 ticket creates and 13 public
comments on one ticket concurrently. Each write is replayed with its
original idempotency key. Final database counts confirmed exactly 12
additional tickets and 13 comments at each size. Replay time is excluded
from the initial write measurements.

| P95 in milliseconds | 10,000 tickets | 100,000 tickets |
|---|---:|---:|
| Pool acquisition including pre-ping | 7.0 | 54.7 |
| SQL cursor execution | 9.4 | 60.9 |
| Technician dashboard | 343.4 | 1,013.7 |
| Requester dashboard | 310.6 | 474.6 |
| Notification list | 307.7 | 517.6 |
| Ticket list | 305.2 | 511.2 |
| MET01 | 298.1 | 530.2 |
| MET02 | 304.0 | 538.9 |
| MET03 | 319.6 | 626.3 |
| MET06 | 341.8 | 608.9 |
| Ticket read during writes | 479.4 | 432.0 |
| Ticket create | 1,105.6 | 1,154.1 |
| Concurrent comment | 745.9 | 769.8 |

The 100,000-ticket run misses the proposed 500 ms general read target.
Pool acquisition and SQL both increased. These percentiles have different
sample populations and cannot be added or subtracted to estimate application
time. Client scheduling, server queueing, connection validation and response
decoding are not isolated. Increasing the connection count needs a separate
controlled comparison. The write samples are small and include contention
on a single ticket.

#### Live Wi-Fi pilot

One authorized generation used the synthetic Sao Mai Wi-Fi guide after
checking read access, with source revalidation after the response. The
separate 24-hour quota window retained the previous ledger, limited to
three calls and 15,000 tokens. The existing 60 percent assistant share
permits one call. Gemini 3.5 Flash Lite returned the expected guide ID,
airplane-mode check, reconnect instructions and escalation to a network
incident. Provider time was 3,301 ms, with 146 input and 120 output tokens.
The verified-free local ledger settled at zero. This was a direct generation
through the project budget and transport adapters with a verified guide.
It does not evaluate vector retrieval, chat UI, general accuracy or billing
outside the local ledger. The original chat window was not extended.

## Phase F verification

Local Chrome smoke checks used authenticated local accounts and synthetic
conversation responses. At 375 CSS pixels the page width stayed within the
viewport for all four roles. The report meter appeared for Admin and IT Manager
only. Requester and Technician saw a restricted-access message in place of
the report content. Clarification focused the composer for all four accounts.
The frontend suite passed 154 tests, including eleven catalog tests. TypeScript
and lint checks passed for the changes. No live model call or write was required. Repeat with an authorized pilot
conversation before release to verify real report data, the draft handoff and
confirmation recovery together. See the [catalog tests](../../src/frontend/src/features/assistant/surface-catalog.test.ts).

### Backend integration checks

Chrome rendered all three existing local requester turns from the rebuilt API,
including a cited answer, a guide and a clarification. Synthetic run responses
rendered Plan, Proposal and Candidate for both management roles in a 313 px
panel without horizontal overflow. All 133 runtime operations matched OpenAPI.
The generated client check covered 74 operations. The checks above did not
submit a new live Gemini request.

The Windows PostgreSQL suite passed 238 tests and skipped four. A separate
isolated Redis run passed all nine tests in the notification, outbox delivery
and SLA scanner groups, covering three of the skips. The Linux SIGKILL test subsequently passed in Docker with
isolated PostgreSQL and Redis. After a worker died between commit and ACK,
Redis unacknowledged deliveries went from one to zero and the durable effect
count remained one. The regenerated TypeScript contract passed Prettier and
the generator freshness check.

The ticket preview, confirmation and recovery tests used
isolated records. The frontend production build and five API contract tests
passed. The existing pilot already used the single assistant request allowed
by its 60 percent share. A fresh embedding and generation require a separately
authorized quota window.

### Phase F follow-up

The requester form retained its title after collapsing and reopening. The impact
selector displayed Vietnamese while preserving MEDIUM. Chrome measured no
horizontal overflow at 320, 375 and 1440 px. Synthetic MET08 turns at 375 px
showed the average for both management roles and suppressed management data for
requesters and technicians. Synthetic run panels displayed scoped workload.
The focused PostgreSQL run passed 25 assistant tests. All six API contract tests,
the generated-client check, TypeScript and the production build passed.
These checks used no new provider requests.

## Phase F.2 verification

Chrome used four local demo accounts. Real messages returned ApprovalList,
TicketList, TaskQueue and SlaOverview at 1440, 375 and 320 CSS pixels.
The manager's local snapshot had ten overdue tickets. Filtering Mạng returned
seven. The dispatch follow-up returned four tasks. The technician account had
no eligible tasks. A PostgreSQL integration fixture separately verified the
assigned Ready task, clock projection, authorization, history and follow-ups
without a provider. The smoke test created local conversations and submitted
no assignment or task transitions. The candidate selector was not populated
in the live dataset. The API and UI still require a feasible candidate and
explicit confirmation. No new live Gemini acceptance is claimed.

At 375 px, controlled Chrome responses supplied a Ready task and two feasible
candidates. Start and Block opened the corresponding native transition forms.
The allocation selector picked the earlier finishing candidate. Neither form
was submitted. The frontend suite passed 156 tests and the production build
completed. The focused backend run passed 37 tests, followed by another pass
of the business integration test after adding admin totals and SLA clocks.
All 133 runtime operations and the 74-operation generated contract matched.

### Phase F.2 follow-up verification (2026-12-21)

The focused PostgreSQL run passed 39 tests. Coverage includes topic resumption,
warranty filtering, another user's access and replay after asset return.
Run tests/qa_phase_f2.py explicitly with pytest against a dedicated test database.
At 375 px Chrome used the local frontend with API requests routed through
FastAPI TestClient. The test submitted a task start and a separate assignment
and verified both database changes. The frontend passed 156 tests and the
production build.

A separate local requester conversation used a synthetic Wi-Fi question and
one indexed guide. Gemini embedding and generation succeeded. The answer
contained Message and Sources with one citation. The isolated 24-hour window
(4 calls, 30,000 tokens) was disabled after the two authorized assistant calls.
Generation recorded 146 input and 128 output tokens. Embedding usage remained
unknown, so the ledger cannot establish the combined token count or cost.
