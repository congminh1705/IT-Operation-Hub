---
id: itoh-task-fnd-16-03
title: "FND-16.03 — Implement guarded human task progress and completion"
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

# FND-16.03 — Implement guarded human task progress and completion

## 1. Identity and objective

- **Parent:** [FND-16](../01-foundation.md#fnd-16); Phase B, decisions/real services.
- **Module:** work-management.
- **Owner:** PO. **Status:** [execution board](../workflow/execution-board.md); the board is the single mutable registry.
- **Objective:** Implement allowed task lifecycle/dependencies, substantive result and remaining zero for Done; never close ticket automatically.
- **Trace:** US-OPS06; AC-OPS06; BR-14–16. (the subset mapped below).
- **Direct task prerequisites:** [FND-16.02](FND-16.02.md)
- **Mapped parent acceptance:** FND-16 criterion 2; FND-16 criterion 3. Parent completion requires the separate coverage and closure rules, not this task alone.
- **Rules:** [task workflow](../workflow/task-workflow.md).

## 2. Scope and expected outputs

**Included:** Implement allowed task lifecycle/dependencies, substantive result and remaining zero for Done; never close ticket automatically.

**Planned output boundaries**

- src/backend/app/modules/work_management/ and its public work-management contracts: this task only.
- Affected Alembic migrations and domain/API/unit/integration tests.
- Existing public services/adapters may be extended narrowly; no Phase A screen rebuild.

**Excluded and phase boundary:** Implement only the named real-service/contract capability and its essential checks. Existing UI is reused; real browser wiring belongs to INT tasks. Do not perform unrelated domain work or production deployment.

Planned module paths are ownership hints, not assertions that files exist. Use the actual established package names and reuse predecessor interfaces; do not create empty scaffolds for these hints. Keep only the part of a listed module needed for this deliverable.

## 3. Embedded context package

| Existing source | Read only these sections / purpose | Authority |
| --- | --- | --- |
| [Parent acceptance](../01-foundation.md#fnd-16) | Criteria 2, 3 and the named objective; parent overview supplies the wider completion target | Planning |
| [requirements/business-rules.md](../../requirements/business-rules.md) | Business rule paragraphs referenced by the selected parent acceptance; retain original state and transaction invariants | Requirement / contract / design |
| [requirements/permissions-matrix.md](../../requirements/permissions-matrix.md) | Current role/record/audience rules for the named module and mid-session changes | Requirement / contract / design |
| [06-acceptance-criteria.md](../../06-acceptance-criteria.md) | Only the linked parent trace AC/TC and applicable cross-cutting cases | Requirement / contract / design |
| [requirements/conceptual-data-model.md](../../requirements/conceptual-data-model.md) | Named module entities, lifecycle, ownership and reviewed constraints | Requirement / contract / design |
| [Dependency evidence](../workflow/execution-board.md) | Read only the named direct prerequisites' outputs/interfaces/results; their cards are linked above | Execution evidence; currently NOT RUN |
| [Parent coverage and closure](../package-task-coverage.md#fnd-16) | Leaf ownership of criteria and any external frontend/integration closure | Derived planning |

Read source rules using the parent trace and the objective, not all milestone files. Use CodeGraph first for existing indexed code around `work-management Implement guarded human task progress and completion`. Validate current source/context at start; planned output paths are not required inputs until their producing task is done.

## 4. Preconditions

A future request authorizes the selected implementation (or this decision-refinement work), the parent is activated, one executor is assigned, named leaf dependencies are done and source context is current. Resolve the affected D-40 decision/access before its consumer; do not invent enterprise policy. Task availability does not grant provider calls, data access or deployment beyond existing authorization.

## 5. Acceptance and verification

| Observable acceptance | Required verification / expected result |
| --- | --- |
| Implement allowed task lifecycle/dependencies, substantive result and remaining zero for Done; never close ticket automatically. | Test premature start, Blocked load, invalid Done/cancel and persisted ticket state independence. |
| Relevant selected parent rules are preserved within this deliverable; unowned outcomes remain assigned to other leaves/closure owners. | Compare actual output and failures to criteria 2, 3 in the parent and [coverage](../package-task-coverage.md#fnd-16); no unrelated or partially completed predecessor is assumed. |
| This phase's source/transport boundary and failure semantics are enforced, with no false completion or sensitive output. | Use actual domain/API checks; real PostgreSQL is required for DB guarantees and fake clock for SLA. Provider mocks cover controlled branches, not A11. Record pass/fail/not-run and verify the phase exclusions above. |

**Checks to execute:** Test premature start, Blocked load, invalid Done/cancel and persisted ticket state independence. Use commands established by the relevant foundation task: frontend scripts in src/frontend, backend uv/check/test scripts in src/backend, or the actual documented evidence harness. Record exact commands at execution; no command/test pass is claimed in planning.

**Completion evidence:** observable result, affected source/test paths, actual check outcomes, review findings, remaining decisions and next eligible task. A service leaf may be DONE independently of later UI wiring; package-level UI acceptance is closed only by its named INT/FE owners.

## 6. Evidence and handoff

- Latest Report ID: FND-16.03/attempt-01.
- Latest history entry: [Format version 1](../workflow/task-history.md#task-fnd-16-03-attempt-01).
- Delivered: Implemented guarded manual task lifecycle. Readiness and start recheck predecessors and reservations, Blocked retains capacity, and Done requires a valid human result and zero remaining minutes. Management cancellation checks successor impact. Task terminal outcomes release reservations while retaining history and leave the ticket unchanged.
- Changed files: `work_management/lifecycle.py`, `allocation.py`, `service.py`, migration 0023, OpenAPI and `tests/test_manual_task_lifecycle.py`
- Checks: 56 backend tests passed on PostgreSQL 18.7. Verified premature start, dependency guard, Blocked capacity, reasoned resume, invalid Done/cancel, terminal history and persisted ticket independence. Scoped FastAPI OpenAPI comparison and five contract tests passed.
- Review: Agent verified. Joint PO acceptance pending.
- Remaining: Real browser and affected-work delivery belong to INT-03. Manual actions do not activate the Draft plan; DAG authoring and activation remain in the workflow package.
- Commit/build: FND-16.03 push receipt pending.
- Next: Joint review of all three FND-16 leaves. Full Parent closure depends on INT-03.


PO previously accepted this service leaf. [Backend delivery](../workflow/task-history.md#fnd-16-backend-delivery). Parent awaits INT-03.

**Current closure — 2026-12-10:** task remains **done**; Parent FND-16 is now **EPIC_DONE** after accepted/merged INT-03. [Latest closure audit](../workflow/task-history.md#phase-c-dependent-parent-closure-20261210). Earlier pending-integration handoffs below/above are historical and superseded for this gate. No new runtime test or live-provider call is claimed. Phase D gates remain separate.
