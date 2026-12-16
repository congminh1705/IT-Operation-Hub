"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { useQueryClient, useQueryState } from "@/app/providers";
import { Feedback } from "@/components/feedback/feedback";
import { Button } from "@/components/ui/button";
import type { PlanPage } from "@/lib/api/contract.generated";
import { createHttpAccountGateway } from "@/lib/api/http-account";
import { queryKey } from "@/lib/api/query-keys";
import type { UserView } from "@/lib/api/types";
import { RealPlanEditor } from "./real-plan-editor";
import "../workforce/workforce-screen.css";

const gateway = createHttpAccountGateway();
async function readPlans(
  path: `/api/v1/tickets/${string}`,
  signal: AbortSignal,
) {
  const first = await gateway.readTicket<PlanPage>(path, signal);
  if (first.kind !== "success") return first;
  const data = { ...first.data, items: [...first.data.items] };
  for (let page = 2; data.items.length < data.total; page++) {
    const next = await gateway.readTicket<PlanPage>(
      `${path}&page=${page}`,
      signal,
    );
    if (next.kind !== "success") return next;
    if (!next.data.items.length) break;
    data.items.push(...next.data.items);
    data.total = next.data.total;
  }
  return { ...first, data };
}
const taskStates = {
  "To Do": "Cần làm",
  Ready: "Sẵn sàng",
  "In Progress": "Đang thực hiện",
  Blocked: "Bị chặn",
  Done: "Hoàn thành",
  Cancelled: "Đã hủy",
};
const labels = {
  Draft: "Bản nháp",
  Effective: "Đang áp dụng",
  Superseded: "Đã thay thế",
  Cancelled: "Đã hủy",
};

