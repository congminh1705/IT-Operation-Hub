"use client";

import { Distribution } from "@/components/layout/distribution";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useMemo, type FormEvent } from "react";
import { useQueryClient, useQueryState } from "@/app/providers";
import { Feedback } from "@/components/feedback/feedback";
import type { WorkspaceSearch } from "@/components/layout/workspace-page";
import { Button } from "@/components/ui/button";
import type { TicketListPage } from "@/lib/api/contract.generated";
import {
  createHttpAccountGateway,
  type TicketPath,
} from "@/lib/api/http-account";
import { queryKey } from "@/lib/api/query-keys";
import type { UserView } from "@/lib/api/types";
import "./ticket-list.css";

const gateway = createHttpAccountGateway();
const statuses = [
  "New",
  "Open",
  "In Progress",
  "Pending",
  "Resolved",
  "Closed",
  "Cancelled",
];
const priorities = ["P1", "P2", "P3", "P4"];
const sorts = ["recent", "oldest", "priority"];

export function RealTicketList({
  user,
  search,
}: {
  user: UserView;
  search: WorkspaceSearch;
}) {
  const client = useQueryClient();
  const router = useRouter();
  const scope =
    user.role === "REQUESTER" || search.scope === "mine" ? "mine" : "work";
  const filters = new URLSearchParams({ scope });
  if (typeof search.q === "string" && search.q.trim())
    filters.set("q", search.q.trim().slice(0, 180));
  if (typeof search.state === "string" && statuses.includes(search.state))
    filters.set("status", search.state);
  if (
    typeof search.priority === "string" &&
    priorities.includes(search.priority)
  )
    filters.set("priority", search.priority);
  if (typeof search.sort === "string" && sorts.includes(search.sort))
    filters.set("sort", search.sort);
  const rawPage = typeof search.page === "string" ? Number(search.page) : 1;
  const page =
    Number.isSafeInteger(rawPage) && rawPage >= 1 && rawPage <= 1_000_000
      ? rawPage
      : 1;
  filters.set("page", String(page));
  const path: TicketPath = `/api/v1/tickets?${filters}`;
  const key = useMemo(
    () =>
      queryKey(
        { userId: user.id, scope: `real:${user.role}:${user.version}` },
        "tickets",
        { path },
      ),
    [path, user.id, user.role, user.version],
  );
  const state = useQueryState<TicketListPage>(key);
  useEffect(() => {
    const read = (signal: AbortSignal) =>
      gateway.readTicket<TicketListPage>(path, signal);
    void client.fetch(key, read);
    return client.poll(key, read);
  }, [client, path, key]);

  function apply(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const input = new FormData(event.currentTarget);
    const next = new URLSearchParams({ scope });
    for (const name of ["q", "state", "priority", "sort"]) {
      const value = input.get(name);
      if (typeof value === "string" && value.trim())
        next.set(name, value.trim());
    }
    router.push(`/tickets?${next}`);
  }

  function pageHref(next: number) {
    const query = new URLSearchParams(filters);
    if (query.has("status")) {
      query.set("state", query.get("status")!);
      query.delete("status");
    }
    query.set("page", String(next));
    return `/tickets?${query}`;
  }

  const data =
    state.status === "success" || state.status === "empty"
      ? state.data
      : undefined;
  return (
    <section className="ticket-list-panel">
      {data && (
        <Distribution
          title="Yêu cầu"
          icon="ticket"
          by="Trạng thái"
          values={data.items.map((item) => item.status)}
        />
      )}
      <header className="ticket-list-header">
        <div>
          <h2>Danh sách yêu cầu</h2>
          {user.role !== "REQUESTER" && (
            <nav className="ticket-list-actions" aria-label="Phạm vi yêu cầu">
              <Link
                href="/tickets?scope=mine"
                aria-current={scope === "mine" ? "page" : undefined}
              >
                Của tôi
              </Link>
              <Link
                href="/tickets?scope=work"
                aria-current={scope === "work" ? "page" : undefined}
              >
                Công việc
              </Link>
            </nav>
          )}
        </div>
        <Link href="/tickets/new" className="ui-button ticket-create-link">
          Tạo yêu cầu
        </Link>
      </header>
      <form key={path} className="ticket-list-filters" onSubmit={apply}>
        <label>
          Tìm kiếm
          <input
            name="q"
            placeholder="Tìm theo mã hoặc tên…"
            maxLength={180}
            defaultValue={filters.get("q") ?? ""}
          />
        </label>
        <label>
          Trạng thái
          <select name="state" defaultValue={filters.get("status") ?? ""}>
            <option value="">Tất cả</option>
            {statuses.map((value) => (
              <option key={value}>{value}</option>
            ))}
          </select>
        </label>
        <label>
          Ưu tiên
          <select name="priority" defaultValue={filters.get("priority") ?? ""}>
            <option value="">Tất cả</option>
            {priorities.map((value) => (
              <option key={value}>{value}</option>
            ))}
          </select>
        </label>
        <label>
          Sắp xếp
          <select name="sort" defaultValue={filters.get("sort") ?? "recent"}>
            <option value="recent">Mới nhất</option>
            <option value="oldest">Cũ nhất</option>
            <option value="priority">Ưu tiên</option>
          </select>
        </label>
        <Button type="submit">Áp dụng</Button>
      </form>
      {state.status === "error" && (
        <Feedback
          kind="error"
          action={{
            label: "Thử lại",
            onClick: () =>
              void client.fetch(key, (signal) =>
                gateway.readTicket<TicketListPage>(path, signal),
              ),
          }}
        />
      )}
      {(state.status === "idle" || state.status === "pending") && (
        <Feedback kind="loading" />
      )}
      {data &&
        (data.items.length === 0 ? (
          <Feedback kind="empty" />
        ) : (
          <table className="ticket-list-table" aria-label="Danh sách yêu cầu">
            <thead>
              <tr>
                <th scope="col">Yêu cầu</th>
                <th scope="col">Trạng thái</th>
                <th scope="col">Ưu tiên</th>
                <th scope="col">SLA</th>
              </tr>
            </thead>
            <tbody>
              {data.items.map((ticket) => (
                <tr key={ticket.id}>
                  <th scope="row">
                    <Link href={`/tickets/${ticket.id}`}>{ticket.code}</Link>
                    <span>{ticket.title}</span>
                  </th>
                  <td data-label="Trạng thái">
                    <span className="ticket-state" data-status={ticket.status}>
                      {ticket.status}
                    </span>
                  </td>
                  <td data-label="Ưu tiên">
                    <span className="queue-priority">{ticket.priority}</span>
                  </td>
                  <td
                    data-label="SLA"
                    className="queue-sla"
                    data-risk={
                      [ticket.sla.response, ticket.sla.resolution].some(
                        (c) => c.label === "breached",
                      )
                        ? "late"
                        : [ticket.sla.response, ticket.sla.resolution].some(
                              (c) => c.label === "at_risk",
                            )
                          ? "risk"
                          : undefined
                    }
                  >
                    {[ticket.sla.response, ticket.sla.resolution].some(
                      (clock) => clock.label === "breached",
                    )
                      ? "Quá hạn"
                      : [ticket.sla.response, ticket.sla.resolution].some(
                            (clock) => clock.label === "at_risk",
                          )
                        ? "Sắp tới hạn"
                        : ticket.sla.resolution.label === "paused"
                          ? "Tạm dừng"
                          : ["resolved", "stopped"].includes(
                                ticket.sla.resolution.label,
                              )
                            ? "Đã dừng"
                            : "Trong hạn"}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        ))}
      {data && (
        <footer className="ticket-list-footer">
          <span>{data.total} yêu cầu</span>
          <nav className="ticket-list-actions" aria-label="Phân trang">
            {page > 1 && <Link href={pageHref(page - 1)}>Trang trước</Link>}
            {page * data.page_size < data.total && (
              <Link href={pageHref(page + 1)}>Trang sau</Link>
            )}
          </nav>
        </footer>
      )}
    </section>
  );
}
