import { nextWorkDate } from "./work-date";
import { expect, test, type Page } from "@playwright/test";
import { execFileSync } from "node:child_process";
import { randomUUID } from "node:crypto";
import { resolve } from "node:path";
import { pathToFileURL } from "node:url";

const evidence =
  process.env.ITOH_AUTOMATION_EVIDENCE ??
  "../../docs/implementation/evidence/INT-03.02";
const password = process.env.ITOH_REAL_E2E_PASSWORD;
test.skip(!password || process.env.ITOH_AUTH_MODE !== "real");
async function login(page: Page, email: string) {
  await page.goto("/login");
  await page.locator("#login-email").fill(email);
  await page.locator("#login-password").fill(password!);
  await page.locator("#access-submit").click();
  await expect(page).not.toHaveURL(/\/login(?:\?|$)/);
}
async function post(page: Page, path: string, data: object, method = "POST") {
  const token = await page.request.get("/api/v1/auth/csrf");
  const response = await page.request.fetch(`/api/v1${path}`, {
    method,
    data,
    headers: {
      Origin: process.env.PLAYWRIGHT_BASE_URL!,
      "X-CSRF-Token": (await token.json()).csrf_token,
      "Idempotency-Key": randomUUID(),
    },
  });
  expect(response.ok(), await response.text()).toBe(true);
  return response.json();
}
async function confirm(page: Page, label: string) {
  await page.getByRole("button", { name: label, exact: true }).click();
  await page
    .getByRole("button", { name: "Xác nhận thao tác", exact: true })
    .click();
}
test("native workflow, policy, separate approval outcome and retry stay scoped", async ({
  page,
  browser,
}) => {
  test.setTimeout(90_000);
  await page.setViewportSize({ width: 1440, height: 1000 });
  const reference = await browser.newPage({
    viewport: { width: 1440, height: 1000 },
  });
  await reference.goto(
    pathToFileURL(resolve("../../docs/design/final/05-ai.html")).href,
  );
  await reference.screenshot({
    path: resolve(evidence + "/ai-reference.png"),
    fullPage: true,
    animations: "disabled",
  });
  await reference.close();
  await login(page, "admin@integration.invalid");
  await page.goto("/automation/policies");
  await page.getByText("Soạn bản nháp quy trình", { exact: true }).click();
  const draft = page.getByRole("form", { name: "Bản nháp quy trình" });
  await draft
    .getByLabel("Tên quy trình")
    .fill("Synthetic integration workflow");
  await draft
    .getByLabel("Tên bước", { exact: true })
    .fill("Synthetic automated step");
  await draft.getByLabel("Ước tính phút").fill("10");
  await draft.getByLabel("Nguồn ước tính").fill("synthetic-reviewed-evidence");
  await confirm(page, "Lưu bản nháp quy trình");
  const summary = page
    .locator("summary")
    .filter({ hasText: "Synthetic integration workflow" });
  await expect(summary).toContainText("Bản nháp");
  await summary.click();
  await confirm(page, "Xem trước công bố");
  await expect(summary).toContainText("Đã công bố");
  const workflows = await (
    await page.request.get("/api/v1/automation/workflows")
  ).json();
  const workflow = workflows.items[0];
  const teams = await (
    await page.request.get("/api/v1/lookups?kind=automation_teams")
  ).json();
  const team = teams.items[0];
  await page.getByText("Tạo chính sách tự động hóa", { exact: true }).click();
  const policyForm = page.getByRole("form", {
    name: "Tạo chính sách",
    exact: true,
  });
  await policyForm
    .getByLabel("Phiên bản quy trình", { exact: true })
    .selectOption(workflow.id);
  await policyForm
    .getByLabel("Bắt đầu hiệu lực")
    .fill(new Date(Date.now() - 86400000).toISOString().slice(0, 16));
  await policyForm
    .getByLabel("Hết hiệu lực")
    .fill(new Date(Date.now() + 86400000).toISOString().slice(0, 16));
  await policyForm.getByLabel("Nhóm được cấp quyền").selectOption(team.id);
  await policyForm
    .getByLabel("Mức ưu tiên")
    .selectOption(["P1", "P2", "P3", "P4"]);
  await policyForm.getByLabel("Hạn mức phân công").fill("2");
  await confirm(page, "Xem trước tạo chính sách");
  await expect(
    page.locator("summary").filter({ hasText: "Chính sách v1" }),
  ).toBeVisible();
  const policies = await (
    await page.request.get("/api/v1/automation/policies")
  ).json();
  const policy = policies.items[0];
  expect(policy.available).toBe(false);
  expect(policy.enabled).toBe(false);
  await page.locator("summary").filter({ hasText: "Chính sách v1" }).click();
  const editor = page.getByRole("form", { name: "Sửa chính sách" });
  await editor.getByLabel("Trạng thái chính sách").selectOption("enabled");
  await confirm(page, "Xem trước thay đổi chính sách");
  await expect(
    page.locator("summary").filter({ hasText: "Chính sách v2" }),
  ).toContainText("Đang có hiệu lực");
  await editor
    .getByRole("button", { name: "Đọc lại phiên bản hiện tại" })
    .click();
  await editor.getByLabel("Trạng thái chính sách").selectOption("disabled");
  await confirm(page, "Xem trước thay đổi chính sách");
  await expect(
    page.locator("summary").filter({ hasText: "Chính sách v3" }),
  ).toContainText("Tắt");
  await editor
    .getByRole("button", { name: "Đọc lại phiên bản hiện tại" })
    .click();
  await editor.getByLabel("Trạng thái chính sách").selectOption("enabled");
  await confirm(page, "Xem trước thay đổi chính sách");
  await expect(
    page.locator("summary").filter({ hasText: "Chính sách v4" }),
  ).toContainText("Đang có hiệu lực");
  await editor
    .getByRole("button", { name: "Đọc lại phiên bản hiện tại" })
    .click();
  await post(
    page,
    `/automation/policies/${policy.id}`,
    { expectedVersion: 4, enabled: false },
    "PATCH",
  );
  await editor.getByLabel("Hạn mức phân công").fill("3");
  await confirm(page, "Xem trước thay đổi chính sách");
  await expect(editor.getByText(/STALE_VERSION/)).toBeVisible();
  await expect(editor.getByLabel("Hạn mức phân công")).toHaveValue("3");
  await editor
    .getByRole("button", { name: "Đọc lại phiên bản hiện tại" })
    .click();
  await editor.getByLabel("Trạng thái chính sách").selectOption("enabled");
  await confirm(page, "Xem trước thay đổi chính sách");
  await expect(
    page.locator("summary").filter({ hasText: "Chính sách v6" }),
  ).toContainText("Đang có hiệu lực");
  await page.evaluate(() => window.scrollTo(0, 0));
  await page.screenshot({
    path: resolve(evidence + "/policies-actual.png"),
    fullPage: true,
    animations: "disabled",
  });
  await page.setViewportSize({ width: 390, height: 844 });
  await expect
    .poll(() =>
      page.evaluate(
        () => document.documentElement.scrollWidth <= window.innerWidth,
      ),
    )
    .toBe(true);
  await page.screenshot({
    path: resolve(evidence + "/policies-mobile.png"),
    fullPage: true,
    animations: "disabled",
  });
  await page.setViewportSize({ width: 1440, height: 1000 });

  const categories = await (
    await page.request.get("/api/v1/lookups?kind=ticket_categories")
  ).json();
  const ticket = await post(page, "/tickets", {
    title: "Synthetic approval integration",
    description: "Controlled native integration evidence",
    category_id: categories.items[0].id,
    type: "INCIDENT",
    impact: "MEDIUM",
    urgency: "MEDIUM",
  });
  const workforce = await (await page.request.get("/api/v1/workforce")).json();
  const technician = workforce.items.find(
    (person: { display_name: string }) =>
      person.display_name === "Integration TECHNICIAN",
  );
  const workDate = nextWorkDate();
  await post(
    page,
    `/workforce/${technician.id}`,
    {
      expectedVersion: technician.version,
      reason: "Synthetic approved work schedule",
      days: [
        {
          local_date: workDate,
          holiday: false,
          budget_minutes: 60,
          working_intervals: [
            {
              starts_at: `${workDate}T08:00:00+07:00`,
              ends_at: `${workDate}T09:00:00+07:00`,
            },
          ],
        },
      ],
    },
    "PATCH",
  );
  await page.goto(`/tickets/${ticket.id}`);
  const plans = page.getByRole("region", { name: "Kế hoạch thực hiện" });
  await plans.getByText("Tạo phiên bản kế hoạch", { exact: true }).click();
  await plans
    .getByLabel("Quy trình đã công bố", { exact: true })
    .selectOption(workflow.id);
  await plans.getByLabel("Mục tiêu").fill("Synthetic approval plan");
  await plans.getByLabel("Bắt đầu công việc").fill(`${workDate}T08:00`);
  await plans.getByLabel("Kết thúc công việc").fill(`${workDate}T09:00`);
  await plans.getByRole("button", { name: "Lưu bản nháp kế hoạch" }).click();
  await expect(plans.getByText(/Đã lưu bản nháp kế hoạch/)).toBeVisible();
  const plan = (
    await (await page.request.get(`/api/v1/tickets/${ticket.id}/plans`)).json()
  ).items[0];
  await post(page, `/plans/${plan.id}/activate`, {
    expectedVersion: ticket.version,
    plan_version_id: plan.plan_version_id,
    expected_effective_version_id: null,
  });
  const fixture = JSON.parse(
    execFileSync(
      process.env.ITOH_REAL_E2E_PYTHON!,
      [
        process.env.ITOH_REAL_E2E_SCRIPT!,
        "automation-evidence",
        ticket.id,
        policy.id,
      ],
      { encoding: "utf8" },
    ),
  );
  await page.setViewportSize({ width: 390, height: 1000 });
  await page.goto("/assistant");
  await page.getByRole("button", { name: "Hoạt động", exact: true }).click();
  const workspace = page.getByRole("region", {
    name: "Hoạt động điều phối độc lập",
  });
  const activityFacts = await (
    await page.request.get("/api/v1/assistant/workspace/activity")
  ).json();
  const exceptionFact = activityFacts.approvals.items.find(
    (item: { id: string }) => item.id === fixture.approval_id,
  );
  expect(exceptionFact).toBeTruthy();
  const exceptionLink = workspace.locator(
    `a[href="/approvals?id=${fixture.approval_id}"]`,
  );
  await expect(exceptionLink).toContainText(exceptionFact.decision_status);
  await expect(exceptionLink).toContainText(exceptionFact.execution_status);
  await workspace
    .getByRole("button", {
      name: `Xem lượt chạy ${fixture.run_id.slice(0, 8)}`,
      exact: true,
    })
    .click();
  await expect(
    workspace.getByRole("heading", { name: "Chi tiết thực thi" }),
  ).toBeVisible();
  await expect(
    workspace.getByRole("list", { name: "Các bước điều phối" }),
  ).toBeVisible();
  await page.screenshot({
    path: resolve(evidence, "workspace-exception-mobile.png"),
    fullPage: true,
    animations: "disabled",
  });
  await exceptionLink.press("Enter");
  await expect(page).toHaveURL(
    new RegExp(`/approvals\\?id=${fixture.approval_id}`),
  );
  await page
    .getByLabel("Lý do quyết định")
    .fill("Synthetic authorized approval review");
  await confirm(page, "Xem trước quyết định");
  await expect(
    page.getByText("Đã phê duyệt; chưa xác nhận thực thi thành công."),
  ).toBeVisible();
  const task = await (
    await page.request.get(`/api/v1/tasks/${plan.tasks[0].id}`)
  ).json();
  expect(task.assignee_id).toBeNull();
  await page.screenshot({
    path: resolve(evidence + "/approved-pending-actual.png"),
    fullPage: true,
    animations: "disabled",
  });
  await page.goto("/automation/activity");
  const run = page.getByRole("region", { name: "Lần điều phối" }).filter({
    has: page.getByRole("heading", {
      name: "ticket.priority_changed",
      exact: true,
    }),
  });
  await expect(run.getByText("Failed", { exact: true })).toBeVisible();
  const retryRequest = page.waitForRequest(
    (request) =>
      request.method() === "POST" && request.url().endsWith("/retry"),
  );
  await confirm(page, "Xem trước phục hồi");
  const retry = await retryRequest;
  await expect(run.getByText("RetryScheduled", { exact: true })).toBeVisible();
  const csrf = await (await page.request.get("/api/v1/auth/csrf")).json();
  const retryKey = await retry.headerValue("idempotency-key");
  expect(retryKey).toBeTruthy();
  const replay = await page.request.post(retry.url(), {
    data: retry.postDataJSON(),
    headers: {
      Origin: process.env.PLAYWRIGHT_BASE_URL!,
      "X-CSRF-Token": csrf.csrf_token,
      "Idempotency-Key": retryKey!,
    },
  });
  expect(replay.status()).toBe(202);
  expect((await replay.json()).run_id).toBe(fixture.run_id);
  await page.screenshot({
    path: resolve(evidence + "/run-queued-actual.png"),
    fullPage: true,
    animations: "disabled",
  });
  const requester = await browser.newContext({
    baseURL: process.env.PLAYWRIGHT_BASE_URL,
  });
  try {
    const other = await requester.newPage();
    await login(other, "requester@integration.invalid");
    await other.goto("/automation/activity");
    await expect(
      other.getByText("Bạn không có quyền truy cập", { exact: true }),
    ).toBeVisible();
    expect(
      (await other.request.get("/api/v1/automation/policies")).status(),
    ).toBe(403);
    expect(
      (
        await other.request.get(`/api/v1/approvals/${fixture.approval_id}`)
      ).status(),
    ).toBe(403);
  } finally {
    await requester.close();
  }
});
