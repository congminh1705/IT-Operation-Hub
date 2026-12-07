import { expect, test, type Page } from "@playwright/test";
import { randomUUID } from "node:crypto";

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

test("real task scope, ticket plan and workforce calendar use native APIs", async ({
  page,
  browser,
}) => {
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
  await create(page, `/tickets/${ticket.id}/plans`, {
    expectedVersion: ticket.version,
    goal: "Synthetic work plan",
    tasks: [
      {
        title: "Verify the upstream link",
        estimated_minutes: 30,
        starts_at: "2026-12-15T08:00:00+07:00",
        ends_at: "2026-12-15T09:00:00+07:00",
        effort_evidence_ref: "synthetic-estimate",
        effort_evidence_version: 1,
        required_skill_ids: [skill.id],
      },
    ],
  });
  await page.goto(`/tickets/${ticket.id}`);
  const plans = page.getByRole("region", { name: "Kế hoạch thực hiện" });
  await plans.getByText("Synthetic work plan", { exact: false }).click();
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
    await staff.goto("/workforce?scope=mine");
    await expect(
      staff.getByText("Chưa có lịch", { exact: false }),
    ).toBeVisible();
  } finally {
    await technician.close();
  }
});
