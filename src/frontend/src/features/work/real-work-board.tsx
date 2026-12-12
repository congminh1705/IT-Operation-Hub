"use client";

import Link from "next/link";
import { useEffect, useMemo, useRef, useState, type FormEvent } from "react";
import { useQueryClient, useQueryState } from "@/app/providers";
import { Feedback } from "@/components/feedback/feedback";
import type { WorkspaceSearch } from "@/components/layout/workspace-page";
import { Button } from "@/components/ui/button";
import type {
  TaskPage,
  TaskStatus,
  TaskView,
} from "@/lib/api/contract.generated";
import { createHttpAccountGateway } from "@/lib/api/http-account";
import { queryKey } from "@/lib/api/query-keys";
import type { UserView } from "@/lib/api/types";
import "./work-board.css";
import "../workforce/workforce-screen.css";
import { RealTaskAssignment } from "./real-task-assignment";

const gateway = createHttpAccountGateway();
const taskLabels = {
  "To Do": "Cần làm",
  Ready: "Sẵn sàng",
  "In Progress": "Đang làm",
  Blocked: "Đang bị chặn",
  Done: "Hoàn thành",
  Cancelled: "Đã hủy",
};
const lanes: { title: string; states: TaskStatus[] }[] = [
  { title: "Sẵn sàng", states: ["To Do", "Ready"] },
  { title: "Đang làm", states: ["In Progress"] },
  { title: "Bị chặn", states: ["Blocked"] },
  { title: "Đã kết thúc", states: ["Done", "Cancelled"] },
];
const dateTime = new Intl.DateTimeFormat("vi-VN", {
  dateStyle: "short",
  timeStyle: "short",
  timeZone: "Asia/Ho_Chi_Minh",
});

const nextStates: Record<TaskStatus, TaskStatus[]> = {
  "To Do": ["Ready"],
  Ready: ["In Progress", "Blocked"],
  "In Progress": ["Blocked", "Done"],
  Blocked: ["Ready"],
  Done: [],
  Cancelled: [],
};
type TaskCommand = TaskStatus | "progress" | "lock";

