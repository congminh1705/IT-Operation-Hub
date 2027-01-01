"use client";

import { useEffect, useMemo, useState } from "react";
import { useQueryClient, useQueryState } from "@/app/providers";
import {
  createHttpAccountGateway,
  type TicketPath,
} from "@/lib/api/http-account";
import { queryKey } from "@/lib/api/query-keys";
import type { ApiOutcome, UserView } from "@/lib/api/types";

export const privateGateway = createHttpAccountGateway();
export function usePrivateTransport() {
  const client = useQueryClient();
  return useMemo(
    () => ({
      ...privateGateway,
      ticket: async <T>(
        path: TicketPath,
        options?: Parameters<typeof privateGateway.ticket>[1],
      ) => {
        const result = await privateGateway.ticket<T>(path, options);
        if (result.kind === "unauthenticated") client.sessionExpired();
        else if (
          result.kind === "forbidden" ||
          result.kind === "not-found" ||
          result.kind === "conflict"
        ) {
          client.invalidate("private-assistant");
          window.dispatchEvent(new Event("focus"));
        }
        return result;
      },
      readTicket: async <T>(path: TicketPath, signal?: AbortSignal) => {
        const result = await privateGateway.readTicket<T>(path, signal);
        if (result.kind === "unauthenticated") client.sessionExpired();
        else if (
          result.kind === "forbidden" ||
          result.kind === "not-found" ||
          result.kind === "conflict"
        ) {
          client.invalidate("private-assistant");
          window.dispatchEvent(new Event("focus"));
        }
        return result;
      },
    }),
    [client],
  );
}
/** Revalidate sensitive projections without displaying the prior cached response. */
export function usePrivateRead<T>(
  user: UserView,
  path: TicketPath,
  loader?: (signal: AbortSignal) => Promise<ApiOutcome<T>>,
) {
  const client = useQueryClient();
  const key = useMemo(
    () =>
      queryKey(
        { userId: user.id, scope: `real:${user.role}:${user.version}` },
        "private-assistant",
        { path },
      ),
    [user.id, user.role, user.version, path],
  );
  const state = useQueryState<T>(key);
  const [validated, setValidated] = useState("");
  useEffect(() => {
    let active = true;
    const read = async () => {
      await client.fetch(
        key,
        loader ?? ((signal) => privateGateway.readTicket<T>(path, signal)),
      );
      if (active) setValidated(path);
    };
    void read();
    const timer = setInterval(() => void read(), 30000);
    const visible = () => {
      if (document.visibilityState === "visible") void read();
    };
    window.addEventListener("focus", visible);
    document.addEventListener("visibilitychange", visible);
    return () => {
      active = false;
      clearInterval(timer);
      window.removeEventListener("focus", visible);
      document.removeEventListener("visibilitychange", visible);
    };
  }, [client, key, path, loader]);
  return {
    state: validated === path ? state : { status: "pending" as const },
    refresh: () =>
      client.fetch(
        key,
        loader ?? ((signal) => privateGateway.readTicket<T>(path, signal)),
      ),
  };
}
