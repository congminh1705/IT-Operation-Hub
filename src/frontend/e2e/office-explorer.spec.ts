import { expect, test, type Page } from "@playwright/test";
test.skip(process.env.ITOH_AUTH_MODE !== "real", "Native dashboard only");
const names = [
  "Hạ tầng IT",
  "Tài chính",
  "Nhân sự",
  "Kinh doanh",
  "Vận hành",
  "Pháp chế",
  "Đào tạo",
];
async function open(page: Page, role = "ADMIN", error = false) {
  const calls: string[] = [];
  const problems: string[] = [];
  page.on("pageerror", (e) => problems.push(e.message));
  await page.route("**/api/v1/**", (route) => {
    const path = new URL(route.request().url()).pathname;
    calls.push(path);
    if (error && path.endsWith("/departments"))
      return route.fulfill({ status: 503, json: {} });
    const user = {
      id: "00000000-0000-4000-8000-000000000001",
      active: true,
      version: 1,
      display_name: "An",
      role,
      email: "staff@example.org",
    };
    const items = path.endsWith("/departments")
      ? names.map((name, i) => ({ id: String(i), name, active: i !== 1 }))
      : path.endsWith("/users")
        ? [{ ...user, department_id: "0" }]
        : path.endsWith("/tasks")
          ? [
              {
                id: "42",
                status: "Blocked",
                title: "Khôi phục kết nối",
                remaining_minutes: 75,
                assignee_id: user.id,
                team_id: "support",
              },
            ]
          : path.endsWith("/lookups")
            ? [
                { id: "support", name: "Hỗ trợ IT", active: true },
                { id: "net", name: "Nhóm Mạng", active: true },
              ]
            : [];
    return route.fulfill({
      json: path.endsWith("/auth/me")
        ? user
        : {
            items,
            page: 1,
            total:
              path.endsWith("/reports") &&
              new URL(route.request().url()).searchParams.get("team_id") ===
                "net"
                ? 7
                : items.length,
            page_size: 100,
            as_of: new Date().toISOString(),
            capacity: {
              known_capacity_minutes: 420,
              allocated_minutes: 200,
              free_minutes: 220,
              unknown_days: 0,
            },
          },
    });
  });
  await page.goto("/dashboard");
  const city = page.getByRole("region", { name: "Không gian điều phối" });
  await expect(city).toBeVisible();
  return { city, calls, problems };
}
test("department office: native WebGL, navigation, workload, responsive layout", async ({
  page,
}, info) => {
  test.setTimeout(90000);
  const { city, problems } = await open(page);
  await expect(city.locator("[data-office-label] strong span")).toHaveText([
    "Thiết bị",
    "Mạng",
    "Phần mềm",
    "Tài khoản",
  ]);
  await expect(city.locator("[data-office-label]").nth(1)).toBeVisible();
  await city.locator(".dx").screenshot({ path: info.outputPath("areas.png") });
  await city.getByRole("button", { name: "Phòng ban", exact: true }).click();
  const canvas = city.locator("canvas");
  await expect(canvas).toBeVisible();
  await expect(city.getByText("Đang dựng văn phòng 3D…")).toHaveCount(0, {
    timeout: 30000,
  });
  await page.evaluate(() =>
    document.querySelector(".dx")!.scrollIntoView({ block: "center" }),
  );
  await page.waitForTimeout(750);
  await city.locator(".dx").screenshot({ path: info.outputPath("office.png") });
  const label = city.locator("[data-office-label]").first();
  await expect(label).toBeVisible();
  await expect(city.locator(".dx-viewport")).toHaveJSProperty(
    "clientHeight",
    await city.locator(".dx-stage").evaluate((el) => el.clientHeight),
  );
  const rect = (await canvas.boundingBox())!;
  const x = rect.x + rect.width / 2,
    y = rect.y + rect.height / 2;
  const pose = () => label.evaluate((el) => [el.style.left, el.style.top]);
  for (const button of ["left", "right"] as const) {
    const before = await pose();
    await page.mouse.move(x, y);
    await page.mouse.down({ button });
    await page.mouse.move(x + 54, y + 31, { steps: 6 });
    await page.mouse.up({ button });
    await expect.poll(pose).not.toEqual(before);
    await expect(city.locator(".dx-panel")).toHaveCount(0);
  }
  await page.waitForTimeout(600);
  const before = await pose();
  await page.mouse.wheel(0, -110);
  await expect.poll(pose).not.toEqual(before);
  await city.getByLabel("Đặt lại camera").click();
  await page.waitForTimeout(750);
  await label.hover();
  await expect(label).toHaveAttribute("data-tooltip", "true");
  await label.click();
  await expect(city.locator(".dx-panel")).toContainText("75 phút");
  await page.waitForTimeout(500);
  await city.locator(".dx").screenshot({ path: info.outputPath("detail.png") });
  await expect(city.locator(".dx-panel")).toContainText("Khôi phục kết nối");
  await city.getByLabel("Đóng chi tiết").click();
  for (const name of [
    "Đặt lại camera",
    "Phóng to",
    "Thu nhỏ",
    "Nhìn từ trên",
    "Góc đẳng cự",
    "Nhãn thông tin",
    "Nhãn thông tin",
  ])
    await city.getByLabel(name, { exact: true }).click();
  await city.getByLabel("Toàn màn hình", { exact: true }).click();
  await expect(city.locator(".dx")).toHaveAttribute("data-full", "true");
  await city.getByLabel("Thoát toàn màn hình").click();
  await city.getByLabel("Tìm trên bản đồ").fill("ha tang");
  await page.waitForTimeout(600);
  await city.getByLabel("Nhãn thông tin").click();
  await canvas.click({ position: { x: rect.width / 2, y: rect.height / 2 } });
  await expect(city.locator(".dx-panel")).toBeVisible();
  await city.getByLabel("Đóng chi tiết").click();
  await city.getByLabel("Nhãn thông tin").click();
  await expect(city.locator("[data-office-label]")).toHaveCount(1);
  await city.getByLabel("Đặt lại camera").click();
  await page.setViewportSize({ width: 390, height: 900 });
  await page.waitForTimeout(700);
  await city.locator(".dx").screenshot({ path: info.outputPath("mobile.png") });
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(390);
  await city.getByRole("button", { name: "Danh sách", exact: true }).click();
  await expect(city.locator(".dx-list")).toContainText("Hạ tầng IT");
  await city.getByLabel("Tìm trên bản đồ").fill("không tồn tại");
  await expect(city.getByText("Không tìm thấy kết quả phù hợp.")).toBeVisible();
  expect(problems).toEqual([]);
});
test("manager sees scoped teams and list when WebGL is unavailable", async ({
  page,
}) => {
  await page.addInitScript(() => {
    Object.defineProperty(HTMLCanvasElement.prototype, "getContext", {
      value: () => null,
    });
  });
  const { city, calls, problems } = await open(page, "IT_MANAGER");
  const areas = city.getByRole("group", { name: "Chọn nhóm hỗ trợ" });
  await expect(areas.getByRole("button")).toHaveText([
    "Thiết bị",
    "Mạng",
    "Phần mềm",
    "Tài khoản",
  ]);
  await areas.getByText("Mạng").click();
  await expect(city.locator(".ops-map a")).toContainText("Yêu cầu đang mở · 7");
  await expect(city.locator(".ops-map a")).toHaveAttribute(
    "href",
    /team_id=net/,
  );
  await city.getByRole("button", { name: "Yêu cầu", exact: true }).click();
  await expect(city.locator(".dx-list")).toContainText("Hỗ trợ IT");
  await expect(city.getByRole("button", { name: "Phòng ban" })).toHaveCount(0);
  await city.getByRole("button", { name: "Nhiệm vụ", exact: true }).click();
  await expect(city.locator(".ops-map a")).toHaveAttribute(
    "href",
    /metric=MET16/,
  );
  expect(calls.some((path) => /\/(departments|users)$/.test(path))).toBe(false);
  expect(problems).toEqual([]);
});
test("failed department read can retry and distinguishes an empty office", async ({
  page,
}) => {
  const { city } = await open(page, "ADMIN", true);
  await city.getByRole("button", { name: "Phòng ban", exact: true }).click();
  await expect(city.getByText(/Không tải được dữ liệu/)).toBeVisible();
  await page.route("**/api/v1/departments?*", (r) =>
    r.fulfill({ json: { total: 0, items: [] } }),
  );
  await city.getByText("Thử lại").first().click();
  await expect(
    city.getByText("Chưa có dữ liệu trong phạm vi của bạn."),
  ).toBeVisible();
});
test("touchscreen: rotate and select a department", async ({
  browser,
  baseURL,
}) => {
  const page = await browser.newPage({
    baseURL,
    hasTouch: true,
    viewport: { width: 390, height: 900 },
  });
  const { city } = await open(page);
  await city.getByRole("button", { name: "Phòng ban", exact: true }).click();
  await city.getByLabel("Tìm trên bản đồ").fill("ha tang");
  const canvas = city.locator("canvas");
  await canvas.scrollIntoViewIfNeeded();
  const label = city.locator("[data-office-label]").first();
  await expect(label).toBeVisible();
  const rect = (await canvas.boundingBox())!;
  const session = await page.context().newCDPSession(page);
  const before = await canvas.screenshot();
  for (const [type, dx] of [
    ["touchStart", 0],
    ["touchMove", 62],
    ["touchEnd", 0],
  ] as const)
    await session.send("Input.dispatchTouchEvent", {
      type,
      touchPoints:
        type === "touchEnd"
          ? []
          : [
              {
                x: rect.x + rect.width * 0.24 + dx,
                y: rect.y + rect.height * 0.57,
              },
            ],
    });
  await page.waitForTimeout(500);
  expect(before.equals(await canvas.screenshot())).toBeFalsy();
  await label.tap();
  await expect(city.locator(".dx-panel")).toContainText("Hạ tầng IT");
  await page.close();
});
test("native admin department matches directory and accessible tasks", async ({
  page,
}) => {
  test.skip(!process.env.ITOH_REAL_E2E_PASSWORD, "Requires isolated API");
  await page.goto("/login");
  await page.locator("#login-email").fill("admin@integration.invalid");
  await page
    .locator("#login-password")
    .fill(process.env.ITOH_REAL_E2E_PASSWORD!);
  await page.locator("#access-submit").click();
  const city = page.getByRole("region", { name: "Không gian điều phối" });
  await city.getByRole("button", { name: "Danh sách", exact: true }).click();
  await city.getByRole("button", { name: "Phòng ban", exact: true }).click();
  const directory = await (
    await page.request.get("/api/v1/departments")
  ).json();
  const people = await (await page.request.get("/api/v1/users")).json();
  const dept = directory.items.find(
    (r: { name: string }) => r.name === "Integration IT",
  );
  const count = people.items.filter(
    (r: { department_id: string }) => r.department_id === dept.id,
  ).length;
  const item = city.locator(".dx-list button").filter({ hasText: dept.name });
  await expect(item).toContainText(count + " nhân sự");
  await item.click();
  await expect(city.locator(".dx-panel .dx-link")).toHaveAttribute(
    "href",
    "/admin/departments?department_id=" + dept.id,
  );
  await expect(city.locator(".dx-panel")).not.toContainText("Chưa có dữ liệu.");
});