export function RealTicketPlans({
  id,
  user,
  ticketVersion,
  onActivate,
}: {
  id: string;
  user: UserView;
  ticketVersion: number;
  onActivate: () => Promise<void>;
}) {
  const client = useQueryClient();
  const path =
    `/api/v1/tickets/${encodeURIComponent(id)}/plans?page_size=100` as const;
  const key = useMemo(
    () =>
      queryKey(
        { userId: user.id, scope: `real:${user.role}:${user.version}` },
        "ticket-plans",
        { path },
      ),
    [user.id, user.role, user.version, path],
  );
  const state = useQueryState<PlanPage>(key);
  const [busy, setBusy] = useState(false);
  const [unknown, setUnknown] = useState(false);
  const [message, setMessage] = useState("");
  const [selected, setSelected] = useState("");
  const receipt = useRef<{
    id: string;
    versionId: string;
    version: number;
    key: string;
    effective: string | null;
    carryover: { id: string; expectedVersion: number }[];
  } | null>(null);
  const management = user.role === "ADMIN" || user.role === "IT_MANAGER";
  const complete =
    state.status === "success" && state.data.items.length === state.data.total;
  const effective =
    state.status === "success"
      ? state.data.items.find((plan) => plan.state === "Effective")
      : undefined;
  const [carryover, setCarryover] = useState<string[]>([]);
  const refresh = async () => {
    await Promise.all([
      onActivate(),
      client.refresh(key, (signal) => readPlans(path, signal)),
    ]);
  };
  useEffect(() => {
    const read = (signal: AbortSignal) => readPlans(path, signal);
    void client.fetch(key, read);
    return client.poll(key, read);
  }, [path, client, key]);

  async function activate(id: string, versionId: string) {
    if (busy) return;
    const request = receipt.current ?? {
      id,
      versionId,
      version: ticketVersion,
      key: crypto.randomUUID(),
      effective: effective?.plan_version_id ?? null,
      carryover:
        effective?.tasks
          .filter((task) => carryover.includes(task.id))
          .map((task) => ({ id: task.id, expectedVersion: task.version })) ??
        [],
    };
    if (request.versionId !== versionId) return;
    receipt.current = request;
    setBusy(true);
    const response = await gateway.ticket(
      `/api/v1/plans/${encodeURIComponent(id)}/activate`,
      {
        method: "POST",
        key: request.key,
        body: {
          expectedVersion: request.version,
          plan_version_id: request.versionId,
          expected_effective_version_id: request.effective,
          carryover: request.carryover,
        },
      },
    );
    if (response.kind === "success") {
      receipt.current = null;
      setUnknown(false);
      setSelected("");
      setMessage("Đã kích hoạt kế hoạch.");
      await Promise.all([
        onActivate(),
        client.refresh(key, (signal) => readPlans(path, signal)),
      ]);
    } else if (
      response.kind === "unknown" ||
      response.kind === "pending" ||
      response.kind === "unavailable"
    ) {
      setMessage("Chưa xác nhận kích hoạt. Kiểm tra lại cùng kế hoạch.");
      setUnknown(true);
    } else {
      receipt.current = null;
      setUnknown(false);
      setMessage(`Không thể kích hoạt (${response.error.code}).`);
      if (response.kind === "conflict") {
        await Promise.all([
          onActivate(),
          client.refresh(key, (signal) => readPlans(path, signal)),
        ]);
      }
    }
    setBusy(false);
  }

  return (
    <section
      className="directory-panel directory-card"
      aria-label="Kế hoạch thực hiện"
    >
      <h3>Kế hoạch thực hiện</h3>
      {management && complete && state.status === "success" && (
        <RealPlanEditor
          ticketId={id}
          version={ticketVersion}
          plans={state.data.items}
          refresh={refresh}
        />
      )}
      {management && effective && (
        <fieldset className="ticket-carry" disabled={busy || Boolean(selected)}>
          <legend>Công việc mang sang kế hoạch mới</legend>
          <p>
            Xác nhận giữ nguyên người phụ trách, trạng thái, lịch phân bổ và
            lịch sử. Công việc đang chạy, bị chặn, có phân bổ hoặc đang khóa bắt
            buộc phải được mang sang cùng các phụ thuộc.
          </p>
          {effective.tasks.map((task) => (
            <label key={task.id}>
              <input
                type="checkbox"
                checked={carryover.includes(task.id)}
                onChange={(event) =>
                  setCarryover((current) =>
                    event.target.checked
                      ? [...current, task.id]
                      : current.filter((id) => id !== task.id),
                  )
                }
              />
              <span>
                {task.title}
                <small>
                  {taskStates[task.status]} · Phiên bản {task.version}
                </small>
              </span>
            </label>
          ))}
        </fieldset>
      )}
      {message && <p role="status">{message}</p>}
      {(state.status === "idle" || state.status === "pending") && (
        <Feedback kind="loading" />
      )}
      {state.status === "error" && (
        <Feedback
          kind="error"
          action={{
            label: "Thử lại",
            onClick: () =>
              void client.fetch(key, (signal) => readPlans(path, signal)),
          }}
        />
      )}
      {state.status === "success" &&
        (state.data.items.length ? (
          state.data.items.map((plan) => {
            const tasks = new Map(
              plan.tasks.map((task) => [task.id, task.title]),
            );
            return (
              <details
                key={plan.plan_version_id}
                open={plan.state === "Effective"}
              >
                <summary>
                  {plan.goal} · {labels[plan.state]}
                </summary>
                <ol className="plan-dependencies">
                  {plan.tasks.map((task) => (
                    <li key={task.id}>
                      <strong>{task.title}</strong>
                      <p>
                        {taskStates[task.status]} · Còn {task.remaining_minutes}{" "}
                        phút
                      </p>
                      {task.predecessor_ids.length > 0 && (
                        <p>
                          Phụ thuộc{" "}
                          {task.predecessor_ids
                            .map(
                              (id) =>
                                tasks.get(id) ?? "Công việc ngoài danh sách",
                            )
                            .join(", ")}
                        </p>
                      )}
                    </li>
                  ))}
                </ol>
                {management &&
                  complete &&
                  plan.state === "Draft" &&
                  (selected === plan.plan_version_id ? (
                    <Button
                      type="button"
                      disabled={busy}
                      onClick={() =>
                        void activate(plan.id, plan.plan_version_id)
                      }
                    >
                      Xác nhận kích hoạt
                    </Button>
                  ) : (
                    <Button
                      type="button"
                      disabled={busy || Boolean(selected)}
                      onClick={() => setSelected(plan.plan_version_id)}
                    >
                      Xem trước kích hoạt
                    </Button>
                  ))}
                {selected === plan.plan_version_id && !unknown && (
                  <Button
                    type="button"
                    disabled={busy}
                    onClick={() => setSelected("")}
                  >
                    Hủy xem trước
                  </Button>
                )}
              </details>
            );
          })
        ) : (
          <Feedback kind="empty" />
        ))}
    </section>
  );
}
