---
id: itoh-task-fnd-13-02
title: "FND-13.02 — Implement visibility-filtered event timeline query"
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

# FND-13.02 — Implement visibility-filtered event timeline query

## 1. Identity and objective

- **Parent:** [FND-13](../01-foundation.md#fnd-13); Phase B, decisions/real services.
- **Module:** tickets-sla.
- **Owner:** PO. **Status:** [execution board](../workflow/execution-board.md); the board is the single mutable registry.
- **Objective:** Expose stable event paging with authorized actor/old/new/reason and no internal note or sensitive text leakage.
- **Trace:** US30, US31; AC30, AC31. (the subset mapped below).
- **Direct task prerequisites:** [FND-13.01](FND-13.01.md)
- **Mapped parent acceptance:** FND-13 criterion 3. Parent completion requires the separate coverage and closure rules, not this task alone.
- **Rules:** [task workflow](../workflow/task-workflow.md).

## 2. Scope and expected outputs

**Included:** Expose stable event paging with authorized actor/old/new/reason and no internal note or sensitive text leakage.

**Planned output boundaries**

- src/backend/app/modules/tickets/ and modules/sla/ and its public tickets-sla contracts: this task only.
- Affected Alembic migrations and domain/API/unit/integration tests.
- Existing public services/adapters may be extended narrowly; no Phase A screen rebuild.

**Excluded and phase boundary:** Implement only the named real-service/contract capability and its essential checks. Existing UI is reused; real browser wiring belongs to INT tasks. Do not perform unrelated domain work or production deployment.

Planned module paths are ownership hints, not assertions that files exist. Use the actual established package names and reuse predecessor interfaces; do not create empty scaffolds for these hints. Keep only the part of a listed module needed for this deliverable.

## 3. Embedded context package

| Existing source | Read only these sections / purpose | Authority |
| --- | --- | --- |
| [Parent acceptance](../01-foundation.md#fnd-13) | Criteria 3 and the named objective; parent overview supplies the wider completion target | Planning |
| [requirements/business-rules.md](../../requirements/business-rules.md) | Business rule paragraphs referenced by the selected parent acceptance; retain original state and transaction invariants | Requirement / contract / design |
| [requirements/permissions-matrix.md](../../requirements/permissions-matrix.md) | Current role/record/audience rules for the named module and mid-session changes | Requirement / contract / design |
| [06-acceptance-criteria.md](../../06-acceptance-criteria.md) | Only the linked parent trace AC/TC and applicable cross-cutting cases | Requirement / contract / design |
| [technical/api-design.md](../../technical/api-design.md) | Named module operations, shared errors/version/idempotency and asynchronous outcome contract | Requirement / contract / design |
| [Dependency evidence](../workflow/execution-board.md) | Read only the named direct prerequisites' outputs/interfaces/results; their cards are linked above | Execution evidence; currently NOT RUN |
| [Parent coverage and closure](../package-task-coverage.md#fnd-13) | Leaf ownership of criteria and any external frontend/integration closure | Derived planning |

Read source rules using the parent trace and the objective, not all milestone files. Use CodeGraph first for existing indexed code around `tickets-sla Implement visibility-filtered event timeline query`. Validate current source/context at start; planned output paths are not required inputs until their producing task is done.

## 4. Preconditions

A future request authorizes the selected implementation (or this decision-refinement work), the parent is activated, one executor is assigned, named leaf dependencies are done and source context is current. Resolve the affected D-40 decision/access before its consumer; do not invent enterprise policy. Task availability does not grant provider calls, data access or deployment beyond existing authorization.

## 5. Acceptance and verification

| Observable acceptance | Required verification / expected result |
| --- | --- |
| Expose stable event paging with authorized actor/old/new/reason and no internal note or sensitive text leakage. | Test same-timestamp ordering, public/internal projections and post-transfer scope. |
| Relevant selected parent rules are preserved within this deliverable; unowned outcomes remain assigned to other leaves/closure owners. | Compare actual output and failures to criteria 3 in the parent and [coverage](../package-task-coverage.md#fnd-13); no unrelated or partially completed predecessor is assumed. |
| This phase's source/transport boundary and failure semantics are enforced, with no false completion or sensitive output. | Use actual domain/API checks; real PostgreSQL is required for DB guarantees and fake clock for SLA. Provider mocks cover controlled branches, not A11. Record pass/fail/not-run and verify the phase exclusions above. |

**Checks to execute:** Test same-timestamp ordering, public/internal projections and post-transfer scope. Use commands established by the relevant foundation task: frontend scripts in src/frontend, backend uv/check/test scripts in src/backend, or the actual documented evidence harness. Record exact commands at execution; no command/test pass is claimed in planning.

**Completion evidence:** observable result, affected source/test paths, actual check outcomes, review findings, remaining decisions and next eligible task. A service leaf may be DONE independently of later UI wiring; package-level UI acceptance is closed only by its named INT/FE owners.

## 6. Evidence and handoff

- Latest Report ID: FND-13.02/attempt-01.
- Latest history entry: [Format version 1](../workflow/task-history.md#task-fnd-13-02-attempt-01).
- Delivered: Added the paged ticket timeline with stable occurred_at/UUID ordering and current ticket scope. Requesters receive public events only. Scoped IT receives permitted actor, assignment changes and stored reasons.
- Changed paths: `tickets/timeline.py`, `tickets/assignment.py`, `tickets/lifecycle.py`, `organization/http.py`, `docs/api/openapi.json`, migration 0016, `tests/test_ticket_priority.py`
- Checks: 47 backend tests on PostgreSQL and Ruff/mypy passed.
- Review: Agent verified. Joint PO review pending.
- Remaining: Real browser and notifications remain for INT-02. Historical assignment reasons that were never stored are absent. Continuous monitoring and alert delivery belong to OPS-03/04.
- Commit/build: FND-13.02 push receipt pending.
- Next: Joint review of the two FND-13 leaves after sequential verification.


PO accepted this service leaf. [Backend delivery evidence](../workflow/task-history.md#fnd-13-backend-delivery). Parent awaits INT-02.

**Current closure — 2026-12-10:** task remains **done**; Parent FND-13 is now **EPIC_DONE** after accepted/merged INT-02. [Latest closure audit](../workflow/task-history.md#phase-c-dependent-parent-closure-20261210). Earlier pending-integration handoffs below/above are historical and superseded for this gate. No new runtime test or live-provider call is claimed. Phase D gates remain separate.
