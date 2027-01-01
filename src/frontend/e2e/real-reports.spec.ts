import { nativeEvidenceDir } from "./native-evidence";
import { test, expect, type Page } from "@playwright/test";
import { resolve } from "node:path";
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
test("native dashboard report populations, empty mean, shared ledger and report explanation", async ({
  page,
  browser,
}) => {
  test.setTimeout(90000);
  await login(page, "requester");
  await expect(
    page.getByRole("heading", { name: "Không gian của bạn", exact: true }),
  ).toBeVisible();
  const categories = (
    await (
      await page.request.get("/api/v1/lookups?kind=ticket_categories")
    ).json()
  ).items;
  const ticket = await write(page, "/tickets", {
    title: "INT06 synthetic native report population",
    description:
      "Synthetic source population for dashboard/report browser checks",
    category_id: categories[0].id,
    type: "INCIDENT",
    impact: "MEDIUM",
    urgency: "MEDIUM",
  });
  await page.goto("/reports");
  await expect(
    page.getByText("Không có quyền truy cập", { exact: false }).first(),
  ).toBeVisible();
  expect(
    (await page.request.get("/api/v1/reports?metric_id=MET01")).status(),
  ).toBe(403);
  const ac = await browser.newContext();
  const admin = await ac.newPage();
  await login(admin, "admin");
  await expect(
    admin.getByRole("heading", { name: "Nhịp vận hành hôm nay", exact: true }),
  ).toBeVisible();
  const city = admin.getByRole("region", { name: "Không gian điều phối" });
  await expect(city).toBeVisible();
  for (const [i, metric] of ["MET16", "MET18", "MET19", "MET20"].entries()) {
    const response = await admin.request.get(
      "/api/v1/reports/coordination?metric_id=" + metric,
    );
    expect(response.ok()).toBeTruthy();
    const { total } = await response.json();
    await expect(admin.locator(".ops-queue-list nav a b").nth(i)).toHaveText(
      total.toLocaleString("vi-VN"),
    );
  }
  await city.getByRole("button", { name: "Nhiệm vụ" }).click();
  await expect(city.locator(".ops-map a").first()).toHaveAttribute(
    "href",
    /metric=MET16/,
  );
  await expect(admin.locator(".ops-capacity")).toContainText(
    "Khả năng tiếp nhận",
  );
  await expect(admin).toHaveURL(/\/dashboard$/);
  const native = await (
    await admin.request.get("/api/v1/reports?metric_id=MET01")
  ).json();
  await expect(admin.locator('[data-metric="MET01"] strong')).toHaveText(
    String(native.total),
  );
  await admin.locator('[data-metric="MET01"] a').click();
  await expect(admin).toHaveURL(/\/reports\?/);
  await expect(
    admin.locator('[data-report-metric="MET01"] [data-report-total]'),
  ).toHaveText("Tổng " + native.total);
  await expect(
    admin.getByRole("link", { name: new RegExp(ticket.code) }).first(),
  ).toBeVisible();
  await admin.screenshot({
    path: resolve(nativeEvidenceDir("INT-06.01") + "/report-actual.png"),
    fullPage: true,
  });
  await admin.goto("/reports?metric=MET08");
  await expect(admin.locator("[data-report-mean]")).toContainText("—");
  await expect(admin.locator("[data-report-mean]")).toContainText("n=0");
  await admin
    .getByRole("link", { name: "Giải thích số liệu theo nguồn", exact: true })
    .click();
  const explanation = admin.getByRole("region", { name: "Giải thích báo cáo" });
  await expect(explanation).toContainText("n=0");
  await expect(explanation).toContainText("—");
  await admin.goto("/reports?metric=MET22");
  const usage = await (await admin.request.get("/api/v1/reports/usage")).json();
  expect(usage.totals.unknown_attempts).toBe(1);
  expect(usage.totals.estimated_cost_microusd).toBeNull();
  await expect(
    admin
      .getByText("Chi phí ước tính (microUSD)", { exact: true })
      .first()
      .locator(".."),
  ).toContainText("Chưa biết");
  await expect(
    admin
      .getByText("Lượt chưa rõ kết quả", { exact: true })
      .first()
      .locator(".."),
  ).toContainText("1");
  await admin.screenshot({
    path: resolve(nativeEvidenceDir("INT-06.01") + "/usage-actual.png"),
    fullPage: true,
  });
  await admin
    .getByRole("link", { name: "Giải thích số liệu theo nguồn", exact: true })
    .click();
  await expect(
    admin
      .getByRole("region", { name: "Giải thích báo cáo" })
      .getByText("Chi phí ước tính (microUSD)", { exact: true })
      .locator(".."),
  ).toContainText("Chưa biết");
  const mc = await browser.newContext();
  const manager = await mc.newPage();
  await login(manager, "it_manager");
  await manager.goto("/reports?metric=MET22");
  await expect(manager.locator('[data-report-metric="MET01"]')).toBeVisible();
  expect(
    (
      await manager.request.get(
        "/api/v1/assistant/report-facts?metric_id=MET22",
      )
    ).status(),
  ).toBe(403);
  await expect(manager.getByText("Chưa biết", { exact: true })).toHaveCount(0);
  const tc = await browser.newContext();
  const tech = await tc.newPage();
  await login(tech, "technician");
  await expect(
    tech.getByRole("heading", { name: "Công việc trong ca", exact: true }),
  ).toBeVisible();
  const person = await (
    await tech.request.get("/api/v1/dashboards/technician")
  ).json();
  await expect(tech.locator("#dashboard-MET14")).toContainText(
    "Tổng " + person.unclaimed_tickets.total,
  );
  await tech.setViewportSize({ width: 390, height: 844 });
  expect(
    await tech.evaluate(
      () => document.documentElement.scrollWidth > innerWidth + 1,
    ),
  ).toBe(false);
  await tech.screenshot({
    path: resolve(nativeEvidenceDir("INT-06.01") + "/dashboard-mobile.png"),
    fullPage: true,
  });
  await ac.close();
  await mc.close();
  await tc.close();
});
