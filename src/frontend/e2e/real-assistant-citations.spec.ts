import { test, expect, type Page } from "@playwright/test";
import { resolve } from "node:path";
import { execFileSync } from "node:child_process";

test.skip(
  !process.env.ITOH_REAL_E2E_PASSWORD ||
    process.env.ITOH_INT05_PROVIDER_FIXTURE !== "1",
);
async function login(page: Page, role: string) {
  await page.goto("/login");
  await page.locator("#login-email").fill(`${role}@integration.invalid`);
  await page
    .locator("#login-password")
    .fill(process.env.ITOH_REAL_E2E_PASSWORD!);
  await page.locator("#access-submit").click();
  await expect(page).not.toHaveURL(/\/login/);
}
async function write(page: Page, path: string, body: object) {
  const csrf = await (await page.request.get("/api/v1/auth/csrf")).json();
  const r = await page.request.post(`/api/v1${path}`, {
    data: body,
    headers: {
      Origin: process.env.PLAYWRIGHT_BASE_URL!,
      "X-CSRF-Token": csrf.csrf_token,
      "Idempotency-Key": crypto.randomUUID(),
    },
  });
  expect(r.ok(), await r.text()).toBeTruthy();
  return r.json();
}
test("native citations, unknown replay, revoked source, provider outage and human composer", async ({
  page,
  browser,
}) => {
  test.setTimeout(90000);
  await login(page, "requester");
  await page.goto("/assistant");
  await page.getByRole("button", { name: "Mở hội thoại", exact: true }).click();
  await expect(page).toHaveURL(/assistant\?id=/);
  const chatId = new URL(page.url()).searchParams.get("id")!;
  await expect(
    page.getByText("Trợ lý sẵn sàng", { exact: true }),
  ).toBeVisible();
  const sent: { key: string | null; body: unknown }[] = [];
  let lose = true;
  await page.route(
    `**/api/v1/assistant/conversations/${chatId}/messages`,
    async (route) => {
      if (route.request().method() !== "POST") return route.continue();
      sent.push({
        key: route.request().headers()["idempotency-key"] ?? null,
        body: route.request().postDataJSON(),
      });
      if (lose) {
        lose = false;
        const response = await route.fetch();
        expect(response.status()).toBe(200);
        await route.abort("failed");
      } else await route.continue();
    },
  );
  await page
    .getByLabel("Nhắn cho Trợ lý AI")
    .fill("Explain the synthetic checklist.");
  await page
    .getByRole("button", { name: "Gửi cho trợ lý", exact: true })
    .click();
  await expect(
    page.getByRole("button", { name: "Kiểm tra lại kết quả", exact: true }),
  ).toBeEnabled();
  await page
    .getByRole("button", { name: "Kiểm tra lại kết quả", exact: true })
    .click();
  const citation = page.getByRole("link", {
    name: "INT05 synthetic cited checklist · v1",
    exact: true,
  });
  await expect(citation).toBeVisible();
  await expect.poll(() => sent.length).toBe(2);
  expect(sent[0]).toEqual(sent[1]);
  await expect(
    page.getByRole("button", { name: "Gửi cho trợ lý", exact: true }),
  ).toBeEnabled();
  expect(
    (
      await (
        await page.request.get(
          `/api/v1/assistant/conversations/${chatId}/messages`,
        )
      ).json()
    ).total,
  ).toBe(1);
  await page.screenshot({
    path: resolve(
      "../../docs/implementation/evidence/INT-05.03/cited-answer-actual.png",
    ),
    fullPage: true,
  });
  await page
    .getByLabel("Nhắn cho Trợ lý AI")
    .fill("Explain the checklist again.");
  await page
    .getByRole("button", { name: "Gửi cho trợ lý", exact: true })
    .click();
  await expect(
    page
      .locator('[data-outcome="REFUSED"]')
      .getByText("Không thể thực hiện", { exact: true }),
  ).toBeVisible();
  await expect(
    page.getByRole("link", { name: "Tạo yêu cầu bằng biểu mẫu" }).first(),
  ).toBeVisible();
  await expect(
    page.getByRole("region", { name: "Hoạt động điều phối độc lập" }),
  ).toBeVisible();
  const adminContext = await browser.newContext();
  const admin = await adminContext.newPage();
  await login(admin, "admin");
  const articleId = new URL(
    (await citation.getAttribute("href"))!,
    page.url(),
  ).searchParams.get("id");
  const staffContext = await browser.newContext();
  const staff = await staffContext.newPage();
  await login(staff, "technician");
  const ticket = (
    await (await staff.request.get("/api/v1/tickets")).json()
  ).items.find(
    (t: { title: string }) =>
      t.title === "INT05 synthetic draft handoff ticket",
  );
  const chat = await write(staff, "/assistant/conversations", {
    visibility: "PUBLIC",
    ticket_id: ticket.id,
  });
  await staff.goto(`/assistant?id=${chat.id}`);
  await staff.getByLabel("Hỗ trợ theo ticket").selectOption("reply_draft");
  await staff
    .getByLabel("Nhắn cho Trợ lý AI")
    .fill("Draft a synthetic response for human review.");
  await staff
    .getByRole("button", { name: "Gửi cho trợ lý", exact: true })
    .click();
  await expect(
    staff
      .locator('[data-outcome="DRAFT"]')
      .getByText("Bản nháp phản hồi", { exact: true }),
  ).toBeVisible();
  await staff
    .getByRole("link", {
      name: "Mở ô phản hồi và kiểm tra bản nháp",
      exact: true,
    })
    .click();
  const handoff = staff.getByRole("region", { name: "Bản nháp từ trợ lý" });
  await expect(handoff).toBeVisible();
  await handoff
    .getByRole("button", { name: "Kiểm tra nguồn và chèn bản nháp" })
    .click();
  const composer = staff.getByRole("textbox", {
    name: "Phản hồi",
    exact: true,
  });
  await expect(composer).toHaveValue("Use the synthetic checklist.");
  await composer.fill("Human edited draft must survive.");
  await expect(handoff.getByRole("button")).toBeDisabled();
  expect(
    (
      await (
        await staff.request.get(`/api/v1/tickets/${ticket.id}/comments`)
      ).json()
    ).items,
  ).toHaveLength(0);
  await staff.screenshot({
    path: resolve(
      "../../docs/implementation/evidence/INT-05.03/draft-composer-actual.png",
    ),
    fullPage: true,
  });
  await write(admin, `/knowledge/${articleId}/access`, {
    expectedVersion: 4,
    reader_user_ids: [],
    reader_team_ids: [],
    reader_roles: [],
    reason: "Synthetic mid-session source revocation",
  });
  await page.evaluate(() => window.dispatchEvent(new Event("focus")));
  await expect(citation).toHaveCount(0);
  await expect(
    page.getByText("Use the synthetic checklist.", { exact: true }),
  ).toHaveCount(0);
  await page.screenshot({
    path: resolve(
      "../../docs/implementation/evidence/INT-05.03/revoked-source-actual.png",
    ),
    fullPage: true,
  });
  execFileSync(
    process.env.ITOH_REAL_E2E_PYTHON!,
    [
      process.env.ITOH_REAL_E2E_SCRIPT!,
      "expire",
      "requester@integration.invalid",
    ],
    { env: process.env },
  );
  await page.evaluate(() => window.dispatchEvent(new Event("focus")));
  await expect(page).toHaveURL(/\/login/);
  await expect(
    page.getByRole("region", { name: "Hoạt động điều phối độc lập" }),
  ).toHaveCount(0);
  await adminContext.close();
  await staffContext.close();
});
