---
id: itoh-api-contract
title: "OpenAPI Document"
type: reference
domain: api
module: contracts
tags: [api, contracts, design]
priority: 1
status: design-draft
owner: PO
approval: needs-review
updated: 2026-11-01
authority: primary
purpose: "Define the OpenAPI contract, security, DEMO examples, and verification conditions."
---

# OpenAPI Document

**Reviewed contract and runtime verification.** [OpenAPI JSON](openapi.json) retains design targets and marks133 implemented operations with x-runtime-implemented. QA-01 checks the complete implemented inventory and all parameters, bodies, responses and security against an actual FastAPI export; the existing generated TypeScript slice checks74 operations separately. Unmarked operations remain design-only. Passing this check does not authorize production deployment.

## Scope and status

| Topic | Artifact / outcome |
| --- | --- |
| Machine-readable contract | [openapi.json](openapi.json): 112 paths, 140 operations, 279 schemas;133 implemented operations verified |
| Traceability | [Operation catalog](operations.md): API01–19 → operationId/method/path/role/scope; UC/BR in the source catalog |
| Rules, TX, events | [API design](../technical/api-design.md): internal EVT01–17 are not HTTP routes |
| Business rules/permissions | [BR](../requirements/business-rules.md), [permissions](../requirements/permissions-matrix.md) |
| Authority | Project-owner review; detailed contract remains design-draft, not self-approved |

## Authentication, concurrency, and errors

PostgreSQL sessions with HttpOnly cookies; proposed cookie name itoh_session requires review, not JWT/localStorage. Login obtains pre-session CSRF and sends X-CSRF-Token. Mutations use CSRF/Origin and idempotency; GET does not change domain state. Backend supplies principal/role/grantor; public APIs accept neither forged requesters nor service identities. DTOs reject undeclared fields.

Versioned mutations use expectedVersion. The same idempotency key/digest returns the prior result; a different digest returns 409. In-flight requests do not call providers or apply effects twice; key lifetimes/retries remain D-40.201 means committed resource, 202 background acceptance only, 200 synchronous results, 204 logout/password change/chat deletion. Approval decisions have separate execution_status. Asset/task allocation remains atomic in domain services.

Error envelope: code/message/field_errors/request_id; 401/403/scoped 404/409/422/429/503. Missing/out-of-scope records share the same 404 message. Oversized files return 413. Lists use items/page/page_size/total after scope; page default 1, page_size 20, maximum 100. Timestamps are UTC with offsets; no secrets in URLs/logs/errors.

## Projections and refinement needs

TicketPublic excludes workforce plans/approvals/notes. TicketInternal is scoped to IT; separate response schemas avoid loading private data then hiding it client-side. Technician workforce access is self/minimal lookup; Admin has no blanket chat access. Assistant conversations belong to their owners; KB uses Published/current ACL. Retention/chat deletion does not delete business/audit/idempotency records. M/A require separately granted KB author/publisher rights; default deny until D-40 is resolved.

Two routes clarify existing UCs: PATCH /auth/profile (UC03, own display/contact details) and GET /lookups (minimum form data, not an employee directory). Profile/lookup naming, DTO enums, cookie names, limits, publisher policy, emergency handover, and exception grants remain D-40 proposals, not new operational decisions. Upload accepts one file per operation, up to 5 per UI action, each ≤10 MB, preserving business limits. Ticket timelines, asset assignment history, related tickets, and message history have GET routes; scope precedes every count. Group labels do not imply generic CRUD/DELETE.

## DEMO flows for contract review

Use fake UUIDs created in the test environment during implementation. Never put actual cookies/API keys/passwords in examples/repository. Tokens below are placeholders.

```http
POST /api/v1/tickets
Content-Type: application/json
X-CSRF-Token: DEMO-CSRF-PLACEHOLDER
Idempotency-Key: DEMO-ticket-001

{"title":"DEMO — prepare devices for fictitious employees","description":"DEMO — confirm configuration and handover deadline.","type":"SERVICE_REQUEST","category_id":"00000000-0000-4000-8000-000000000001","impact":"LOW","urgency":"LOW"}
```

Expected: 201/New/version; requester from session; SLA snapshot; same-key replay creates no duplicate ticket/event. Automation does not assign without a grant.

```http
POST /api/v1/approvals/00000000-0000-4000-8000-000000000002/decisions
Content-Type: application/json
X-CSRF-Token: DEMO-CSRF-PLACEHOLDER
Idempotency-Key: DEMO-approval-001

{"expectedVersion":2,"decision":"APPROVE","reason":"DEMO — resources checked","snapshot_versions":{"00000000-0000-4000-8000-000000000003":4}}
```

Expected: saved decision is distinct from execution. Changed versions/policy/skills/capacity cause 409 or execution Conflict after revalidation, not assignment from an old snapshot.

## Verification and future handover

### Frontend contract generation and drift checks

The FND-03.01 slice covers six account operations (CSRF, login, current user, logout, profile and password) and two ticket reads (list and detail). The [generator](generate_frontend_contract.py) reads OpenAPI and emits the selected DTOs and account operation metadata. Run these commands from the repo root:

