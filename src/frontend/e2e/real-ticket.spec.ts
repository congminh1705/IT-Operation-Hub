import { expect, test, type Page, type TestInfo } from "@playwright/test";
import { execFileSync } from "node:child_process";

const password = process.env.ITOH_REAL_E2E_PASSWORD;
test.skip(!password || process.env.ITOH_AUTH_MODE !== "real");

async function login(page: Page, email: string) {
  await page.goto("/login");
  await page.locator("#login-email").fill(email);
  await page.locator("#login-password").fill(password!);
  await page.locator("#access-submit").click();
  await expect(page).not.toHaveURL(/\/login(?:\?|$)/);
}

async function captureRealLayout(page: Page, info: TestInfo, name: string) {
  const original = page.viewportSize();
  for (const width of [1440, 390]) {
    await page.setViewportSize({ width, height: 1000 });
    await page.evaluate(() => window.scrollTo(0, 0));
    await expect
      .poll(() =>
        page.evaluate(() => {
          const root = document.documentElement;
          return root.scrollWidth - root.clientWidth;
        }),
      )
      .toBeLessThanOrEqual(1);
    await page.screenshot({
      path: info.outputPath(`${name}-${width}.png`),
      fullPage: true,
      animations: "disabled",
    });
  }
  if (original) await page.setViewportSize(original);
}

