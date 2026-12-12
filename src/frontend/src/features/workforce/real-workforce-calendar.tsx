"use client";

import { useEffect, useMemo, useState, type FormEvent } from "react";
import { useQueryClient, useQueryState } from "@/app/providers";
import { Feedback } from "@/components/feedback/feedback";
import { Button } from "@/components/ui/button";
import { createHttpAccountGateway } from "@/lib/api/http-account";
import { queryKey } from "@/lib/api/query-keys";
import type { UserView } from "@/lib/api/types";
import "./workforce-screen.css";

import { RealWorkforceEditor } from "./real-workforce-editor";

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
  const [selected, setSelected] = useState("");
  const [people, setPeople] = useState<{ id: string; display_name: string }[]>(
    [],
  );
  const [peoplePage, setPeoplePage] = useState(1);
  const [total, setTotal] = useState(0);
  const [peopleError, setPeopleError] = useState(false);
  const management = user.role === "ADMIN" || user.role === "IT_MANAGER";
  const accountId = management && selected ? selected : user.id;
  useEffect(() => {
    if (!management) return;
    const controller = new AbortController();
    void gateway
      .readTicket<{ items: typeof people; total: number }>(
        `/api/v1/workforce?page_size=100&page=${peoplePage}`,
        controller.signal,
      )
      .then((result) => {
        if (controller.signal.aborted) return;
        setPeopleError(result.kind !== "success");
        if (result.kind === "success") {
          setPeople(result.data.items);
          setTotal(result.data.total);
        }
      });
    return () => controller.abort();
  }, [management, user.id, peoplePage]);
  const [range, setRange] = useState(() => {
    const date = today();
    return { start_date: date, end_date: date };
  });
  const query = new URLSearchParams(range);
  const path =
    `/api/v1/workforce/${encodeURIComponent(accountId)}/availability?${query}` as const;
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
      <h2>{management ? "Nhân sự và lịch" : "Lịch của tôi"}</h2>
      {management && (
        <label>
          Nhân sự
          <select
            aria-label="Nhân sự"
            value={accountId}
            onChange={(event) => setSelected(event.target.value)}
          >
            <option value={user.id}>Của tôi</option>
            {selected &&
              selected !== user.id &&
              !people.some((person) => person.id === selected) && (
                <option value={selected}>Nhân sự đang xem</option>
              )}
            {people
              .filter((person) => person.id !== user.id)
              .map((person) => (
                <option key={person.id} value={person.id}>
                  {person.display_name}
                </option>
              ))}
          </select>
        </label>
      )}
      {management && (total > 100 || peoplePage > 1) && (
        <nav className="work-controls" aria-label="Phân trang nhân sự">
          <Button
            disabled={peoplePage === 1}
            onClick={() => setPeoplePage((current) => current - 1)}
          >
            Nhân sự trang trước
          </Button>
          <span>Trang {peoplePage}</span>
          <Button
            disabled={peoplePage * 100 >= total}
            onClick={() => setPeoplePage((current) => current + 1)}
          >
            Nhân sự trang sau
          </Button>
        </nav>
      )}
      {peopleError && (
        <p role="alert">
          Không tải được danh sách nhân sự. Hãy tải lại trang để thử lại.
        </p>
      )}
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
      {management && (
        <RealWorkforceEditor
          key={accountId}
          id={accountId}
          canVerify={accountId !== user.id}
          refresh={() =>
            client.refresh(key, (signal) =>
              gateway.readTicket<Availability>(path, signal),
            )
          }
        />
      )}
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
        <>
          <dl className="workforce-metrics" aria-label="Tổng quan lịch đã chọn">
            {[
              [
                "Ngày có lịch",
                state.data.days.filter((d) => d.status === "available").length,
              ],
              [
                "Phút khả dụng đã biết",
                state.data.days.some((d) => d.capacity_minutes !== null)
                  ? state.data.days.reduce(
                      (sum, d) => sum + (d.capacity_minutes ?? 0),
                      0,
                    )
                  : "Chưa biết",
              ],
              [
                "Ngày nghỉ hoặc vắng",
                state.data.days.filter(
                  (d) => d.status === "off" || d.status === "absent",
                ).length,
              ],
              [
                "Ngày chưa có lịch",
                state.data.days.filter((d) => d.status === "unknown").length,
              ],
            ].map(([label, value], index) => (
              <div key={label}>
                <dt>{label}</dt>
                <dd>
                  {value}
                  {index !== 1 &&
                    typeof value === "number" &&
                    state.data.days.length > 0 && (
                      <div className="calendar-share" aria-hidden="true">
                        <i
                          style={{
                            width: (100 * value) / state.data.days.length + "%",
                          }}
                        />
                      </div>
                    )}
                </dd>
              </div>
            ))}
          </dl>
          <ul className="calendar-days">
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
        </>
      )}
    </section>
  );
}
