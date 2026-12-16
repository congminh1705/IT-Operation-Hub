import { renderToStaticMarkup } from "react-dom/server";
import { expect, it } from "vitest";
import { pageRange, Pagination } from "./pagination";

it("keeps both boundaries and the current page without expanding long lists", () => {
  expect(pageRange(1, 100)).toEqual([1, 2, 3, 4, 5, null, 100]);
  expect(pageRange(50, 100)).toEqual([1, null, 49, 50, 51, null, 100]);
  expect(pageRange(100, 100)).toEqual([1, null, 96, 97, 98, 99, 100]);
  expect(pageRange(2, 3)).toEqual([1, 2, 3]);
});
it("hides the pager for a single page", () => {
  expect(
    renderToStaticMarkup(
      <Pagination total={20} size={20} page={1} onChange={() => {}} />,
    ),
  ).toBe("");
});
it("marks the current page and disables next at the last partial page", () => {
  const html = renderToStaticMarkup(
    <Pagination total={41} size={20} page={3} onChange={() => {}} />,
  );
  expect(html).toContain('aria-current="page"');
  expect(html).toMatch(/data-arrow="next"[^>]*disabled/);
  expect(html).not.toContain('type="submit"');
});
it("does not infer a last page for knowledge versions", () => {
  const html = renderToStaticMarkup(
    <Pagination page={2} hasNext={false} onChange={() => {}} />,
  );
  expect(html).toContain("Trang 2");
  expect(html).not.toContain("pager-numbers");
  expect(html).toMatch(/data-arrow="next"[^>]*disabled/);
});