test("requester creates and searches real ticket; technician sees own internal reply only", async ({
  page,
  browser,
}, info) => {
  test.setTimeout(60_000);
  await login(page, "requester@integration.invalid");
  await page.goto("/tickets/new");
  await page.getByLabel("Tiêu đề").fill("INT-02 synthetic network issue");
  await page
    .getByLabel("Mô tả")
    .fill("Verify creation with native ticket data");
  await page.getByLabel("Danh mục").selectOption({ label: "Network" });
  await captureRealLayout(page, info, "ticket-create");
  await page.getByRole("button", { name: "Xem trước yêu cầu" }).click();
  await page.getByRole("button", { name: "Gửi yêu cầu" }).click();
  await expect(page).toHaveURL(/\/tickets\/[\da-f-]{36}$/);
  const detail = new URL(page.url()).pathname;
  await expect(
    page.getByRole("heading", { name: /INT-02 synthetic network issue/ }),
  ).toBeVisible();
  await page.goto("/tickets?q=synthetic+network");
  await expect(
    page.getByRole("rowheader", { name: /INT-02 synthetic network issue/ }),
  ).toBeVisible();
  await captureRealLayout(page, info, "ticket-list");

  const context = await browser.newContext({
    baseURL: process.env.PLAYWRIGHT_BASE_URL,
  });
  try {
    const staff = await context.newPage();
    await login(staff, "technician@integration.invalid");
    await staff.goto(detail);
    await staff.getByRole("button", { name: "Nhận yêu cầu" }).click();
    await expect(staff.getByText("Đã lưu thay đổi.")).toBeVisible();
    await staff.getByRole("button", { name: "Ghi chú nội bộ" }).click();
    await staff
      .getByRole("textbox", { name: "Phản hồi", exact: true })
      .fill("Private technician observation");
    await staff.getByRole("button", { name: "Trao đổi công khai" }).click();
    await expect(
      staff.getByRole("textbox", { name: "Phản hồi", exact: true }),
    ).toHaveValue("");
    await staff.getByRole("button", { name: "Ghi chú nội bộ" }).click();
    await expect(
      staff.getByRole("textbox", { name: "Phản hồi", exact: true }),
    ).toHaveValue("Private technician observation");
    await staff.getByRole("button", { name: "Xem trước phản hồi" }).click();
    await staff.getByRole("button", { name: "Xác nhận gửi" }).click();
    await expect(
      staff.getByText("Private technician observation"),
    ).toBeVisible();
    const internalFiles = staff.getByRole("region", { name: "Tệp phản hồi" });
    await internalFiles.locator("input[type=file]").setInputFiles({
      name: "note-evidence.pdf",
      mimeType: "application/pdf",
      buffer: Buffer.from("%PDF-1.7\n%%EOF"),
    });
    let uploadKey: string | undefined;
    const attach = (url: URL) =>
      url.pathname.endsWith("/attachments") &&
      url.searchParams.has("comment_id");
    await staff.route(attach, async (route) => {
      if (route.request().method() !== "POST") {
        await route.continue();
        return;
      }
      uploadKey = route.request().headers()["idempotency-key"];
      expect((await route.fetch()).status()).toBe(201);
      await route.abort("failed");
    });
    await internalFiles.getByRole("button", { name: "Tải tệp lên" }).click();
    await expect(
      internalFiles.getByText(/Chưa xác nhận kết quả/),
    ).toBeVisible();
    await staff.unroute(attach);
    const retryUpload = staff.waitForRequest(
      (request) =>
        request.method() === "POST" && attach(new URL(request.url())),
    );
    await internalFiles
      .getByRole("button", { name: "Kiểm tra lại tải lên" })
      .click();
    expect((await retryUpload).headers()["idempotency-key"]).toBe(uploadKey);
    const evidence = internalFiles.getByRole("link", {
      name: "note-evidence.pdf",
    });
    await expect(evidence).toBeVisible();
    await expect(evidence).toHaveCount(1);
    const downloadPath = (await evidence.getAttribute("href"))!;
    expect((await staff.request.get(downloadPath)).status()).toBe(200);
    await page.goto(detail);
    await expect(
      page.getByRole("heading", { name: /INT-02 synthetic network issue/ }),
    ).toBeVisible();
    await expect(page.getByText("Private technician observation")).toHaveCount(
      0,
    );
    expect((await page.request.get(downloadPath)).status()).toBe(404);
    await staff.getByRole("button", { name: "Trao đổi công khai" }).click();
    await staff
      .getByRole("textbox", { name: "Phản hồi", exact: true })
      .fill("The support team is checking the issue");
    await staff.getByRole("button", { name: "Xem trước phản hồi" }).click();
    await staff.getByRole("button", { name: "Xác nhận gửi" }).click();
    await expect(
      staff.getByText("The support team is checking the issue"),
    ).toBeVisible();
    await expect(
      staff.getByRole("button", { name: "Xem trước phản hồi" }),
    ).toBeEnabled();
    await captureRealLayout(staff, info, "ticket-detail");
    await page.goto("/dashboard");
    execFileSync(process.env.ITOH_REAL_E2E_PYTHON!, [
      process.env.ITOH_REAL_E2E_SCRIPT!,
      "deliver-notifications",
    ]);
    await page.goto("/notifications");
    const inbox = page.getByRole("region", { name: "Thông báo", exact: true });
    await expect(
      inbox.getByText("1 thông báo chưa đọc", { exact: true }),
    ).toBeVisible();
    await expect(page.locator("[data-unread-count]")).toHaveAttribute(
      "data-unread-count",
      "1",
    );
    await captureRealLayout(page, info, "notifications");
    await page.getByRole("button", { name: "Chưa đọc", exact: true }).click();
    await page.getByRole("button", { name: "Đánh dấu đã đọc" }).click();
    await expect(
      inbox.getByText("0 thông báo chưa đọc", { exact: true }),
    ).toBeVisible();
    await expect(page.locator("[data-unread-count]")).toHaveCount(0);
    await expect(page.getByRole("link", { name: "Mở yêu cầu" })).toHaveCount(0);
    await page.getByRole("button", { name: "Tất cả", exact: true }).click();
    await expect(page.getByRole("link", { name: "Mở yêu cầu" })).toBeVisible();
    const routingUrl = `/api/v1${detail}/assignment-options`;
    expect((await page.request.get(routingUrl)).status()).toBe(403);
    expect((await staff.request.get(routingUrl)).status()).toBe(403);
    const management = await browser.newContext({
      baseURL: process.env.PLAYWRIGHT_BASE_URL,
    });
    try {
      const manager = await management.newPage();
      await login(manager, "it_manager@integration.invalid");
      await manager.goto(detail);
      await expect(manager.getByLabel("Nhóm phụ trách")).toContainText(
        "Intake",
      );
      await expect(manager.getByLabel("Người phụ trách")).toContainText(
        "Integration TECHNICIAN",
      );
      await manager
        .getByLabel("Lý do phân công")
        .fill("Verify native manager assignment");
      await manager.getByRole("button", { name: "Lưu phân công" }).click();
      await expect(manager.getByText("Đã lưu thay đổi.")).toBeVisible();
    } finally {
      await management.close();
    }

    const labels = {
      Open: "Đã mở",
      "In Progress": "Đang xử lý",
      Pending: "Đang chờ",
      Resolved: "Đã giải quyết",
      Closed: "Đã đóng",
    };
    const checkBadges = async (target: Page, status: keyof typeof labels) => {
      const badges = target.locator(".ticket-detail-badges");
      await expect(badges).toHaveAttribute("data-status", status);
      await expect(badges.locator("[data-status]")).toHaveText(labels[status]);
      await expect(badges.locator("[data-priority]")).toHaveText(/^P[1-4]$/);
    };
    const transition = async (
      target: Page,
      status: keyof typeof labels,
      note?: string,
    ) => {
      await target.locator('select[name="target_status"]').selectOption(status);
      if (note) {
        await target.getByLabel("Lý do", { exact: true }).fill(note);
        await target.getByLabel("Ghi chú công khai").fill(note);
      }
      const result = target.waitForResponse(
        (response) =>
          response.request().method() === "POST" &&
          response.url().endsWith("/transitions"),
      );
      await target.getByRole("button", { name: "Cập nhật trạng thái" }).click();
      expect((await result).status()).toBe(200);
      await checkBadges(target, status);
    };
    await staff.goto(detail);
    await transition(staff, "Open");
    await transition(staff, "In Progress");
    await transition(
      staff,
      "Pending",
      "Please confirm whether the issue still occurs",
    );
    await expect(staff.getByText("Tạm dừng", { exact: true })).toBeVisible();
    await page.goto(detail);
    await page
      .getByRole("textbox", { name: "Phản hồi", exact: true })
      .fill("The issue still occurs");
    await page.getByRole("button", { name: "Xem trước phản hồi" }).click();
    await page.getByRole("button", { name: "Xác nhận gửi" }).click();
    await checkBadges(page, "In Progress");
    await staff.goto(detail);
    await transition(
      staff,
      "Resolved",
      "Restored access through native troubleshooting",
    );
    await page.goto(detail);
    await transition(page, "Closed");
  } finally {
    await context.close();
  }
});

