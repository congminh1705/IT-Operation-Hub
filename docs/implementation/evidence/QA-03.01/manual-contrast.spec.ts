// Reproduce: copy to src/frontend/e2e/real-qa03-contrast-temp.spec.ts, run
// real_auth_browser.py on that spec, then remove only the temporary copy.
// Source retained with evidence; no application CSS or markup is changed.
import AxeBuilder from "@axe-core/playwright";
import { expect, test } from "@playwright/test";
import { mkdirSync, writeFileSync } from "node:fs";
import { resolve } from "node:path";
test("capture painted backgrounds for unresolved contrast, not a WCAG certificate", async ({ page }) => {
  test.setTimeout(90000);
  const out = resolve("../../docs/implementation/evidence/QA-03.01/contrast");
  mkdirSync(out, { recursive: true });
  await page.emulateMedia({ reducedMotion: "reduce" });
  const records: object[] = [];
  for (const state of ["login", "admin", "empty-work"]) {
    if (state === "login") await page.goto("/login");
    else if (state === "admin") {
      await page.locator("#login-email").fill("admin@integration.invalid");
      await page.locator("#login-password").fill(process.env.ITOH_REAL_E2E_PASSWORD!);
      await page.locator("#access-submit").click();
      await expect(page).toHaveURL(/\/dashboard$/);
    } else await page.goto("/work");
    await page.evaluate(() => document.fonts.ready);
    const result = await new AxeBuilder({ page }).withRules(["color-contrast"]).analyze();
    for (const rule of result.incomplete) for (const node of rule.nodes) {
      const selector = node.target[0] as string;
      const target = page.locator(selector).first();
      const name = `${state}-${records.length}`;
      await target.scrollIntoViewIfNeeded();
      const paint = await target.evaluate((el) => {
        const css = getComputedStyle(el);
        const rect = el.getBoundingClientRect();
        let alpha = 1;
        for (let p: Element | null = el; p; p = p.parentElement) alpha *= Number(getComputedStyle(p).opacity);
        const boxes: { x: number; y: number; width: number; height: number }[] = [];
        for (const child of el.childNodes) {
          if (child.nodeType !== Node.TEXT_NODE || !child.textContent?.trim()) continue;
          const range = document.createRange(); range.selectNodeContents(child);
          for (const b of range.getClientRects()) boxes.push({ x: b.x - rect.x, y: b.y - rect.y, width: b.width, height: b.height });
        }
        const input = el instanceof HTMLInputElement && !el.value;
        const color = input ? getComputedStyle(el, "::placeholder").color : css.color;
        if (input) {
          const x = parseFloat(css.paddingLeft) + parseFloat(css.borderLeftWidth);
          const y = parseFloat(css.paddingTop) + parseFloat(css.borderTopWidth);
          boxes.push({ x, y, width: rect.width - x - parseFloat(css.paddingRight) - parseFloat(css.borderRightWidth), height: parseFloat(css.lineHeight) || parseFloat(css.fontSize) * 1.2 });
        }
        return { color, alpha, boxes, ariaHidden: el.closest('[aria-hidden="true"]') !== null, text: el.textContent?.trim(), width: rect.width, height: rect.height };
      });
      await target.screenshot({ path: resolve(out, `${name}-actual.png`), animations: "disabled" });
      await target.screenshot({ path: resolve(out, `${name}-background.png`), animations: "disabled", style: "* { -webkit-text-fill-color: transparent !important; text-shadow: none !important; }" });
      records.push({ name, state, selector, paint, checks: node.any.map(c => ({ id: c.id, data: c.data })) });
    }
  }
  writeFileSync(resolve(out, "paint.json"), JSON.stringify(records, null, 2));
  expect(records.length).toBeGreaterThan(0);
});
