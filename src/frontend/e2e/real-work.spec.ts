import { nextWorkDate } from "./work-date";
import { nativeEvidenceDir } from "./native-evidence";
import { expect, test, type Page } from "@playwright/test";
import { randomUUID } from "node:crypto";
import { resolve } from "node:path";
import { pathToFileURL } from "node:url";

const password = process.env.ITOH_REAL_E2E_PASSWORD;
test.skip(!password || process.env.ITOH_AUTH_MODE !== "real");

async function login(page: Page, email: string) {
  await page.goto("/login");
  await page.locator("#login-email").fill(email);
  await page.locator("#login-password").fill(password!);
  await page.locator("#access-submit").click();
  await expect(page).not.toHaveURL(/\/login(?:\?|$)/);
}

async function create(page: Page, path: string, data: object) {
  const token = await page.request.get("/api/v1/auth/csrf");
  expect(token.status()).toBe(200);
  const response = await page.request.post(`/api/v1${path}`, {
    data,
    headers: {
      Origin: process.env.PLAYWRIGHT_BASE_URL!,
      "X-CSRF-Token": (await token.json()).csrf_token,
      "Idempotency-Key": randomUUID(),
    },
  });
  expect(response.status(), await response.text()).toBe(201);
  return response.json();
}

async function saveWorkforce(page: Page) {
  await page.getByRole("button", { name: "Lưu cấu hình nhân sự" }).click();
  await page.getByRole("button", { name: "Xác nhận lưu cấu hình" }).click();
}

