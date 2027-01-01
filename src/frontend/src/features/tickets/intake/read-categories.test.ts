import { expect, it, vi } from "vitest";
import { categoryPath, readCategories } from "./read-categories";
const readTicket = vi.hoisted(() => vi.fn());
vi.mock("@/lib/api/http-account", () => ({
  createHttpAccountGateway: () => ({ readTicket }),
}));
function response(page: number, count: number) {
  return {
    kind: "success",
    status: 200,
    data: {
      page,
      page_size: 100,
      total: 101,
      items: Array.from({ length: count }, (_, i) => ({
        id: String(100 * (page - 1) + i),
        name: "Category " + i,
      })),
    },
  };
}
it("loads category 101 and propagates cancellation to later pages", async () => {
  const signal = new AbortController().signal;
  readTicket
    .mockResolvedValueOnce(response(1, 100))
    .mockResolvedValueOnce(response(2, 1));
  const result = await readCategories(signal);
  expect(readTicket).toHaveBeenLastCalledWith(categoryPath + "&page=2", signal);
  expect(result.kind === "success" && result.data.items[100]?.id).toBe("100");
});
it("does not present a partial list when the next page fails", async () => {
  const failure = { kind: "forbidden", status: 403 };
  readTicket
    .mockResolvedValueOnce(response(1, 100))
    .mockResolvedValueOnce(failure);
  expect(await readCategories(new AbortController().signal)).toBe(failure);
});
