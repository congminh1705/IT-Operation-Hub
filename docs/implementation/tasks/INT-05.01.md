---
id: itoh-task-int-05-01
title: "INT-05.01 — Connect real KB, retrieval, chat ownership and availability"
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

# INT-05.01 — Connect real KB, retrieval, chat ownership and availability

## 1. Identity and objective

- **Parent:** [INT-05](../07-integration.md#int-05); Phase C, real integration.
- **Module:** assistant-knowledge.
- **Owner:** PO. **Status:** [execution board](../workflow/execution-board.md); the board is the single mutable registry.
- **Objective:** Wire Published/version/ACL/index/read/chat/source/settings to reviewed real adapters and suppress revoked history/in-flight output.
- **Trace:** FE-13–15; US-AI01–08; US-OPS11. (the subset mapped below).
- **Direct task prerequisites:** [INT-03.03](INT-03.03.md), [INT-04.02](INT-04.02.md), [OPS-15.02](OPS-15.02.md), [OPS-19.02](OPS-19.02.md)
- **Mapped parent acceptance:** INT-05 criterion 1. Parent completion requires the separate coverage and closure rules, not this task alone.
- **Rules:** [task workflow](../workflow/task-workflow.md).

**Design constraint:** preserve [v1.3 / D-51](../../design/implementation-scope.md#acceptance-boundary) on affected UI. This task retains its existing adapter/check objective; it does not add a redesign or unowned frontend features.

**Final HTML reference:** [`05-ai.html#ai-normal`](../../design/final/05-ai.html#ai-normal) ? [`06-knowledge-assets.html#article`](../../design/final/06-knowledge-assets.html#article). Open only the affected task-owned surfaces when exercising UI; service/build/operations-only work uses this as context, not a new UI deliverable.

> **Approved format v1.3 / D-51:** Read [current visual standard](../../design/approved-format.md) before UI work. All post-login screens use the Mac/Teal dashboard format; only coordination uses the Night City panel; login stays D-47. Named final HTML/SVG references below now provide the current v1.3 business layout/state and appearance; login is retained unchanged. Apply only this task scope and capture actual conformance evidence. Completed foundation tasks are not retroactively reclassified as UI implementation.

## 2. Scope and expected outputs

**Included:** Wire Published/version/ACL/index/read/chat/source/settings to reviewed real adapters and suppress revoked history/in-flight output.

**Planned output boundaries**

- src/frontend/src/lib/api and affected assistant-knowledge feature hooks/forms: real adapter wiring.
- Affected backend DTO/operation projection only if a real contract discrepancy is observed.
- Integration checks for the named flow and this task handoff; reuse Phase A components.

**Excluded and phase boundary:** Connect only the named real flow and narrowly fix observed contract mismatches; do not rebuild screens or silently load mock data in real mode.

Planned module paths are ownership hints, not assertions that files exist. Use the actual established package names and reuse predecessor interfaces; do not create empty scaffolds for these hints. Keep only the part of a listed module needed for this deliverable.

## 3. Embedded context package

| Existing source | Read only these sections / purpose | Authority |
| --- | --- | --- |
| [Parent acceptance](../07-integration.md#int-05) | Criteria 1 and the named objective; parent overview supplies the wider completion target | Planning |
| [technical/api-design.md](../../technical/api-design.md) | Named module operations, shared errors/version/idempotency and asynchronous outcome contract | Requirement / contract / design |
| [requirements/permissions-matrix.md](../../requirements/permissions-matrix.md) | Current role/record/audience rules for the named module and mid-session changes | Requirement / contract / design |
| [06-acceptance-criteria.md](../../06-acceptance-criteria.md) | Only the linked parent trace AC/TC and applicable cross-cutting cases | Requirement / contract / design |
| [Dependency evidence](../workflow/execution-board.md) | Read only the named direct prerequisites' outputs/interfaces/results; their cards are linked above | Execution evidence; currently NOT RUN |
| [Parent coverage and closure](../package-task-coverage.md#int-05) | Leaf ownership of criteria and any external frontend/integration closure | Derived planning |

Read source rules using the parent trace and the objective, not all milestone files. Use CodeGraph first for existing indexed code around `assistant-knowledge Connect real KB, retrieval, chat ownership and availability`. Validate current source/context at start; planned output paths are not required inputs until their producing task is done.

## 4. Preconditions

A future request authorizes the selected implementation (or this decision-refinement work), the parent is activated, one executor is assigned, named leaf dependencies are done and source context is current. Resolve the affected D-40 decision/access before its consumer; do not invent enterprise policy. Task availability does not grant provider calls, data access or deployment beyond existing authorization.

## 5. Acceptance and verification

| Observable acceptance | Required verification / expected result |
| --- | --- |
| Wire Published/version/ACL/index/read/chat/source/settings to reviewed real adapters and suppress revoked history/in-flight output. | Test current author/publisher rights, owner-only chats and stale-index revocation. |
| Relevant selected parent rules are preserved within this deliverable; unowned outcomes remain assigned to other leaves/closure owners. | Compare actual output and failures to criteria 1 in the parent and [coverage](../package-task-coverage.md#int-05); no unrelated or partially completed predecessor is assumed. |
| This phase's source/transport boundary and failure semantics are enforced, with no false completion or sensitive output. | Run real API plus targeted browser flows against the reviewed backend; fixtures cannot replace real effects. Record pass/fail/not-run and verify the phase exclusions above. |

**Checks to execute:** Test current author/publisher rights, owner-only chats and stale-index revocation. Use commands established by the relevant foundation task: frontend scripts in src/frontend, backend uv/check/test scripts in src/backend, or the actual documented evidence harness. Record exact commands at execution; no command/test pass is claimed in planning.

**Completion evidence:** observable result, affected source/test paths, actual check outcomes, review findings, remaining decisions and next eligible task. A service leaf may be DONE independently of later UI wiring; package-level UI acceptance is closed only by its named INT/FE owners.

## 6. Evidence and handoff

**Current handoff:** review; scoped technical verification passed, joint PO acceptance pending. INT-05.02/03 still required before Parent completion.

- Latest Report ID: INT-05.01/attempt-01.
- Latest history entry: [Format v1](../workflow/task-history.md#task-int-05-01-attempt-01).
- Delivered result / incomplete scope: real KB list/source/editorial/version/publish/ACL/retire, owner-only chat/create/delete/history, admin settings and minimal user availability. Sensitive reads revalidate without retaining old visible response; drafts survive source revalidation. No fixture fallback or new provider call. Trusted action cards/activity and cited/failure evidence remain .02/.03.
- Actual changed paths / key symbols: real-knowledge.tsx; real-assistant.tsx; real-private-read.ts; real-record-choices.tsx; real-workspace-entry.tsx; real transport/proxy; knowledge management discovery, EditorialView.capabilities and AssistantAvailability.
- Acceptance and check summary: focused PostgreSQL/runtime OpenAPI 13 passed; native Chrome 1 passed (7.0 s scenario / 10.1 s total final), frontend 135 passed; types, scoped ESLint/Ruff and mypy 107 app files passed; 71-operation runtime/generated contract matched. Production build/full Parent regression deferred until .02/.03, not claimed passed.
- Review type / findings / resolution: Codex self-review. Corrected editorial page limit and empty search q; waited for confirmed receipts in browser; stopped old INT-04 API to avoid port/schema confusion. Added scoped discovery because existing API had only per-ID editorial access, not a safe author-grant list. Minimal availability does not expose Admin configuration. PO visual/business review pending.
- Remaining blockers / decisions / defects: no open leaf technical failure; Parent incomplete. Current assistant default is unavailable without verified trusted provider profile; manual forms remain usable. No paid/live rerun to render static UI; .03 must reuse recorded D-39 live evidence with transparent controlled failures.
- Commit/build if available: e765934 on phase-c/int-05-assistant-knowledge-integration from merged main 0243c627; pushed and remote SHA verified e765934e301cea288fd2719560329cafcf45e0ad. No Parent PR yet.
- Next eligible task / resume step: INT-05.02 under authorized whole-Parent/grouped PO acceptance; no next Parent.

- Final Parent verification: [INT-05.03/attempt-01](../workflow/task-history.md#task-int-05-03-attempt-01). Cả ba task đã triển khai và đạt kiểm tra kỹ thuật, cùng ở review; PO chưa nghiệm thu. Hồi quy 160 pass/1 Linux-only skip; frontend136; Chrome production3 luồng và smoke4 vai trò/mobile đạt. Bản review và giới hạn nằm trong báo cáo tổng hợp.

Keep sections 1-5 unchanged unless a justified authorized refinement is recorded. Update this handoff after every attempt, including unfinished/blocked work; retain earlier attempt reports in history. Synchronize the execution-board state/owner and current-context latest summary/history link. Do not duplicate report bodies in the board, invent evidence or mark unrelated parent/system gates passed.

> **Semantic UI states:** Follow the mandatory state-color mapping in [approved format](../../design/approved-format.md): active blue, ready/done green, waiting amber, blocked/error/overdue rose, locked/disabled gray. Use business enums and visible labels; capture task-owned evidence against the current final HTML.

> **PO-approved presentation refinements:** The current [approved format](../../design/approved-format.md) and final HTML include bright KPI frames/labels, unified toolbar/sidebar/account block with a default avatar, readable teal actions, and state-driven steppers (done green / awaiting approval amber / future gray). Assignment lock in an awaiting-approval proposal is amber; generic disabled/locked controls remain gray. Apply only the elements owned by this task. This refines appearance, not functional scope or dependencies.
