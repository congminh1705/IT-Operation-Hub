import { nativeEvidenceDir } from "./native-evidence";
import { test, expect, type Page } from "@playwright/test";
import { execFileSync } from "node:child_process";
import { resolve } from "node:path";
import { mkdirSync, writeFileSync } from "node:fs";
test.skip(
  !process.env.ITOH_REAL_E2E_PASSWORD || process.env.ITOH_AUTH_MODE !== "real",
);
async function login(page: Page, role: string) {
  await page.goto("/login");
  await page.locator("#login-email").fill(role + "@integration.invalid");
  await page
    .locator("#login-password")
    .fill(process.env.ITOH_REAL_E2E_PASSWORD!);
  await page.locator("#access-submit").click();
  await expect(page).not.toHaveURL(/\/login/);
}
async function write(page: Page, path: string, data: object) {
  const token = (await (await page.request.get("/api/v1/auth/csrf")).json())
    .csrf_token;
  const r = await page.request.post("/api/v1" + path, {
    data,
    headers: {
      Origin: process.env.PLAYWRIGHT_BASE_URL!,
      "X-CSRF-Token": token,
      "Idempotency-Key": crypto.randomUUID(),
    },
  });
  expect(r.ok(), await r.text()).toBeTruthy();
  return r.json();
}
test("native inbox badge/read retry, current-rights revocation, safe audit detail and route inventory", async ({
  page,
  browser,
}) => {
  test.setTimeout(150000);
  mkdirSync(resolve(nativeEvidenceDir("INT-06.02")), {
    recursive: true,
  });
  await login(page, "requester");
  const category = (
    await (
      await page.request.get("/api/v1/lookups?kind=ticket_categories")
    ).json()
  ).items[0];
  const ticket = await write(page, "/tickets", {
    title: "INT06 monitoring synthetic ticket",
    description: "Synthetic current-rights notification flow",
    category_id: category.id,
    type: "INCIDENT",
    impact: "MEDIUM",
    urgency: "MEDIUM",
  });
  const ac = await browser.newContext();
  const admin = await ac.newPage();
  await login(admin, "admin");
  const users = (await (await admin.request.get("/api/v1/users")).json()).items;
  const tech = users.find((u: { role: string }) => u.role === "TECHNICIAN");
  await write(admin, `/tickets/${ticket.id}/assignment`, {
    expectedVersion: ticket.version,
    team_id: ticket.team_id,
    assignee_id: tech.id,
    reason: "Synthetic assignment for native inbox proof",
    reason_code: "OTHER",
  });
  execFileSync(
    process.env.ITOH_REAL_E2E_PYTHON!,
    [process.env.ITOH_REAL_E2E_SCRIPT!, "deliver-notifications"],
    { env: process.env },
  );
  const tc = await browser.newContext();
  const staff = await tc.newPage();
  await login(staff, "technician");
  await staff.goto("/notifications");
  const notices = await (
    await staff.request.get("/api/v1/notifications")
  ).json();
  expect(notices.unread_count).toBeGreaterThan(0);
  await expect(staff.locator(".notice-badge")).toHaveText(
    String(notices.unread_count),
  );
  await expect(
    staff.getByRole("link", { name: "Mở yêu cầu", exact: true }).first(),
  ).toBeVisible();
  let lose = true;
  const attempts: { key: string | undefined; body: unknown }[] = [];
  await staff.route("**/api/v1/notifications/*/read", async (route) => {
    attempts.push({
      key: route.request().headers()["idempotency-key"],
      body: route.request().postData(),
    });
    if (lose) {
      lose = false;
      const r = await route.fetch();
      expect(r.status()).toBe(200);
      await route.abort("failed");
    } else await route.continue();
  });
  await staff
    .getByRole("button", { name: "Đánh dấu đã đọc", exact: true })
    .first()
    .click();
  await expect(
    staff.getByText("Chưa xác nhận thông báo đã đọc.", { exact: true }),
  ).toBeVisible();
  await staff
    .getByRole("button", { name: "Kiểm tra lại trạng thái đọc", exact: true })
    .click();
  await expect(
    staff.getByText("Đã xác minh trạng thái đã đọc.", { exact: true }),
  ).toBeVisible();
  expect(attempts).toHaveLength(2);
  expect(attempts[0]).toEqual(attempts[1]);
  await staff.screenshot({
    path: resolve(nativeEvidenceDir("INT-06.02") + "/inbox-actual.png"),
    fullPage: true,
  });
  const current = await (
    await admin.request.get(`/api/v1/tickets/${ticket.id}`)
  ).json();
  await write(admin, `/tickets/${ticket.id}/assignment`, {
    expectedVersion: current.version,
    team_id: ticket.team_id,
    assignee_id: null,
    reason: "Synthetic release before membership removal",
  });
  const teams = (await (await admin.request.get("/api/v1/teams")).json()).items;
  const team = teams.find((t: { id: string }) => t.id === ticket.team_id);
  await write(admin, `/teams/${team.id}/members`, {
    expectedVersion: team.version,
    user_id: tech.id,
    active: false,
    reason: "Synthetic current-rights revocation",
  });
  await staff.evaluate(() => window.dispatchEvent(new Event("focus")));
  await expect(
    staff.getByRole("link", { name: "Mở yêu cầu", exact: true }),
  ).toHaveCount(0);
  await expect(staff).toHaveURL(/\/login/);
  await login(staff, "technician");
  await staff.goto("/notifications");
  await expect(
    staff.getByRole("heading", { name: "Thông báo của bạn", exact: true }),
  ).toBeVisible();
  await expect(
    staff.getByRole("link", { name: "Mở yêu cầu", exact: true }),
  ).toHaveCount(0);
  await staff.goto(`/tickets/${ticket.id}`);
  expect(
    (await staff.request.get(`/api/v1/tickets/${ticket.id}`)).status(),
  ).toBe(404);
  await admin.goto("/audit?q=ticket.");
  await expect(admin.getByRole("table")).toBeVisible();
  const audit = await (
    await admin.request.get("/api/v1/audit?q=ticket.")
  ).json();
  expect(audit.total).toBeGreaterThan(0);
  await admin
    .getByRole("link", { name: "Xem sự kiện", exact: true })
    .first()
    .click();
  await expect(
    admin.getByRole("region", { name: "Chi tiết sự kiện" }),
  ).toBeVisible();
  await expect(
    admin.getByRole("heading", { name: "Trước", exact: true }),
  ).toBeVisible();
  await admin.screenshot({
    path: resolve(nativeEvidenceDir("INT-06.02") + "/audit-actual.png"),
    fullPage: true,
  });
  await admin.setViewportSize({ width: 390, height: 844 });
  expect(
    await admin.evaluate(
      () => document.documentElement.scrollWidth > innerWidth + 1,
    ),
  ).toBe(false);
  await admin.screenshot({
    path: resolve(nativeEvidenceDir("INT-06.02") + "/audit-mobile.png"),
    fullPage: true,
  });
  await admin.setViewportSize({ width: 1440, height: 1000 });
  await admin.goto("/reports?metric=MET01");
  await expect(admin.locator("[data-report-total]")).toBeVisible();
  await admin.getByLabel("Từ ngày", { exact: true }).fill("2026-12-01");
  await admin.route(/\/api\/v1\/reports\?/, (route) => route.abort("failed"));
  await admin.evaluate(() => window.dispatchEvent(new Event("focus")));
  await expect(
    admin.getByRole("button", { name: "Thử lại", exact: true }).last(),
  ).toBeVisible();
  await expect(admin.locator("[data-report-total]")).toHaveCount(0);
  await expect(admin.getByLabel("Từ ngày", { exact: true })).toHaveValue(
    "2026-12-01",
  );
  await admin.unroute(/\/api\/v1\/reports\?/);
  await admin
    .getByRole("button", { name: "Thử lại", exact: true })
    .last()
    .click();
  await expect(admin.locator("[data-report-total]")).toBeVisible();
  const inventory: Record<string, string[]> = {};
  for (const role of ["requester", "technician", "it_manager", "admin"]) {
    const context = await browser.newContext();
    const p = await context.newPage();
    await login(p, role);
    const paths = [
      "/dashboard",
      "/tickets?scope=mine",
      "/tickets/new",
      "/assistant",
      "/knowledge",
      "/assets?scope=mine",
      "/notifications",
      "/profile",
      "/profile/security",
    ];
    if (role !== "requester")
      paths.push(
        "/work?scope=mine",
        "/workforce",
        "/tickets?scope=work",
        "/assets?scope=work",
        "/work?scope=team",
      );
    if (["it_manager", "admin"].includes(role))
      paths.push(
        "/reports",
        "/audit",
        "/automation/policies",
        "/automation/activity",
        "/approvals",
      );
    if (role === "admin")
      paths.push(
        "/admin/users",
        "/admin/users/new",
        "/admin/departments",
        "/admin/teams",
        "/admin/categories",
        "/admin/sla",
        "/admin/assistant",
      );
    inventory[role] = [];
    for (const path of paths) {
      await p.goto(path);
      await expect(p.locator("#workspace-main")).toBeVisible();
      await expect(
        p.getByText("Chức năng chưa triển khai", { exact: true }),
      ).toHaveCount(0);
      await expect(
        p.getByText("Bố cục làm việc theo quyền của bạn.", { exact: true }),
      ).toBeVisible();
      inventory[role].push(path);
    }
    await p.goto("/logout");
    await expect(p).toHaveURL(/\/login/);
    inventory[role].push("/logout");
    await context.close();
  }
  writeFileSync(
    resolve(nativeEvidenceDir("INT-06.02") + "/route-smoke.json"),
    JSON.stringify(
      {
        native: true,
        readOnlyRouteSmoke: inventory,
        notificationReadAttempts: attempts.length,
        limitations:
          "Route smoke does not submit every domain form; native mutation suites and prior INT evidence remain separate.",
      },
      null,
      2,
    ) + "\n",
  );
  await ac.close();
  await tc.close();
});
