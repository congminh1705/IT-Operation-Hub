"use client";

import { useEffect, useMemo, useState } from "react";
import { useQueryClient, useQueryState } from "@/app/providers";
import {
  createHttpAccountGateway,
  type TicketPath,
} from "@/lib/api/http-account";
import { queryKey } from "@/lib/api/query-keys";
import type { UserView } from "@/lib/api/types";

export const privateGateway = createHttpAccountGateway();
/** Revalidate sensitive projections without displaying the prior cached response. */
export function usePrivateRead<T>(user: UserView, path: TicketPath) {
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
      await client.fetch(key, (signal) =>
        privateGateway.readTicket<T>(path, signal),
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
  }, [client, key, path]);
  return {
    state: validated === path ? state : { status: "pending" as const },
    refresh: () =>
      client.fetch(key, (signal) => privateGateway.readTicket<T>(path, signal)),
  };
}
