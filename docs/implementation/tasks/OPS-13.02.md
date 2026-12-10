---
id: itoh-task-ops-13-02
title: "OPS-13.02 — Expose committed task result and safe deny/handoff"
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

# OPS-13.02 — Expose committed task result and safe deny/handoff

## 1. Identity and objective

- **Parent:** [OPS-13](../04-operations-assistant.md#ops-13); Phase B, decisions/real services.
- **Module:** ai_assistant/task-actions.
- **Owner:** PO. **Status:** [execution board](../workflow/execution-board.md); the board is the single mutable registry.
- **Objective:** Resolve repeated/unknown outcome using native saved result and return typed linked effect, never model-text success or borrowed AI grant.
- **Trace:** US-AI03 (task); AC-AI03, AC-OPS06. (the subset mapped below).
- **Direct task prerequisites:** [OPS-13.01](OPS-13.01.md)
- **Mapped parent acceptance:** OPS-13 criterion 3. Parent completion requires the separate coverage and closure rules, not this task alone.
- **Rules:** [task workflow](../workflow/task-workflow.md).

## 2. Scope and expected outputs

**Included:** Resolve repeated/unknown outcome using native saved result and return typed linked effect, never model-text success or borrowed AI grant.

**Planned output boundaries**

- src/backend/app/modules/ai_assistant/ and its public ai_assistant/task-actions contracts: this task only.
- Affected Alembic migrations and domain/API/unit/integration tests.
- Existing public services/adapters may be extended narrowly; no Phase A screen rebuild.

**Excluded and phase boundary:** Implement only the named real-service/contract capability and its essential checks. Existing UI is reused; real browser wiring belongs to INT tasks. Do not perform unrelated domain work or production deployment.

Planned module paths are ownership hints, not assertions that files exist. Use the actual established package names and reuse predecessor interfaces; do not create empty scaffolds for these hints. Keep only the part of a listed module needed for this deliverable.

## 3. Embedded context package

| Existing source | Read only these sections / purpose | Authority |
| --- | --- | --- |
| [Parent acceptance](../04-operations-assistant.md#ops-13) | Criteria 3 and the named objective; parent overview supplies the wider completion target | Planning |
| [ai/use-cases-stories-and-acceptance.md](../../ai/use-cases-stories-and-acceptance.md) | The linked assistant AC/TC and trusted action/audience behavior | Requirement / contract / design |
| [requirements/business-rules.md](../../requirements/business-rules.md) | Business rule paragraphs referenced by the selected parent acceptance; retain original state and transaction invariants | Requirement / contract / design |
| [requirements/permissions-matrix.md](../../requirements/permissions-matrix.md) | Current role/record/audience rules for the named module and mid-session changes | Requirement / contract / design |
| [ai/integration-and-non-regression.md](../../ai/integration-and-non-regression.md) | Only the named objective, trace IDs and selected parent rules | Requirement / contract / design |
| [Dependency evidence](../workflow/execution-board.md) | Read only the named direct prerequisites' outputs/interfaces/results; their cards are linked above | Execution evidence; currently NOT RUN |
| [Parent coverage and closure](../package-task-coverage.md#ops-13) | Leaf ownership of criteria and any external frontend/integration closure | Derived planning |

Read source rules using the parent trace and the objective, not all milestone files. Use CodeGraph first for existing indexed code around `ai_assistant/task-actions Expose committed task result and safe deny/handoff`. Validate current source/context at start; planned output paths are not required inputs until their producing task is done.

## 4. Preconditions

A future request authorizes the selected implementation (or this decision-refinement work), the parent is activated, one executor is assigned, named leaf dependencies are done and source context is current. Resolve the affected D-40 decision/access before its consumer; do not invent enterprise policy. Task availability does not grant provider calls, data access or deployment beyond existing authorization.

## 5. Acceptance and verification

| Observable acceptance | Required verification / expected result |
| --- | --- |
| Resolve repeated/unknown outcome using native saved result and return typed linked effect, never model-text success or borrowed AI grant. | Test duplicate confirmation, revoked assignment and unsupported colleague-action intents. |
| Relevant selected parent rules are preserved within this deliverable; unowned outcomes remain assigned to other leaves/closure owners. | Compare actual output and failures to criteria 3 in the parent and [coverage](../package-task-coverage.md#ops-13); no unrelated or partially completed predecessor is assumed. |
| This phase's source/transport boundary and failure semantics are enforced, with no false completion or sensitive output. | Use actual domain/API checks; real PostgreSQL is required for DB guarantees and fake clock for SLA. Provider mocks cover controlled branches, not A11. Record pass/fail/not-run and verify the phase exclusions above. |

**Checks to execute:** Test duplicate confirmation, revoked assignment and unsupported colleague-action intents. Use commands established by the relevant foundation task: frontend scripts in src/frontend, backend uv/check/test scripts in src/backend, or the actual documented evidence harness. Record exact commands at execution; no command/test pass is claimed in planning.

**Completion evidence:** observable result, affected source/test paths, actual check outcomes, review findings, remaining decisions and next eligible task. A service leaf may be DONE independently of later UI wiring; package-level UI acceptance is closed only by its named INT/FE owners.

## 6. Evidence and handoff

- Status: done. PO accepted the backend delivery on 2026-12-04. [Acceptance record](../workflow/task-history.md#ops13-po-acceptance). Delivery: [PR #84](https://github.com/congminh1705/IT-Operation-Hub/pull/84) (open).
- Latest report: [OPS-13.02/attempt-01](../workflow/task-history.md#task-ops-13-02-attempt-01).
- Delivered result: GET outcome exposes the committed version and result to the card owner with current authority. A retry with either the same or a new idempotency key returns the same effect. Unsupported intent, stale content and revoked assignment are refused.
- Evidence: [API fixtures](../../../src/backend/tests/test_assistant_task_actions.py), 11 passed. Implementation commit: 092f211.
- Remaining scope: Browser integration and package acceptance evidence belong to INT-05.

**Report contract:** after every actual attempt or session handoff, append a report to [task history](../workflow/task-history.md#reports) using [Format version 1](../workflow/task-history.md#entry-format), preserving its ten subsections and tables. Apply the [report validation checklist](../workflow/task-history.md#report-validation-before-handoff), then update this section with the latest report and current summary. A report may end in blocked/review/in-progress; it does not imply DONE.

Keep sections 1-5 unchanged unless a justified authorized refinement is recorded. Update this handoff after every attempt, including unfinished/blocked work; retain earlier attempt reports in history. Synchronize the execution-board state/owner and current-context latest summary/history link. Do not duplicate report bodies in the board, invent evidence or mark unrelated parent/system gates passed.

**Current closure — 2026-12-10:** task remains **done**; Parent OPS-13 is now **EPIC_DONE** after accepted/merged INT-05. [Latest closure audit](../workflow/task-history.md#phase-c-dependent-parent-closure-20261210). Earlier pending-integration handoffs below/above are historical and superseded for this gate. No new runtime test or live-provider call is claimed. Phase D gates remain separate.
