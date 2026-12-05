"use client";

import Link from "next/link";
import { useEffect, useMemo, useRef, useState } from "react";
import { useQueryClient, useQueryState } from "@/app/providers";
import { Feedback } from "@/components/feedback/feedback";
import { Button } from "@/components/ui/button";
import type { NotificationViewPage } from "@/lib/api/contract.generated";
import { createHttpAccountGateway } from "@/lib/api/http-account";
import { queryKey } from "@/lib/api/query-keys";
import type { UserView } from "@/lib/api/types";
import { isTicketDetail } from "@/lib/navigation";
import "./monitoring.css";

const gateway = createHttpAccountGateway();

export function useRealNotifications(user: UserView, page = 1) {
  const client = useQueryClient();
  const key = useMemo(
    () =>
      queryKey(
        { userId: user.id, scope: `real:${user.role}:${user.version}` },
        "notifications",
        { page: String(page) },
      ),
    [user.id, user.role, user.version, page],
  );
  const state = useQueryState<NotificationViewPage>(key);
  const read = (signal: AbortSignal) =>
    gateway.readTicket<NotificationViewPage>(
      `/api/v1/notifications?page=${page}`,
      signal,
    );
  useEffect(() => {
    const query = (signal: AbortSignal) =>
      gateway.readTicket<NotificationViewPage>(
        `/api/v1/notifications?page=${page}`,
        signal,
      );
    void client.fetch(key, query);
    return client.poll(key, query);
  }, [client, key, page]);
  return { state, refresh: () => client.fetch(key, read) };
}

export function RealNotifications({ user }: { user: UserView }) {
  const [page, setPage] = useState(1);
  const [pending, setPending] = useState("");
  const [feedback, setFeedback] = useState("");
  const intents = useRef(new Map<string, string>());
  const { state, refresh } = useRealNotifications(user, page);
  const first = useRealNotifications(user);
  if (state.status === "idle" || state.status === "pending")
    return <Feedback kind="loading" />;
  if (state.status === "error")
    return (
      <Feedback
        kind="error"
        action={{ label: "Thử lại", onClick: () => void refresh() }}
      />
    );
  if (state.status !== "success" && state.status !== "empty") return null;
  const { items, total, unread_count, page_size } = state.data;

  async function mark(id: string) {
    if (pending) return;
    setPending(id);
    setFeedback("");
    const key = intents.current.get(id) ?? crypto.randomUUID();
    intents.current.set(id, key);
    const result = await gateway.ticket(
      `/api/v1/notifications/${encodeURIComponent(id)}/read`,
      { method: "POST", key },
    );
    if (result.kind === "success") intents.current.delete(id);
    else setFeedback("Chưa xác nhận thông báo đã đọc.");
    await Promise.all([refresh(), first.refresh()]);
    setPending("");
  }

  return (
    <section aria-label="Thông báo">
      <p>{unread_count} thông báo chưa đọc</p>
      <p role="status">{feedback}</p>
      {items.length ? (
        <ul>
          {items.map((notice) => (
            <li key={notice.id}>
              <p>{notice.safe_summary}</p>
              {notice.resource_reference &&
                isTicketDetail(notice.resource_reference) && (
                  <Link href={notice.resource_reference}>Mở yêu cầu</Link>
                )}
              {!notice.read_at && (
                <Button
                  type="button"
                  disabled={Boolean(pending)}
                  onClick={() => void mark(notice.id)}
                >
                  Đánh dấu đã đọc
                </Button>
              )}
            </li>
          ))}
        </ul>
      ) : (
        <Feedback kind="empty" />
      )}
      {page > 1 && (
        <Button type="button" onClick={() => setPage(page - 1)}>
          Trang trước
        </Button>
      )}
      {page * page_size < total && (
        <Button type="button" onClick={() => setPage(page + 1)}>
          Trang sau
        </Button>
      )}
    </section>
  );
}