test("lost create response and rejected intake file recover on the same ticket", async ({
  page,
}) => {
  await login(page, "requester@integration.invalid");
  await page.goto("/tickets/new");
  await page.getByLabel("Tiêu đề").fill("INT-02 response recovery issue");
  await page
    .getByLabel("Mô tả")
    .fill("Recover the committed ticket after a lost response");
  await page.getByLabel("Danh mục").selectOption({ label: "Network" });
  let firstKey: string | undefined;
  await page.getByLabel("Tệp đính kèm", { exact: true }).setInputFiles({
    name: "intake-evidence.pdf",
    mimeType: "application/pdf",
    buffer: Buffer.from("Rejected PDF body"),
  });
  await page.getByRole("button", { name: "Xem trước yêu cầu" }).click();
  await page.route(
    "**/api/v1/tickets",
    async (route) => {
      firstKey = route.request().headers()["idempotency-key"];
      const result = await route.fetch();
      expect(result.status()).toBe(201);
      await route.abort("failed");
    },
    { times: 1 },
  );
  await page.getByRole("button", { name: "Gửi yêu cầu" }).click();
  await expect(page.getByText(/Chưa xác nhận đã tạo yêu cầu/)).toBeVisible();
  const retry = page.waitForRequest(
    (request) =>
      request.method() === "POST" &&
      new URL(request.url()).pathname === "/api/v1/tickets",
  );
  await page.getByRole("button", { name: "Gửi yêu cầu" }).click();
  expect((await retry).headers()["idempotency-key"]).toBe(firstKey);
  await expect(
    page.getByRole("status").filter({ hasText: "Không tải được tệp" }),
  ).toBeVisible();
  const savedPath = await page
    .getByRole("link", { name: "Mở yêu cầu đã tạo" })
    .getAttribute("href");
  await expect(page.getByLabel("Tiêu đề")).toHaveValue(
    "INT-02 response recovery issue",
  );
  await page
    .getByRole("button", { name: "Bỏ tệp intake-evidence.pdf" })
    .click();
  await page.getByLabel("Tệp đính kèm", { exact: true }).setInputFiles({
    name: "intake-evidence.pdf",
    mimeType: "application/pdf",
    buffer: Buffer.from("%PDF-1.7\n%%EOF"),
  });
  await page.getByRole("button", { name: "Thử lại tệp đính kèm" }).click();
  await expect(page).toHaveURL(/\/tickets\/[\da-f-]{36}$/);
  expect(new URL(page.url()).pathname).toBe(savedPath);
  await expect(
    page.getByRole("link", { name: "intake-evidence.pdf" }),
  ).toBeVisible();
  const result = await page.request.get(
    "/api/v1/tickets?scope=mine&q=INT-02+response+recovery+issue",
  );
  expect((await result.json()).total).toBe(1);
});
