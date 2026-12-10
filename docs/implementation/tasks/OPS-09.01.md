---
id: itoh-task-ops-09-01
title: "OPS-09.01 — Implement allowlisted scoped reads and cited guidance"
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

# OPS-09.01 — Implement allowlisted scoped reads and cited guidance

## 1. Identity and objective

- **Parent:** [OPS-09](../04-operations-assistant.md#ops-09); Phase B, decisions/real services.
- **Module:** ai_assistant/read-tools.
- **Owner:** PO. **Status:** [execution board](../workflow/execution-board.md); the board is the single mutable registry.
- **Objective:** Route questions to authorized Published RAG and existing ticket/asset read services; server assembles allowed tools/source citations.
- **Trace:** US-AI01, US-AI02; AC-AI01, AC-AI02. (the subset mapped below).
- **Direct task prerequisites:** [OPS-07.02](OPS-07.02.md), [OPS-08.03](OPS-08.03.md), [OPS-02.03](OPS-02.03.md)
- **Mapped parent acceptance:** OPS-09 criterion 1; OPS-09 criterion 2. Parent completion requires the separate coverage and closure rules, not this task alone.
- **Rules:** [task workflow](../workflow/task-workflow.md).

## 2. Scope and expected outputs

**Included:** Route questions to authorized Published RAG and existing ticket/asset read services; server assembles allowed tools/source citations.

**Planned output boundaries**

- src/backend/app/modules/ai_assistant/ and its public ai_assistant/read-tools contracts: this task only.
- Affected Alembic migrations and domain/API/unit/integration tests.
- Existing public services/adapters may be extended narrowly; no Phase A screen rebuild.

**Excluded and phase boundary:** Implement only the named real-service/contract capability and its essential checks. Existing UI is reused; real browser wiring belongs to INT tasks. Do not perform unrelated domain work or production deployment.

Planned module paths are ownership hints, not assertions that files exist. Use the actual established package names and reuse predecessor interfaces; do not create empty scaffolds for these hints. Keep only the part of a listed module needed for this deliverable.

## 3. Embedded context package

| Existing source | Read only these sections / purpose | Authority |
| --- | --- | --- |
| [Parent acceptance](../04-operations-assistant.md#ops-09) | Criteria 1, 2 and the named objective; parent overview supplies the wider completion target | Planning |
| [ai/use-cases-stories-and-acceptance.md](../../ai/use-cases-stories-and-acceptance.md) | The linked assistant AC/TC and trusted action/audience behavior | Requirement / contract / design |
| [10-ai-assistant.md](../../10-ai-assistant.md) | The named intent/source/action/provider boundary relevant to the objective | Requirement / contract / design |
| [requirements/permissions-matrix.md](../../requirements/permissions-matrix.md) | Current role/record/audience rules for the named module and mid-session changes | Requirement / contract / design |
| [06-acceptance-criteria.md](../../06-acceptance-criteria.md) | Only the linked parent trace AC/TC and applicable cross-cutting cases | Requirement / contract / design |
| [Dependency evidence](../workflow/execution-board.md) | Read only the named direct prerequisites' outputs/interfaces/results; their cards are linked above | Execution evidence; currently NOT RUN |
| [Parent coverage and closure](../package-task-coverage.md#ops-09) | Leaf ownership of criteria and any external frontend/integration closure | Derived planning |

Read source rules using the parent trace and the objective, not all milestone files. Use CodeGraph first for existing indexed code around `ai_assistant/read-tools Implement allowlisted scoped reads and cited guidance`. Validate current source/context at start; planned output paths are not required inputs until their producing task is done.

## 4. Preconditions

A future request authorizes the selected implementation (or this decision-refinement work), the parent is activated, one executor is assigned, named leaf dependencies are done and source context is current. Resolve the affected D-40 decision/access before its consumer; do not invent enterprise policy. Task availability does not grant provider calls, data access or deployment beyond existing authorization.

## 5. Acceptance and verification

| Observable acceptance | Required verification / expected result |
| --- | --- |
| Route questions to authorized Published RAG and existing ticket/asset read services; server assembles allowed tools/source citations. | Test inaccessible IDs, missing sources and no arbitrary SQL/URL/external-image fetch tool. |
| Relevant selected parent rules are preserved within this deliverable; unowned outcomes remain assigned to other leaves/closure owners. | Compare actual output and failures to criteria 1, 2 in the parent and [coverage](../package-task-coverage.md#ops-09); no unrelated or partially completed predecessor is assumed. |
| This phase's source/transport boundary and failure semantics are enforced, with no false completion or sensitive output. | Use actual domain/API checks; real PostgreSQL is required for DB guarantees and fake clock for SLA. Provider mocks cover controlled branches, not A11. Record pass/fail/not-run and verify the phase exclusions above. |

**Checks to execute:** Test inaccessible IDs, missing sources and no arbitrary SQL/URL/external-image fetch tool. Use commands established by the relevant foundation task: frontend scripts in src/frontend, backend uv/check/test scripts in src/backend, or the actual documented evidence harness. Record exact commands at execution; no command/test pass is claimed in planning.

**Completion evidence:** observable result, affected source/test paths, actual check outcomes, review findings, remaining decisions and next eligible task. A service leaf may be DONE independently of later UI wiring; package-level UI acceptance is closed only by its named INT/FE owners.

## 6. Evidence and handoff

- Status: done. PO accepted the backend and API. [Acceptance](../workflow/task-history.md#ops09-po-acceptance).
- Latest report: [OPS-09.01/attempt-01](../workflow/task-history.md#task-ops-09-01-attempt-01).
- Existing conversation message API accepts an optional typed ticket/asset ID. The server uses the existing scoped read services and returns only the record code, state and canonical internal citation. Ordinary guidance retains the authorized Published RAG path.
- An accessible asset and ticket returned safe status. Foreign and absent IDs produced indistinguishable insufficient-evidence payloads. An unsupported tool name was rejected and no record details were sent to a provider.
- Limits: no live provider or browser wiring. INT-05 owns integration.

**Report contract:** after every actual attempt or session handoff, append a report to [task history](../workflow/task-history.md#reports) using [Format version 1](../workflow/task-history.md#entry-format), preserving its ten subsections and tables. Apply the [report validation checklist](../workflow/task-history.md#report-validation-before-handoff), then update this section with the latest report and current summary. A report may end in blocked/review/in-progress; it does not imply DONE.

Keep sections 1-5 unchanged unless a justified authorized refinement is recorded. Update this handoff after every attempt, including unfinished/blocked work; retain earlier attempt reports in history. Synchronize the execution-board state/owner and current-context latest summary/history link. Do not duplicate report bodies in the board, invent evidence or mark unrelated parent/system gates passed.

**Current closure — 2026-12-10:** task remains **done**; Parent OPS-09 is now **EPIC_DONE** after accepted/merged INT-05. [Latest closure audit](../workflow/task-history.md#phase-c-dependent-parent-closure-20261210). Earlier pending-integration handoffs below/above are historical and superseded for this gate. No new runtime test or live-provider call is claimed. Phase D gates remain separate.
