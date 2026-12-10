---
id: itoh-task-ops-14-01
title: "OPS-14.01 — Inventory management intents and secure form ownership"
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

# OPS-14.01 — Inventory management intents and secure form ownership

## 1. Identity and objective

- **Parent:** [OPS-14](../04-operations-assistant.md#ops-14); Phase B, decisions/real services.
- **Module:** ai_assistant/management-actions.
- **Owner:** PO. **Status:** [execution board](../workflow/execution-board.md); the board is the single mutable registry.
- **Objective:** Enumerate assignment/lock/approval/asset/admin intent-to-native-form mappings and unsupported handoffs; credential inputs stay outside provider/chat payload.
- **Trace:** US-AI03 (management); AC-AI03; AC-OPS08, AC-OPS09; D-29/42. (the subset mapped below).
- **Direct task prerequisites:** [OPS-13.02](OPS-13.02.md), [WF-07.02](WF-07.02.md), [FND-17.03](FND-17.03.md)
- **Mapped parent acceptance:** OPS-14 criterion 1; OPS-14 criterion 3. Parent completion requires the separate coverage and closure rules, not this task alone.
- **Rules:** [task workflow](../workflow/task-workflow.md).

## 2. Scope and expected outputs

**Included:** Enumerate assignment/lock/approval/asset/admin intent-to-native-form mappings and unsupported handoffs; credential inputs stay outside provider/chat payload.

**Planned output boundaries**

- src/backend/app/modules/ai_assistant/ and its public ai_assistant/management-actions contracts: this task only.
- Affected Alembic migrations and domain/API/unit/integration tests.
- Existing public services/adapters may be extended narrowly; no Phase A screen rebuild.

**Excluded and phase boundary:** Implement only the named real-service/contract capability and its essential checks. Existing UI is reused; real browser wiring belongs to INT tasks. Do not perform unrelated domain work or production deployment.

Planned module paths are ownership hints, not assertions that files exist. Use the actual established package names and reuse predecessor interfaces; do not create empty scaffolds for these hints. Keep only the part of a listed module needed for this deliverable.

## 3. Embedded context package

| Existing source | Read only these sections / purpose | Authority |
| --- | --- | --- |
| [Parent acceptance](../04-operations-assistant.md#ops-14) | Criteria 1, 3 and the named objective; parent overview supplies the wider completion target | Planning |
| [ai/use-cases-stories-and-acceptance.md](../../ai/use-cases-stories-and-acceptance.md) | The linked assistant AC/TC and trusted action/audience behavior | Requirement / contract / design |
| [requirements/permissions-matrix.md](../../requirements/permissions-matrix.md) | Current role/record/audience rules for the named module and mid-session changes | Requirement / contract / design |
| [requirements/business-rules.md](../../requirements/business-rules.md) | Business rule paragraphs referenced by the selected parent acceptance; retain original state and transaction invariants | Requirement / contract / design |
| [ai/integration-and-non-regression.md](../../ai/integration-and-non-regression.md) | Only the named objective, trace IDs and selected parent rules | Requirement / contract / design |
| [Dependency evidence](../workflow/execution-board.md) | Read only the named direct prerequisites' outputs/interfaces/results; their cards are linked above | Execution evidence; currently NOT RUN |
| [Parent coverage and closure](../package-task-coverage.md#ops-14) | Leaf ownership of criteria and any external frontend/integration closure | Derived planning |

Read source rules using the parent trace and the objective, not all milestone files. Use CodeGraph first for existing indexed code around `ai_assistant/management-actions Inventory management intents and secure form ownership`. Validate current source/context at start; planned output paths are not required inputs until their producing task is done.

## 4. Preconditions

A future request authorizes the selected implementation (or this decision-refinement work), the parent is activated, one executor is assigned, named leaf dependencies are done and source context is current. Resolve the affected D-40 decision/access before its consumer; do not invent enterprise policy. Task availability does not grant provider calls, data access or deployment beyond existing authorization.

## 5. Acceptance and verification

| Observable acceptance | Required verification / expected result |
| --- | --- |
| Enumerate assignment/lock/approval/asset/admin intent-to-native-form mappings and unsupported handoffs; credential inputs stay outside provider/chat payload. | Review registry against existing use cases and test secret-field exclusion. |
| Relevant selected parent rules are preserved within this deliverable; unowned outcomes remain assigned to other leaves/closure owners. | Compare actual output and failures to criteria 1, 3 in the parent and [coverage](../package-task-coverage.md#ops-14); no unrelated or partially completed predecessor is assumed. |
| This phase's source/transport boundary and failure semantics are enforced, with no false completion or sensitive output. | Use actual domain/API checks; real PostgreSQL is required for DB guarantees and fake clock for SLA. Provider mocks cover controlled branches, not A11. Record pass/fail/not-run and verify the phase exclusions above. |

**Checks to execute:** Review registry against existing use cases and test secret-field exclusion. Use commands established by the relevant foundation task: frontend scripts in src/frontend, backend uv/check/test scripts in src/backend, or the actual documented evidence harness. Record exact commands at execution; no command/test pass is claimed in planning.

**Completion evidence:** observable result, affected source/test paths, actual check outcomes, review findings, remaining decisions and next eligible task. A service leaf may be DONE independently of later UI wiring; package-level UI acceptance is closed only by its named INT/FE owners.

## 6. Evidence and handoff

- Status: done. PO accepted the backend delivery on 2026-12-04. [Acceptance record](../workflow/task-history.md#ops14-po-acceptance). Delivery: [PR #85](https://github.com/congminh1705/IT-Operation-Hub/pull/85) (open).
- Latest report: [OPS-14.01/attempt-01](../workflow/task-history.md#task-ops-14-01-attempt-01).
- Delivered result: Sixteen intent keys are inventoried. The resolver accepts only the intent and returns non-cacheable metadata. Unknown intents, endpoint/actor overrides and account or credential fields are rejected.
- Evidence: [API tests](../../../src/backend/tests/test_assistant_management_forms.py), 1 passed, 1 warning. Implementation commit: 463723c.
- Remaining scope: OPS-15.02 wires the forms. INT-05 verifies actual browser behavior.

**Report contract:** after every actual attempt or session handoff, append a report to [task history](../workflow/task-history.md#reports) using [Format version 1](../workflow/task-history.md#entry-format), preserving its ten subsections and tables. Apply the [report validation checklist](../workflow/task-history.md#report-validation-before-handoff), then update this section with the latest report and current summary. A report may end in blocked/review/in-progress; it does not imply DONE.

Keep sections 1-5 unchanged unless a justified authorized refinement is recorded. Update this handoff after every attempt, including unfinished/blocked work; retain earlier attempt reports in history. Synchronize the execution-board state/owner and current-context latest summary/history link. Do not duplicate report bodies in the board, invent evidence or mark unrelated parent/system gates passed.

**Current closure — 2026-12-10:** task remains **done**; Parent OPS-14 is now **EPIC_DONE** after accepted/merged INT-05. [Latest closure audit](../workflow/task-history.md#phase-c-dependent-parent-closure-20261210). Earlier pending-integration handoffs below/above are historical and superseded for this gate. No new runtime test or live-provider call is claimed. Phase D gates remain separate.
