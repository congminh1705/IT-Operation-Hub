"use client";

import { useEffect, useRef, useState, type FormEvent } from "react";
import { Button } from "@/components/ui/button";
import type {
  PlanView,
  WorkflowVersionView,
  WorkflowVersionPage,
} from "@/lib/api/contract.generated";
import { createHttpAccountGateway } from "@/lib/api/http-account";

const gateway = createHttpAccountGateway();
type Row = {
  id: string;
  title: string;
  minutes: string;
  start: string;
  end: string;
  evidence: string;
  evidenceVersion: string;
  skills: string[];
  predecessors: string[];
};
const blank = (): Row => ({
  id: crypto.randomUUID(),
  title: "",
  minutes: "",
  start: "",
  end: "",
  evidence: "",
  evidenceVersion: "1",
  skills: [],
  predecessors: [],
});

export function RealPlanEditor({
  ticketId,
  version,
  plans,
  refresh,
}: {
  ticketId: string;
  version: number;
  plans: PlanView[];
  refresh: () => Promise<void>;
}) {
  const [rows, setRows] = useState<Row[]>(() => [blank()]);
  const [catalog, setCatalog] = useState<{ id: string; name: string }[]>([]);
  const [workflows, setWorkflows] = useState<WorkflowVersionView[]>([]);
  const [workflow, setWorkflow] = useState("");
  const [busy, setBusy] = useState(false);
  const [unknown, setUnknown] = useState(false);
  const [message, setMessage] = useState("");
  const receipt = useRef<{ key: string; body: Record<string, unknown> } | null>(
    null,
  );
  useEffect(() => {
    const controller = new AbortController();
    void (async () => {
      const items: WorkflowVersionView[] = [];
      for (let page = 1; ; page++) {
        const result = await gateway.readTicket<WorkflowVersionPage>(
          `/api/v1/automation/workflows?page=${page}&page_size=100`,
          controller.signal,
        );
        if (result.kind !== "success" || controller.signal.aborted) return;
        items.push(...result.data.items);
        if (!result.data.items.length || items.length >= result.data.total)
          break;
      }
      if (!controller.signal.aborted)
        setWorkflows(items.filter((item) => item.published_at));
    })();
    void gateway
      .readTicket<{ items: typeof catalog }>(
        "/api/v1/workforce/skills",
        controller.signal,
      )
      .then((result) => {
        if (!controller.signal.aborted && result.kind === "success")
          setCatalog(result.data.items);
      });
    return () => controller.abort();
  }, []);
  const update = (id: string, fields: Partial<Row>) =>
    setRows((current) =>
      current.map((row) => (row.id === id ? { ...row, ...fields } : row)),
    );
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy) return;
    const fields = new FormData(event.currentTarget);
    const request = receipt.current ?? {
      key: crypto.randomUUID(),
      body: {
        expectedVersion: version,
        plan_id: fields.get("plan") || null,
        workflow_version_id: workflow || null,
        goal: String(fields.get("goal")),
        tasks: rows.map((row) => ({
          title: row.title,
          estimated_minutes: Number(row.minutes),
          starts_at: `${row.start}:00+07:00`,
          ends_at: `${row.end}:00+07:00`,
          effort_evidence_ref: row.evidence,
          effort_evidence_version: Number(row.evidenceVersion),
          required_skill_ids: row.skills,
        })),
        dependencies: rows.flatMap((row, task_index) =>
          row.predecessors.map((id) => ({
            task_index,
            predecessor_index: rows.findIndex((item) => item.id === id),
          })),
        ),
      },
    };
    receipt.current = request;
    setBusy(true);
    const result = await gateway.ticket(
      `/api/v1/tickets/${encodeURIComponent(ticketId)}/plans`,
      { method: "POST", ...request },
    );
    if (result.kind === "success") {
      receipt.current = null;
      setUnknown(false);
      setMessage("Đã lưu bản nháp kế hoạch. Cần xác nhận kích hoạt riêng.");
      await refresh();
    } else if (
      result.kind === "unknown" ||
      result.kind === "pending" ||
      result.kind === "unavailable"
    ) {
      setUnknown(true);
      setMessage("Chưa xác nhận bản nháp. Kiểm tra lại cùng nội dung.");
    } else {
      receipt.current = null;
      setUnknown(false);
      setMessage(`Không thể lưu kế hoạch (${result.error.code}).`);
      await refresh();
    }
    setBusy(false);
  }
  return (
    <details className="work-panel">
      <summary>Tạo phiên bản kế hoạch</summary>
      <p>Thời gian theo GMT+7. Bản mới chỉ có hiệu lực sau khi kích hoạt.</p>
      <form
        className="workforce-editor"
        onSubmit={(event) => void submit(event)}
      >
        <fieldset disabled={busy || unknown}>
          <label>
            Quy trình đã công bố (tùy chọn)
            <select
              aria-label="Quy trình đã công bố"
              value={workflow}
              onChange={(event) => {
                const id = event.target.value;
                setWorkflow(id);
                const selected = workflows.find((item) => item.id === id);
                if (!selected) return;
                const ids = selected.content.steps.map(() =>
                  crypto.randomUUID(),
                );
                setRows(
                  selected.content.steps.map((step, index) => ({
                    id: ids[index],
                    title: step.title,
                    minutes: String(step.estimated_minutes),
                    evidence: step.effort_evidence_ref,
                    evidenceVersion: String(step.effort_evidence_version),
                    skills: step.required_skill_ids,
                    start: "",
                    end: "",
                    predecessors:
                      selected.content.dependencies
                        ?.filter((edge) => edge.task_index === index)
                        .map((edge) => ids[edge.predecessor_index]) ?? [],
                  })),
                );
              }}
            >
              <option value="">Kế hoạch thủ công</option>
              {workflows.map((item) => (
                <option key={item.id} value={item.id}>
                  {item.content.title} · v{item.version}
                </option>
              ))}
            </select>
          </label>
          {workflow && (
            <p>
              Bản kế hoạch phải giữ nguyên các bước, ước tính, kỹ năng và phụ
              thuộc của phiên bản quy trình. Server kiểm tra lại trước khi lưu.
            </p>
          )}
          <label>
            Kế hoạch
            <select name="plan">
              <option value="">Kế hoạch mới</option>
              {Array.from(
                new Map(plans.map((plan) => [plan.id, plan])).values(),
              ).map((plan) => (
                <option key={plan.id} value={plan.id}>
                  {plan.goal}
                </option>
              ))}
            </select>
          </label>
          <label>
            Mục tiêu
            <textarea name="goal" required maxLength={4000} />
          </label>
          {rows.map((row, index) => (
            <fieldset key={row.id}>
              <legend>Công việc {index + 1}</legend>
              <label>
                Tên công việc
                <input
                  required
                  maxLength={180}
                  value={row.title}
                  onChange={(event) =>
                    update(row.id, { title: event.target.value })
                  }
                />
              </label>
              <label>
                Ước tính phút
                <input
                  type="number"
                  required
                  min={1}
                  value={row.minutes}
                  onChange={(event) =>
                    update(row.id, { minutes: event.target.value })
                  }
                />
              </label>
              <label>
                Bắt đầu công việc
                <input
                  type="datetime-local"
                  required
                  value={row.start}
                  onChange={(event) =>
                    update(row.id, { start: event.target.value })
                  }
                />
              </label>
              <label>
                Kết thúc công việc
                <input
                  type="datetime-local"
                  required
                  value={row.end}
                  onChange={(event) =>
                    update(row.id, { end: event.target.value })
                  }
                />
              </label>
              <label>
                Nguồn ước tính
                <input
                  required
                  maxLength={120}
                  value={row.evidence}
                  onChange={(event) =>
                    update(row.id, { evidence: event.target.value })
                  }
                />
              </label>
              <label>
                Phiên bản nguồn ước tính
                <input
                  type="number"
                  required
                  min={1}
                  value={row.evidenceVersion}
                  onChange={(event) =>
                    update(row.id, { evidenceVersion: event.target.value })
                  }
                />
              </label>
              <label>
                Kỹ năng yêu cầu
                <select
                  multiple
                  value={row.skills}
                  onChange={(event) =>
                    update(row.id, {
                      skills: Array.from(
                        event.target.selectedOptions,
                        (option) => option.value,
                      ),
                    })
                  }
                >
                  {catalog.map((skill) => (
                    <option key={skill.id} value={skill.id}>
                      {skill.name}
                    </option>
                  ))}
                </select>
              </label>
              <label>
                Công việc tiên quyết
                <select
                  multiple
                  value={row.predecessors}
                  onChange={(event) =>
                    update(row.id, {
                      predecessors: Array.from(
                        event.target.selectedOptions,
                        (option) => option.value,
                      ),
                    })
                  }
                >
                  {rows
                    .filter((other) => other.id !== row.id)
                    .map((other) => (
                      <option key={other.id} value={other.id}>
                        {other.title || "Chưa đặt tên"}
                      </option>
                    ))}
                </select>
              </label>
              {rows.length > 1 && (
                <Button
                  type="button"
                  onClick={() =>
                    setRows((current) =>
                      current
                        .filter((item) => item.id !== row.id)
                        .map((item) => ({
                          ...item,
                          predecessors: item.predecessors.filter(
                            (id) => id !== row.id,
                          ),
                        })),
                    )
                  }
                >
                  Bỏ công việc {index + 1}
                </Button>
              )}
            </fieldset>
          ))}
          <Button
            type="button"
            disabled={rows.length >= 50}
            onClick={() => setRows((current) => [...current, blank()])}
          >
            Thêm công việc
          </Button>
        </fieldset>
        <Button type="submit" disabled={busy}>
          {unknown ? "Kiểm tra lại bản nháp" : "Lưu bản nháp kế hoạch"}
        </Button>
      </form>
      <p role="status">{message}</p>
    </details>
  );
}
