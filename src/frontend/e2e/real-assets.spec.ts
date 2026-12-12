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
  const response = await page.request.fetch(`/api/v1${path}`, {
    method,
    data: body,
    headers: {
      Origin: process.env.PLAYWRIGHT_BASE_URL!,
      "X-CSRF-Token": (await csrf.json()).csrf_token,
      "Idempotency-Key": randomUUID(),
    },
  });
  expect(response.ok(), await response.text()).toBeTruthy();
  return response.json();
}
test("real asset records, metadata and ticket picker preserve independent scopes", async ({
  page,
  browser,
}) => {
  test.setTimeout(90_000);
  await login(page, "admin");
  await page.goto("/assets?scope=work");
  await page.getByRole("button", { name: "Thêm tài sản", exact: true }).click();
  const form = page.getByRole("form", { name: "Thông tin tài sản" });
  await form.getByLabel("Mã tài sản").fill("INT04-LAPTOP");
  await form.getByLabel("Serial", { exact: true }).fill("INT04-SECRET-SERIAL");
  await expect(form.getByLabel("Nhóm quản lý").locator("option")).toHaveCount(
    2,
  );
  await form.getByLabel("Nhóm quản lý").selectOption({ index: 1 });
  await form.getByLabel("Nguồn ghi nhận").fill("PO-INVENTORY-INT04");
  await form.getByRole("button", { name: "Tạo tài sản", exact: true }).click();
  await form.getByRole("button", { name: "Xác nhận thao tác" }).click();
  await expect(
    page.getByRole("link", { name: "Xem hồ sơ INT04-LAPTOP" }),
  ).toBeVisible();
  const stock = (await (await page.request.get("/api/v1/assets")).json())
    .items[0];
  const users = (await (await page.request.get("/api/v1/users")).json()).items;
  const requester = users.find(
    (u: { email: string }) => u.email === "requester@integration.invalid",
  );
  await write(page, `/assets/${stock.id}/assignments`, {
    expected_version: 1,
    user_id: requester.id,
  });
  await page.getByRole("link", { name: "Xem hồ sơ INT04-LAPTOP" }).click();
  await page
    .getByRole("button", { name: "Sửa thông tin", exact: true })
    .click();
  const edit = page.getByRole("form", { name: "Thông tin tài sản" });
  await edit.getByLabel("Serial", { exact: true }).fill("INT04-DRAFT-SERIAL");
  await write(
    page,
    `/assets/${stock.id}`,
    { expected_version: 2, serial: "INT04-EXTERNAL-SERIAL" },
    "PATCH",
  );
  await edit.getByRole("button", { name: "Lưu thông tin tài sản" }).click();
  await edit.getByRole("button", { name: "Xác nhận thao tác" }).click();
  await expect(edit).toContainText("VERSION_CONFLICT");
  await expect(edit.getByLabel("Serial", { exact: true })).toHaveValue(
    "INT04-DRAFT-SERIAL",
  );
  await page.reload();
  await expect(
    page.getByText("LAPTOP · INT04-EXTERNAL-SERIAL", { exact: true }),
  ).toBeVisible();
  await page
    .getByRole("button", { name: "Lịch sử cấp phát", exact: true })
    .click();
  await expect(
    page.getByRole("region", { name: "Lịch sử cấp phát" }),
  ).toContainText("Đang giữ");
  await page.screenshot({
    path: resolve(nativeEvidenceDir("INT-04.01") + "/asset-actual.png"),
    fullPage: true,
  });
  const requestContext = await browser.newContext();
  const own = await requestContext.newPage();
  await login(own, "requester");
  await own.goto("/assets?scope=mine");
  await expect(
    own.getByRole("link", { name: "Xem hồ sơ INT04-LAPTOP" }),
  ).toBeVisible();
  await expect(
    own.getByText("INT04-EXTERNAL-SERIAL", { exact: true }),
  ).toHaveCount(0);
  expect(
    (await own.request.get(`/api/v1/assets/${randomUUID()}`)).status(),
  ).toBe(404);
  await own.goto("/tickets/new");
  const picker = own.getByRole("combobox", {
    name: "Thiết bị liên quan",
    exact: true,
  });
  await expect(picker.locator("option")).toHaveCount(2);
  await picker.selectOption(stock.id);
  await own.getByLabel("Danh mục").selectOption({ index: 1 });
  await own
    .getByLabel("Tiêu đề", { exact: true })
    .fill("Synthetic asset support ticket");
  await own
    .getByLabel("Mô tả", { exact: true })
    .fill("Native asset picker and independent access evidence");
  await own
    .getByRole("button", { name: "Xem trước yêu cầu", exact: true })
    .click();
  await own.getByRole("button", { name: "Gửi yêu cầu", exact: true }).click();
  await expect(own).toHaveURL(/\/tickets\/[a-f0-9-]+$/);
  const tickets = (
    await (await own.request.get(`/api/v1/assets/${stock.id}/tickets`)).json()
  ).items;
  expect(tickets).toHaveLength(1);
  const techContext = await browser.newContext();
  const tech = await techContext.newPage();
  await login(tech, "technician");
  await tech.goto("/assets?scope=work");
  await expect(
    tech.getByRole("link", { name: "Xem hồ sơ INT04-LAPTOP" }),
  ).toBeVisible();
  await tech.goto("/tickets/new");
  await expect(
    tech
      .getByRole("combobox", { name: "Thiết bị liên quan", exact: true })
      .locator("option"),
  ).toHaveCount(1);
  expect(
    (await tech.request.get(`/api/v1/assets/${stock.id}/tickets`)).status(),
  ).toBe(200);
  await own.setViewportSize({ width: 390, height: 844 });
  await own.goto(`/assets?scope=mine&id=${stock.id}`);
  await expect(
    own.getByRole("heading", { name: "INT04-LAPTOP", exact: true }),
  ).toBeVisible();
  await own.screenshot({
    path: resolve(nativeEvidenceDir("INT-04.01") + "/asset-mobile.png"),
    fullPage: true,
  });
  expect(
    await own.evaluate(
      () => document.documentElement.scrollWidth <= window.innerWidth,
    ),
  ).toBeTruthy();
  await requestContext.close();
  await techContext.close();
});