function TaskCommands({
  task,
  user,
  refresh,
  expanded,
  onExpandedChange,
}: {
  expanded: boolean;
  onExpandedChange: (open: boolean) => void;
  task: TaskView;
  user: UserView;
  refresh: () => Promise<void>;
}) {
  const [target, setTarget] = useState<TaskCommand>("progress");
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  const [unconfirmed, setUnconfirmed] = useState(false);
  const previous = useRef<{
    endpoint: "progress" | "transitions" | "assignment-lock";
    body: Record<string, unknown>;
    key: string;
  } | null>(null);
  const canManage = user.role === "ADMIN" || user.role === "IT_MANAGER";
  const terminal = task.status === "Done" || task.status === "Cancelled";
  if (terminal || (!canManage && task.assignee_id !== user.id)) return null;
  const choices = canManage
    ? [...nextStates[task.status], "Cancelled" as const]
    : nextStates[task.status];
  const canChangeLock =
    canManage &&
    Boolean(task.assignee_id) &&
    (!task.assignment_locked ||
      task.status === "To Do" ||
      task.status === "Ready");
  const action =
    target === "lock" && canChangeLock
      ? "lock"
      : choices.includes(target as TaskStatus)
        ? target
        : "progress";
  const completion = action === "Done";
  const isProgress = action === "progress";
  const isLock = action === "lock";

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy) return;
    const form = new FormData(event.currentTarget);
    const body = {
      expectedVersion: task.version,
      ...(!isProgress && {
        ...(isLock
          ? { locked: !task.assignment_locked }
          : { target_status: action }),
        reason: String(form.get("reason") ?? "").trim() || null,
      }),
      ...((completion || isProgress) && {
        result: String(form.get("result") ?? "").trim() || null,
        remaining_minutes: completion ? 0 : Number(form.get("remaining")),
      }),
    };
    const endpoint = isProgress
      ? "progress"
      : isLock
        ? "assignment-lock"
        : "transitions";
    const request = previous.current ?? {
      endpoint,
      body,
      key: crypto.randomUUID(),
    };
    previous.current = request;
    setBusy(true);
    const result = await gateway.ticket<TaskView>(
      `/api/v1/tasks/${encodeURIComponent(task.id)}/${request.endpoint}`,
      {
        method: "POST",
        body: request.body,
        key: request.key,
      },
    );
    if (result.kind === "success") {
      previous.current = null;
      setUnconfirmed(false);
      setMessage("Đã lưu thay đổi.");
      await refresh();
    } else if (
      result.kind === "unknown" ||
      result.kind === "pending" ||
      result.kind === "unavailable"
    ) {
      setUnconfirmed(true);
      setMessage(
        "Chưa xác nhận thay đổi. Thử lại cùng nội dung để kiểm tra kết quả.",
      );
    } else {
      previous.current = null;
      setUnconfirmed(false);
      setMessage(`Không thể lưu công việc (${result.error.code}).`);
      if (
        result.kind === "conflict" ||
        result.kind === "forbidden" ||
        result.kind === "not-found"
      )
        await refresh();
    }
    setBusy(false);
  }

  return (
    <details
      open={expanded}
      onToggle={(event) => onExpandedChange(event.currentTarget.open)}
    >
      <summary>Cập nhật công việc</summary>
      <form
        className="workforce-editor"
        onSubmit={(event) => void submit(event)}
      >
        <fieldset disabled={busy || unconfirmed}>
          <label>
            Thao tác
            <select
              value={action}
              disabled={busy}
              onChange={(event) => setTarget(event.target.value as TaskCommand)}
            >
              <option value="progress">Cập nhật tiến độ</option>
              {canChangeLock && (
                <option value="lock">
                  {task.assignment_locked
                    ? "Mở khóa phân công"
                    : "Khóa phân công"}
                </option>
              )}
              {choices.map((status) => (
                <option key={status} value={status}>
                  {taskLabels[status]}
                </option>
              ))}
            </select>
          </label>
          {isProgress && (
            <label>
              Số phút còn lại
              <input
                name="remaining"
                type="number"
                min={0}
                max={2147483647}
                required
                defaultValue={task.remaining_minutes}
              />
            </label>
          )}
          {(completion || isProgress) && (
            <label>
              Kết quả
              <textarea name="result" maxLength={10000} required={completion} />
            </label>
          )}
          {!isProgress && (
            <label>
              Lý do
              <input
                name="reason"
                minLength={isLock ? 10 : undefined}
                required={
                  isLock ||
                  action === "Blocked" ||
                  action === "Cancelled" ||
                  task.status === "Blocked"
                }
              />
            </label>
          )}
        </fieldset>
        <Button type="submit" disabled={busy}>
          {unconfirmed ? "Kiểm tra lại kết quả" : "Lưu cập nhật"}
        </Button>
      </form>
      <p role="status">{message}</p>
    </details>
  );
}

