"use client";

import { useRef, useState, type FormEvent } from "react";
import { Button } from "@/components/ui/button";
import type { TaskView } from "@/lib/api/contract.generated";
import { createHttpAccountGateway } from "@/lib/api/http-account";

type Candidate = {
  account_id: string;
  display_name: string;
  workforce_version: number;
  allocations: { starts_at: string; ends_at: string }[];
};
type Candidates = {
  task_version: number;
  candidates: Candidate[];
  infeasible: Record<string, number>;
};
const gateway = createHttpAccountGateway();

export function RealTaskAssignment({
  task,
  refresh,
}: {
  task: TaskView;
  refresh: () => Promise<void>;
}) {
  const [options, setOptions] = useState<Candidates | null>(null);
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  const [unknown, setUnknown] = useState(false);
  const attempt = useRef<{ key: string; body: Record<string, unknown> } | null>(
    null,
  );
  if (task.status === "Done" || task.status === "Cancelled") return null;
  const path = `/api/v1/tasks/${encodeURIComponent(task.id)}` as const;

  async function load() {
    if (busy) return;
    setBusy(true);
    setMessage("");
    const result = await gateway.readTicket<Candidates>(
      `${path}/allocation-candidates?action=general`,
    );
    if (result.kind === "success") setOptions(result.data);
    else setMessage("Không lấy được phương án phân công.");
    setBusy(false);
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy || !options) return;
    const fields = new FormData(event.currentTarget);
    const candidate = options.candidates.find(
      (item) => item.account_id === fields.get("account"),
    );
    if (!candidate && !attempt.current) return;
    const request = attempt.current ?? {
      key: crypto.randomUUID(),
      body: {
        expectedVersion: options.task_version,
        team_id: task.team_id,
        assignee_id: candidate!.account_id,
        expected_workforce_version: candidate!.workforce_version,
        allocations: candidate!.allocations,
        reason: String(fields.get("reason")),
      },
    };
    attempt.current = request;
    setBusy(true);
    const result = await gateway.ticket(`${path}/assignment`, {
      method: "POST",
      key: request.key,
      body: request.body,
    });
    if (result.kind === "success") {
      attempt.current = null;
      setUnknown(false);
      setOptions(null);
      setMessage("Đã phân công công việc.");
      await refresh();
    } else if (
      result.kind === "unknown" ||
      result.kind === "pending" ||
      result.kind === "unavailable"
    ) {
      setUnknown(true);
      setMessage("Chưa xác nhận phân công. Kiểm tra lại cùng phương án.");
    } else {
      attempt.current = null;
      setUnknown(false);
      setMessage(
        `Không thể phân công (${result.error.code}). Tải lại phương án trước khi thử lại.`,
      );
      setOptions(null);
      await refresh();
    }
    setBusy(false);
  }

  return (
    <details>
      <summary>Phân công công việc</summary>
      <Button disabled={busy || unknown} onClick={() => void load()}>
        Tải phương án phân công
      </Button>
      {options &&
        (options.candidates.length ? (
          <form
            className="workforce-editor"
            onSubmit={(event) => void submit(event)}
          >
            <fieldset disabled={busy || unknown}>
              <label>
                Người thực hiện
                <select aria-label="Người thực hiện" name="account" required>
                  {options.candidates.map((candidate) => (
                    <option
                      key={candidate.account_id}
                      value={candidate.account_id}
                    >
                      {candidate.display_name}
                    </option>
                  ))}
                </select>
              </label>
              <ul>
                {options.candidates.map((candidate) => (
                  <li key={candidate.account_id}>
                    {candidate.display_name}
                    <ul>
                      {candidate.allocations.map((slot) => (
                        <li key={slot.starts_at}>
                          {new Date(slot.starts_at).toLocaleString("vi-VN", {
                            timeZone: "Asia/Ho_Chi_Minh",
                          })}{" "}
                          –{" "}
                          {new Date(slot.ends_at).toLocaleString("vi-VN", {
                            timeZone: "Asia/Ho_Chi_Minh",
                          })}{" "}
                          (GMT+7)
                        </li>
                      ))}
                    </ul>
                  </li>
                ))}
              </ul>
              <label>
                Lý do phân công
                <input
                  name="reason"
                  minLength={10}
                  maxLength={10000}
                  required
                />
              </label>
            </fieldset>
            <Button type="submit" disabled={busy}>
              {unknown ? "Kiểm tra lại kết quả" : "Xác nhận phân công"}
            </Button>
          </form>
        ) : (
          <p>Chưa có người đáp ứng yêu cầu kỹ năng và lịch phân bổ.</p>
        ))}
      <p role="status">{message}</p>
    </details>
  );
}
