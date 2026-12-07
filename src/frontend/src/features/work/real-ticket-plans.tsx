"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { useQueryClient, useQueryState } from "@/app/providers";
import { Feedback } from "@/components/feedback/feedback";
import { Button } from "@/components/ui/button";
import type { PlanPage } from "@/lib/api/contract.generated";
import { createHttpAccountGateway } from "@/lib/api/http-account";
import { queryKey } from "@/lib/api/query-keys";
import type { UserView } from "@/lib/api/types";

const gateway = createHttpAccountGateway();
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
  const [message, setMessage] = useState("");
  const [selected, setSelected] = useState("");
  const receipt = useRef<{
    id: string;
    versionId: string;
    version: number;
    key: string;
  } | null>(null);
  const management = user.role === "ADMIN" || user.role === "IT_MANAGER";
  const noEffective =
    state.status === "success" &&
    state.data.items.length === state.data.total &&
    !state.data.items.some((plan) => plan.state === "Effective");
  useEffect(() => {
    const read = (signal: AbortSignal) =>
      gateway.readTicket<PlanPage>(path, signal);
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
          expected_effective_version_id: null,
        },
      },
    );
    if (response.kind === "success") {
      receipt.current = null;
      setSelected("");
      setMessage("Đã kích hoạt kế hoạch.");
      await Promise.all([
        onActivate(),
        client.refresh(key, (signal) =>
          gateway.readTicket<PlanPage>(path, signal),
        ),
      ]);
    } else if (
      response.kind === "unknown" ||
      response.kind === "pending" ||
      response.kind === "unavailable"
    ) {
      setMessage("Chưa xác nhận kích hoạt. Kiểm tra lại cùng kế hoạch.");
    } else {
      receipt.current = null;
      setMessage(`Không thể kích hoạt (${response.error.code}).`);
      if (response.kind === "conflict") {
        await Promise.all([
          onActivate(),
          client.refresh(key, (signal) =>
            gateway.readTicket<PlanPage>(path, signal),
          ),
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
              void client.fetch(key, (signal) =>
                gateway.readTicket<PlanPage>(path, signal),
              ),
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
                <ol>
                  {plan.tasks.map((task) => (
                    <li key={task.id}>
                      <strong>{task.title}</strong>
                      <p>Còn {task.remaining_minutes} phút</p>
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
                  noEffective &&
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
              </details>
            );
          })
        ) : (
          <Feedback kind="empty" />
        ))}
    </section>
  );
}