test("real task scope, ticket plan and workforce calendar use native APIs", async ({
  page,
  browser,
}) => {
  test.setTimeout(90_000);
  await page.setViewportSize({ width: 1440, height: 1000 });
  const reference = await browser.newPage({
    viewport: { width: 1440, height: 1000 },
  });
  for (const [file, name] of [
    ["03-work.html", "work"],
    ["04-workforce.html", "workforce"],
  ]) {
    await reference.goto(
      pathToFileURL(resolve("../../docs/design/final", file)).href,
    );
    await reference.screenshot({
      path: resolve(nativeEvidenceDir("INT-03.01"), `${name}-reference.png`),
      fullPage: true,
      animations: "disabled",
    });
  }
  await reference.close();
  await login(page, "admin@integration.invalid");
  const categories = await page.request.get(
    "/api/v1/lookups?kind=ticket_categories",
  );
  expect(categories.status()).toBe(200);
  const category = (await categories.json()).items[0];
  const ticket = await create(page, "/tickets", {
    title: "Synthetic workboard ticket",
    description: "Native plan provenance",
    category_id: category.id,
    type: "INCIDENT",
    impact: "MEDIUM",
    urgency: "MEDIUM",
  });
  const skill = await create(page, "/workforce/skills", {
    name: "Synthetic work skill",
  });
  await page.goto(`/tickets/${ticket.id}`);
  const plans = page.getByRole("region", { name: "Kế hoạch thực hiện" });
  await plans.getByText("Tạo phiên bản kế hoạch", { exact: true }).click();
  await plans.getByLabel("Mục tiêu").fill("Synthetic work plan");
  await plans
    .getByLabel("Tên công việc", { exact: true })
    .fill("Verify the upstream link");
  await plans.getByLabel("Ước tính phút").fill("30");
  const workDate = nextWorkDate();
  await plans.getByLabel("Bắt đầu công việc").fill(`${workDate}T08:00`);
  await plans.getByLabel("Kết thúc công việc").fill(`${workDate}T09:00`);
  await plans
    .getByLabel("Nguồn ước tính", { exact: true })
    .fill("synthetic-estimate");
  await plans.getByLabel("Kỹ năng yêu cầu").selectOption(skill.id);
  await plans.getByRole("button", { name: "Lưu bản nháp kế hoạch" }).click();
  await expect(plans.getByText(/Đã lưu bản nháp kế hoạch/)).toBeVisible();
  await plans
    .locator("summary")
    .filter({ hasText: "Synthetic work plan" })
    .click();
  await expect(plans.getByText("Verify the upstream link")).toBeVisible();
  await plans.getByRole("button", { name: "Xem trước kích hoạt" }).click();
  await plans.getByRole("button", { name: "Xác nhận kích hoạt" }).click();
  await expect(plans.getByText("Đã kích hoạt kế hoạch.")).toBeVisible();
  await page.goto("/work?scope=work");
  await expect(
    page.getByRole("heading", { name: "Verify the upstream link" }),
  ).toBeVisible();
  await page.getByText("Cập nhật công việc", { exact: true }).click();
  await page.getByLabel("Thao tác").selectOption("Ready");
  await page.getByRole("button", { name: "Lưu cập nhật" }).click();
  await expect(page.getByText(/ALLOCATION_REQUIRED/)).toBeVisible();
  await expect(
    page.getByRole("heading", { name: "Verify the upstream link" }),
  ).toBeVisible();

  const technician = await browser.newContext({
    baseURL: process.env.PLAYWRIGHT_BASE_URL,
  });
  try {
    const staff = await technician.newPage();
    await login(staff, "technician@integration.invalid");
    await staff.goto("/work?scope=team");
    await expect(
      staff.getByRole("heading", { name: "Verify the upstream link" }),
    ).toBeVisible();
    await staff.goto("/work?scope=mine");
    await expect(
      staff.getByRole("heading", { name: "Verify the upstream link" }),
    ).toHaveCount(0);
    const me = await staff.request.get("/api/v1/auth/me");
    const staffId = (await me.json()).id;
    await page.goto("/workforce");
    await page.getByLabel("Nhân sự", { exact: true }).selectOption(staffId);
    await page.getByText("Chỉnh lịch và kỹ năng", { exact: true }).click();
    await page.getByLabel("Loại cập nhật").selectOption("skill");
    await page.getByLabel("Kỹ năng", { exact: true }).selectOption(skill.id);
    await page.getByLabel("Nguồn bằng chứng").fill("synthetic-evidence");
    await page.getByLabel("Phiên bản bằng chứng").fill("1");
    await page
      .getByLabel("Lý do", { exact: true })
      .fill("Synthetic skill verification");
    await saveWorkforce(page);
    await expect(page.getByText("Đã lưu cấu hình nhân sự.")).toBeVisible();
    await page.getByLabel("Loại cập nhật").selectOption("calendar");
    await page.getByLabel("Ngày làm việc", { exact: true }).fill(workDate);
    await page.getByLabel("Ngân sách phút").fill("60");
    await page.getByLabel("Bắt đầu", { exact: true }).fill("08:00");
    await page.getByLabel("Kết thúc", { exact: true }).fill("09:00");
    await page
      .getByLabel("Lý do", { exact: true })
      .fill("Synthetic working calendar");
    const saved = page.waitForResponse(
      (response) =>
        response.request().method() === "PATCH" &&
        response.url().includes("/workforce/"),
    );
    await saveWorkforce(page);
    expect((await saved).status()).toBe(200);
    await page.evaluate(() => {
      (document.activeElement as HTMLElement)?.blur();
      window.scrollTo(0, 0);
    });
    await page.screenshot({
      path: resolve(nativeEvidenceDir("INT-03.01") + "/workforce-actual.png"),
      fullPage: true,
      animations: "disabled",
    });
    await page.goto("/work?scope=work");
    await page.getByText("Phân công công việc", { exact: true }).click();
    await page.getByRole("button", { name: "Tải phương án phân công" }).click();
    await page.getByLabel("Người thực hiện").selectOption(staffId);
    await page
      .getByLabel("Lý do phân công")
      .fill("Synthetic capacity-backed assignment");
    const assignmentKeys: (string | undefined)[] = [];
    await page.route("**/api/v1/tasks/*/assignment", async (route) => {
      assignmentKeys.push(route.request().headers()["idempotency-key"]);
      if (assignmentKeys.length === 1) {
        const response = await route.fetch();
        expect(response.status()).toBe(200);
        await route.abort("failed");
      } else await route.continue();
    });
    await page.getByRole("button", { name: "Xác nhận phân công" }).click();
    await expect(page.getByText(/Chưa xác nhận phân công/)).toBeVisible();
    await page.getByRole("button", { name: "Kiểm tra lại kết quả" }).click();
    await expect(page.getByText("Đã phân công công việc.")).toBeVisible();
    expect(assignmentKeys).toHaveLength(2);
    expect(assignmentKeys[0]).toBeTruthy();
    expect(assignmentKeys[1]).toBe(assignmentKeys[0]);
    await page.unroute("**/api/v1/tasks/*/assignment");
    await page.getByText("Cập nhật công việc", { exact: true }).click();
    await page.getByLabel("Thao tác").selectOption("lock");
    await page
      .getByLabel("Lý do", { exact: true })
      .fill("Synthetic assignment protection");
    await page.getByRole("button", { name: "Lưu cập nhật" }).click();
    await expect(page.getByText("Đã lưu thay đổi.")).toBeVisible();
    const currentTicket = await (
      await page.request.get(`/api/v1/tickets/${ticket.id}`)
    ).json();
    await create(page, `/tickets/${ticket.id}/plans`, {
      expectedVersion: currentTicket.version,
      goal: "Replacement with protected work",
      tasks: [
        {
          title: "Follow-up verification",
          estimated_minutes: 10,
          starts_at: `${workDate}T10:00:00+07:00`,
          ends_at: `${workDate}T11:00:00+07:00`,
          effort_evidence_ref: "synthetic-followup",
          effort_evidence_version: 1,
          required_skill_ids: [],
        },
      ],
    });
    await page.goto(`/tickets/${ticket.id}`);
    await plans
      .locator("summary")
      .filter({ hasText: "Replacement with protected work" })
      .click();
    await plans.getByRole("button", { name: "Xem trước kích hoạt" }).click();
    await plans.getByRole("button", { name: "Xác nhận kích hoạt" }).click();
    await expect(plans.getByText(/CARRYOVER_REQUIRED/)).toBeVisible();
    await plans.getByRole("button", { name: "Hủy xem trước" }).click();
    await plans
      .getByRole("checkbox", { name: /Verify the upstream link/ })
      .check();
    await plans.getByRole("button", { name: "Xem trước kích hoạt" }).click();
    await plans.getByRole("button", { name: "Xác nhận kích hoạt" }).click();
    await expect(plans.getByText("Đã kích hoạt kế hoạch.")).toBeVisible();
    await staff.goto("/work?scope=mine");
    await expect(
      staff.getByRole("heading", { name: "Verify the upstream link" }),
    ).toBeVisible();
    await staff.getByText("Cập nhật công việc", { exact: true }).click();
    for (const state of ["Ready", "In Progress"]) {
      await staff.getByLabel("Thao tác").selectOption(state);
      const updated = staff.waitForResponse(
        (response) =>
          response.request().method() === "POST" &&
          response.url().includes("/transitions"),
      );
      await staff.getByRole("button", { name: "Lưu cập nhật" }).click();
      expect((await updated).status()).toBe(200);
    }
    await expect(
      staff
        .locator(".work-card")
        .filter({ hasText: "Verify the upstream link" })
        .locator(".work-state"),
    ).toHaveText("Đang làm");
    await expect(staff.getByLabel("Thao tác")).toBeVisible();
    await staff.getByLabel("Thao tác").selectOption("progress");
    await staff.getByLabel("Số phút còn lại").fill("10");
    const progressed = staff.waitForResponse(
      (response) =>
        response.request().method() === "POST" &&
        response.url().includes("/progress"),
    );
    await staff.getByRole("button", { name: "Lưu cập nhật" }).click();
    expect((await progressed).status()).toBe(200);
    await staff.getByLabel("Thao tác").selectOption("Done");
    await staff
      .getByLabel("Kết quả", { exact: true })
      .fill("Synthetic verified resolution");
    await staff.getByRole("button", { name: "Lưu cập nhật" }).click();
    await expect(staff.getByText("Hoàn thành", { exact: true })).toBeVisible();
    await staff.screenshot({
      path: resolve(nativeEvidenceDir("INT-03.01") + "/work-actual.png"),
      fullPage: true,
      animations: "disabled",
    });
    await staff.setViewportSize({ width: 390, height: 844 });
    await expect
      .poll(() =>
        staff.evaluate(
          () => document.documentElement.scrollWidth <= window.innerWidth,
        ),
      )
      .toBe(true);
    await staff.screenshot({
      path: resolve(nativeEvidenceDir("INT-03.01") + "/work-mobile.png"),
      fullPage: true,
      animations: "disabled",
    });
    await staff.goto("/workforce?scope=mine");
    await expect(
      staff
        .locator(".calendar-days")
        .getByText("Chưa có lịch", { exact: false })
        .first(),
    ).toBeVisible();
    await page.goto("/workforce");
    await page.getByLabel("Nhân sự", { exact: true }).selectOption(staffId);
    await page.getByText("Chỉnh lịch và kỹ năng", { exact: true }).click();
    await page.getByLabel("Loại cập nhật").selectOption("skill");
    await page.getByLabel("Kỹ năng", { exact: true }).selectOption(skill.id);
    await page.getByLabel("Xác minh", { exact: true }).selectOption("no");
    await page
      .getByLabel("Lý do", { exact: true })
      .fill("Synthetic verification revocation");
    const revoked = page.waitForResponse(
      (response) =>
        response.request().method() === "PATCH" &&
        response.url().includes("/workforce/"),
    );
    await saveWorkforce(page);
    expect((await revoked).status()).toBe(200);
    await expect(page.getByLabel("Loại cập nhật")).toBeEnabled();
    await page.getByLabel("Loại cập nhật").selectOption("absence");
    for (const hour of ["10", "12"]) {
      await page
        .getByLabel("Bắt đầu", { exact: true })
        .fill(`${workDate}T${hour}:00`);
      await page
        .getByLabel("Kết thúc", { exact: true })
        .fill(`${workDate}T${hour}:30`);
      await page
        .getByLabel("Lý do", { exact: true })
        .fill("Synthetic absence after revision");
      const absent = page.waitForResponse(
        (response) =>
          response.request().method() === "POST" &&
          response.url().endsWith("/absences"),
      );
      await saveWorkforce(page);
      expect((await absent).status()).toBe(201);
      await expect(page.getByLabel("Loại cập nhật")).toBeEnabled();
    }
  } finally {
    await technician.close();
  }
});
