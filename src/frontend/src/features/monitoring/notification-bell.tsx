"use client";

import { PrioritySummary } from "@/components/ui/priority-badge";
import Link from "next/link";
import {
  useEffect,
  useId,
  useRef,
  useState,
  useSyncExternalStore,
} from "react";
import { isTicketDetail } from "@/lib/navigation";
import { useOptionalSessionStore } from "@/features/auth/session";
import {
  useOptionalRealSession,
  useRealSession,
} from "@/features/auth/real-session";
import type { RealSessionStore } from "@/features/auth/real-session-store";
import type { UserView } from "@/lib/api/types";
import { Icon } from "@/components/layout/icon";
import { useRealNotifications } from "./real-notifications";
import "./monitoring.css";

const emptySubscribe = () => () => {};
const zero = () => 0;

export function NotificationBell({ prefix }: { prefix: string }) {
  const real = useOptionalRealSession();
  return real && !prefix ? (
    <SignedInBell store={real} />
  ) : (
    <DemoBell prefix={prefix} />
  );
}

function SignedInBell({ store }: { store: RealSessionStore }) {
  const state = useRealSession(store);
  return state.status === "authenticated" ? (
    <RealBell key={state.user.id} user={state.user} />
  ) : null;
}

function RealBell({ user }: { user: UserView }) {
  const { state } = useRealNotifications(user);
  const page =
    state.status === "success" || state.status === "empty"
      ? state.data
      : undefined;
  return (
    <Bell
      prefix=""
      unread={page?.unread_count ?? 0}
      message={
        page
          ? undefined
          : state.status === "error"
            ? "Không thể tải thông báo."
            : "Đang tải thông báo…"
      }
      items={
        page?.items.slice(0, 5).map((item) => ({
          id: item.id,
          label: item.safe_summary,
          unread: !item.read_at,
          href:
            item.resource_reference && isTicketDetail(item.resource_reference)
              ? item.resource_reference
              : undefined,
        })) ?? []
      }
    />
  );
}

function DemoBell({ prefix }: { prefix: string }) {
  const store = useOptionalSessionStore();
  const notices = store?.notifications;
  useSyncExternalStore(
    notices?.subscribe ?? emptySubscribe,
    notices?.getSnapshot ?? zero,
    zero,
  );
  const unread = prefix ? 0 : (notices?.unread() ?? 0);
  const items = prefix
    ? []
    : (notices
        ?.list()
        .slice(0, 5)
        .map((row) => ({
          id: row.id,
          label: row.label,
          unread: !row.readAt,
        })) ?? []);
  return <Bell prefix={prefix} unread={unread} items={items} />;
}

function Bell({
  prefix,
  unread,
  items,
  message,
}: {
  prefix: string;
  unread: number;
  items: { id: string; label: string; unread: boolean; href?: string }[];
  message?: string;
}) {
  const [open, setOpen] = useState(false);
  const id = useId();
  const root = useRef<HTMLDivElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    if (!open) return;
    function outside(event: Event) {
      if (event.target instanceof Node && !root.current?.contains(event.target))
        setOpen(false);
    }
    function escape(event: KeyboardEvent) {
      if (event.key === "Escape") {
        event.preventDefault();
        setOpen(false);
        trigger.current?.focus();
      }
    }
    document.addEventListener("pointerdown", outside);
    document.addEventListener("focusin", outside);
    document.addEventListener("keydown", escape);
    return () => {
      document.removeEventListener("pointerdown", outside);
      document.removeEventListener("focusin", outside);
      document.removeEventListener("keydown", escape);
    };
  }, [open]);
  return (
    <div ref={root}>
      <button
        type="button"
        ref={trigger}
        className="shell-icon-button notice-bell"
        aria-controls={open ? id : undefined}
        aria-expanded={open}
        onClick={() => setOpen((value) => !value)}
        aria-label="Thông báo"
        aria-describedby={unread ? `${id}-count` : undefined}
      >
        <Icon name="bell" />
        {unread > 0 && (
          <span
            className="notice-badge"
            aria-hidden="true"
            data-unread-count={unread}
          >
            {unread > 99 ? "99+" : unread}
          </span>
        )}
      </button>
      {unread > 0 && (
        <span id={`${id}-count`} hidden>
          {unread} thông báo chưa đọc
        </span>
      )}
      {open && (
        <section
          className="notice-popover"
          id={id}
          aria-label="Thông báo gần đây"
        >
          <header>
            <strong>Thông báo</strong>
            <span>{unread} chưa đọc</span>
          </header>
          {items.length ? (
            <ul>
              {items.map((item) => (
                <li key={item.id} data-unread={item.unread}>
                  {item.unread && (
                    <span className="shell-sr-only">Chưa đọc. </span>
                  )}
                  {item.href ? (
                    <Link href={item.href} onClick={() => setOpen(false)}>
                      <PrioritySummary text={item.label} />
                    </Link>
                  ) : (
                    <span>
                      <PrioritySummary text={item.label} />
                    </span>
                  )}
                </li>
              ))}
            </ul>
          ) : (
            <p role="status">{message ?? "Bạn chưa có thông báo nào."}</p>
          )}
          <Link href={`${prefix}/notifications`} onClick={() => setOpen(false)}>
            Xem tất cả thông báo
          </Link>
        </section>
      )}
    </div>
  );
}
