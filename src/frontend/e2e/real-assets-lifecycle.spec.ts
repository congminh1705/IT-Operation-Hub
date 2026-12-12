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
test("real lifecycle dialogs preserve atomic conflicts, holder history and lost-response receipts", async ({
  page,
  browser,
}) => {
  test.setTimeout(90_000);
  page.setDefaultTimeout(10000);
  await login(page, "admin");
  const team = (
    await (
      await page.request.get("/api/v1/lookups?kind=automation_teams")
    ).json()
  ).items[0];
  const asset = await write(page, "/assets/planning-inventory", {
    team_id: team.id,
    code: "INT04-ATOMIC",
    asset_type: "LAPTOP",
    state: "In Stock",
    source_ref: "PO-INT04-LIFECYCLE",
    source_version: 1,
  });
  const people = (
    await (
      await page.request.get("/api/v1/lookups?kind=asset_recipients")
    ).json()
  ).items;
  const holder = people.find(
    (p: { name: string }) => p.name === "Integration REQUESTER",
  );
  const managerContext = await browser.newContext();
  const manager = await managerContext.newPage();
  await login(manager, "it_manager");
  expect(
    (
      await manager.request.get("/api/v1/lookups?kind=asset_recipients")
    ).status(),
  ).toBe(200);
  await page.goto(`/assets?scope=work&id=${asset.id}`);
  const open = async () => {
    await page
      .getByRole("button", { name: "Cấp phát / thu hồi", exact: true })
      .click();
    return page.getByRole("dialog", {
      name: "Cấp phát / thu hồi",
      exact: true,
    });
  };
  let dialog = await open();
  await dialog
    .getByRole("combobox", { name: "Người nhận", exact: true })
    .selectOption(holder.id);
  await dialog.getByRole("button", { name: "Xem trước thao tác" }).click();
  await write(manager, `/assets/${asset.id}/assignments`, {
    expected_version: 1,
    user_id: holder.id,
  });
  await dialog.getByRole("button", { name: "Xác nhận thao tác" }).click();
  await expect(dialog).toContainText("VERSION_CONFLICT");
  await expect(
    dialog.getByRole("combobox", { name: "Người nhận", exact: true }),
  ).toHaveValue(holder.id);
  await page.screenshot({
    path: resolve(nativeEvidenceDir("INT-04.02") + "/atomic-conflict.png"),
    fullPage: true,
  });
  await dialog.getByRole("button", { name: "Đóng và xem hồ sơ" }).click();
  dialog = await open();
  await expect(
    dialog.getByRole("combobox", { name: "Thao tác", exact: true }),
  ).toHaveValue("return");
  await dialog.getByRole("button", { name: "Xem trước thao tác" }).click();
  await dialog.getByRole("button", { name: "Xác nhận thao tác" }).click();
  await expect(dialog).toContainText("Đã hoàn tất thao tác");
  await dialog.getByRole("button", { name: "Đóng và xem hồ sơ" }).click();
  await page
    .getByRole("button", { name: "Lịch sử cấp phát", exact: true })
    .click();
  await expect(
    page.getByRole("region", { name: "Lịch sử cấp phát" }),
  ).toContainText("Đã thu hồi");
  dialog = await open();
  await dialog
    .getByRole("combobox", { name: "Người nhận", exact: true })
    .selectOption(holder.id);
  const receipts: { key: string | null; body: string | null }[] = [];
  let lose = true;
  await page.route(
    `**/api/v1/assets/${asset.id}/assignments`,
    async (route) => {
      if (route.request().method() !== "POST") return route.continue();
      receipts.push({
        key: route.request().headers()["idempotency-key"] ?? null,
        body: route.request().postData(),
      });
      if (lose) {
        lose = false;
        const response = await route.fetch();
        expect(response.status()).toBe(200);
        await route.abort("failed");
      } else await route.continue();
    },
  );
  await dialog.getByRole("button", { name: "Xem trước thao tác" }).click();
  await dialog.getByRole("button", { name: "Xác nhận thao tác" }).click();
  await expect(
    dialog.getByRole("button", { name: "Kiểm tra lại kết quả" }),
  ).toBeVisible();
  await expect(
    dialog.getByRole("button", { name: "Đóng và xem hồ sơ" }),
  ).toBeDisabled();
  await dialog.getByRole("button", { name: "Kiểm tra lại kết quả" }).click();
  await expect(dialog).toContainText("Đã hoàn tất thao tác");
  expect(receipts).toHaveLength(2);
  expect(receipts[1]).toEqual(receipts[0]);
  const current = await (
    await page.request.get(`/api/v1/assets/${asset.id}`)
  ).json();
  expect(current.asset.version).toBe(4);
  expect(current.assignment_history).toHaveLength(2);
  expect(current.current_assignment.holder_id).toBe(holder.id);
  await dialog.getByRole("button", { name: "Đóng và xem hồ sơ" }).click();
  dialog = await open();
  await dialog
    .getByRole("combobox", { name: "Thao tác", exact: true })
    .selectOption("transition");
  await dialog
    .getByRole("combobox", { name: "Trạng thái sau thao tác", exact: true })
    .selectOption("Retired");
  await dialog
    .getByLabel("Lý do đổi trạng thái")
    .fill("Synthetic retirement while held must be rejected");
  await dialog.getByRole("button", { name: "Xem trước thao tác" }).click();
  await dialog.getByRole("button", { name: "Xác nhận thao tác" }).click();
  await expect(dialog).toContainText("ASSET_TRANSITION_DENIED");
  await dialog.getByRole("button", { name: "Đóng và xem hồ sơ" }).click();
  dialog = await open();
  await dialog
    .getByRole("combobox", { name: "Trạng thái sau thao tác", exact: true })
    .selectOption("Under Repair");
  await dialog.getByRole("button", { name: "Xem trước thao tác" }).click();
  await dialog.getByRole("button", { name: "Xác nhận thao tác" }).click();
  await expect(dialog).toContainText("Đã hoàn tất thao tác");
  await dialog.getByRole("button", { name: "Đóng và xem hồ sơ" }).click();
  dialog = await open();
  await dialog
    .getByRole("combobox", { name: "Thao tác", exact: true })
    .selectOption("transition");
  await dialog
    .getByRole("combobox", { name: "Trạng thái sau thao tác", exact: true })
    .selectOption("Retired");
  await dialog
    .getByLabel("Lý do đổi trạng thái")
    .fill("Synthetic device retirement after return");
  await dialog.getByRole("button", { name: "Xem trước thao tác" }).click();
  await dialog.getByRole("button", { name: "Xác nhận thao tác" }).click();
  await expect(dialog).toContainText("Đã hoàn tất thao tác");
  await dialog.getByRole("button", { name: "Đóng và xem hồ sơ" }).click();
  expect(
    (await (await page.request.get(`/api/v1/assets/${asset.id}`)).json()).asset
      .state,
  ).toBe("Retired");
  await expect(
    page.getByRole("button", { name: "Cấp phát / thu hồi", exact: true }),
  ).toHaveCount(0);
  await page.screenshot({
    path: resolve(nativeEvidenceDir("INT-04.02") + "/retired-actual.png"),
    fullPage: true,
  });
  await managerContext.close();
});
