"use client";

import { useEffect, useMemo, useState, type FormEvent } from "react";
import { useQueryClient, useQueryState } from "@/app/providers";
import { Feedback } from "@/components/feedback/feedback";
import { Button } from "@/components/ui/button";
import { createHttpAccountGateway } from "@/lib/api/http-account";
import { queryKey } from "@/lib/api/query-keys";
import type { UserView } from "@/lib/api/types";
import "./workforce-screen.css";

type Availability = {
  days: {
    local_date: string;
    status: keyof typeof labels;
    capacity_minutes: number | null;
    slots: { starts_at: string; ends_at: string }[];
  }[];
};
const gateway = createHttpAccountGateway();
const labels = {
  unknown: "Chưa có lịch",
  off: "Ngày nghỉ",
  absent: "Vắng mặt",
  available: "Có lịch làm việc",
};
const clock = new Intl.DateTimeFormat("vi-VN", {
  hour: "2-digit",
  minute: "2-digit",
  timeZone: "Asia/Ho_Chi_Minh",
});
function today() {
  return new Intl.DateTimeFormat("sv-SE", {
    dateStyle: "short",
    timeZone: "Asia/Ho_Chi_Minh",
  }).format(new Date());
}

export function RealWorkforceCalendar({ user }: { user: UserView }) {
  const client = useQueryClient();
  const [range, setRange] = useState(() => {
    const date = today();
    return { start_date: date, end_date: date };
  });
  const query = new URLSearchParams(range);
  const path =
    `/api/v1/workforce/${encodeURIComponent(user.id)}/availability?${query}` as const;
  const key = useMemo(
    () =>
      queryKey(
        { userId: user.id, scope: `real:${user.role}:${user.version}` },
        "workforce-availability",
        { path },
      ),
    [user.id, user.role, user.version, path],
  );
  const state = useQueryState<Availability>(key);
  useEffect(() => {
    const read = (signal: AbortSignal) =>
      gateway.readTicket<Availability>(path, signal);
    void client.fetch(key, read);
    return client.poll(key, read);
  }, [path, client, key]);

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    setRange({
      start_date: String(data.get("from")),
      end_date: String(data.get("to")),
    });
  }

  return (
    <section className="workforce workforce-panel" aria-label="Lịch của tôi">
      <h2>Lịch của tôi</h2>
      <form className="work-controls" onSubmit={submit}>
        <label>
          Từ ngày
          <input
            required
            type="date"
            name="from"
            defaultValue={range.start_date}
          />
        </label>
        <label>
          Đến ngày
          <input required type="date" name="to" defaultValue={range.end_date} />
        </label>
        <Button type="submit">Xem lịch</Button>
      </form>
      {(state.status === "idle" || state.status === "pending") && (
        <Feedback kind="loading" />
      )}
      {state.status === "error" && (
        <Feedback
          kind="error"
          action={{
            label: "Thử lại",
            onClick: () =>
              void client.fetch(key, (signal) =>
                gateway.readTicket<Availability>(path, signal),
              ),
          }}
        />
      )}
      {state.status === "success" && (
        <ul>
          {state.data.days.map((day) => (
            <li key={day.local_date}>
              <time dateTime={day.local_date}>{day.local_date}</time> ·{" "}
              {labels[day.status]}
              {day.capacity_minutes !== null && (
                <p>{day.capacity_minutes} phút khả dụng</p>
              )}
              {day.slots.length > 0 && (
                <ul>
                  {day.slots.map((slot) => (
                    <li key={slot.starts_at}>
                      {clock.format(new Date(slot.starts_at))} –{" "}
                      {clock.format(new Date(slot.ends_at))}
                    </li>
                  ))}
                </ul>
              )}
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
