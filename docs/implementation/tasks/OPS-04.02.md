---
id: itoh-task-ops-04-02
title: "OPS-04.02 — Implement own notification paging and idempotent read"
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

# OPS-04.02 — Implement own notification paging and idempotent read

## 1. Identity and objective

- **Parent:** [OPS-04](../04-operations-assistant.md#ops-04); Phase B, decisions/real services.
- **Module:** notifications.
- **Owner:** PO. **Status:** [execution board](../workflow/execution-board.md); the board is the single mutable registry.
- **Objective:** Query own list/count/readAt and recheck current target access before preview/link; repeated read changes no other user state.
- **Trace:** US16 (notification), US33, US34; AC16, AC33, AC34. (the subset mapped below).
- **Direct task prerequisites:** [OPS-04.01](OPS-04.01.md)
- **Mapped parent acceptance:** OPS-04 criterion 2. Parent completion requires the separate coverage and closure rules, not this task alone.
- **Rules:** [task workflow](../workflow/task-workflow.md).

## 2. Scope and expected outputs

**Included:** Query own list/count/readAt and recheck current target access before preview/link; repeated read changes no other user state.

**Planned output boundaries**

- src/backend/app/modules/notifications/ and its public notifications contracts: this task only.
- Affected Alembic migrations and domain/API/unit/integration tests.
- Existing public services/adapters may be extended narrowly; no Phase A screen rebuild.

**Excluded and phase boundary:** Implement only the named real-service/contract capability and its essential checks. Existing UI is reused; real browser wiring belongs to INT tasks. Do not perform unrelated domain work or production deployment.

Planned module paths are ownership hints, not assertions that files exist. Use the actual established package names and reuse predecessor interfaces; do not create empty scaffolds for these hints. Keep only the part of a listed module needed for this deliverable.

## 3. Embedded context package

| Existing source | Read only these sections / purpose | Authority |
| --- | --- | --- |
| [Parent acceptance](../04-operations-assistant.md#ops-04) | Criteria 2 and the named objective; parent overview supplies the wider completion target | Planning |
| [requirements/business-rules.md](../../requirements/business-rules.md) | Business rule paragraphs referenced by the selected parent acceptance; retain original state and transaction invariants | Requirement / contract / design |
| [requirements/permissions-matrix.md](../../requirements/permissions-matrix.md) | Current role/record/audience rules for the named module and mid-session changes | Requirement / contract / design |
| [06-acceptance-criteria.md](../../06-acceptance-criteria.md) | Only the linked parent trace AC/TC and applicable cross-cutting cases | Requirement / contract / design |
| [technical/api-design.md](../../technical/api-design.md) | Named module operations, shared errors/version/idempotency and asynchronous outcome contract | Requirement / contract / design |
| [Dependency evidence](../workflow/execution-board.md) | Read only the named direct prerequisites' outputs/interfaces/results; their cards are linked above | Execution evidence; currently NOT RUN |
| [Parent coverage and closure](../package-task-coverage.md#ops-04) | Leaf ownership of criteria and any external frontend/integration closure | Derived planning |

Read source rules using the parent trace and the objective, not all milestone files. Use CodeGraph first for existing indexed code around `notifications Implement own notification paging and idempotent read`. Validate current source/context at start; planned output paths are not required inputs until their producing task is done.

## 4. Preconditions

A future request authorizes the selected implementation (or this decision-refinement work), the parent is activated, one executor is assigned, named leaf dependencies are done and source context is current. Resolve the affected D-40 decision/access before its consumer; do not invent enterprise policy. Task availability does not grant provider calls, data access or deployment beyond existing authorization.

## 5. Acceptance and verification

| Observable acceptance | Required verification / expected result |
| --- | --- |
| Query own list/count/readAt and recheck current target access before preview/link; repeated read changes no other user state. | Test forged recipient/read IDs and revoked-link generic projection. |
| Relevant selected parent rules are preserved within this deliverable; unowned outcomes remain assigned to other leaves/closure owners. | Compare actual output and failures to criteria 2 in the parent and [coverage](../package-task-coverage.md#ops-04); no unrelated or partially completed predecessor is assumed. |
| This phase's source/transport boundary and failure semantics are enforced, with no false completion or sensitive output. | Use actual domain/API checks; real PostgreSQL is required for DB guarantees and fake clock for SLA. Provider mocks cover controlled branches, not A11. Record pass/fail/not-run and verify the phase exclusions above. |

**Checks to execute:** Test forged recipient/read IDs and revoked-link generic projection. Use commands established by the relevant foundation task: frontend scripts in src/frontend, backend uv/check/test scripts in src/backend, or the actual documented evidence harness. Record exact commands at execution; no command/test pass is claimed in planning.

**Completion evidence:** observable result, affected source/test paths, actual check outcomes, review findings, remaining decisions and next eligible task. A service leaf may be DONE independently of later UI wiring; package-level UI acceptance is closed only by its named INT/FE owners.

## 6. Evidence and handoff

- Current status: done following [PO acceptance](../workflow/task-history.md#ai08-ops04-po-acceptance). The prior evidence below records the state at verification.

- Status: review; backend complete, PO acceptance pending.
- Latest Report ID: OPS-04.02/attempt-01.
- Latest history entry: [Report and acceptance evidence](../workflow/task-history.md#task-ops-04-02-attempt-01).
- Delivered: own paginated inbox/total/unread_count, idempotent read_at, current target authorization on list and read replay. Revoked access produces generic content and no resource link. No recipient impersonation.
- Main paths: notifications/read.py, organization/http.py, main.py validation; static OpenAPI, contract generator and frontend generated types; test_notifications.py and test_runtime_openapi.py.
- Checks: full backend 105 passed / 1 Linux-only skipped, then final affected suite 12 passed (including an additional validation check). Ruff/mypy, 23-operation contract check, frontend typecheck and 14 API adapter tests passed.
- API: GET /api/v1/notifications; POST /api/v1/notifications/{id}/read. Existing session/CSRF/Origin/idempotency required as applicable. Own scope for all four human roles. Errors 401/403/404/409/422/503, safe no-store responses.
- Review: Codex self-review; PO has not accepted OPS-04 yet. No known scoped backend blocker.
- Limits: no persistent DEMO account/server created; synthetic test sessions are removed with each schema. Browser binding and Parent closure remain INT-02/INT-06. Migration downgrade and production deployment not run.
- Git: phase-b/ops-04-authorized-notifications; final SHA/push in current-context delivery record.
- Next: joint PO acceptance and Parent delivery, then separately authorized next work. INT-02.01 also requires OPS-05.03; do not treat OPS-04 alone as enough.

**Current closure — 2026-12-10:** task remains **done**; Parent OPS-04 is now **EPIC_DONE** after accepted/merged INT-02, INT-06. [Latest closure audit](../workflow/task-history.md#phase-c-dependent-parent-closure-20261210). Earlier pending-integration handoffs below/above are historical and superseded for this gate. No new runtime test or live-provider call is claimed. Phase D gates remain separate.
