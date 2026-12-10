---
id: itoh-task-ops-19-02
title: "OPS-19.02 — Generate explanations with native fact parity"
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

# OPS-19.02 — Generate explanations with native fact parity

## 1. Identity and objective

- **Parent:** [OPS-19](../04-operations-assistant.md#ops-19); Phase B, decisions/real services.
- **Module:** ai_assistant/reports.
- **Owner:** PO. **Status:** [execution board](../workflow/execution-board.md); the board is the single mutable registry.
- **Objective:** Supply verified facts to explanation adapter and preserve no-data/unknown cost semantics with matching report/drill-down links.
- **Trace:** US-AI06; AC-AI06. (the subset mapped below).
- **Direct task prerequisites:** [OPS-19.01](OPS-19.01.md)
- **Mapped parent acceptance:** OPS-19 criterion 3. Parent completion requires the separate coverage and closure rules, not this task alone.
- **Rules:** [task workflow](../workflow/task-workflow.md).

## 2. Scope and expected outputs

**Included:** Supply verified facts to explanation adapter and preserve no-data/unknown cost semantics with matching report/drill-down links.

**Planned output boundaries**

- src/backend/app/modules/ai_assistant/ and its public ai_assistant/reports contracts: this task only.
- Affected Alembic migrations and domain/API/unit/integration tests.
- Existing public services/adapters may be extended narrowly; no Phase A screen rebuild.

**Excluded and phase boundary:** Implement only the named real-service/contract capability and its essential checks. Existing UI is reused; real browser wiring belongs to INT tasks. Do not perform unrelated domain work or production deployment.

Planned module paths are ownership hints, not assertions that files exist. Use the actual established package names and reuse predecessor interfaces; do not create empty scaffolds for these hints. Keep only the part of a listed module needed for this deliverable.

## 3. Embedded context package

| Existing source | Read only these sections / purpose | Authority |
| --- | --- | --- |
| [Parent acceptance](../04-operations-assistant.md#ops-19) | Criteria 3 and the named objective; parent overview supplies the wider completion target | Planning |
| [ai/use-cases-stories-and-acceptance.md](../../ai/use-cases-stories-and-acceptance.md) | The linked assistant AC/TC and trusted action/audience behavior | Requirement / contract / design |
| [requirements/metrics-catalog.md](../../requirements/metrics-catalog.md) | Only the MET population/formula/time/scope IDs in the parent trace | Requirement / contract / design |
| [requirements/permissions-matrix.md](../../requirements/permissions-matrix.md) | Current role/record/audience rules for the named module and mid-session changes | Requirement / contract / design |
| [Dependency evidence](../workflow/execution-board.md) | Read only the named direct prerequisites' outputs/interfaces/results; their cards are linked above | Execution evidence; currently NOT RUN |
| [Parent coverage and closure](../package-task-coverage.md#ops-19) | Leaf ownership of criteria and any external frontend/integration closure | Derived planning |

Read source rules using the parent trace and the objective, not all milestone files. Use CodeGraph first for existing indexed code around `ai_assistant/reports Generate explanations with native fact parity`. Validate current source/context at start; planned output paths are not required inputs until their producing task is done.

## 4. Preconditions

A future request authorizes the selected implementation (or this decision-refinement work), the parent is activated, one executor is assigned, named leaf dependencies are done and source context is current. Resolve the affected D-40 decision/access before its consumer; do not invent enterprise policy. Task availability does not grant provider calls, data access or deployment beyond existing authorization.

## 5. Acceptance and verification

| Observable acceptance | Required verification / expected result |
| --- | --- |
| Supply verified facts to explanation adapter and preserve no-data/unknown cost semantics with matching report/drill-down links. | Run TC-AI09/17 and compare native versus assistant values/filters/time boundaries. |
| Relevant selected parent rules are preserved within this deliverable; unowned outcomes remain assigned to other leaves/closure owners. | Compare actual output and failures to criteria 3 in the parent and [coverage](../package-task-coverage.md#ops-19); no unrelated or partially completed predecessor is assumed. |
| This phase's source/transport boundary and failure semantics are enforced, with no false completion or sensitive output. | Use actual domain/API checks; real PostgreSQL is required for DB guarantees and fake clock for SLA. Provider mocks cover controlled branches, not A11. Record pass/fail/not-run and verify the phase exclusions above. |

**Checks to execute:** Run TC-AI09/17 and compare native versus assistant values/filters/time boundaries. Use commands established by the relevant foundation task: frontend scripts in src/frontend, backend uv/check/test scripts in src/backend, or the actual documented evidence harness. Record exact commands at execution; no command/test pass is claimed in planning.

**Completion evidence:** observable result, affected source/test paths, actual check outcomes, review findings, remaining decisions and next eligible task. A service leaf may be DONE independently of later UI wiring; package-level UI acceptance is closed only by its named INT/FE owners.

## 6. Evidence and handoff

**Current handoff:** Phase B backend accepted by PO and done. [PO acceptance](../workflow/task-history.md#ops19-po-acceptance). Browser acceptance remains with INT-05/06.

**Report contract:** after every actual attempt or session handoff, append a report to [task history](../workflow/task-history.md#reports) using [Format version 1](../workflow/task-history.md#entry-format), preserving its ten subsections and tables. Apply the [report validation checklist](../workflow/task-history.md#report-validation-before-handoff), then update this section with the latest report and current summary. A report may end in blocked/review/in-progress; it does not imply DONE.

- Latest Report ID: OPS-19.02/attempt-01.
- Latest history entry: [Format version 1 report](../workflow/task-history.md#task-ops-19-02-attempt-01).
- Delivered result / incomplete scope: Private assistant messages accept report_filters. Synthetic metered provider can choose a verified highlight. Native data stays authoritative and remains available when model output is rejected or unavailable. History requires current scope and stores the report selector rather than a report snapshot.
- Actual changed paths / key symbols: See section 3 of the linked report.
- Acceptance and check summary: Focused PostgreSQL/API/OpenAPI checks 20 passed; see shared regression evidence.
- Review type / findings / resolution: Codex self-review complete; PO accepted the backend scope.
- Remaining blockers / decisions / defects: Browser integration and live model acceptance have not run. Provider execution only under an isolated synthetic profile.
- Commit/build if available: 67b49a8 on phase-b/ops-19-assistant-report-explanations.
- Next eligible task / resume step: Parent PR requested. INT-05.01 resumes once its other prerequisites are done.

Keep sections 1-5 unchanged unless a justified authorized refinement is recorded. Update this handoff after every attempt, including unfinished/blocked work; retain earlier attempt reports in history. Synchronize the execution-board state/owner and current-context latest summary/history link. Do not duplicate report bodies in the board, invent evidence or mark unrelated parent/system gates passed.

**Current closure — 2026-12-10:** task remains **done**; Parent OPS-19 is now **EPIC_DONE** after accepted/merged INT-05, INT-06. [Latest closure audit](../workflow/task-history.md#phase-c-dependent-parent-closure-20261210). Earlier pending-integration handoffs below/above are historical and superseded for this gate. No new runtime test or live-provider call is claimed. Phase D gates remain separate.
