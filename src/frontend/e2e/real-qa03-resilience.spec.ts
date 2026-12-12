import { expect, test, type Page } from "@playwright/test";
import { mkdirSync, writeFileSync } from "node:fs";
import { resolve } from "node:path";

test.skip(
  !process.env.ITOH_REAL_E2E_PASSWORD || process.env.ITOH_AUTH_MODE !== "real",
);
const evidence = resolve(
  process.env.ITOH_QA03_EVIDENCE ??
    "../../docs/implementation/evidence/QA-03.02",
);
mkdirSync(evidence, { recursive: true });
async function login(page: Page, role = "requester") {
  await page.goto("/login");
  await page.locator("#login-email").fill(`${role}@integration.invalid`);
  await page
    .locator("#login-password")
    .fill(process.env.ITOH_REAL_E2E_PASSWORD!);
  await page.locator("#access-submit").click();
  await expect(page).toHaveURL(/\/dashboard$/);
}

test("slow and failed login never duplicates a request or reports success", async ({
  page,
}) => {
  await page.goto("/login");
  let count = 0;
  let release!: () => void;
  const held = new Promise<void>((resolve) => {
    release = resolve;
  });
  await page.route("**/api/v1/auth/login", async (route) => {
    count++;
    await held;
    await route.abort("failed");
  });
  await page.locator("#login-email").fill("requester@integration.invalid");
  await page
    .locator("#login-password")
    .fill(process.env.ITOH_REAL_E2E_PASSWORD!);
  await page.locator("#access-submit").click();
  await expect(page.locator("#access-submit")).toBeDisabled();
  await page.locator("#login-password").press("Enter");
  await expect.poll(() => count).toBe(1);
  release();
  await expect(page.locator("#access-submit")).toBeEnabled();
  await expect(page.locator("#access-summary")).not.toBeEmpty();
  await expect(page.locator("#login-email")).toHaveValue(
    "requester@integration.invalid",
  );
  await expect(page.locator(".workspace-shell")).toHaveCount(0);
  await page.unroute("**/api/v1/auth/login");
  await login(page);
});

test("native stale profile and network failure preserve draft and focus", async ({
  page,
}) => {
  await login(page);
  await page.goto("/profile");
  await page.locator("#profile-name").fill("QA03 unsaved human draft");
  const me = await (await page.request.get("/api/v1/auth/me")).json();
  const csrf = await (await page.request.get("/api/v1/auth/csrf")).json();
  const response = await page.request.patch("/api/v1/auth/profile", {
    headers: {
      Origin: process.env.PLAYWRIGHT_BASE_URL!,
      "X-CSRF-Token": csrf.csrf_token,
      "Idempotency-Key": crypto.randomUUID(),
    },
    data: {
      display_name: "QA03 concurrent server version",
      expectedVersion: me.version,
    },
  });
  expect(response.status()).toBe(200);
  await page.getByRole("button", { name: "Lưu thay đổi", exact: true }).click();
  const conflict = page
    .getByRole("alert")
    .filter({ hasText: "Hồ sơ đã thay đổi" });
  await expect(conflict).toBeVisible();
  await expect(conflict).toBeFocused();
  await expect(page.locator("#profile-name")).toHaveValue(
    "QA03 unsaved human draft",
  );
  await page.getByRole("button", { name: "Tải lại hồ sơ" }).click();
  await expect(page.locator("#profile-name")).toHaveValue(
    "QA03 unsaved human draft",
  );
  await page.route("**/api/v1/auth/profile", (route) => route.abort("failed"));
  await page.getByRole("button", { name: "Lưu thay đổi", exact: true }).click();
  await expect(
    page.getByRole("alert").filter({ hasText: "Tên đã nhập vẫn còn" }),
  ).toBeFocused();
  await expect(page.locator("#profile-name")).toHaveValue(
    "QA03 unsaved human draft",
  );
  expect(
    (await (await page.request.get("/api/v1/auth/me")).json()).display_name,
  ).toBe("QA03 concurrent server version");
  await page.screenshot({
    path: resolve(evidence, "profile-network-draft.png"),
    fullPage: true,
  });
  await page.unroute("**/api/v1/auth/profile");
  await page.getByRole("button", { name: "Lưu thay đổi", exact: true }).click();
  await expect(
    page.getByRole("status").filter({ hasText: "Đã lưu hồ sơ" }),
  ).toBeVisible();
});