export function RealWorkBoard({
  user,
  search,
}: {
  user: UserView;
  search: WorkspaceSearch;
}) {
  // Moving between lanes remounts the task card. Keep disclosure state on the board.
  const [expandedTasks, setExpandedTasks] = useState<ReadonlySet<string>>(
    () => new Set(),
  );
  const client = useQueryClient();
  const technician = user.role === "TECHNICIAN";
  const mine =
    search.scope === "mine" || (technician && search.scope !== "team");
  const rawPage = typeof search.page === "string" ? Number(search.page) : 1;
  const page =
    Number.isSafeInteger(rawPage) && rawPage >= 1 && rawPage <= 1_000_000
      ? rawPage
      : 1;
  const scope = mine ? "mine" : "work";
  const path = `/api/v1/tasks?scope=${scope}&page=${page}` as const;
  const key = useMemo(
    () =>
      queryKey(
        { userId: user.id, scope: `real:${user.role}:${user.version}` },
        "work-tasks",
        { path },
      ),
    [path, user.id, user.role, user.version],
  );
  const state = useQueryState<TaskPage>(key);
  useEffect(() => {
    const load = (signal: AbortSignal) =>
      gateway.readTicket<TaskPage>(path, signal);
    void client.fetch(key, load);
    return client.poll(key, load);
  }, [client, key, path]);
  const data =
    state.status === "success" || state.status === "empty"
      ? state.data
      : undefined;
  const urlScope = mine ? "mine" : technician ? "team" : "work";

  return (
    <div className="work-board">
      <section className="work-panel" aria-label="Danh sách công việc">
        <nav className="work-controls" aria-label="Phạm vi công việc">
          <Link
            href="/work?scope=mine"
            aria-current={mine ? "page" : undefined}
          >
            Của tôi
          </Link>
          <Link
            href={technician ? "/work?scope=team" : "/work?scope=work"}
            aria-current={!mine ? "page" : undefined}
          >
            {technician ? "Công việc nhóm" : "Công việc IT"}
          </Link>
        </nav>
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
                  gateway.readTicket<TaskPage>(path, signal),
                ),
            }}
          />
        )}
        {data &&
          (data.items.length ? (
            <div className="work-columns work-lanes">
              {lanes.map((lane) => {
                const tasks = data.items.filter((task) =>
                  lane.states.includes(task.status),
                );
                if (!tasks.length && lane.states.includes("Done")) return null;
                return (
                  <section key={lane.title}>
                    <h2>
                      {lane.title} · {tasks.length}
                    </h2>
                    {!tasks.length && <p>Không có việc trên trang này.</p>}
                    <ul>
                      {tasks.map((task) => (
                        <li key={task.id} className="work-card">
                          <h3>{task.title}</h3>
                          <p
                            className="work-state"
                            data-state={
                              task.status === "In Progress"
                                ? "active"
                                : task.status === "Blocked"
                                  ? "blocked"
                                  : task.status === "Ready" ||
                                      task.status === "Done"
                                    ? "ready"
                                    : "locked"
                            }
                          >
                            {taskLabels[task.status]}
                          </p>
                          <p>Còn {task.remaining_minutes} phút</p>
                          <p>
                            Hạn{" "}
                            <time dateTime={task.ends_at}>
                              {dateTime.format(new Date(task.ends_at))}
                            </time>
                          </p>
                          {task.assignment_locked && <p>Đã khóa phân công</p>}
                          {task.result && <p>{task.result}</p>}
                          {(user.role === "ADMIN" ||
                            user.role === "IT_MANAGER") && (
                            <RealTaskAssignment
                              task={task}
                              refresh={() =>
                                client.refresh(key, (signal) =>
                                  gateway.readTicket<TaskPage>(path, signal),
                                )
                              }
                            />
                          )}
                          <TaskCommands
                            expanded={expandedTasks.has(task.id)}
                            onExpandedChange={(open) =>
                              setExpandedTasks((previous) => {
                                if (previous.has(task.id) === open)
                                  return previous;
                                const next = new Set(previous);
                                if (open) next.add(task.id);
                                else next.delete(task.id);
                                return next;
                              })
                            }
                            task={task}
                            user={user}
                            refresh={() =>
                              client.refresh(key, (signal) =>
                                gateway.readTicket<TaskPage>(path, signal),
                              )
                            }
                          />
                        </li>
                      ))}
                    </ul>
                  </section>
                );
              })}
            </div>
          ) : (
            <Feedback kind="empty" />
          ))}
        {data && (
          <nav className="work-controls" aria-label="Phân trang công việc">
            {page > 1 && (
              <Link href={`/work?scope=${urlScope}&page=${page - 1}`}>
                Trang trước
              </Link>
            )}
            {page * data.page_size < data.total && (
              <Link href={`/work?scope=${urlScope}&page=${page + 1}`}>
                Trang sau
              </Link>
            )}
          </nav>
        )}
      </section>
    </div>
  );
}
