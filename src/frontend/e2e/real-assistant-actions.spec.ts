import { nextWorkDate } from "./work-date";
import { nativeEvidenceDir } from "./native-evidence";
import { test, expect, type Page } from "@playwright/test";
import { randomUUID } from "node:crypto";
import { resolve } from "node:path";
const password = process.env.ITOH_REAL_E2E_PASSWORD;
test.skip(!password || process.env.ITOH_AUTH_MODE !== "real");
async function login(page: Page, role: string) {
  await page.goto("/login");
  await page.locator("#login-email").fill(`${role}@integration.invalid`);
  await page.locator("#login-password").fill(password!);
  await page.locator("#access-submit").click();
  await expect(page).not.toHaveURL(/\/login(?:\?|$)/);
}
async function write(page: Page, path: string, body: object, method = "POST") {
  const csrf = await page.request.get("/api/v1/auth/csrf");
  const r = await page.request.fetch(`/api/v1${path}`, {
    method,
    data: body,
    headers: {
      Origin: process.env.PLAYWRIGHT_BASE_URL!,
      "X-CSRF-Token": (await csrf.json()).csrf_token,
      "Idempotency-Key": randomUUID(),
    },
  });
  expect(r.ok(), await r.text()).toBeTruthy();
  return r.json();
}
async function confirm(page: Page) {
  await page
    .getByLabel("Tôi đã kiểm tra nội dung và xác nhận ghi nghiệp vụ", {
      exact: true,
    })
    .check();
  await page
    .getByRole("button", { name: "Xác nhận ghi nghiệp vụ", exact: true })
    .click();
  await expect(
    page.getByText("Đã xác nhận kết quả ghi từ API nghiệp vụ.", {
      exact: true,
    }),
  ).toBeVisible();
}
test("native reviewed cards edit digest, reconcile lost response, reject stale and preserve independent forms", async ({
  page,
  browser,
}) => {
  test.setTimeout(120000);
  page.setDefaultTimeout(10000);
  await login(page, "requester");
  await page.goto("/assistant");
  await page.getByRole("button", { name: "Mở hội thoại", exact: true }).click();
  await expect(page).toHaveURL(/\/assistant\?id=/);
  const chatId = new URL(page.url()).searchParams.get("id")!;
  await page
    .getByRole("button", { name: "Mở thẻ hành động có xác nhận", exact: true })
    .click();
  const cards = page.getByRole("region", { name: "Thẻ hành động có xác nhận" });
  await cards
    .getByLabel("Tiêu đề yêu cầu")
    .fill("INT05 confirmed synthetic ticket");
  await cards
    .getByLabel("Mô tả yêu cầu")
    .fill("Original synthetic description reviewed by the requester");
  await cards.getByLabel("Danh mục").selectOption({ index: 1 });
  await cards.getByLabel("Tệp của yêu cầu", { exact: true }).setInputFiles({
    name: "review.pdf",
    mimeType: "application/pdf",
    buffer: Buffer.from("%PDF-1.4\nSynthetic reviewed attachment\n%%EOF"),
  });
  const firstResponse = page.waitForResponse(
    (r) =>
      r.url().endsWith("/api/v1/assistant/ticket-drafts") &&
      r.request().method() === "POST",
  );
  await cards
    .getByRole("button", { name: "Xem trước yêu cầu", exact: true })
    .click();
  const first = await (await firstResponse).json();
  await expect(
    cards.getByRole("region", { name: "Bản xem trước đã xác minh" }),
  ).toBeVisible();
  expect((await (await page.request.get("/api/v1/tickets")).json()).total).toBe(
    0,
  );
  expect(JSON.stringify(first)).not.toContain("content_base64");
  await cards
    .getByRole("button", { name: "Sửa và tạo lại bản xem trước" })
    .click();
  await cards
    .getByLabel("Mô tả yêu cầu")
    .fill("Edited synthetic description approved after a new digest");
  const changedResponse = page.waitForResponse(
    (r) =>
      r.url().endsWith(`/api/v1/assistant/ticket-drafts/${first.id}`) &&
      r.request().method() === "PATCH",
  );
  await cards
    .getByRole("button", { name: "Xem trước yêu cầu", exact: true })
    .click();
  const changed = await (await changedResponse).json();
  expect(changed.version).toBe(first.version + 1);
  expect(changed.preview_digest).not.toBe(first.preview_digest);
  await expect(
    cards.getByLabel("Tôi đã kiểm tra nội dung và xác nhận ghi nghiệp vụ", {
      exact: true,
    }),
  ).not.toBeChecked();
  const submissions: { key: string | undefined; body: string | null }[] = [];
  let lose = true;
  await page.route(
    `**/api/v1/assistant/ticket-drafts/${first.id}/confirm`,
    async (route) => {
      submissions.push({
        key: route.request().headers()["idempotency-key"],
        body: route.request().postData(),
      });
      if (lose) {
        lose = false;
        const result = await route.fetch();
        expect(result.status()).toBe(201);
        await route.abort("failed");
      } else await route.continue();
    },
  );
  await cards
    .getByLabel("Tôi đã kiểm tra nội dung và xác nhận ghi nghiệp vụ", {
      exact: true,
    })
    .check();
  await cards
    .getByRole("button", { name: "Xác nhận ghi nghiệp vụ", exact: true })
    .click();
  await expect(
    cards.getByRole("button", {
      name: "Kiểm tra lại cùng thao tác",
      exact: true,
    }),
  ).toBeVisible();
  await expect(cards.getByLabel("Nhóm thao tác")).toBeDisabled();
  await cards
    .getByRole("button", { name: "Kiểm tra lại cùng thao tác", exact: true })
    .click();
  await expect(
    cards.getByText("Đã xác nhận kết quả ghi từ API nghiệp vụ.", {
      exact: true,
    }),
  ).toBeVisible();
  expect(submissions).toHaveLength(2);
  expect(submissions[0].key).toBeTruthy();
  expect(submissions[1]).toEqual(submissions[0]);
  const tickets = (await (await page.request.get("/api/v1/tickets")).json())
    .items;
  expect(tickets).toHaveLength(1);
  const ticket = tickets[0];
  expect(ticket.description).toBe(
    "Edited synthetic description approved after a new digest",
  );
  expect(
    (
      await (
        await page.request.get(`/api/v1/tickets/${ticket.id}/attachments`)
      ).json()
    ).items,
  ).toHaveLength(1);
  await cards.getByRole("button", { name: "Đọc kết quả đã lưu" }).click();
  await expect(
    cards.getByText("Đã đọc kết quả đã lưu; không thực hiện thêm thao tác.", {
      exact: true,
    }),
  ).toBeVisible();
  expect(submissions).toHaveLength(2);
  await page.screenshot({
    path: resolve(
      nativeEvidenceDir("INT-05.02") + "/ticket-receipt-actual.png",
    ),
    fullPage: true,
  });
  const adminContext = await browser.newContext();
  const admin = await adminContext.newPage();
  await login(admin, "admin");
  const users = (await (await admin.request.get("/api/v1/users")).json()).items;
  const techId = users.find(
    (u: { role: string }) => u.role === "TECHNICIAN",
  ).id;
  await write(admin, `/tickets/${ticket.id}/assignment`, {
    expectedVersion: ticket.version,
    team_id: ticket.team_id,
    assignee_id: techId,
    reason: "Synthetic native assignment for card checks",
  });
  const staffContext = await browser.newContext();
  const staff = await staffContext.newPage();
  await login(staff, "technician");
  let current = await (
    await staff.request.get(`/api/v1/tickets/${ticket.id}`)
  ).json();
  if (current.status === "New")
    current = await write(staff, `/tickets/${ticket.id}/transitions`, {
      expectedVersion: current.version,
      target_status: "Open",
    });
  await write(staff, `/tickets/${ticket.id}/transitions`, {
    expectedVersion: current.version,
    target_status: "In Progress",
  });
  const linked = await write(page, "/assistant/conversations", {
    visibility: "PUBLIC",
    ticket_id: ticket.id,
  });
  await page.goto(`/assistant?id=${linked.id}`);
  await page
    .getByRole("button", { name: "Mở thẻ hành động có xác nhận", exact: true })
    .click();
  await page.getByLabel("Nhóm thao tác").selectOption("ticket");
  await page
    .getByRole("button", { name: "Mở thao tác ticket", exact: true })
    .click();
  await page
    .getByLabel("Nội dung gửi", { exact: true })
    .fill("Synthetic reviewed requester response");
  await page.getByRole("button", { name: "Xem trước thao tác ticket" }).click();
  await expect(
    page.getByRole("region", { name: "Bản xem trước đã xác minh" }),
  ).toBeVisible();
  current = await (
    await admin.request.get(`/api/v1/tickets/${ticket.id}`)
  ).json();
  await write(
    admin,
    `/tickets/${ticket.id}/priority`,
    {
      expectedVersion: current.version,
      priority: "P1",
      reason: "Synthetic external update for stale preview",
    },
    "POST",
  );
  await page
    .getByLabel("Tôi đã kiểm tra nội dung và xác nhận ghi nghiệp vụ", {
      exact: true,
    })
    .check();
  await page
    .getByRole("button", { name: "Xác nhận ghi nghiệp vụ", exact: true })
    .click();
  await expect(
    page.getByRole("status").filter({ hasText: "STALE_VERSION" }),
  ).toBeVisible();
  await expect(page.getByLabel("Nội dung gửi", { exact: true })).toHaveValue(
    "Synthetic reviewed requester response",
  );
  const comments = (
    await (
      await page.request.get(`/api/v1/tickets/${ticket.id}/comments`)
    ).json()
  ).items;
  expect(comments).toHaveLength(0);
  await admin.goto("/assistant");
  expect((await (await admin.request.get("/api/v1/auth/me")).json()).role).toBe(
    "ADMIN",
  );
  const metadata = admin.getByRole("region", {
    name: "Biểu mẫu quản lý an toàn",
  });
  await expect(metadata).toBeVisible({ timeout: 10000 });
  await metadata.getByRole("combobox").selectOption("admin.user_create");
  const formRequest = admin.waitForRequest(
    (r) =>
      r.url().endsWith("/api/v1/assistant/management-forms") &&
      r.method() === "POST",
  );
  await metadata
    .getByRole("button", { name: "Kiểm tra quyền mở biểu mẫu" })
    .click();
  expect((await formRequest).postDataJSON()).toEqual({
    intent: "admin.user_create",
  });
  await expect(
    metadata.getByRole("link", { name: "Mở chức năng gốc" }),
  ).toHaveAttribute("href", "/admin/users/new");
  expect(await metadata.locator('input[type="password"]').count()).toBe(0);
  await admin
    .getByRole("button", { name: /^Xem lượt chạy / })
    .first()
    .click();
  await expect(
    admin.getByRole("list", { name: "Các bước điều phối" }).locator("li"),
  ).toHaveCount(4);
  await expect(
    admin
      .getByRole("list", { name: "Các bước điều phối" })
      .getByText("Ghi nghiệp vụ", { exact: true }),
  ).toBeVisible();
  await admin.screenshot({
    path: resolve(
      nativeEvidenceDir("INT-05.02") + "/independent-activity-actual.png",
    ),
    fullPage: true,
  });
  // Native task fixture uses reviewed domain APIs, not client demo stores.
  current = await (
    await admin.request.get(`/api/v1/tickets/${ticket.id}`)
  ).json();
  const workDate = nextWorkDate();
  const start = `${workDate}T08:00:00+07:00`,
    end = `${workDate}T09:00:00+07:00`;
  await write(
    admin,
    `/workforce/${techId}`,
    {
      expectedVersion: 1,
      reason: "Synthetic verified working calendar",
      days: [
        {
          local_date: workDate,
          holiday: false,
          budget_minutes: 60,
          working_intervals: [{ starts_at: start, ends_at: end }],
        },
      ],
    },
    "PATCH",
  );
  const plan = await write(admin, `/tickets/${ticket.id}/plans`, {
    expectedVersion: current.version,
    goal: "Synthetic card execution plan",
    tasks: [
      {
        title: "INT05 human-confirmed task",
        estimated_minutes: 30,
        starts_at: start,
        ends_at: end,
        effort_evidence_ref: "SYNTHETIC-INT05",
        effort_evidence_version: 1,
        required_skill_ids: [],
      },
    ],
  });
  await write(admin, `/plans/${plan.id}/activate`, {
    expectedVersion: current.version,
    plan_version_id: plan.plan_version_id,
    expected_effective_version_id: null,
  });
  const task = plan.tasks[0];
  await write(admin, `/tasks/${task.id}/assignment`, {
    expectedVersion: 1,
    assignee_id: techId,
    team_id: ticket.team_id,
    reason: "Synthetic current capacity assignment",
    allocations: [{ starts_at: start, ends_at: `${workDate}T08:30:00+07:00` }],
  });
  await write(staff, `/tasks/${task.id}/transitions`, {
    expectedVersion: 2,
    target_status: "Ready",
  });
  const internal = await write(staff, "/assistant/conversations", {
    visibility: "INTERNAL",
    ticket_id: ticket.id,
  });
  await staff.goto(`/assistant?id=${internal.id}`);
  await staff
    .getByRole("button", { name: "Mở thẻ hành động có xác nhận", exact: true })
    .click();
  await staff.getByLabel("Nhóm thao tác").selectOption("task");
  await staff
    .getByRole("button", {
      name: "INT05 human-confirmed task · Ready",
      exact: true,
    })
    .click();
  await staff
    .getByRole("button", { name: "Xem trước thao tác công việc" })
    .click();
  await confirm(staff);
  expect(
    (await (await staff.request.get(`/api/v1/tasks/${task.id}`)).json()).status,
  ).toBe("In Progress");
  const before = await (
    await admin.request.get("/api/v1/assistant/workspace/activity")
  ).json();
  await staff
    .getByRole("button", { name: "Xóa hội thoại", exact: true })
    .click();
  await staff
    .getByRole("button", { name: "Xác nhận xóa hội thoại", exact: true })
    .click();
  await expect(staff).toHaveURL(/\/assistant$/);
  const after = await (
    await admin.request.get("/api/v1/assistant/workspace/activity")
  ).json();
  expect(after.runs.items.map((r: { id: string }) => r.id)).toEqual(
    before.runs.items.map((r: { id: string }) => r.id),
  );
  expect(
    (await (await staff.request.get(`/api/v1/tasks/${task.id}`)).json()).status,
  ).toBe("In Progress");
  const progress = page.getByRole("region", { name: "Yêu cầu cần theo dõi" });
  await progress.getByRole("radio").first().check();
  await page
    .getByRole("button", { name: "Xem tiến độ yêu cầu", exact: true })
    .click();
  await expect(
    page
      .getByRole("heading", { name: "Tiến độ yêu cầu", exact: true })
      .locator("..")
      .getByText("In Progress", { exact: true }),
  ).toBeVisible();
  expect(
    (
      await admin.request.get(`/api/v1/assistant/conversations/${chatId}`)
    ).status(),
  ).toBe(404);
  await adminContext.close();
  await staffContext.close();
});
