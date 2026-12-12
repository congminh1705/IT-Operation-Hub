"use client";

import { Distribution } from "@/components/layout/distribution";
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
import { usePrivateTransport } from "@/features/assistant/real-private-read";
import "./monitoring.css";

const gateway = createHttpAccountGateway();

export function useRealNotifications(
  user: UserView,
  page = 1,
  unreadOnly = false,
) {
  const client = useQueryClient();
  const path =
    `/api/v1/notifications?page=${page}&unread_only=${unreadOnly}` as const;
  const key = useMemo(
    () =>
      queryKey(
        { userId: user.id, scope: `real:${user.role}:${user.version}` },
        "notifications",
        { path },
      ),
    [user.id, user.role, user.version, path],
  );
  const state = useQueryState<NotificationViewPage>(key);
  const read = (signal: AbortSignal) =>
    gateway.readTicket<NotificationViewPage>(path, signal);
  useEffect(() => {
    const query = (signal: AbortSignal) =>
      gateway.readTicket<NotificationViewPage>(path, signal);
    void client.fetch(key, query);
    const refreshCurrent = () => {
      if (document.visibilityState === "visible") void client.fetch(key, query);
    };
    const timer = setInterval(refreshCurrent, 30000);
    window.addEventListener("focus", refreshCurrent);
    document.addEventListener("visibilitychange", refreshCurrent);
    return () => {
      clearInterval(timer);
      window.removeEventListener("focus", refreshCurrent);
      document.removeEventListener("visibilitychange", refreshCurrent);
    };
  }, [client, key, path]);
  return { state, refresh: () => client.fetch(key, read) };
}

export function RealNotifications({ user }: { user: UserView }) {
  const commandGateway = usePrivateTransport();
  const [page, setPage] = useState(1);
  const [unreadOnly, setUnreadOnly] = useState(false);
  const [pending, setPending] = useState("");
  const [feedback, setFeedback] = useState("");
  const [unconfirmed, setUnconfirmed] = useState("");
  const intents = useRef(new Map<string, string>());
  const { state, refresh } = useRealNotifications(user, page, unreadOnly);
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
    const result = await commandGateway.ticket(
      `/api/v1/notifications/${encodeURIComponent(id)}/read`,
      { method: "POST", key },
    );
    if (result.kind === "success") {
      intents.current.delete(id);
      setUnconfirmed("");
      setFeedback("Đã xác minh trạng thái đã đọc.");
    } else {
      setFeedback("Chưa xác nhận thông báo đã đọc.");
      if (["unknown", "pending", "unavailable"].includes(result.kind))
        setUnconfirmed(id);
    }
    await Promise.all([refresh(), first.refresh()]);
    if (
      result.kind === "success" &&
      unreadOnly &&
      items.length === 1 &&
      page > 1
    )
      setPage(page - 1);
    setPending("");
  }

  return (
    <section
      className="automation automation-panel monitoring"
      aria-label="Thông báo"
    >
      <Distribution
        title="Thông báo"
        icon="bell"
        by="Trạng thái đọc"
        values={items.map((n) => (n.read_at ? "Đã đọc" : "Chưa đọc"))}
      />
      <h2>Thông báo của bạn</h2>
      <div className="automation-actions" aria-label="Lọc thông báo">
        {[false, true].map((onlyUnread) => (
          <Button
            type="button"
            key={String(onlyUnread)}
            aria-pressed={unreadOnly === onlyUnread}
            variant={unreadOnly === onlyUnread ? "primary" : "secondary"}
            disabled={Boolean(pending)}
            onClick={() => {
              setUnreadOnly(onlyUnread);
              setPage(1);
            }}
          >
            {onlyUnread ? "Chưa đọc" : "Tất cả"}
          </Button>
        ))}
      </div>
      <p role="status">{unread_count} thông báo chưa đọc</p>
      {feedback && <p role="status">{feedback}</p>}
      {unconfirmed && (
        <Button
          disabled={Boolean(pending)}
          onClick={() => void mark(unconfirmed)}
        >
          Kiểm tra lại trạng thái đọc
        </Button>
      )}
      {items.length ? (
        <ul className="monitoring-list">
          {items.map((notice) => (
            <li key={notice.id} data-unread={!notice.read_at}>
              <p>{notice.safe_summary}</p>
              <div className="automation-actions">
                {notice.resource_reference &&
                  isTicketDetail(notice.resource_reference) && (
                    <Link
                      className="ui-button"
                      data-variant="secondary"
                      href={notice.resource_reference}
                    >
                      Mở yêu cầu
                    </Link>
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
              </div>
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
