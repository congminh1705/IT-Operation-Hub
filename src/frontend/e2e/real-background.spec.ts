import { nativeEvidenceDir } from "./native-evidence";
import { expect, test, type APIRequestContext } from "@playwright/test";
import { execFileSync, spawn, type ChildProcess } from "node:child_process";
import { randomUUID } from "node:crypto";
import { writeFileSync } from "node:fs";
import { resolve } from "node:path";

const password = process.env.ITOH_REAL_E2E_PASSWORD;
test.skip(
  !password ||
    process.env.ITOH_AUTH_MODE !== "real" ||
    !process.env.ITOH_TEST_REDIS_URL,
);
async function write(
  api: APIRequestContext,
  path: string,
  data: object,
  method = "POST",
) {
  const csrf = await (await api.get("/api/v1/auth/csrf")).json();
  const response = await api.fetch(`/api/v1${path}`, {
    method,
    data,
    headers: {
      Origin: process.env.PLAYWRIGHT_BASE_URL!,
      "X-CSRF-Token": csrf.csrf_token,
      "Idempotency-Key": randomUUID(),
    },
  });
  expect(response.ok(), await response.text()).toBe(true);
  return response.json();
}
const script = resolve("../backend/tests/int03_browser_worker.py");
function control(...args: string[]) {
  return execFileSync(process.env.ITOH_REAL_E2E_PYTHON!, [script, ...args], {
    encoding: "utf8",
  });
}
async function start(): Promise<ChildProcess> {
  const child = spawn(
    process.env.ITOH_REAL_E2E_PYTHON!,
    ["-u", script, "run"],
    { windowsHide: true, stdio: ["ignore", "pipe", "pipe"] },
  );
  child.stderr!.on("data", () => {});
  await new Promise<void>((resolve, reject) => {
    const timeout = setTimeout(() => {
      child.kill();
      reject(new Error("Isolated worker readiness timed out"));
    }, 30_000);
    let output = "";
    child.stdout!.on("data", (chunk) => {
      output = (output + chunk.toString()).slice(-2000);
      if (output.includes("INT03_WORKER_READY")) {
        clearTimeout(timeout);
        resolve();
      }
    });
    child.once("error", () => {
      clearTimeout(timeout);
      reject(new Error("Isolated worker could not start"));
    });
    child.once("exit", () => {
      clearTimeout(timeout);
      reject(new Error("Isolated worker exited before readiness"));
    });
  });
  return child;
}
async function stop(child: ChildProcess) {
  if (child.exitCode !== null) return;
  const exited = new Promise<void>((resolve) =>
    child.once("exit", () => resolve()),
  );
  child.kill();
  await exited;
}
type Run = {
  id: string;
  version: number;
  event_id: string;
  event_type: string;
  status: string;
  source_versions: Record<string, number>;
  action_count: number;
  actions: { id: string; type: string; execution_status: string }[];
};

