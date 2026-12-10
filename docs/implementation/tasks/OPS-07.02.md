---
id: itoh-task-ops-07-02
title: "OPS-07.02 — Implement live-ACL vector retrieval and source validation"
type: planning
domain: development
module: delivery
tags: [tasks, planning, implementation]
priority: 1
status: planned
owner: PO
approval: needs-review
updated: 2026-11-09
authority: derived
purpose: "Define one bounded deliverable with explicit context, dependencies, ownership and verification."
---

# OPS-07.02 — Implement live-ACL vector retrieval and source validation

## 1. Identity and objective

- **Parent:** [OPS-07](../04-operations-assistant.md#ops-07); Phase B, decisions/real services.
- **Module:** knowledge/indexing.
- **Owner:** PO. **Status:** [execution board](../workflow/execution-board.md); the board is the single mutable registry.
- **Objective:** Filter readable current Published versions before retrieval/provider, recheck at output/citations and return insufficient evidence when absent.
- **Trace:** US-OPS11 (RAG); AC-OPS11; NFR22. (the subset mapped below).
- **Direct task prerequisites:** [OPS-07.01](OPS-07.01.md)
- **Mapped parent acceptance:** OPS-07 criterion 2; OPS-07 criterion 3. Parent completion requires the separate coverage and closure rules, not this task alone.
- **Rules:** [task workflow](../workflow/task-workflow.md).

## 2. Scope and expected outputs

**Included:** Filter readable current Published versions before retrieval/provider, recheck at output/citations and return insufficient evidence when absent.

**Planned output boundaries**

- src/backend/app/modules/knowledge/ and its public knowledge/indexing contracts: this task only.
- Affected Alembic migrations and domain/API/unit/integration tests.
- Existing public services/adapters may be extended narrowly; no Phase A screen rebuild.

**Excluded and phase boundary:** Implement only the named real-service/contract capability and its essential checks. Existing UI is reused; real browser wiring belongs to INT tasks. Do not perform unrelated domain work or production deployment.

Planned module paths are ownership hints, not assertions that files exist. Use the actual established package names and reuse predecessor interfaces; do not create empty scaffolds for these hints. Keep only the part of a listed module needed for this deliverable.

## 3. Embedded context package

| Existing source | Read only these sections / purpose | Authority |
| --- | --- | --- |
| [Parent acceptance](../04-operations-assistant.md#ops-07) | Criteria 2, 3 and the named objective; parent overview supplies the wider completion target | Planning |
| [requirements/business-rules.md](../../requirements/business-rules.md) | Business rule paragraphs referenced by the selected parent acceptance; retain original state and transaction invariants | Requirement / contract / design |
| [10-ai-assistant.md](../../10-ai-assistant.md) | The named intent/source/action/provider boundary relevant to the objective | Requirement / contract / design |
| [technical/architecture.md](../../technical/architecture.md) | Transactions, model boundary, events or recovery sections actually used by this deliverable | Requirement / contract / design |
| [06-acceptance-criteria.md](../../06-acceptance-criteria.md) | Only the linked parent trace AC/TC and applicable cross-cutting cases | Requirement / contract / design |
| [Dependency evidence](../workflow/execution-board.md) | Read only the named direct prerequisites' outputs/interfaces/results; their cards are linked above | Execution evidence; currently NOT RUN |
| [Parent coverage and closure](../package-task-coverage.md#ops-07) | Leaf ownership of criteria and any external frontend/integration closure | Derived planning |

Read source rules using the parent trace and the objective, not all milestone files. Use CodeGraph first for existing indexed code around `knowledge/indexing Implement live-ACL vector retrieval and source validation`. Validate current source/context at start; planned output paths are not required inputs until their producing task is done.

## 4. Preconditions

A future request authorizes the selected implementation (or this decision-refinement work), the parent is activated, one executor is assigned, named leaf dependencies are done and source context is current. Resolve the affected D-40 decision/access before its consumer; do not invent enterprise policy. Task availability does not grant provider calls, data access or deployment beyond existing authorization.

## 5. Acceptance and verification

| Observable acceptance | Required verification / expected result |
| --- | --- |
| Filter readable current Published versions before retrieval/provider, recheck at output/citations and return insufficient evidence when absent. | Test stale-vector revocation/injection/no-source with real PostgreSQL/pgvector and bounded mock embeddings; live calls retain D-39 controls. |
| Relevant selected parent rules are preserved within this deliverable; unowned outcomes remain assigned to other leaves/closure owners. | Compare actual output and failures to criteria 2, 3 in the parent and [coverage](../package-task-coverage.md#ops-07); no unrelated or partially completed predecessor is assumed. |
| This phase's source/transport boundary and failure semantics are enforced, with no false completion or sensitive output. | Use actual domain/API checks; real PostgreSQL is required for DB guarantees and fake clock for SLA. Provider mocks cover controlled branches, not A11. Record pass/fail/not-run and verify the phase exclusions above. |

**Checks to execute:** Test stale-vector revocation/injection/no-source with real PostgreSQL/pgvector and bounded mock embeddings; live calls retain D-39 controls. Use commands established by the relevant foundation task: frontend scripts in src/frontend, backend uv/check/test scripts in src/backend, or the actual documented evidence harness. Record exact commands at execution; no command/test pass is claimed in planning.

**Completion evidence:** observable result, affected source/test paths, actual check outcomes, review findings, remaining decisions and next eligible task. A service leaf may be DONE independently of later UI wiring; package-level UI acceptance is closed only by its named INT/FE owners.

## 6. Evidence and handoff

- Status: done. PO accepted the backend tested with PostgreSQL/pgvector and synthetic embedding fixtures. [Acceptance](../workflow/task-history.md#ops07-po-acceptance).
- Latest report: [OPS-07.02/attempt-01](../workflow/task-history.md#task-ops-07-02-attempt-01).
- Readability, matching index profile, publication and revision filter the SQL candidates. The answer is projected as text and version links only after revalidation. No eligible candidates returns insufficient evidence.
- An outsider caused no query embedding. The authorized reader received a version link. ACL revoked during generation hid the output and old source link despite the vector row still being present.
- Limits: a live embedding profile has not been enabled. INT-05 browser integration remains outstanding.

**Report contract:** after every actual attempt or session handoff, append a report to [task history](../workflow/task-history.md#reports) using [Format version 1](../workflow/task-history.md#entry-format), preserving its ten subsections and tables. Apply the [report validation checklist](../workflow/task-history.md#report-validation-before-handoff), then update this section with the latest report and current summary. A report may end in blocked/review/in-progress; it does not imply DONE.

Keep sections 1-5 unchanged unless a justified authorized refinement is recorded. Update this handoff after every attempt, including unfinished/blocked work; retain earlier attempt reports in history. Synchronize the execution-board state/owner and current-context latest summary/history link. Do not duplicate report bodies in the board, invent evidence or mark unrelated parent/system gates passed.

**Current closure — 2026-12-10:** task remains **done**; Parent OPS-07 is now **EPIC_DONE** after accepted/merged INT-05. [Latest closure audit](../workflow/task-history.md#phase-c-dependent-parent-closure-20261210). Earlier pending-integration handoffs below/above are historical and superseded for this gate. No new runtime test or live-provider call is claimed. Phase D gates remain separate.
