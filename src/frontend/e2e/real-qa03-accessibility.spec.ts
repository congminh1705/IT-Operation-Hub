import { nextWorkDate } from "./work-date";
import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";
import { mkdirSync, writeFileSync } from "node:fs";
import { resolve } from "node:path";
import { pathToFileURL } from "node:url";

test.skip(
  !process.env.ITOH_REAL_E2E_PASSWORD || process.env.ITOH_AUTH_MODE !== "real",
);
const evidence = resolve(
  process.env.ITOH_QA03_EVIDENCE ??
    "../../docs/implementation/evidence/QA-03.01",
);
mkdirSync(evidence, { recursive: true });

async function login(page: Page, role: string) {
  await page.goto("/login");
  await page
    .locator("#login-email")
    .fill(`${role.toLowerCase()}@integration.invalid`);
  await page
    .locator("#login-password")
    .fill(process.env.ITOH_REAL_E2E_PASSWORD!);
  await page.locator("#access-submit").press("Enter");
  await expect(page).toHaveURL(/\/dashboard$/);
}

async function audit(page: Page, name: string) {
  await page.evaluate(() => document.fonts.ready);
  const result = await new AxeBuilder({ page })
    .withTags(["wcag2a", "wcag2aa", "wcag21aa", "wcag22aa"])
    .analyze();
  writeFileSync(
    resolve(evidence, `${name}-axe.json`),
    JSON.stringify(
      {
        url: result.url,
        timestamp: result.timestamp,
        testEngine: result.testEngine,
        violations: result.violations,
        incomplete: result.incomplete,
        passedRules: result.passes.map((p) => p.id),
      },
      null,
      2,
    ),
  );
  expect(
    result.violations.map((v) => ({
      id: v.id,
      impact: v.impact,
      nodes: v.nodes.map((n) => n.target),
    })),
  ).toEqual([]);
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth + 1,
    ),
  ).toBe(true);
}

for (const role of ["REQUESTER", "TECHNICIAN", "IT_MANAGER", "ADMIN"]) {
  for (const width of [320, 390, 768, 1440]) {
    test(`${role} ${width}px native main journeys, keyboard and accessible names`, async ({
      page,
    }) => {
      test.setTimeout(90000);
      await page.setViewportSize({ width, height: 1000 });
      await page.emulateMedia({ reducedMotion: "reduce" });
      await login(page, role);
      await expect(page.locator("#workspace-main h1")).toBeVisible();
      await audit(page, `${role}-${width}-dashboard`);
      await page.keyboard.press("Control+Home");
      await page.locator(".shell-skip").focus();
      await page.keyboard.press("Enter");
      await expect(page.locator("#workspace-main")).toBeFocused();
      if (width <= 720) {
        const menu = page.getByRole("button", { name: "Mở điều hướng" });
        await menu.press("Enter");
        const drawer = page.getByRole("dialog", { name: "Điều hướng" });
        await expect(drawer).toBeVisible();
        await page.keyboard.press("Shift+Tab");
        expect(
          await drawer.evaluate((el) => el.contains(document.activeElement)),
        ).toBe(true);
        await page.keyboard.press("Escape");
        await expect(drawer).not.toBeVisible();
        await expect(menu).toBeFocused();
      }
      for (const route of [
        "/profile",
        role === "REQUESTER" ? "/tickets" : "/work",
        "/assistant",
      ]) {
        await page.goto(route);
        await expect(page.locator("#workspace-main h1")).toBeVisible();
        await expect(
          page.locator("#workspace-main [data-feedback=loading]"),
        ).toHaveCount(0);
        await audit(page, `${role}-${width}-${route.slice(1)}`);
      }
      await page.screenshot({
        path: resolve(evidence, `${role}-${width}-actual.png`),
        fullPage: true,
      });
    });
  }
}

