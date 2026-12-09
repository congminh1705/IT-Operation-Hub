---
id: itoh-task-int-04-01
title: "INT-04.01 — Connect scoped asset records and ticket pickers"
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

# INT-04.01 — Connect scoped asset records and ticket pickers

## 1. Identity and objective

- **Parent:** [INT-04](../07-integration.md#int-04); Phase C, real integration.
- **Module:** assets.
- **Owner:** PO. **Status:** [execution board](../workflow/execution-board.md); the board is the single mutable registry.
- **Objective:** Replace mock asset metadata/list/detail/history and eligible ticket lookup with real APIs/current projections.
- **Trace:** FE-12; US35–40; US13 asset link. (the subset mapped below).
- **Direct task prerequisites:** [INT-02.03](INT-02.03.md), [OPS-02.03](OPS-02.03.md)
- **Mapped parent acceptance:** INT-04 criterion 1. Parent completion requires the separate coverage and closure rules, not this task alone.
- **Rules:** [task workflow](../workflow/task-workflow.md).

**Design constraint:** preserve [v1.3 / D-51](../../design/implementation-scope.md#acceptance-boundary) on affected UI. This task retains its existing adapter/check objective; it does not add a redesign or unowned frontend features.

**Final HTML reference:** [`06-knowledge-assets.html#asset`](../../design/final/06-knowledge-assets.html#asset). Open only the affected task-owned surfaces when exercising UI; service/build/operations-only work uses this as context, not a new UI deliverable.

> **Approved format v1.3 / D-51:** Read [current visual standard](../../design/approved-format.md) before UI work. All post-login screens use the Mac/Teal dashboard format; only coordination uses the Night City panel; login stays D-47. Named final HTML/SVG references below now provide the current v1.3 business layout/state and appearance; login is retained unchanged. Apply only this task scope and capture actual conformance evidence. Completed foundation tasks are not retroactively reclassified as UI implementation.

## 2. Scope and expected outputs

**Included:** Replace mock asset metadata/list/detail/history and eligible ticket lookup with real APIs/current projections.

**Planned output boundaries**

- src/frontend/src/lib/api and affected assets feature hooks/forms: real adapter wiring.
- Affected backend DTO/operation projection only if a real contract discrepancy is observed.
- Integration checks for the named flow and this task handoff; reuse Phase A components.

**Excluded and phase boundary:** Connect only the named real flow and narrowly fix observed contract mismatches; do not rebuild screens or silently load mock data in real mode.

Planned module paths are ownership hints, not assertions that files exist. Use the actual established package names and reuse predecessor interfaces; do not create empty scaffolds for these hints. Keep only the part of a listed module needed for this deliverable.

## 3. Embedded context package

| Existing source | Read only these sections / purpose | Authority |
| --- | --- | --- |
| [Parent acceptance](../07-integration.md#int-04) | Criteria 1 and the named objective; parent overview supplies the wider completion target | Planning |
| [technical/api-design.md](../../technical/api-design.md) | Named module operations, shared errors/version/idempotency and asynchronous outcome contract | Requirement / contract / design |
| [requirements/permissions-matrix.md](../../requirements/permissions-matrix.md) | Current role/record/audience rules for the named module and mid-session changes | Requirement / contract / design |
| [06-acceptance-criteria.md](../../06-acceptance-criteria.md) | Only the linked parent trace AC/TC and applicable cross-cutting cases | Requirement / contract / design |
| [Dependency evidence](../workflow/execution-board.md) | Read only the named direct prerequisites' outputs/interfaces/results; their cards are linked above | Execution evidence; currently NOT RUN |
| [Parent coverage and closure](../package-task-coverage.md#int-04) | Leaf ownership of criteria and any external frontend/integration closure | Derived planning |

Read source rules using the parent trace and the objective, not all milestone files. Use CodeGraph first for existing indexed code around `assets Connect scoped asset records and ticket pickers`. Validate current source/context at start; planned output paths are not required inputs until their producing task is done.

## 4. Preconditions

A future request authorizes the selected implementation (or this decision-refinement work), the parent is activated, one executor is assigned, named leaf dependencies are done and source context is current. Resolve the affected D-40 decision/access before its consumer; do not invent enterprise policy. Task availability does not grant provider calls, data access or deployment beyond existing authorization.

## 5. Acceptance and verification

| Observable acceptance | Required verification / expected result |
| --- | --- |
| Replace mock asset metadata/list/detail/history and eligible ticket lookup with real APIs/current projections. | Test requester/support/manager populations, forged IDs and independent related-ticket access. |
| Relevant selected parent rules are preserved within this deliverable; unowned outcomes remain assigned to other leaves/closure owners. | Compare actual output and failures to criteria 1 in the parent and [coverage](../package-task-coverage.md#int-04); no unrelated or partially completed predecessor is assumed. |
| This phase's source/transport boundary and failure semantics are enforced, with no false completion or sensitive output. | Run real API plus targeted browser flows against the reviewed backend; fixtures cannot replace real effects. Record pass/fail/not-run and verify the phase exclusions above. |

**Checks to execute:** Test requester/support/manager populations, forged IDs and independent related-ticket access. Use commands established by the relevant foundation task: frontend scripts in src/frontend, backend uv/check/test scripts in src/backend, or the actual documented evidence harness. Record exact commands at execution; no command/test pass is claimed in planning.

**Completion evidence:** observable result, affected source/test paths, actual check outcomes, review findings, remaining decisions and next eligible task. A service leaf may be DONE independently of later UI wiring; package-level UI acceptance is closed only by its named INT/FE owners.

## 6. Evidence and handoff

**Current handoff:** DONE after explicit joint PO acceptance on 2026-12-09; Parent EPIC_DONE. [Acceptance and Parent PR delivery](../workflow/task-history.md#int04-po-acceptance) supersedes pending-review instructions in the technical evidence below.

- Parent delivery: [PR #93](https://github.com/congminh1705/IT-Operation-Hub/pull/93), open into main, not merged; acceptance commit 9bef6c3 pushed. PO to review/merge.
- Latest Report ID: INT-04.01/attempt-01.
- Latest history entry: [Format v1](../workflow/task-history.md#task-int-04-01-attempt-01).
- Delivered result / incomplete scope: real list/detail/history/related tickets, metadata create/edit and current ticket asset candidates; no fixture fallback. Lifecycle commands belong to INT-04.02 and are not claimed complete here.
- Actual changed paths / key symbols: real-assets.tsx, real-asset-metadata.tsx, real-ticket-asset-picker.tsx; real ticket/auth entry; assets proxy; scoped holder_name projection; asset OpenAPI and generated contract.
- Acceptance and check summary: PostgreSQL asset catalog/lifecycle 2 passed; exception regression 1 passed in preceding review; Chrome real-assets 1 passed (7.3 s; 10.4 s total), frontend 135 passed, types/ESLint/Ruff passed; runtime contract 65 operations matched.
- Review type / findings / resolution: Codex self-review. Fixed missing asset proxy. Corrected stale design asset contract to actual existing runtime endpoints/DTOs; closed response DTOs and optional holder_name only after assignment scope filtering. UI form keeps initial expected version and retains stale draft; duplicate read does not rebase it. Locator mistakes fixed before final pass.
- Remaining blockers / decisions / defects: no open .01 technical failure. PO review pending; .02 and Parent regression/build have now passed, linked in the final .02 report. Model/device suggestions are not stock. No production deployment or new model call.
- Commit/build if available: b1fab8a on phase-c/int-04-asset-integration from merged main 7e12720. Documentation and remote delivery verified in the subsequent delivery note. No PR yet.
- Next eligible task / resume step: .02 is also review; final Parent checks and local PO instructions are in [INT-04.02/attempt-01](../workflow/task-history.md#task-int-04-02-attempt-01). Joint PO acceptance is pending; no next Parent started.

Keep sections 1-5 unchanged unless a justified authorized refinement is recorded. Update this handoff after every attempt, including unfinished/blocked work; retain earlier attempt reports in history. Synchronize the execution-board state/owner and current-context latest summary/history link. Do not duplicate report bodies in the board, invent evidence or mark unrelated parent/system gates passed.

> **Semantic UI states:** Follow the mandatory state-color mapping in [approved format](../../design/approved-format.md): active blue, ready/done green, waiting amber, blocked/error/overdue rose, locked/disabled gray. Use business enums and visible labels; capture task-owned evidence against the current final HTML.

> **PO-approved presentation refinements:** The current [approved format](../../design/approved-format.md) and final HTML include bright KPI frames/labels, unified toolbar/sidebar/account block with a default avatar, readable teal actions, and state-driven steppers (done green / awaiting approval amber / future gray). Assignment lock in an awaiting-approval proposal is amber; generic disabled/locked controls remain gray. Apply only the elements owned by this task. This refines appearance, not functional scope or dependencies.
