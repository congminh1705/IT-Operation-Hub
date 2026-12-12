import { expect, test } from "@playwright/test";
import { loginMonitoring } from "./monitoring-helpers";

test("workspace motion follows input and accessibility preferences", async ({
  page,
}) => {
  await page.emulateMedia({ reducedMotion: "no-preference" });
  await loginMonitoring(page, "admin", "/dashboard");
  const kpi = page.locator("a.report-kpi").first();
  await expect(kpi).toHaveAttribute("data-metric", "MET01");
  await kpi.hover();
  await expect(kpi).toHaveCSS("translate", "0px -2px");
  await page.emulateMedia({ reducedMotion: "reduce" });
  await expect(kpi).toHaveCSS("translate", "none");
  await expect(kpi).toHaveCSS("transition-duration", "0s");
  await page.setViewportSize({ width: 390, height: 760 });
  const trigger = page.locator(".shell-menu-trigger");
  await trigger.click();
  const drawer = page.locator(".shell-drawer");
  await expect(drawer).toBeVisible();
  await expect(drawer).toHaveCSS("transition-duration", "0s");
  await page.keyboard.press("Escape");
  await expect(trigger).toBeFocused();
  await page.emulateMedia({ reducedMotion: "no-preference" });
  await trigger.click();
  await expect(drawer).toHaveCSS("transition-property", "transform");
  await page.keyboard.press("Escape");
  await expect(trigger).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(drawer).toHaveCSS("transition-duration", "0s");
});

test("user actions remain reachable without sideways scrolling", async ({
  page,
}) => {
  await loginMonitoring(page, "admin", "/admin/users");
  const table = page.locator(".user-directory");
  await expect(table).toBeVisible();
  for (const width of [1280, 768, 390, 320]) {
    await page.setViewportSize({ width, height: 740 });
    expect(
      await table.evaluate((el) => el.scrollWidth - el.clientWidth),
    ).toBeLessThanOrEqual(1);
    await expect(table.getByRole("button").first()).toBeVisible();
  }
  await table.getByRole("button").first().click();
  await expect(page.locator("#access-review-title")).toBeFocused();
});

test("short landscape viewport can reach the entire account menu", async ({
  page,
}) => {
  await page.setViewportSize({ width: 720, height: 260 });
  await loginMonitoring(page, "admin", "/dashboard");
  await page.locator(".shell-avatar-button").click();
  const menu = page.locator(".shell-account-popover");
  await expect(menu).toBeVisible();
  await menu.getByRole("link").last().focus();
  await expect(menu.getByRole("link").last()).toBeInViewport({ ratio: 0.95 });
  await page.keyboard.press("Escape");
  await expect(page.locator(".shell-avatar-button")).toBeFocused();
});

test("ticket filters use readable columns on narrow screens", async ({
  page,
}) => {
  await loginMonitoring(page, "admin", "/tickets?scope=work");
  const filters = page.locator(".ticket-list-filters");
  await expect(filters).toBeVisible();
  for (const [width, columns] of [
    [1440, 6],
    [960, 3],
    [768, 2],
    [390, 2],
    [320, 1],
  ]) {
    await page.setViewportSize({ width, height: 800 });
    await expect
      .poll(() =>
        filters.evaluate(
          (el) => getComputedStyle(el).gridTemplateColumns.split(" ").length,
        ),
      )
      .toBe(columns);
  }
  await filters.locator("summary").click();
  await expect(filters.locator("details")).toHaveAttribute("open", "");
  expect(await filters.evaluate((el) => el.scrollWidth <= el.clientWidth)).toBe(
    true,
  );
});