test("production worker reassigns with all pages closed and polling cannot replay effects", async ({
  page,
  context,
}) => {
  test.setTimeout(120_000);
  await page.goto("/login");
  await page.locator("#login-email").fill("admin@integration.invalid");
  await page.locator("#login-password").fill(password!);
  await page.locator("#access-submit").click();
  await expect(page).not.toHaveURL(/\/login(?:\?|$)/);
  const api = context.request;
  const me = await (await api.get("/api/v1/auth/me")).json();
  const teams = await (await api.get("/api/v1/teams")).json();
  const team = teams.items[0];
  await write(api, `/teams/${team.id}/members`, {
    user_id: me.id,
    expectedVersion: team.version,
    active: true,
    reason: "Synthetic independent worker membership",
  });
  // Membership changes revoke affected sessions; obtain the new authorization context.
  await page.goto("/login");
  await page.locator("#login-email").fill("admin@integration.invalid");
  await page.locator("#login-password").fill(password!);
  await page.locator("#access-submit").click();
  await expect(page).not.toHaveURL(/\/login(?:\?|$)/);
  const workforceResponse = await api.get("/api/v1/workforce");
  expect(workforceResponse.status()).toBe(200);
  const people = await workforceResponse.json();
  const technician = people.items.find(
    (person: { display_name: string }) =>
      person.display_name === "Integration TECHNICIAN",
  );
  const day = new Intl.DateTimeFormat("sv-SE", {
    timeZone: "Asia/Ho_Chi_Minh",
  }).format(new Date(Date.now() + 8 * 86400000));
  const slot = {
    starts_at: `${day}T09:00:00+07:00`,
    ends_at: `${day}T09:30:00+07:00`,
  };
  for (const person of people.items.filter((person: { id: string }) =>
    [me.id, technician.id].includes(person.id),
  )) {
    await write(
      api,
      `/workforce/${person.id}`,
      {
        expectedVersion: person.version,
        reason: "Synthetic independent working calendar",
        days: [
          {
            local_date: day,
            holiday: false,
            budget_minutes: 60,
            working_intervals: [
              {
                starts_at: `${day}T09:00:00+07:00`,
                ends_at: `${day}T10:00:00+07:00`,
              },
            ],
          },
        ],
      },
      "PATCH",
    );
  }
  const workflow = await write(api, "/automation/workflows", {
    title: "Synthetic independent workflow",
    steps: [
      {
        title: "Independent reassignment task",
        estimated_minutes: 30,
        effort_evidence_ref: "synthetic-reviewed-estimate",
        effort_evidence_version: 1,
        required_skill_ids: [],
      },
    ],
  });
  await write(api, `/automation/workflows/versions/${workflow.id}/publish`, {
    expectedVersion: workflow.version,
  });
  const policy = await write(api, "/automation/policies", {
    workflow_version_id: workflow.id,
    starts_at: new Date(Date.now() - 60000).toISOString(),
    expires_at: new Date(Date.now() + 86400000).toISOString(),
    team_ids: [team.id],
    priorities: ["P1", "P2", "P3", "P4"],
    actions: ["assign", "reassign", "deadline_reminder"],
    assignment_limit: 3,
    reminder_limit: 2,
    reminder_interval_minutes: 30,
    reminder_recipient: "assignee",
  });
  await write(
    api,
    `/automation/policies/${policy.id}`,
    { expectedVersion: policy.version, enabled: true },
    "PATCH",
  );
  const categories = await (
    await api.get("/api/v1/lookups?kind=ticket_categories")
  ).json();
  const ticket = await write(api, "/tickets", {
    title: "Independent worker synthetic ticket",
    description: "Background independence evidence",
    category_id: categories.items[0].id,
    type: "INCIDENT",
    impact: "MEDIUM",
    urgency: "MEDIUM",
  });
  const plan = await write(api, `/tickets/${ticket.id}/plans`, {
    expectedVersion: ticket.version,
    workflow_version_id: workflow.id,
    goal: "Independent worker evidence",
    tasks: workflow.content.steps.map((step: object) => ({
      ...step,
      starts_at: `${day}T09:00:00+07:00`,
      ends_at: `${day}T10:00:00+07:00`,
    })),
  });
  await write(api, `/plans/${plan.id}/activate`, {
    expectedVersion: ticket.version,
    plan_version_id: plan.plan_version_id,
    expected_effective_version_id: null,
  });
  const taskId = plan.tasks[0].id;
  const profile = await (
    await api.get(`/api/v1/workforce/${technician.id}`)
  ).json();
  // A manual assignment is intentionally protected from automatic reassignment.
  // Establish the automated prerequisite through the same validated domain service.
  const assigned = JSON.parse(
    control("initial", taskId, policy.id, technician.id),
  );
  const ready = await write(api, `/tasks/${taskId}/transitions`, {
    expectedVersion: assigned.version,
    target_status: "Ready",
  });
  await page.close();
  expect(context.pages()).toHaveLength(0);
  const worker = await start();
  try {
    await write(api, `/workforce/${technician.id}/absences`, {
      expectedVersion: profile.version,
      ...slot,
      ends_at: `${day}T10:00:00+07:00`,
      reason: "Synthetic absence with workspace closed",
    });
    try {
      await expect
        .poll(
          async () =>
            (await (await api.get(`/api/v1/tasks/${taskId}`)).json())
              .assignee_id,
          { timeout: 30_000 },
        )
        .toBe(me.id);
    } catch (error) {
      const diagnostic = await (
        await api.get("/api/v1/automation/runs?page_size=100")
      ).json();
      const candidates = await (
        await api.get(
          `/api/v1/tasks/${taskId}/allocation-candidates?action=general`,
        )
      ).json();
      console.log(
        JSON.stringify({ synthetic_worker_diagnostic: diagnostic, candidates }),
      );
      throw error;
    }
    expect(context.pages()).toHaveLength(0);
    const changed = await (await api.get(`/api/v1/tasks/${taskId}`)).json();
    expect(changed.version).toBe(ready.version + 1);
    const reads = async (): Promise<Run[]> =>
      (await (await api.get("/api/v1/automation/runs?page_size=100")).json())
        .items;
    let absence!: Run;
    await expect
      .poll(
        async () => {
          absence = (await reads()).find(
            (run) =>
              run.event_type === "availability.changed" &&
              run.source_versions[technician.id] === profile.version + 1,
          )!;
          return absence?.status;
        },
        { timeout: 30_000 },
      )
      .toBe("Processed");
    expect(
      absence.actions.filter(
        (action) => action.type === "task.assignment_automated",
      ),
    ).toHaveLength(1);
    control("replay", absence.id);
    const monitor = await context.newPage();
    await monitor.setViewportSize({ width: 1440, height: 1000 });
    await monitor.clock.install();
    let runReads = 0;
    const mutations: string[] = [];
    monitor.on("request", (request) => {
      if (
        request.url().includes("/api/v1/automation/runs") &&
        request.method() === "GET"
      )
        runReads++;
      if (
        request.url().includes("/api/v1/") &&
        ["POST", "PATCH", "PUT", "DELETE"].includes(request.method())
      )
        mutations.push(request.method());
    });
    await monitor.goto("/automation/activity");
    await expect(
      monitor.getByText("task.assignment_automated · Succeeded", {
        exact: true,
      }),
    ).toBeVisible();
    const initialReads = runReads;
    for (let poll = 0; poll < 2; poll++) {
      const response = monitor.waitForResponse(
        (response) =>
          response.url().includes("/api/v1/automation/runs") &&
          response.request().method() === "GET",
      );
      await monitor.clock.fastForward(31_000);
      await (await response).finished();
      await monitor.clock.runFor(100);
      await expect.poll(() => runReads).toBeGreaterThan(initialReads + poll);
    }
    expect(mutations).toEqual([]);
    const after = await (await api.get(`/api/v1/tasks/${taskId}`)).json();
    expect(after.version).toBe(changed.version);
    const replayed = await (
      await api.get(`/api/v1/automation/runs/${absence.id}`)
    ).json();
    expect(replayed.actions.map((action: { id: string }) => action.id)).toEqual(
      absence.actions.map((action) => action.id),
    );
    expect(replayed.action_count).toBe(1);
    await monitor.screenshot({
      path: resolve(
        nativeEvidenceDir("INT-03.03") + "/independent-assignment-actual.png",
      ),
      fullPage: true,
      animations: "disabled",
    });
    await monitor.close();
    const locked = await write(api, `/tasks/${taskId}/assignment-lock`, {
      expectedVersion: after.version,
      locked: true,
      reason: "Synthetic protection during risk monitoring",
    });
    const risks: string[] = JSON.parse(control("risk", ticket.id));
    let riskRuns: Run[] = [];
    await expect
      .poll(
        async () => {
          riskRuns = (await reads()).filter((run) =>
            risks.includes(run.event_id),
          );
          return riskRuns.filter((run) => run.status === "Processed").length;
        },
        { timeout: 30_000 },
      )
      .toBe(2);
    const riskActions = riskRuns.flatMap((run) => run.actions);
    expect(
      riskActions.filter(
        (action) => action.type === "automation.deadline_reminder_requested",
      ),
    ).toHaveLength(1);
    expect(
      riskActions.filter(
        (action) => action.type === "automation.exception_review_requested",
      ),
    ).toHaveLength(1);
    const preserved = await (await api.get(`/api/v1/tasks/${taskId}`)).json();
    expect(preserved.version).toBe(locked.version);
    expect(preserved.assignee_id).toBe(me.id);
    expect(preserved.assignment_locked).toBe(true);
    const riskPage = await context.newPage();
    await riskPage.setViewportSize({ width: 1440, height: 1000 });
    await riskPage.goto("/automation/activity");
    await expect(
      riskPage
        .getByRole("region", { name: "Lần điều phối" })
        .filter({
          has: riskPage.getByRole("heading", {
            name: "ticket.sla_risk",
            exact: true,
          }),
        })
        .getByText("automation.exception_review_requested · AwaitingApproval", {
          exact: true,
        }),
    ).toBeVisible();
    await riskPage.screenshot({
      path: resolve(
        nativeEvidenceDir("INT-03.03") + "/risk-monitoring-actual.png",
      ),
      fullPage: true,
      animations: "disabled",
    });
    const currentTicket = await (
      await api.get(`/api/v1/tickets/${ticket.id}`)
    ).json();
    expect(currentTicket.version).toBe(ticket.version + 1);
    writeFileSync(
      resolve(nativeEvidenceDir("INT-03.03") + "/worker-observations.json"),
      JSON.stringify(
        {
          format_version: 1,
          observed_at: new Date().toISOString(),
          worker:
            "Production delivery_consumers registry over isolated Redis/Celery",
          data: "Synthetic accounts and isolated PostgreSQL schema",
          external_model_called_in_this_test: false,
          inherited_live_model_evidence:
            "task-history.md#ai-08-evidence-cross-check",
          workspace_pages_open_at_reassignment: 0,
          task_version_before: ready.version,
          task_version_after: changed.version,
          assignment_actions: absence.action_count,
          task_version_after_broker_replay_and_polling: after.version,
          run_reads_before_timer: initialReads,
          run_reads_after_two_polls: runReads,
          browser_mutations_during_polling: mutations,
          risk_source:
            "Two controlled current-version ticket.sla_risk domain events",
          risk_runs_processed: riskRuns.filter(
            (run) => run.status === "Processed",
          ).length,
          deadline_reminder_intents: riskActions.filter(
            (action) =>
              action.type === "automation.deadline_reminder_requested",
          ).length,
          exception_review_intents: riskActions.filter(
            (action) => action.type === "automation.exception_review_requested",
          ).length,
          locked_task_version_before_risk: locked.version,
          locked_task_version_after_risk: preserved.version,
          current_ticket_version_after_risk: currentTicket.version,
        },
        null,
        2,
      ) + "\n",
    );
  } finally {
    await stop(worker);
  }
});