test("populated ticket and dependency list remain keyboard operable at 320px", async ({
  page,
}) => {
  test.setTimeout(90000);
  await page.setViewportSize({ width: 320, height: 1000 });
  await page.emulateMedia({ reducedMotion: "reduce" });
  await login(page, "REQUESTER");
  await page.goto("/tickets/new");
  await page.getByLabel("Tiêu đề").fill("QA03 keyboard native ticket");
  await page.getByLabel("Mô tả").fill("Synthetic accessible native journey");
  await page.getByLabel("Danh mục").selectOption({ label: "Network" });
  await audit(page, "populated-ticket-form-320");
  await page.getByRole("button", { name: "Xem trước yêu cầu" }).press("Enter");
  await page.getByRole("button", { name: "Gửi yêu cầu" }).press("Enter");
  await expect(page).toHaveURL(/\/tickets\/[\da-f-]{36}$/);
  const detail = new URL(page.url()).pathname;
  await page.goto("/logout");
  await expect(page).toHaveURL(/\/login$/);
  await login(page, "ADMIN");
  const token = (await (await page.request.get("/api/v1/auth/csrf")).json())
    .csrf_token;
  const skillResponse = await page.request.post("/api/v1/workforce/skills", {
    data: { name: "QA03 synthetic skill" },
    headers: {
      Origin: process.env.PLAYWRIGHT_BASE_URL!,
      "X-CSRF-Token": token,
      "Idempotency-Key": crypto.randomUUID(),
    },
  });
  expect(skillResponse.status()).toBe(201);
  const skill = await skillResponse.json();
  await page.goto(detail);
  const plans = page.getByRole("region", { name: "Kế hoạch thực hiện" });
  await plans
    .locator("summary")
    .filter({ hasText: "Tạo phiên bản kế hoạch" })
    .press("Enter");
  await plans.getByLabel("Mục tiêu").fill("QA03 dependency alternative");
  const workDate = nextWorkDate();
  for (let i = 0; i < 2; i++) {
    if (i)
      await plans
        .getByRole("button", { name: "Thêm công việc", exact: true })
        .press("Enter");
    await plans
      .getByLabel("Tên công việc", { exact: true })
      .nth(i)
      .fill(`QA03 step ${i + 1}`);
    await plans.getByLabel("Ước tính phút").nth(i).fill("30");
    await plans
      .getByLabel("Bắt đầu công việc")
      .nth(i)
      .fill(`${workDate}T${i ? "09" : "08"}:00`);
    await plans
      .getByLabel("Kết thúc công việc")
      .nth(i)
      .fill(`${workDate}T${i ? "10" : "09"}:00`);
    await plans
      .getByLabel("Nguồn ước tính", { exact: true })
      .nth(i)
      .fill("qa03-synthetic");
    await plans.getByLabel("Kỹ năng yêu cầu").nth(i).selectOption(skill.id);
  }
  await plans
    .getByLabel("Công việc tiên quyết")
    .nth(1)
    .selectOption({ label: "QA03 step 1" });
  await plans
    .getByRole("button", { name: "Lưu bản nháp kế hoạch" })
    .press("Enter");
  await expect(plans.getByText(/Đã lưu bản nháp kế hoạch/)).toBeVisible();
  await plans
    .locator("summary")
    .filter({ hasText: "QA03 dependency alternative" })
    .press("Enter");
  await expect(plans.getByText(/Phụ thuộc QA03 step 1/)).toBeVisible();
  await plans
    .getByRole("button", { name: "Xem trước kích hoạt" })
    .press("Enter");
  await plans
    .getByRole("button", { name: "Xác nhận kích hoạt" })
    .press("Enter");
  await expect(plans.getByText("Đã kích hoạt kế hoạch.")).toBeVisible();
  await page.screenshot({
    path: resolve(evidence, "dependency-list-320-actual.png"),
    fullPage: true,
  });
  await page.goto("/work?scope=work");
  for (const title of ["QA03 step 1", "QA03 step 2"])
    await expect(
      page.getByRole("heading", { name: title, exact: true }),
    ).toBeVisible();
  await audit(page, "populated-work-list-320");
  await page
    .locator("summary")
    .filter({ hasText: "Cập nhật công việc" })
    .first()
    .press("Enter");
  await expect(page.getByLabel("Thao tác").first()).toBeVisible();
  await page.screenshot({
    path: resolve(evidence, "work-list-keyboard-320-actual.png"),
    fullPage: true,
  });
});

test("login keyboard, eye selection, reduced motion and 200 percent layout zoom", async ({
  page,
  browser,
}) => {
  await page.setViewportSize({ width: 1440, height: 1000 });
  await page.goto("/login");
  await audit(page, "login");
  await page.locator("#login-email").focus();
  await page.keyboard.press("Tab");
  await expect(page.locator("#login-password")).toBeFocused();
  await page.locator("#login-password").fill("Synthetic selection");
  await page
    .locator("#login-password")
    .evaluate((el: HTMLInputElement) => el.setSelectionRange(2, 7));
  await page.locator("#access-toggle").click();
  await expect(page.locator("#login-password")).toHaveAttribute("type", "text");
  expect(
    await page
      .locator("#login-password")
      .evaluate((el: HTMLInputElement) => [el.selectionStart, el.selectionEnd]),
  ).toEqual([2, 7]);
  await page.emulateMedia({ reducedMotion: "reduce" });
  await expect(
    page.getByRole("button", { name: "Đã giảm chuyển động" }),
  ).toBeDisabled();
  const reference = await browser.newPage({
    viewport: { width: 1440, height: 1000 },
    reducedMotion: "reduce",
  });
  for (const file of ["login.html", "05-ai.html", "index.html"]) {
    await reference.goto(
      pathToFileURL(resolve("../../docs/design/final", file)).href,
    );
    await reference.screenshot({
      path: resolve(evidence, `reference-${file}.png`),
      fullPage: true,
      animations: "disabled",
    });
  }
  await reference.close();
  for (const role of ["REQUESTER", "TECHNICIAN", "IT_MANAGER", "ADMIN"]) {
    await login(page, role);
    await page.evaluate(() => {
      document.documentElement.style.zoom = "2";
    });
    await expect(page.locator("#workspace-main h1")).toBeVisible();
    await audit(page, `${role}-zoom200`);
    await page.screenshot({
      path: resolve(evidence, `${role}-zoom200-actual.png`),
      fullPage: true,
    });
    await page.evaluate(() => {
      document.documentElement.style.zoom = "";
    });
    await page.goto("/logout");
    await expect(page).toHaveURL(/\/login$/);
  }
});
