---
id: itoh-task-int-06-02
title: "INT-06.02 — Connect notifications, audit and complete adapter inventory"
type: planning
domain: development
module: delivery
tags: [tasks, planning, implementation]
priority: 1
status: planned
owner: PO
approval: needs-review
updated: 2026-11-10
authority: derived
purpose: "Define one bounded deliverable with explicit context, dependencies, ownership and verification."
---

# INT-06.02 — Connect notifications, audit and complete adapter inventory

## 1. Identity and objective

- **Parent:** [INT-06](../07-integration.md#int-06); Phase C, real integration.
- **Module:** reporting-notifications-audit.
- **Owner:** PO. **Status:** [execution board](../workflow/execution-board.md); the board is the single mutable registry.
- **Objective:** Wire real unread/read/audit/search projections and inspect every frontend route/form for intended real adapter; mock remains explicit demo-only.
- **Trace:** FE-16–17; US34/41–47; US-OPS12; US-AI06. (the subset mapped below).
- **Direct task prerequisites:** [INT-06.01](INT-06.01.md)
- **Mapped parent acceptance:** INT-06 criterion 1; INT-06 criterion 3. Parent completion requires the separate coverage and closure rules, not this task alone.
- **Rules:** [task workflow](../workflow/task-workflow.md).

**Design constraint:** preserve [v1.3 / D-51](../../design/implementation-scope.md#acceptance-boundary) on affected UI. This task retains its existing adapter/check objective; it does not add a redesign or unowned frontend features.

**Final HTML reference:** [`dashboard.html?role=manager`](../../design/final/dashboard.html?role=manager) ? [`07-monitoring.html#reports`](../../design/final/07-monitoring.html#reports). Open only the affected task-owned surfaces when exercising UI; service/build/operations-only work uses this as context, not a new UI deliverable.

> **Approved format v1.3 / D-51:** Read [current visual standard](../../design/approved-format.md) before UI work. All post-login screens use the Mac/Teal dashboard format; only coordination uses the Night City panel; login stays D-47. Named final HTML/SVG references below now provide the current v1.3 business layout/state and appearance; login is retained unchanged. Apply only this task scope and capture actual conformance evidence. Completed foundation tasks are not retroactively reclassified as UI implementation.

## 2. Scope and expected outputs

**Included:** Wire real unread/read/audit/search projections and inspect every frontend route/form for intended real adapter; mock remains explicit demo-only.

**Planned output boundaries**

- src/frontend/src/lib/api and affected reporting-notifications-audit feature hooks/forms: real adapter wiring.
- Affected backend DTO/operation projection only if a real contract discrepancy is observed.
- Integration checks for the named flow and this task handoff; reuse Phase A components.

**Excluded and phase boundary:** Connect only the named real flow and narrowly fix observed contract mismatches; do not rebuild screens or silently load mock data in real mode.

Planned module paths are ownership hints, not assertions that files exist. Use the actual established package names and reuse predecessor interfaces; do not create empty scaffolds for these hints. Keep only the part of a listed module needed for this deliverable.

## 3. Embedded context package

| Existing source | Read only these sections / purpose | Authority |
| --- | --- | --- |
| [Parent acceptance](../07-integration.md#int-06) | Criteria 1, 3 and the named objective; parent overview supplies the wider completion target | Planning |
| [technical/api-design.md](../../technical/api-design.md) | Named module operations, shared errors/version/idempotency and asynchronous outcome contract | Requirement / contract / design |
| [requirements/permissions-matrix.md](../../requirements/permissions-matrix.md) | Current role/record/audience rules for the named module and mid-session changes | Requirement / contract / design |
| [06-acceptance-criteria.md](../../06-acceptance-criteria.md) | Only the linked parent trace AC/TC and applicable cross-cutting cases | Requirement / contract / design |
| [Dependency evidence](../workflow/execution-board.md) | Read only the named direct prerequisites' outputs/interfaces/results; their cards are linked above | Execution evidence; currently NOT RUN |
| [Parent coverage and closure](../package-task-coverage.md#int-06) | Leaf ownership of criteria and any external frontend/integration closure | Derived planning |

Read source rules using the parent trace and the objective, not all milestone files. Use CodeGraph first for existing indexed code around `reporting-notifications-audit Connect notifications, audit and complete adapter inventory`. Validate current source/context at start; planned output paths are not required inputs until their producing task is done.

## 4. Preconditions

A future request authorizes the selected implementation (or this decision-refinement work), the parent is activated, one executor is assigned, named leaf dependencies are done and source context is current. Resolve the affected D-40 decision/access before its consumer; do not invent enterprise policy. Task availability does not grant provider calls, data access or deployment beyond existing authorization.

## 5. Acceptance and verification

| Observable acceptance | Required verification / expected result |
| --- | --- |
| Wire real unread/read/audit/search projections and inspect every frontend route/form for intended real adapter; mock remains explicit demo-only. | Test role/cache/polling/revoked link behavior and report adapter inventory for all enabled interactions. |
| Relevant selected parent rules are preserved within this deliverable; unowned outcomes remain assigned to other leaves/closure owners. | Compare actual output and failures to criteria 1, 3 in the parent and [coverage](../package-task-coverage.md#int-06); no unrelated or partially completed predecessor is assumed. |
| This phase's source/transport boundary and failure semantics are enforced, with no false completion or sensitive output. | Run real API plus targeted browser flows against the reviewed backend; fixtures cannot replace real effects. Record pass/fail/not-run and verify the phase exclusions above. |

**Checks to execute:** Test role/cache/polling/revoked link behavior and report adapter inventory for all enabled interactions. Use commands established by the relevant foundation task: frontend scripts in src/frontend, backend uv/check/test scripts in src/backend, or the actual documented evidence harness. Record exact commands at execution; no command/test pass is claimed in planning.

**Completion evidence:** observable result, affected source/test paths, actual check outcomes, review findings, remaining decisions and next eligible task. A service leaf may be DONE independently of later UI wiring; package-level UI acceptance is closed only by its named INT/FE owners.

## 6. Evidence and handoff

- PO accepted 2026-12-10: done; Parent EPIC_DONE. [Acceptance](../workflow/task-history.md#int06-po-acceptance). Prior review statements below are historical.

- Latest report: [INT-06.02/attempt-01 — FINAL REPORT Parent](../workflow/task-history.md#task-int-06-02-attempt-01). [Scoped .01 evidence](../workflow/task-history.md#task-int-06-01-attempt-01).
- Delivered: scope kỹ thuật cả hai leaf hoàn tất; native dashboards/reports/facts, notifications/audit và inventory real adapters. Code115828f/.01,627f621/.02.
- Actual checks: backend161 pass/1 Linux skip/1 existing Starlette warning; frontend137 pass; production Chrome2 flows incl72 route visits, explicit DEMO27 pass/1 optional capture skip; types/lint/build/Ruff/mypy107/runtime74 pass. Review app4role/18MET reads pass.
- State: review, PO chưa nghiệm thu; Parent EPIC_IN_PROGRESS, chưa PR. Không tự done Phase C/release.
- App: http://127.0.0.1:3101/login; tài khoản/cách xem/restart/giới hạn trong final report. Source627f621 đã push/remote verified trên phase-c/int-06-reporting-audit-integration.
- Limits: synthetic local data/ledger, không model/provider live/deployment mới; không submit lại tất cả forms hoặc Linux SIGKILL. Agent visual review khác PO acceptance.
- Next: PO nghiệm thu Parent, sau chốt mới DONE/Parent PR; chưa bắt đầu QA-01.

Keep sections 1-5 unchanged unless a justified authorized refinement is recorded. Update this handoff after every attempt, including unfinished/blocked work; retain earlier attempt reports in history. Synchronize the execution-board state/owner and current-context latest summary/history link. Do not duplicate report bodies in the board, invent evidence or mark unrelated parent/system gates passed.

> **Semantic UI states:** Follow the mandatory state-color mapping in [approved format](../../design/approved-format.md): active blue, ready/done green, waiting amber, blocked/error/overdue rose, locked/disabled gray. Use business enums and visible labels; capture task-owned evidence against the current final HTML.

> **PO-approved presentation refinements:** The current [approved format](../../design/approved-format.md) and final HTML include bright KPI frames/labels, unified toolbar/sidebar/account block with a default avatar, readable teal actions, and state-driven steppers (done green / awaiting approval amber / future gray). Assignment lock in an awaiting-approval proposal is amber; generic disabled/locked controls remain gray. Apply only the elements owned by this task. This refines appearance, not functional scope or dependencies.


- INT-06 delivery: [PR #95](https://github.com/congminh1705/IT-Operation-Hub/pull/95) open into main, not merged; PO accepted both leaves done/Parent EPIC_DONE. Published title/body verified with eight required headings.
