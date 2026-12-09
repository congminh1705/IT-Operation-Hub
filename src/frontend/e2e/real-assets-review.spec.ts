import { test, expect } from "@playwright/test";
import { writeFile } from "node:fs/promises";
import { resolve } from "node:path";
test.skip(process.env.ITOH_INT04_REVIEW_SMOKE !== "1");

test("production review inventory, filters and four current roles", async ({
  browser,
}) => {
  test.setTimeout(60_000);
  const results: object[] = [];
  for (const role of ["admin", "it_manager", "technician", "requester"]) {
    const context = await browser.newContext();
    const page = await context.newPage();
    await page.goto("/login");
    await page.locator("#login-email").fill(`${role}@integration.invalid`);
    await page
      .locator("#login-password")
      .fill(process.env.ITOH_REAL_E2E_PASSWORD!);
    await page.locator("#access-submit").click();
    await expect(page).not.toHaveURL(/\/login(?:\?|$)/);
    await page.goto(`/assets?scope=${role === "requester" ? "mine" : "work"}`);
    await expect(
      page.getByRole("link", { name: "Xem hồ sơ INT04-LT-OWN", exact: true }),
    ).toBeVisible();
    const manager = role === "admin" || role === "it_manager";
    const data = await (await page.request.get("/api/v1/assets")).json();
    expect(data.total).toBe(manager ? 3 : 1);
    if (manager) {
      await page.getByLabel("Trạng thái tài sản").selectOption("In Stock");
      await expect(
        page.getByRole("link", {
          name: "Xem hồ sơ INT04-LT-STOCK",
          exact: true,
        }),
      ).toBeVisible();
      await expect(
        page.getByRole("link", { name: "Xem hồ sơ INT04-LT-OWN", exact: true }),
      ).toHaveCount(0);
      await page.getByLabel("Trạng thái tài sản").selectOption("");
    }
    if (role === "requester") {
      expect(JSON.stringify(data)).not.toContain("SERIAL");
      expect(
        (
          await page.request.get("/api/v1/lookups?kind=asset_recipients")
        ).status(),
      ).toBe(403);
    }
    await page
      .getByRole("link", { name: "Xem hồ sơ INT04-LT-OWN", exact: true })
      .click();
    await page
      .getByRole("button", { name: "Ticket liên quan", exact: true })
      .click();
    await expect(
      page.getByRole("region", { name: "Ticket liên quan" }).getByRole("link"),
    ).toHaveCount(1);
    if (role === "admin") {
      await page.screenshot({
        path: resolve(
          "../../docs/implementation/evidence/INT-04.02/review-application.png",
        ),
        fullPage: true,
      });
      await page.goto("/assets?scope=work");
      await page
        .getByRole("link", { name: "Xem hồ sơ INT04-LT-STOCK", exact: true })
        .click();
      await page.setViewportSize({ width: 390, height: 844 });
      await page.emulateMedia({ reducedMotion: "reduce" });
      const opener = page.getByRole("button", {
        name: "Cấp phát / thu hồi",
        exact: true,
      });
      await opener.click();
      const dialog = page.getByRole("dialog", {
        name: "Cấp phát / thu hồi",
        exact: true,
      });
      await expect(dialog).toBeVisible();
      await expect(
        dialog
          .getByRole("combobox", { name: "Người nhận", exact: true })
          .locator("option"),
      ).toHaveCount(5);
      expect(
        await dialog.evaluate((node) => node.scrollWidth <= window.innerWidth),
      ).toBeTruthy();
      await page.keyboard.press("Tab");
      expect(
        await dialog.evaluate((node) => node.contains(document.activeElement)),
      ).toBeTruthy();
      await page.screenshot({
        path: resolve(
          "../../docs/implementation/evidence/INT-04.02/lifecycle-mobile.png",
        ),
        fullPage: true,
      });
      await page.keyboard.press("Escape");
      await expect(dialog).toHaveCount(0);
      await expect(opener).toBeFocused();
    }
    if (role === "technician") {
      await expect(
        page.getByRole("link", {
          name: "Yêu cầu hỗ trợ thiết bị",
          exact: true,
        }),
      ).toHaveCount(0);
      await expect(
        page.getByRole("button", { name: "Cấp phát / thu hồi", exact: true }),
      ).toHaveCount(0);
    }
    results.push({
      role,
      login: "pass",
      scope: "pass",
      visible_assets: data.total,
    });
    await context.close();
  }
  await writeFile(
    resolve("../../docs/implementation/evidence/INT-04.02/review-smoke.json"),
    JSON.stringify(
      {
        observed_at: new Date().toISOString(),
        application: "http://127.0.0.1:3101",
        mode: "Production build, native API, isolated synthetic INT04 review schema",
        results,
      },
      null,
      2,
    ),
  );
});
