# Frontend foundation

The original FE-01.01 foundation remains at `/`. The business workspace now has
native adapters for identity, administration, tickets, work, automation, assets,
knowledge, assistant, dashboards, reports, notifications and scoped audit.
Real integration and explicit frontend DEMO mode have separate data sources.

## Runtime and installation

Run commands in `src/frontend`. The package manager is pinned to pnpm 12.16.1;
`devEngines.runtime` selects Node 24.22.2 for this project without replacing system Node.
An initial install needs network access to npm and the Node distribution host.
Use `pnpm.cmd` on Windows when PowerShell execution policy blocks `pnpm.ps1`;
on other shells use `pnpm`. A pnpm installation supporting automatic
`packageManager` selection can bootstrap the pinned version.

```powershell
pnpm.cmd install --frozen-lockfile
pnpm.cmd exec node --version
$env:ITOH_AUTH_MODE='demo' # Explicit frontend-only demo; use real settings below for integration.
pnpm.cmd typecheck
pnpm.cmd lint
pnpm.cmd format:check
pnpm.cmd test
pnpm.cmd build
pnpm.cmd dev --hostname 127.0.0.1
```

Visit `http://127.0.0.1:3000/`. Expected: HTTP 200, Vietnamese document language,
the IT Operations Hub heading and a Vietnamese foundation message. No API,
database, credentials or remote fonts are needed. Stop with Ctrl+C. For a built
production smoke check, run `pnpm.cmd start --hostname 127.0.0.1` after `build`.

Vitest runs the task-owned unit tests. Playwright exercises the generic UI in
Chromium: keyboard containment/return, Escape, field errors, pending states,
draft preservation, small-screen reflow and 200% CSS zoom.
`typecheck` generates Next route types before strict TypeScript checking, so it
also works before the first build. Lint is separate from the production build.

Resolved direct versions are in `package.json` and the real `pnpm-lock.yaml`.
Historical candidates in the version catalog are not an instruction to upgrade
unrelated packages. Run frozen install in a fresh checkout to reproduce this set;
do not hand-edit the lockfile. Build artifacts, dependency folders, local secrets
and TypeScript cache files are ignored by the frontend-local `.gitignore`.

The current workspace visual baseline is v1.3 / D-51 (Mac/Teal); D-47 login
remains unchanged. `/preview/primitives` and `/preview/feedback` are isolated
component previews, not completed business routes.

Run `pnpm.cmd exec playwright install chromium` once, then `pnpm.cmd test:e2e`.
An existing Chromium executable can be selected with the
`PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH` environment variable. The tests reuse the
local dev server at port 3000 or start it if absent. By default screenshots go to
ignored `test-results/feedback-captures`; set `FEEDBACK_EVIDENCE_DIR` explicitly
to save a task handoff. Optional reference captures require the approved local
design server and `DESIGN_REFERENCE_URL=http://127.0.0.1:8790`; they are skipped
when that variable is absent. No design server is required for application tests.
For production-render verification after `build`, set `PLAYWRIGHT_USE_BUILD=1`
and `PLAYWRIGHT_BASE_URL=http://127.0.0.1:3102` before running the suite.

Compatibility adjustment: ESLint 9.39.5 replaces the historical ESLint 10
candidate because the resolved Next plugin peer ranges exclude ESLint 10.
No peer-range overrides or disabled strict checks are used.

## Workspace shell (FE-02.03)

`/dashboard`, `/tickets`, `/work`, `/profile`, and the other declared navigation
destinations render honest placeholder screens. Their real feature behavior and
session routing belong to later tasks. The ordinary shell explicitly uses the
REQUESTER fixture until FE-03 session integration; a `role` query cannot change it.

For isolated four-role review, open `/preview/workspace/requester/dashboard`,
`/preview/workspace/technician/dashboard`, `/preview/workspace/manager/dashboard`
or `/preview/workspace/admin/dashboard`. These developer fixture routes are not
role switching in product navigation or a service authorization mechanism.
`?fixture=long-name` is an optional preview-only typography stress case.

`navigation.ts` projects the declared persona's role/capabilities into visible
destinations and bounded navigation scope. It never loads a whole department for
client filtering. Search only navigates to a pending ticket destination; logout
only opens an explicitly unimplemented placeholder and does not claim to end a
session. Real route/service authorization and data remain owned by later tasks.

The existing sprite and default avatar from the approved design are reused.
Playwright covers the four-role matrix, desktop rail, mobile drawer, account
disclosure, skip link, active queries, search encoding and 320/390/768/1440 layouts.
Set `SHELL_EVIDENCE_DIR` explicitly to save a shell handoff; default captures remain
under ignored `test-results`. Optional reference captures still require
`DESIGN_REFERENCE_URL`. No new runtime or test package was added for this task.

## Real cookie-session integration (INT-01.01)

Set `ITOH_AUTH_MODE=real` and `ITOH_BACKEND_ORIGIN` to the FastAPI origin
in the Next process. The browser uses the frontend origin for auth and the scoped administration API routes.
Configure `ITOH_AUTH_ORIGINS` on FastAPI to allow that exact browser origin.
For local loopback HTTP, use `ITOH_AUTH_INSECURE_DEV=1` on the backend only.
Use the same settings at Next build and runtime. INT-06 makes real mode the
default when `ITOH_AUTH_MODE` is absent; `ITOH_BACKEND_ORIGIN` is still required.
Missing backend configuration fails startup rather than serving synthetic data.
For the existing frontend DEMO/preview, explicitly set `ITOH_AUTH_MODE=demo`
before build and startup (PowerShell: `$env:ITOH_AUTH_MODE='demo'`). Invalid mode
values fail validation; real API errors never fall back to DEMO data.

Real mode renders the authenticated workspace shell with the account returned
by FastAPI. Profile, password and administration forms use that session.
All enabled business routes now use native adapters; the INT-06 inventory and
scope/check limitations are recorded in implementation task-history. Account creation requires an existing trusted D-29 verification
ID and the temporary password is submitted only to the server.

With `ITOH_TEST_DATABASE_URL` set to a disposable PostgreSQL database, run
`.venv/Scripts/python.exe tests/real_auth_browser.py` from `src/backend`.
The harness starts FastAPI at `http://127.0.0.1:8101` and Next at
`http://127.0.0.1:3101`, creates synthetic accounts in an isolated schema and
removes the schema afterwards. It generates a per-run password in memory.
Use the Playwright-installed Chromium or set
`PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH` to a local Chrome/Chromium binary.

For the INT-01.02 administration and password checks, run
`.venv/Scripts/python.exe tests/real_auth_browser.py e2e/real-admin.spec.ts`
from `src/backend` with the same PostgreSQL and Chrome settings. The harness
creates synthetic D-29 verification evidence in the isolated test schema.

## Phase F assistant UI

The server panel validator, local adapter and tree validator live in [surface-catalog.ts](src/features/assistant/surface-catalog.ts).
[AssistantSurface](src/features/assistant/assistant-surface.tsx) renders the local
catalog. Register new controls explicitly, gate them by current role and outcome,
and bind them to existing application handlers. Keep model text literal.
Run `npx vitest run src/features/assistant/surface-catalog.test.ts` for the
role matrix, malformed trees, citation binding and report snapshots.
See [delivery evidence](../../docs/implementation/05-acceptance.md#phase-f-verification).
