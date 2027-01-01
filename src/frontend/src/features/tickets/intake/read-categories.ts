import type { NamedPage } from "@/lib/api/contract.generated";
import { createHttpAccountGateway } from "@/lib/api/http-account";
import type { ApiOutcome } from "@/lib/api/types";

const gateway = createHttpAccountGateway();
export const categoryPath =
  "/api/v1/lookups?kind=ticket_categories&page_size=100";
export async function readCategories(
  signal: AbortSignal,
): Promise<ApiOutcome<NamedPage>> {
  const first = await gateway.readTicket<NamedPage>(categoryPath, signal);
  if (first.kind !== "success") return first;
  const items = [...first.data.items];
  for (let page = 2; items.length < first.data.total; page++) {
    const next = await gateway.readTicket<NamedPage>(
      `${categoryPath}&page=${page}`,
      signal,
    );
    if (next.kind !== "success") return next;
    if (
      next.data.page !== page ||
      next.data.total !== first.data.total ||
      !next.data.items.length
    )
      return {
        kind: "unknown",
        effect: "unconfirmed",
        message: "Danh mục đã thay đổi. Vui lòng tải lại.",
      };
    items.push(...next.data.items);
  }
  if (new Set(items.map((item) => item.id)).size !== items.length)
    return {
      kind: "unknown",
      effect: "unconfirmed",
      message: "Danh mục đã thay đổi. Vui lòng tải lại.",
    };
  return { ...first, data: { ...first.data, items } };
}
