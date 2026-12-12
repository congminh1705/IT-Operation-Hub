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
async function write(page: Page, path: string, body: object) {
  const csrf = await page.request.get("/api/v1/auth/csrf");
  const r = await page.request.post(`/api/v1${path}`, {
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
test("native KB author/publisher/reader, revoked source and owner-only chat", async ({
  page,
  browser,
}) => {
  test.setTimeout(90000);
  page.setDefaultTimeout(10000);
  await login(page, "it_manager");
  await page.goto("/knowledge");
  await page
    .getByRole("button", {
      name: "Bài viết được cấp quyền biên tập",
      exact: true,
    })
    .click();
  await page
    .getByLabel("Tiêu đề", { exact: true })
    .fill("INT05 synthetic knowledge article");
  await Promise.all([
    page.waitForResponse(
      (r) =>
        r.url().includes("/api/v1/knowledge/editorial") &&
        r.request().method() === "GET",
    ),
    page.evaluate(() => window.dispatchEvent(new Event("focus"))),
  ]);
  await expect(page.getByLabel("Tiêu đề", { exact: true })).toHaveValue(
    "INT05 synthetic knowledge article",
  );
  await page.getByRole("button", { name: "Tạo bài viết", exact: true }).click();
  await page.getByRole("button", { name: "Xác nhận thao tác" }).click();
  await expect(
    page.getByText(
      "Đã ghi nhận thao tác. Kết quả thực thi xem ở trạng thái hiện tại.",
      { exact: true },
    ),
  ).toBeVisible();
  await page
    .getByRole("link", {
      name: "INT05 synthetic knowledge article",
      exact: true,
    })
    .click();
  await expect(page).toHaveURL(/edit=1/);
  const id = new URL(page.url()).searchParams.get("id")!;
  const editorialProbe = await page.request.get(
    `/api/v1/knowledge/${id}/editorial`,
  );
  expect(editorialProbe.status(), await editorialProbe.text()).toBe(200);
  await page.getByRole("button", { name: "Mở thao tác biên tập" }).click();
  await page
    .getByLabel("Nội dung", { exact: true })
    .fill("Synthetic source content for current ACL evidence.");
  await page.getByRole("button", { name: "Xem trước thay đổi" }).click();
  await page.getByRole("button", { name: "Xác nhận thao tác" }).click();
  await expect(
    page.getByText(
      "Đã ghi nhận thao tác. Kết quả thực thi xem ở trạng thái hiện tại.",
      { exact: true },
    ),
  ).toBeVisible();
  const editorial = await (
    await page.request.get(`/api/v1/knowledge/${id}/editorial`)
  ).json();
  expect(editorial.versions).toHaveLength(1);
  expect(editorial.capabilities).toEqual(["author", "access"]);
  const adminContext = await browser.newContext();
  const admin = await adminContext.newPage();
  await login(admin, "admin");
  await admin.goto(`/knowledge?id=${id}&edit=1`);
  await admin.getByRole("button", { name: "Mở thao tác biên tập" }).click();
  await admin.getByLabel("Phiên bản công bố").fill("1");
  await admin.getByRole("button", { name: "Xem trước thay đổi" }).click();
  await admin.getByRole("button", { name: "Xác nhận thao tác" }).click();
  await expect(
    admin.getByText(
      "Đã ghi nhận thao tác. Kết quả thực thi xem ở trạng thái hiện tại.",
      { exact: true },
    ),
  ).toBeVisible();
  let article = (
    await (await admin.request.get(`/api/v1/knowledge/${id}/editorial`)).json()
  ).article;
  await write(admin, `/knowledge/${id}/access`, {
    expectedVersion: article.revision,
    reader_user_ids: [],
    reader_team_ids: [],
    reader_roles: ["REQUESTER"],
    reason: "Synthetic publication to requester audience",
  });
  const requestContext = await browser.newContext();
  const requester = await requestContext.newPage();
  await login(requester, "requester");
  await requester.goto("/knowledge");
  await requester
    .getByRole("link", {
      name: "INT05 synthetic knowledge article",
      exact: true,
    })
    .click();
  await expect(
    requester.getByText("Synthetic source content for current ACL evidence.", {
      exact: true,
    }),
  ).toBeVisible();
  await requester.screenshot({
    path: resolve(nativeEvidenceDir("INT-05.01") + "/article-actual.png"),
    fullPage: true,
  });
  article = (
    await (await admin.request.get(`/api/v1/knowledge/${id}/editorial`)).json()
  ).article;
  await write(admin, `/knowledge/${id}/access`, {
    expectedVersion: article.revision,
    reader_user_ids: [],
    reader_team_ids: [],
    reader_roles: [],
    reason: "Synthetic source access revocation evidence",
  });
  await Promise.all([
    requester.waitForResponse(
      (r) =>
        r.url().includes(`/api/v1/knowledge/${id}/versions/1`) &&
        r.status() === 404,
    ),
    requester.evaluate(() => window.dispatchEvent(new Event("focus"))),
  ]);
  await expect(
    requester.getByText("Synthetic source content for current ACL evidence.", {
      exact: true,
    }),
  ).toHaveCount(0);
  expect(
    (
      await requester.request.get(`/api/v1/knowledge/${id}/versions/1`)
    ).status(),
  ).toBe(404);
  await requester.goto("/assistant");
  await requester
    .getByRole("button", { name: "Mở hội thoại", exact: true })
    .click();
  await expect(requester).toHaveURL(/\/assistant\?id=/);
  const chatId = new URL(requester.url()).searchParams.get("id")!;
  await expect(
    requester.getByText(
      "Trợ lý chưa khả dụng. Bạn vẫn có thể dùng biểu mẫu thủ công.",
      { exact: true },
    ),
  ).toBeVisible();
  await expect(
    requester.getByRole("button", { name: "Gửi cho trợ lý", exact: true }),
  ).toBeDisabled();
  expect(
    (
      await admin.request.get(`/api/v1/assistant/conversations/${chatId}`)
    ).status(),
  ).toBe(404);
  expect(
    (await requester.request.get("/api/v1/admin/assistant")).status(),
  ).toBe(403);
  await requester.setViewportSize({ width: 390, height: 844 });
  await requester.screenshot({
    path: resolve(nativeEvidenceDir("INT-05.01") + "/chat-mobile.png"),
    fullPage: true,
  });
  expect(
    await requester.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
  ).toBeTruthy();
  await requester
    .getByRole("button", { name: "Xóa hội thoại", exact: true })
    .click();
  await requester
    .getByRole("button", { name: "Xác nhận xóa hội thoại", exact: true })
    .click();
  await expect(requester).toHaveURL(/\/assistant$/);
  expect(
    (
      await requester.request.get(`/api/v1/assistant/conversations/${chatId}`)
    ).status(),
  ).toBe(404);
  await adminContext.close();
  await requestContext.close();
});
