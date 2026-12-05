"use client";

import Link from "next/link";
import { useSyncExternalStore } from "react";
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
    <RealBell user={state.user} />
  ) : null;
}

function RealBell({ user }: { user: UserView }) {
  const { state } = useRealNotifications(user);
  const unread =
    state.status === "success" || state.status === "empty"
      ? state.data.unread_count
      : 0;
  return <Bell prefix="" unread={unread} />;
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
  return <Bell prefix={prefix} unread={unread} />;
}

function Bell({ prefix, unread }: { prefix: string; unread: number }) {
  return (
    <Link
      className="shell-icon-button notice-bell"
      href={`${prefix}/notifications`}
      aria-label="Thông báo"
      aria-description={unread ? `${unread} thông báo chưa đọc` : undefined}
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
    </Link>
  );
}
