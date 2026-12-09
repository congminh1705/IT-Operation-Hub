---
id: itoh-task-int-05-03
title: "INT-05.03 — Verify cited generation and safe provider failures"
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

# INT-05.03 — Verify cited generation and safe provider failures

## 1. Identity and objective

- **Parent:** [INT-05](../07-integration.md#int-05); Phase C, real integration.
- **Module:** assistant-knowledge.
- **Owner:** PO. **Status:** [execution board](../workflow/execution-board.md); the board is the single mutable registry.
- **Objective:** Observe actual authorized cited outputs and controlled failure/unknown outcome paths while manual forms stay usable; reuse live evidence within shared D-39 budget.
- **Trace:** FE-13–15; US-AI01–08; US-OPS11. (the subset mapped below).
- **Direct task prerequisites:** [INT-05.02](INT-05.02.md)
- **Mapped parent acceptance:** INT-05 criterion 3. Parent completion requires the separate coverage and closure rules, not this task alone.
- **Rules:** [task workflow](../workflow/task-workflow.md).

**Design constraint:** preserve [v1.3 / D-51](../../design/implementation-scope.md#acceptance-boundary) on affected UI. This task retains its existing adapter/check objective; it does not add a redesign or unowned frontend features.

**Final HTML reference:** [`05-ai.html#ai-normal`](../../design/final/05-ai.html#ai-normal) ? [`06-knowledge-assets.html#article`](../../design/final/06-knowledge-assets.html#article). Open only the affected task-owned surfaces when exercising UI; service/build/operations-only work uses this as context, not a new UI deliverable.

> **Approved format v1.3 / D-51:** Read [current visual standard](../../design/approved-format.md) before UI work. All post-login screens use the Mac/Teal dashboard format; only coordination uses the Night City panel; login stays D-47. Named final HTML/SVG references below now provide the current v1.3 business layout/state and appearance; login is retained unchanged. Apply only this task scope and capture actual conformance evidence. Completed foundation tasks are not retroactively reclassified as UI implementation.

## 2. Scope and expected outputs

**Included:** Observe actual authorized cited outputs and controlled failure/unknown outcome paths while manual forms stay usable; reuse live evidence within shared D-39 budget.

**Planned output boundaries**

- src/frontend/src/lib/api and affected assistant-knowledge feature hooks/forms: real adapter wiring.
- Affected backend DTO/operation projection only if a real contract discrepancy is observed.
- Integration checks for the named flow and this task handoff; reuse Phase A components.

**Excluded and phase boundary:** Connect only the named real flow and narrowly fix observed contract mismatches; do not rebuild screens or silently load mock data in real mode.

Planned module paths are ownership hints, not assertions that files exist. Use the actual established package names and reuse predecessor interfaces; do not create empty scaffolds for these hints. Keep only the part of a listed module needed for this deliverable.

## 3. Embedded context package

| Existing source | Read only these sections / purpose | Authority |
| --- | --- | --- |
| [Parent acceptance](../07-integration.md#int-05) | Criteria 3 and the named objective; parent overview supplies the wider completion target | Planning |
| [technical/api-design.md](../../technical/api-design.md) | Named module operations, shared errors/version/idempotency and asynchronous outcome contract | Requirement / contract / design |
| [requirements/permissions-matrix.md](../../requirements/permissions-matrix.md) | Current role/record/audience rules for the named module and mid-session changes | Requirement / contract / design |
| [06-acceptance-criteria.md](../../06-acceptance-criteria.md) | Only the linked parent trace AC/TC and applicable cross-cutting cases | Requirement / contract / design |
| [Dependency evidence](../workflow/execution-board.md) | Read only the named direct prerequisites' outputs/interfaces/results; their cards are linked above | Execution evidence; currently NOT RUN |
| [Parent coverage and closure](../package-task-coverage.md#int-05) | Leaf ownership of criteria and any external frontend/integration closure | Derived planning |

Read source rules using the parent trace and the objective, not all milestone files. Use CodeGraph first for existing indexed code around `assistant-knowledge Verify cited generation and safe provider failures`. Validate current source/context at start; planned output paths are not required inputs until their producing task is done.

## 4. Preconditions

A future request authorizes the selected implementation (or this decision-refinement work), the parent is activated, one executor is assigned, named leaf dependencies are done and source context is current. Resolve the affected D-40 decision/access before its consumer; do not invent enterprise policy. Task availability does not grant provider calls, data access or deployment beyond existing authorization.

## 5. Acceptance and verification

| Observable acceptance | Required verification / expected result |
| --- | --- |
| Observe actual authorized cited outputs and controlled failure/unknown outcome paths while manual forms stay usable; reuse live evidence within shared D-39 budget. | Run relevant TC-AI01-12 and required real-model/source cases with recorded usage and no unnecessary paid reruns. |
| Relevant selected parent rules are preserved within this deliverable; unowned outcomes remain assigned to other leaves/closure owners. | Compare actual output and failures to criteria 3 in the parent and [coverage](../package-task-coverage.md#int-05); no unrelated or partially completed predecessor is assumed. |
| This phase's source/transport boundary and failure semantics are enforced, with no false completion or sensitive output. | Run real API plus targeted browser flows against the reviewed backend; fixtures cannot replace real effects. Record pass/fail/not-run and verify the phase exclusions above. |

**Checks to execute:** Run relevant TC-AI01-12 and required real-model/source cases with recorded usage and no unnecessary paid reruns. Use commands established by the relevant foundation task: frontend scripts in src/frontend, backend uv/check/test scripts in src/backend, or the actual documented evidence harness. Record exact commands at execution; no command/test pass is claimed in planning.

**Completion evidence:** observable result, affected source/test paths, actual check outcomes, review findings, remaining decisions and next eligible task. A service leaf may be DONE independently of later UI wiring; package-level UI acceptance is closed only by its named INT/FE owners.

## 6. Evidence and handoff

- Latest Report ID: INT-05.03/attempt-01; [báo cáo Format v1 tổng hợp Parent](../workflow/task-history.md#task-int-05-03-attempt-01).
- Delivered: native cited outputs/current-source revocation, unknown replay, controlled provider failure, safe native composer handoff; independent activity/stepper and requester progress.
- Checks: PostgreSQL/Redis 160 passed, 1 Linux-only skipped, 1 existing Starlette warning; frontend136/types/scoped lint/build passed; 3 Chrome production scenarios and 4-role/mobile smoke passed; runtime72 operations matched.
- Evidence: [JUnit](../evidence/INT-05.03/backend-full-junit.xml), [provider receipts](../evidence/INT-05.03/provider-receipts.json), [app smoke](../evidence/INT-05.03/review-smoke.json). Code4049779; branch phase-c/int-05-assistant-knowledge-integration.
- State: review, PO pending. Parent EPIC_IN_PROGRESS; không còn thiếu scope kỹ thuật đã phân công, chưa done/PR.
- Limits: controlled provider trên native backend/index, không có Gemini live mới. Reuse D-39 evidence theo báo cáo; QA-04 release/live gate và INT-06 reporting UI giữ scope riêng.
- Review app: http://127.0.0.1:3101/login; tài khoản/bước kiểm tra/restart và giới hạn ghi đầy đủ trong báo cáo.
- Next: PO nghiệm thu; sau chốt mới done/Parent PR. Chưa bắt đầu INT-06.

Keep sections 1-5 unchanged unless a justified authorized refinement is recorded. Update this handoff after every attempt, including unfinished/blocked work; retain earlier attempt reports in history. Synchronize the execution-board state/owner and current-context latest summary/history link. Do not duplicate report bodies in the board, invent evidence or mark unrelated parent/system gates passed.

> **Semantic UI states:** Follow the mandatory state-color mapping in [approved format](../../design/approved-format.md): active blue, ready/done green, waiting amber, blocked/error/overdue rose, locked/disabled gray. Use business enums and visible labels; capture task-owned evidence against the current final HTML.

> **PO-approved presentation refinements:** The current [approved format](../../design/approved-format.md) and final HTML include bright KPI frames/labels, unified toolbar/sidebar/account block with a default avatar, readable teal actions, and state-driven steppers (done green / awaiting approval amber / future gray). Assignment lock in an awaiting-approval proposal is amber; generic disabled/locked controls remain gray. Apply only the elements owned by this task. This refines appearance, not functional scope or dependencies.
