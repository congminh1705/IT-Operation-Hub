---
id: itoh-task-ops-15-02
title: "OPS-15.02 — Wire trusted workspace forms and outcome projections"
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

# OPS-15.02 — Wire trusted workspace forms and outcome projections

## 1. Identity and objective

- **Parent:** [OPS-15](../04-operations-assistant.md#ops-15); Phase B, decisions/real services.
- **Module:** ai_assistant/workspace.
- **Owner:** PO. **Status:** [execution board](../workflow/execution-board.md); the board is the single mutable registry.
- **Objective:** Align existing Phase A chat/suggestions/forms/detail/stepper interfaces with scoped domain outcomes; keep full exception diff and separate decision/effect semantics.
- **Trace:** US-AI03 (workspace); AC-AI03; D-42; NFR26. (the subset mapped below).
- **Direct task prerequisites:** [OPS-15.01](OPS-15.01.md)
- **Mapped parent acceptance:** OPS-15 criterion 1; OPS-15 criterion 3. Parent completion requires the separate coverage and closure rules, not this task alone.
- **Rules:** [task workflow](../workflow/task-workflow.md).

## 2. Scope and expected outputs

**Included:** Align existing Phase A chat/suggestions/forms/detail/stepper interfaces with scoped domain outcomes; keep full exception diff and separate decision/effect semantics.

**Planned output boundaries**

- src/backend/app/modules/ai_assistant/ and its public ai_assistant/workspace contracts: this task only.
- Affected Alembic migrations and domain/API/unit/integration tests.
- Existing public services/adapters may be extended narrowly; no Phase A screen rebuild.

**Excluded and phase boundary:** Implement only the named real-service/contract capability and its essential checks. Existing UI is reused; real browser wiring belongs to INT tasks. Do not perform unrelated domain work or production deployment.

Planned module paths are ownership hints, not assertions that files exist. Use the actual established package names and reuse predecessor interfaces; do not create empty scaffolds for these hints. Keep only the part of a listed module needed for this deliverable.

## 3. Embedded context package

| Existing source | Read only these sections / purpose | Authority |
| --- | --- | --- |
| [Parent acceptance](../04-operations-assistant.md#ops-15) | Criteria 1, 3 and the named objective; parent overview supplies the wider completion target | Planning |
| [ai/use-cases-stories-and-acceptance.md](../../ai/use-cases-stories-and-acceptance.md) | The linked assistant AC/TC and trusted action/audience behavior | Requirement / contract / design |
| [07-uiux-specification.md](../../07-uiux-specification.md) | The named screen/interaction and its validation/conflict/responsive behavior | Requirement / contract / design |
| [design/design-system.md](../../design/design-system.md) | Reusable components, visual tokens and accessibility for changed UI | Requirement / contract / design |
| [04-information-architecture.md](../../04-information-architecture.md) | Only the named objective, trace IDs and selected parent rules | Requirement / contract / design |
| [Dependency evidence](../workflow/execution-board.md) | Read only the named direct prerequisites' outputs/interfaces/results; their cards are linked above | Execution evidence; currently NOT RUN |
| [Parent coverage and closure](../package-task-coverage.md#ops-15) | Leaf ownership of criteria and any external frontend/integration closure | Derived planning |

Read source rules using the parent trace and the objective, not all milestone files. Use CodeGraph first for existing indexed code around `ai_assistant/workspace Wire trusted workspace forms and outcome projections`. Validate current source/context at start; planned output paths are not required inputs until their producing task is done.

## 4. Preconditions

A future request authorizes the selected implementation (or this decision-refinement work), the parent is activated, one executor is assigned, named leaf dependencies are done and source context is current. Resolve the affected D-40 decision/access before its consumer; do not invent enterprise policy. Task availability does not grant provider calls, data access or deployment beyond existing authorization.

## 5. Acceptance and verification

| Observable acceptance | Required verification / expected result |
| --- | --- |
| Align existing Phase A chat/suggestions/forms/detail/stepper interfaces with scoped domain outcomes; keep full exception diff and separate decision/effect semantics. | Contract-test normal/exception/unknown outcomes and approved-not-success; real UI adapter wiring is INT-05. |
| Relevant selected parent rules are preserved within this deliverable; unowned outcomes remain assigned to other leaves/closure owners. | Compare actual output and failures to criteria 1, 3 in the parent and [coverage](../package-task-coverage.md#ops-15); no unrelated or partially completed predecessor is assumed. |
| This phase's source/transport boundary and failure semantics are enforced, with no false completion or sensitive output. | Use actual domain/API checks; real PostgreSQL is required for DB guarantees and fake clock for SLA. Provider mocks cover controlled branches, not A11. Record pass/fail/not-run and verify the phase exclusions above. |

**Checks to execute:** Contract-test normal/exception/unknown outcomes and approved-not-success; real UI adapter wiring is INT-05. Use commands established by the relevant foundation task: frontend scripts in src/frontend, backend uv/check/test scripts in src/backend, or the actual documented evidence harness. Record exact commands at execution; no command/test pass is claimed in planning.

**Completion evidence:** observable result, affected source/test paths, actual check outcomes, review findings, remaining decisions and next eligible task. A service leaf may be DONE independently of later UI wiring; package-level UI acceptance is closed only by its named INT/FE owners.

## 6. Evidence and handoff

- Status: done. PO accepted the backend delivery on 2026-12-04. [Acceptance record](../workflow/task-history.md#ops15-po-acceptance). Delivery: [PR #86](https://github.com/congminh1705/IT-Operation-Hub/pull/86) (open).
- Latest report: [OPS-15.02/attempt-01](../workflow/task-history.md#task-ops-15-02-attempt-01).
- Delivered result: The run detail includes before/after data, proposed slots, task and ticket identifiers, source versions, decision status and execution status. Ordered steps expose current/future/committed/failed/unknown effects based on stored evidence. OpenAPI and generated TypeScript now include both workspace reads, alongside existing chat and trusted forms.
- Evidence: [API fixtures](../../../src/backend/tests/test_assistant_workspace.py), 15 passed, 1 warning. Implementation commit: a7db6bf.
- Remaining scope: INT-05 owns the live browser adapter and integrated acceptance.

**Report contract:** after every actual attempt or session handoff, append a report to [task history](../workflow/task-history.md#reports) using [Format version 1](../workflow/task-history.md#entry-format), preserving its ten subsections and tables. Apply the [report validation checklist](../workflow/task-history.md#report-validation-before-handoff), then update this section with the latest report and current summary. A report may end in blocked/review/in-progress; it does not imply DONE.

Keep sections 1-5 unchanged unless a justified authorized refinement is recorded. Update this handoff after every attempt, including unfinished/blocked work; retain earlier attempt reports in history. Synchronize the execution-board state/owner and current-context latest summary/history link. Do not duplicate report bodies in the board, invent evidence or mark unrelated parent/system gates passed.

**Current closure — 2026-12-10:** task remains **done**; Parent OPS-15 is now **EPIC_DONE** after accepted/merged INT-05. [Latest closure audit](../workflow/task-history.md#phase-c-dependent-parent-closure-20261210). Earlier pending-integration handoffs below/above are historical and superseded for this gate. No new runtime test or live-provider call is claimed. Phase D gates remain separate.
