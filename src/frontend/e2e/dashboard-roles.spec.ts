import { test, expect } from "@playwright/test";
test.skip(process.env.ITOH_AUTH_MODE !== "real", "Native dashboard only");
for (const role of ["REQUESTER", "TECHNICIAN", "IT_MANAGER", "ADMIN"])
  test("dashboard scope and layout " + role, async ({ page }, testInfo) => {
    const management = ["ADMIN", "IT_MANAGER"].includes(role);
    const requests: string[] = [];
    const errors: string[] = [];
    page.on("pageerror", (e) => errors.push(e.message));
    await page.route("**/api/v1/**", (route) => {
      const url = new URL(route.request().url());
      const path = url.pathname;
      requests.push(path + url.search);
      const empty = { items: [], total: 0 };
      const as_of = "2026-12-16T00:00:00Z";
      let json: object = empty;
      if (path.endsWith("/auth/me"))
        json = {
          id: "00000000-0000-4000-8000-000000000001",
          email: "staff@example.org",
          display_name: "Anh Minh",
          role,
          active: true,
          version: 1,
        };
      else if (path.endsWith("/workspace/activity"))
        json =
          role === "REQUESTER"
            ? { ticket: null }
            : management
              ? { tasks: empty, runs: empty, approvals: empty }
              : { tasks: empty };
      else if (path.endsWith("/lookups"))
        json = { items: [{ id: "team1", name: "Hỗ trợ IT" }], total: 1 };
      else if (path.endsWith("/requester"))
        json = {
          as_of,
          waiting_requests: { ...empty, total: 12 },
          assigned_assets: empty,
        };
      else if (path.endsWith("/technician"))
        json = {
          as_of,
          assigned_tickets: { ...empty, total: 12 },
          unclaimed_tickets: empty,
          sla_at_risk: empty,
          sla_breached: empty,
          assigned_tasks: empty,
        };
      else if (path.includes("/reports"))
        json = {
          as_of,
          items: [],
          total: Number(url.searchParams.get("metric_id")?.slice(3) ?? 0),
          capacity: {
            known_capacity_minutes: 480,
            allocated_minutes: 360,
            free_minutes: 120,
            unknown_days: 0,
          },
        };
      return route.fulfill({ json });
    });
    await page.goto("/dashboard");
    await expect(page.locator(".metric-bars").first()).toBeVisible();
    await expect(page.locator(".dx")).toHaveCount(management ? 1 : 0);
    await expect(
      page.locator('a[href="/automation/policies"]').first(),
    ).toHaveCount(management ? 1 : 0);
    if (management) {
      await expect(page.locator(".ops-queue-list nav a b")).toHaveText([
        "16",
        "18",
        "19",
        "20",
      ]);
      await page.locator(".ops-layers button").nth(1).click();
      await expect(page.locator(".dx-stage small").first()).toContainText(
        "· 1",
      );
      await page.getByRole("button", { name: "Nhiệm vụ", exact: true }).click();
      await expect(page.locator(".dx-stage small").first()).toContainText(
        "· 16",
      );
      await expect(page.locator(".ops-map a")).toHaveAttribute(
        "href",
        /team_id=team1/,
      );
      await expect(
        page.locator(".ops-layers").getByText("Phòng ban"),
      ).toHaveCount(role === "ADMIN" ? 1 : 0);
    } else {
      await page.locator(".hub-pager").first().getByLabel("Trang sau").click();
      await expect
        .poll(() =>
          requests.some((r) =>
            r.includes(
              role === "REQUESTER"
                ? "request_page=2&asset_page=1"
                : "assigned_page=2&unclaimed_page=1",
            ),
          ),
        )
        .toBeTruthy();
      expect(requests.some((r) => r.includes("/reports"))).toBeFalsy();
    }
    for (const width of [1440, 768, 390, 320]) {
      await page.setViewportSize({ width, height: 960 });
      expect(
        await page.evaluate(() => document.documentElement.scrollWidth),
        String(width),
      ).toBeLessThanOrEqual(width);
      if (role === "ADMIN")
        await page.locator(".ops-dashboard").screenshot({
          path: testInfo.outputPath("map-" + width + ".png"),
          animations: "disabled",
        });
    }
    if (management) {
      for (const [i, id] of ["MET16", "MET18", "MET19", "MET20"].entries()) {
        const link = page.locator(".ops-queue-list nav a").nth(i);
        await expect(link).toBeVisible();
        await expect(link).toHaveAttribute("href", new RegExp("metric=" + id));
      }
    }
    if (role !== "ADMIN") {
      await page.goto("/reports?metric=MET22");
      await expect(
        page.locator(management ? '[data-report-metric="MET01"]' : "main"),
      ).toBeVisible();
      await page.goto("/assistant?source=report&metric=MET22");
      await expect(page.locator(".assistant-shortcuts").first()).toBeVisible();
      expect(
        requests.some(
          (r) => r.includes("reports/usage") || r.includes("report-facts"),
        ),
      ).toBeFalsy();
    }
    const forbidden = [
      ...(role !== "ADMIN"
        ? [
            "/admin/users",
            "/admin/assistant",
            "/admin/departments",
            "/admin/teams",
            "/admin/categories",
            "/admin/sla",
          ]
        : []),
      ...(!management
        ? [
            "/audit",
            "/approvals",
            "/automation/activity",
            "/automation/policies",
            "/reports",
          ]
        : []),
      ...(role === "REQUESTER" ? ["/work", "/workforce"] : []),
    ];
    for (const path of forbidden) {
      await page.goto(path);
      await expect(page.locator(".workspace-recovery")).toBeVisible();
    }
    if (!management) {
      await page.goto("/knowledge?id=example&edit=1");
      await expect(
        page.getByText("Không có quyền truy cập trang biên tập."),
      ).toBeVisible();
      expect(requests.some((r) => r.includes("/editorial"))).toBeFalsy();
    }
    if (role === "REQUESTER") {
      await page.goto("/assets?scope=work");
      await expect(
        page.getByText("Thiết bị đang được cấp cho bạn"),
      ).toBeVisible();
      await expect(page.locator('a[href="/assets?scope=work"]')).toHaveCount(0);
      await expect
        .poll(() => requests.some((r) => r.includes("/assets?scope=own")))
        .toBeTruthy();
    }
    expect(errors).toEqual([]);
  });