```text
python docs/api/generate_frontend_contract.py
python docs/api/generate_frontend_contract.py --check
python -B -m unittest discover -s docs/api -p test_frontend_contract.py
pnpm --dir src/frontend typecheck
pnpm --dir src/frontend exec vitest run src/lib/api/http-account.test.ts
```

Review generated diffs and run the drift check before committing contract changes. TypeScript tests pin the account fields, supported profile fields and public/internal ticket boundary. The ticket server selects and authorizes its projection before serializing a response. The public TypeScript boundary excludes internal ticket context and preserves the draft's omitted, null or UUID assignee states.

The [account HTTP adapter](../../src/frontend/src/lib/api/http-account.ts) uses same-origin browser cookies, fetches the session-bound CSRF token before each mutation and forwards the draft idempotency header only where specified. It never automatically retries a mutation. Keep a caller-provided key with the confirmed intent for any later reconciliation. The browser supplies Origin and manages cookie values. Scoped account reads reuse the existing QueryClient identity key, abort signal and unauthorized handler. The app continues using its explicit DEMO transport until INT-01.

Login returns a generic 401 for invalid credentials. Use GET /auth/csrf?purpose=login to request a pre-session token. Authenticated mutations request GET /auth/csrf with the current cookie. Profile updates require display_name and expectedVersion. Contact phone remains an open policy proposal.

After the server implements the selected slice, export the FastAPI application's OpenAPI JSON to a local file and run:

```text
python docs/api/generate_frontend_contract.py --runtime /path/to/runtime-openapi.json
```

The check resolves local references and compares effective security, parameters, request schemas, status codes, response headers and response schemas. The operation IDs must match. Documented field names, required fields and additional-property constraints are significant. Prose and ordering of unordered schema alternatives are ignored. Resolve reported differences against the reviewed contract before updating the draft and regenerating. Real browser cookies, authorization, scope and concurrent mutations still require service and INT-01 verification.

[OpenAPI 3.1.1](https://spec.openapis.org/oas/v3.1.1.html) · [C4](../architecture/c4/README.md) · [DBML/ER](../database/README.md).

## Action cards and shared AI screen — D-42

AssistantResult includes action_cards (declarations, not effects). A trusted registry maps form_key to existing forms/APIs. Prefill contains no permissions/secrets/endpoints and only form-allowed fields. User confirmation sends the domain request with the operation's CSRF/version/idempotency controls. Tickets retain API13 draft/confirm; other forms use core APIs, not a generic proxy. Workspace unification does not change routes/operation counts; the new schema remains design-draft. Requesters see public ticket progress, not automation traces; forms/status remain available when the assistant is unavailable.

## Complete implemented boundary (QA-01)

Export FastAPI OpenAPI to a temporary JSON, then run `python docs/api/check_runtime_contract.py <runtime-export.json> --prove-drift` from the repository root using the backend environment. Missing/unexpected operations, operationId mismatches, parameters/request/response/security drift fail. The negative control intentionally removes a team-list parameter to demonstrate rejection outside the original generated-client slice. Run `python docs/api/generate_frontend_contract.py --check` and `python -m unittest discover -s docs/api -p "test_*.py"` separately. CI retains runtime export and build artifacts; historical actual evidence lives under docs/implementation/evidence/QA-01.01/.

## Phase F surface contract

AssistantResult and WorkspaceRunDetail carry an optional surface for rolling
upgrades. Current responses include version 1.0, catalog urn:itoh:a2ui:assistant:1
and a root Column. Message panels bind to the enclosing turn. Source and control
panels follow its outcome. The turn surface ID joins conversation and message
UUIDs with a hyphen. Run surfaces use the run UUID. Proposal and Candidate IDs
reference scoped exceptions. Nodes contain no arbitrary URLs or commands.
Clients check IDs, panel membership and current permissions before rendering.
No new operation, persistent layout or provider request is required.

Report turns return the existing ReportFacts schema in AssistantResult.report.
The content field holds explanatory text only. Clients should bind the metric
and report_path to the authorized turn and citation. WorkspaceException exposes
visible_open_tasks and visible_remaining_minutes for a proposed assignee.
These aggregates count unfinished work in effective plans within the caller's
task scope. An absent assignee has no workload value.

## Phase F.2 chat tools

AssistantResult.business optionally carries a BusinessCard, scoped BusinessRow
records and existing TaskView projections. The server selects a matching
SurfaceNode kind. The client checks role, task ownership for personal queues,
object IDs, turn and panel binding before mounting the trusted UI. Model output
does not specify URLs or commands. No new database migration is required.
The existing messages endpoint uses the same expectedVersion and idempotency key
for natural-language follow-ups. Short filters use the previous turn.
Explicit topic resumption can reuse the most recent matching business query
within the last ten turns of that private conversation. Results are reauthorized.
Personal asset rows include derived warranty status in detail and omit expiry
dates and serial numbers. Native task mutation endpoints still
check authorization, version and business rules.