test("native polling pauses in inactive page and resumes; no-approval workspace keeps draft", async ({
  page,
}) => {
  await login(page, "admin");
  test.setTimeout(150000);
  const trace: { path: string; status: number }[] = [];
  page.on("response", (response) => {
    if (response.url().includes("/api/v1/"))
      trace.push({
        path: new URL(response.url()).pathname,
        status: response.status(),
      });
  });
  let reads = 0;
  page.on("request", (request) => {
    if (/\/api\/v1\/tickets\?/.test(request.url())) reads++;
  });
  await page.goto("/tickets");
  await expect.poll(() => reads).toBeGreaterThan(0);
  const initial = reads;
  await page.waitForTimeout(31000);
  await expect.poll(() => reads).toBeGreaterThan(initial);
  await page.waitForTimeout(500);
  await page.evaluate(() => {
    Object.defineProperty(document, "visibilityState", {
      configurable: true,
      value: "hidden",
    });
    Object.defineProperty(document, "hidden", {
      configurable: true,
      value: true,
    });
    Object.defineProperty(document, "hasFocus", {
      configurable: true,
      value: () => false,
    });
    document.dispatchEvent(new Event("visibilitychange"));
    window.dispatchEvent(new Event("blur"));
  });
  const inactive = reads;
  await page.waitForTimeout(31000);
  expect(reads).toBe(inactive);
  await page.evaluate(() => {
    Object.defineProperty(document, "visibilityState", {
      configurable: true,
      value: "visible",
    });
    Object.defineProperty(document, "hidden", {
      configurable: true,
      value: false,
    });
    Object.defineProperty(document, "hasFocus", {
      configurable: true,
      value: () => true,
    });
    document.dispatchEvent(new Event("visibilitychange"));
    window.dispatchEvent(new Event("focus"));
  });
  await page.waitForTimeout(1000);
  await page.waitForTimeout(31000);
  await page.waitForTimeout(1000);
  writeFileSync(
    resolve(evidence, "polling-trace.json"),
    JSON.stringify(
      {
        trace,
        initial,
        inactive,
        reads,
        page: await page.evaluate(() => ({
          visible: document.visibilityState,
          focus: document.hasFocus(),
          heading: document.querySelector("h1")?.textContent,
        })),
      },
      null,
      2,
    ),
  );
  await expect.poll(() => reads).toBeGreaterThan(inactive);
  await page.goto("/assistant");
  await page.setViewportSize({ width: 390, height: 1000 });
  await page.getByRole("button", { name: "Mở hội thoại", exact: true }).click();
  const draft = page.getByRole("textbox", { name: "Nhắn cho Trợ lý AI" });
  await draft.fill("QA03 unsent native workspace draft");
  await page.getByRole("button", { name: "Hoạt động", exact: true }).click();
  await expect(
    page.getByRole("region", { name: "Hoạt động điều phối độc lập" }),
  ).toBeVisible();
  const workspace = page.getByRole("region", {
    name: "Hoạt động điều phối độc lập",
  });
  await expect(
    workspace.getByRole("link", { name: "Không có ngoại lệ trong phạm vi" }),
  ).toBeVisible();
  const activityFacts = await (
    await page.request.get("/api/v1/assistant/workspace/activity")
  ).json();
  expect(activityFacts.approvals.total).toBe(0);
  await expect(workspace.locator('a[href^="/approvals?id="]')).toHaveCount(0);
  await expect(
    page.getByRole("button", { name: /Xem trước quyết định|Phê duyệt/ }),
  ).toHaveCount(0);
  await page.getByRole("button", { name: "Hội thoại", exact: true }).click();
  await expect(draft).toHaveValue("QA03 unsent native workspace draft");
  expect(
    await page.evaluate(() => [localStorage.length, sessionStorage.length]),
  ).toEqual([0, 0]);
  await page.screenshot({
    path: resolve(evidence, "workspace-draft-mobile.png"),
    fullPage: true,
  });
});
