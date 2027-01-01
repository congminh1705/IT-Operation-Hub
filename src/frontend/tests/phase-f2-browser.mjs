import { chromium } from "@playwright/test";
import { createInterface } from "node:readline";
const lines = createInterface({
  input: process.stdin,
});
const it = lines[Symbol.asyncIterator]();
(async () => {
  const browser = await chromium.launch({ channel: "chrome", headless: true });
  try {
    const page = await browser.newPage({
      viewport: { width: 375, height: 812 },
    });
    page.setDefaultTimeout(6500);
    let serial = Promise.resolve();
    await page.route("**/api/**", (route) => {
      serial = serial.then(async () => {
        const r = route.request(),
          url = new URL(r.url()),
          headers = {};
        for (const key of ["content-type", "x-csrf-token", "idempotency-key"])
          if (r.headers()[key]) headers[key] = r.headers()[key];
        console.log(
          JSON.stringify({
            method: r.method(),
            path: url.pathname + url.search,
            headers,
            body: r.postData(),
          }),
        );
        const result = JSON.parse((await it.next()).value);
        await route.fulfill({ ...result, contentType: "application/json" });
      });
      return serial;
    });
    await page.goto("http://127.0.0.1:3000/assistant");
    async function ask(q) {
      await page.locator(".chat-entry textarea").fill(q);
      await page.locator(".chat-entry button[type=submit]").click();
    }
    const tech = process.argv[2] === "tech";
    await ask(tech ? "Công việc tiếp theo của tôi là gì?" : "Tổng quan SLA");
    const item = page.locator(".biz-task").first();
    if (tech) {
      await item.getByRole("button", { name: "Bắt đầu" }).click();
      const reply = page.waitForResponse(
        (r) => r.url().endsWith("/transitions") && r.ok(),
      );
      await item.getByRole("button", { name: "Lưu cập nhật" }).click();
      await reply;
    } else {
      await page.getByRole("button", { name: "Đề xuất điều phối" }).click();
      await item.locator("select[name=account]").waitFor();
      await item
        .locator("input[name=reason]")
        .fill("Verified synthetic allocation");
      const reply = page.waitForResponse(
        (r) => r.url().endsWith("/assignment") && r.ok(),
      );
      await item.getByRole("button", { name: "Xác nhận phân công" }).click();
      await reply;
    }
  } finally {
    await browser.close();
    lines.close();
    process.stdin.destroy();
  }
})().catch((e) => {
  console.error(e);
  process.exitCode = 1;
});
