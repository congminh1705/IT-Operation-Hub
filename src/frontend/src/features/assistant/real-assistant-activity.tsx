"use client";
import { runPanels, statusLabel, ticketLabel } from "./surface-catalog";
import { HostSurface } from "../assistant/assistant-surface";
import { Icon } from "@/components/layout/icon";
import Link from "next/link";
import { useState } from "react";
import { Button } from "@/components/ui/button";
import type { UserView } from "@/lib/api/types";
import type {
  WorkspaceActivity,
  RunView,
  WorkspaceRunDetail,
  ManagementFormView,
} from "@/lib/api/contract.generated";
import { usePrivateTransport, usePrivateRead } from "./real-private-read";
import { RealRecordChoices } from "./real-record-choices";
import {
  AutomationReadFeedback,
  AutomationPaging,
  automationTone,
} from "@/features/automation/real-automation-shared";

const events: Record<string, string> = {
  "load.changed": "Tải công việc thay đổi",
  "task.assignment_automated": "Phân công tự động",
  "ticket.sla_risk": "Nguy cơ trễ SLA",
  "ticket.priority_changed": "Thay đổi mức ưu tiên",
  "ticket.risk_changed": "Rủi ro yêu cầu thay đổi",
  "availability.changed": "Lịch làm việc thay đổi",
  "membership.changed": "Thành viên nhóm thay đổi",
  "skills.changed": "Kỹ năng thay đổi",
  "automation.re_evaluation_requested": "Đánh giá lại công việc",
  "task.assigned": "Đã giao công việc",
  "task.assignment_lock_changed": "Thay đổi khóa phân công",
  "task.progressed": "Cập nhật tiến độ",
  "task.completed": "Hoàn tất công việc",
  "task.blocked": "Công việc bị chặn",
};
const states: Record<string, string> = {
  Processed: "Đã xử lý",
  Failed: "Thất bại",
  Queued: "Chờ xử lý",
  Claimed: "Đang xử lý",
  RetryScheduled: "Chờ thử lại",
};
const runTime = new Intl.DateTimeFormat("vi-VN", {
  timeZone: "Asia/Ho_Chi_Minh",
  hour: "2-digit",
  minute: "2-digit",
  day: "2-digit",
  month: "2-digit",
  year: "numeric",
});

function RunSummary({
  item,
  expanded,
  toggle,
}: {
  item: RunView;
  expanded: boolean;
  toggle: () => void;
}) {
  const labels: Record<string, string> = {
    "task.assignment_automated": "phân công đã lưu",
    "automation.exception_review_requested": "yêu cầu xem xét",
    "automation.deadline_reminder_requested": "yêu cầu nhắc hạn",
  };
  const counts = new Map<string, number>();
  for (const action of item.actions) {
    const label = labels[action.type] ?? "thao tác khác";
    counts.set(label, (counts.get(label) ?? 0) + 1);
  }
  const more = item.action_count - item.actions.length;
  const id = item.id.slice(0, 8);
  return (
    <button
      type="button"
      className="run-toggle"
      aria-expanded={expanded}
      aria-label={`Xem lượt chạy ${id}`}
      aria-describedby={`run-${item.id}`}
      onClick={toggle}
    >
      <span id={`run-${item.id}`} className="run-info">
        <span className="run-name">
          {events[item.event_type] ?? "Cập nhật công việc"}
        </span>
        <span className="run-meta">
          <time dateTime={item.occurred_at}>
            {runTime.format(new Date(item.occurred_at))}
          </time>{" "}
          · #{id}
        </span>
        <span className="run-state" data-tone={automationTone(item.status)}>
          {states[item.status] ?? item.status}
        </span>
        {item.action_count > 0 && (
          <span className="run-results">
            {[...counts].map(([label, n]) => (
              <span key={label}>
                {n} {label}
              </span>
            ))}
            {more > 0 && <span>+{more} thao tác khác</span>}
          </span>
        )}
      </span>
      <svg
        width="18"
        height="18"
        viewBox="0 0 20 20"
        fill="none"
        stroke="currentColor"
        strokeWidth="1.8"
        aria-hidden="true"
      >
        <path d="m5 8 5 5 5-5" />
      </svg>
    </button>
  );
}

export function RealAssistantActivity({ user }: { user: UserView }) {
  const manager = user.role === "ADMIN" || user.role === "IT_MANAGER";
  const [page, setPage] = useState(1);
  const [run, setRun] = useState("");
  const [ticket, setTicket] = useState("");
  const result = usePrivateRead<WorkspaceActivity>(
    user,
    `/api/v1/assistant/workspace/activity?page=${page}&page_size=10${user.role === "REQUESTER" && ticket ? `&ticket_id=${encodeURIComponent(ticket)}` : ""}`,
  );
  if (result.state.status === "success" || result.state.status === "empty") {
    const data = result.state.data;
    if (
      "ticket" in data !== (user.role === "REQUESTER") ||
      "tasks" in data !== (user.role !== "REQUESTER") ||
      "runs" in data !== manager ||
      "approvals" in data !== manager
    )
      return (
        <p role="alert">Không thể hiển thị hoạt động trong phạm vi hiện tại.</p>
      );
  }
  return (
    <section
      className="assistant-activity-pane"
      id="assistant-activity-pane"
      aria-label="Hoạt động điều phối độc lập"
    >
      <header className="automation-panel ai-status">
        <div className="activity-heading">
          <h2>
            <Icon name="clock" />
            {manager ? "Điều phối tự động" : "Cập nhật tự động"}
          </h2>
          <button
            type="button"
            aria-label="Làm mới hoạt động"
            title="Làm mới hoạt động"
            disabled={result.state.status === "pending"}
            onClick={() => void result.refresh()}
          >
            <svg
              width="19"
              height="19"
              viewBox="0 0 24 24"
              fill="none"
              stroke="currentColor"
              strokeWidth="1.8"
              strokeLinecap="round"
              strokeLinejoin="round"
              aria-hidden="true"
            >
              <path d="M20 10a8.3 8.3 0 1 0-.9 6M20 4v6h-6" />
            </svg>
          </button>
        </div>
        <p>
          {manager
            ? "Theo chính sách đã bật · Cập nhật mỗi 30 giây"
            : "Theo dõi tiến độ trong phạm vi bạn được phép xem."}
        </p>
        {(result.state.status === "success" ||
          result.state.status === "empty") &&
          ("approvals" in result.state.data ? (
            <Link
              href="/approvals"
              className="automation-status ai-exception-count"
              data-tone={result.state.data.approvals.total ? "waiting" : "done"}
            >
              <Icon
                name={
                  result.state.data.approvals.total ? "bell" : "check-circle"
                }
              />
              <span>
                {result.state.data.approvals.total
                  ? result.state.data.approvals.total +
                    " ngoại lệ trong phạm vi"
                  : "Không có ngoại lệ trong phạm vi"}
              </span>
              <Icon name="arrow-right" />
            </Link>
          ) : (
            <span className="automation-status">
              Chỉ hiển thị việc đúng quyền
            </span>
          ))}
      </header>
      <AutomationReadFeedback
        status={result.state.status}
        refresh={result.refresh}
      />
      {user.role === "REQUESTER" && (
        <form
          onSubmit={(event) => {
            event.preventDefault();
            const selected = new FormData(event.currentTarget).get(
              "progress_ticket",
            );
            setTicket(typeof selected === "string" ? selected : "");
          }}
        >
          <RealRecordChoices
            user={user}
            path="/api/v1/tickets"
            name="progress_ticket"
            label="Yêu cầu cần theo dõi"
          />
          <Button type="submit">Xem tiến độ yêu cầu</Button>
        </form>
      )}
      {(result.state.status === "success" ||
        result.state.status === "empty") && (
        <div className="automation">
          {"ticket" in result.state.data ? (
            <section className="automation-panel">
              <h3>Tiến độ yêu cầu</h3>
              <p>
                {result.state.data.ticket
                  ? ticketLabel(result.state.data.ticket.status)
                  : "Chọn yêu cầu trong danh sách để xem tiến độ theo quyền của bạn."}
              </p>
              <Link href="/tickets?scope=mine">Yêu cầu của tôi</Link>
            </section>
          ) : (
            <>
              <section
                hidden={
                  "runs" in result.state.data &&
                  result.state.data.tasks.total === 0
                }
                className="automation-panel ai-task-list"
              >
                <h3>Công việc được phép</h3>
                {result.state.data.tasks.items.length === 0 && (
                  <p>Chưa có công việc trên trang này.</p>
                )}
                <ul>
                  {result.state.data.tasks.items.map((t) => (
                    <li key={t.id}>
                      <Link href="/work?scope=mine">
                        {t.title} · {statusLabel(t.status)}
                      </Link>
                    </li>
                  ))}
                </ul>
                <AutomationPaging
                  page={page}
                  total={result.state.data.tasks.total}
                  size={10}
                  onChange={setPage}
                />
              </section>
              {"runs" in result.state.data && (
                <>
                  <section className="automation-panel ai-run-list">
                    <h3>
                      Lượt chạy nền <span>{result.state.data.runs.total}</span>
                    </h3>
                    {result.state.data.runs.items.length === 0 && (
                      <p>Chưa có lượt chạy trên trang này.</p>
                    )}
                    <ul>
                      {result.state.data.runs.items.map((r) => (
                        <li key={r.id}>
                          <RunSummary
                            item={r}
                            expanded={run === r.id}
                            toggle={() => setRun(run === r.id ? "" : r.id)}
                          />
                          {run === r.id && <RunDetail user={user} id={run} />}
                        </li>
                      ))}
                    </ul>
                    <p className="run-hint">
                      “Đã xử lý” chỉ xác nhận sự kiện đã được xử lý. Mở từng
                      lượt để kiểm tra kết quả ghi nghiệp vụ.
                    </p>
                    <AutomationPaging
                      page={page}
                      total={result.state.data.runs.total}
                      size={10}
                      onChange={setPage}
                    />
                  </section>
                  <section
                    hidden={result.state.data.approvals.total === 0}
                    className="automation-panel ai-exceptions"
                  >
                    <h3>Ngoại lệ cần đối chiếu</h3>
                    {result.state.data.approvals.items.length === 0 && (
                      <p>Chưa có ngoại lệ trên trang này.</p>
                    )}
                    <ul>
                      {result.state.data.approvals.items.map((a) => (
                        <li key={a.id}>
                          <strong>{a.impact}</strong>
                          <p>{proposalReason(a.reason)}</p>
                          <Link href={`/approvals?id=${a.id}`}>
                            {statusLabel(a.decision_status)} ·{" "}
                            {executionLabel(a.execution_status)} ·{" "}
                            {a.id.slice(0, 8)}
                          </Link>
                        </li>
                      ))}
                    </ul>
                    <AutomationPaging
                      page={page}
                      total={result.state.data.approvals.total}
                      size={10}
                      onChange={setPage}
                    />
                  </section>
                </>
              )}
            </>
          )}
        </div>
      )}
      {manager && (
        <Link className="ui-button" href="/automation/activity">
          <Icon name="history" />
          Xem lịch sử hoạt động
        </Link>
      )}
    </section>
  );
}
function RunDetail({ user, id }: { user: UserView; id: string }) {
  const result = usePrivateRead<WorkspaceRunDetail>(
    user,
    `/api/v1/assistant/workspace/runs/${id}`,
  );
  return (
    <HostSurface kind="Run">
      <section className="run-detail">
        <h3>Chi tiết thực thi</h3>
        <AutomationReadFeedback
          status={result.state.status}
          refresh={result.refresh}
        />
        {(result.state.status === "success" ||
          result.state.status === "empty") && (
          <RunPanels user={user} id={id} data={result.state.data} />
        )}
      </section>
    </HostSurface>
  );
}
const formRoutes: Record<string, string> = {
  "ticket.assign": "/tickets?scope=work",
  "task.assign": "/work?scope=work",
  "task.lock": "/work?scope=work",
  "approval.decide": "/approvals",
  "asset.create": "/assets?scope=work",
  "asset.edit": "/assets?scope=work",
  "asset.assignment": "/assets?scope=work",
  "asset.return": "/assets?scope=work",
  "asset.transition": "/assets?scope=work",
  "admin.user_create": "/admin/users/new",
  "admin.user_update": "/admin/users",
  "admin.user_handover": "/admin/users",
  "policy.edit": "/automation/policies",
  "workforce.absence": "/workforce",
  "knowledge.secure_form": "/knowledge",
  "task.assignment_compensation": "/work?scope=work",
};
export function RealManagementForms({ user }: { user: UserView }) {
  const privateGateway = usePrivateTransport();
  const [intent, setIntent] = useState("ticket.assign");
  const [view, setView] = useState<ManagementFormView | null>(null);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  if (user.role !== "ADMIN" && user.role !== "IT_MANAGER") return null;
  async function resolve() {
    if (busy) return;
    setBusy(true);
    setView(null);
    const result = await privateGateway.ticket<ManagementFormView>(
      "/api/v1/assistant/management-forms",
      { method: "POST", key: crypto.randomUUID(), body: { intent } },
    );
    setBusy(false);
    if (
      result.kind === "success" &&
      result.data.form_key === intent &&
      formRoutes[result.data.form_key]
    ) {
      setView(result.data);
      setMessage("");
    } else
      setMessage(
        "Không mở được biểu mẫu theo quyền hiện tại. Không có thao tác nghiệp vụ nào được ghi.",
      );
  }
  return (
    <HostSurface kind="Management">
      <section className="ai-form-access" aria-label="Biểu mẫu quản lý an toàn">
        <h3>Biểu mẫu quản lý</h3>
        <p>
          Chỉ tên thao tác được gửi để kiểm tra quyền. Hãy nhập thông tin tài
          khoản, mật khẩu và dữ liệu quản trị ở màn hình bảo mật.
        </p>
        <div className="ai-form-controls">
          <select
            aria-label="Biểu mẫu"
            value={intent}
            disabled={busy}
            onChange={(e) => {
              setIntent(e.target.value);
              setMessage("");
              setView(null);
            }}
          >
            {Object.keys(formRoutes)
              .filter((k) => user.role === "ADMIN" || !k.startsWith("admin."))
              .map((k) => (
                <option key={k} value={k}>
                  {
                    (
                      {
                        "ticket.assign": "Phân công ticket",
                        "task.assign": "Phân công công việc",
                        "task.lock": "Khóa phân công",
                        "approval.decide": "Duyệt ngoại lệ",
                        "asset.create": "Thêm tài sản",
                        "asset.edit": "Sửa tài sản",
                        "asset.assignment": "Cấp phát tài sản",
                        "asset.return": "Thu hồi tài sản",
                        "asset.transition": "Đổi trạng thái tài sản",
                        "admin.user_create": "Tạo người dùng",
                        "admin.user_update": "Quản lý người dùng",
                        "admin.user_handover": "Bàn giao quyền truy cập",
                        "policy.edit": "Chính sách tự động hóa",
                        "workforce.absence": "Ghi nhận vắng mặt",
                        "knowledge.secure_form": "Biên tập tri thức",
                        "task.assignment_compensation": "Đối chiếu phân công",
                      } as Record<string, string>
                    )[k]
                  }
                </option>
              ))}
          </select>
          <Button disabled={busy} onClick={() => void resolve()}>
            <Icon name="lock" /> Kiểm tra quyền mở biểu mẫu
          </Button>
        </div>
        <p role="status">{message}</p>
        {view && (
          <>
            <p>
              {view.render_mode === "UNSUPPORTED_HANDOFF"
                ? "Thao tác này chưa có handoff trực tiếp; mở chức năng gốc để đối chiếu thủ công."
                : view.render_mode === "SECURE_HANDOFF"
                  ? "Tiếp tục ở màn bảo mật; không nhập dữ liệu quản trị vào chat."
                  : "Tiếp tục ở biểu mẫu nghiệp vụ; vẫn cần xác nhận tại đó."}
            </p>
            <Link href={formRoutes[view.form_key]}>Mở chức năng gốc</Link>
          </>
        )}
      </section>
    </HostSurface>
  );
}

function executionLabel(value: string) {
  return value === "Pending" ? "Chờ thực thi" : statusLabel(value);
}
function proposalReason(value: string) {
  switch (value) {
    case "capacity":
      return "Điều chỉnh công suất";
    case "schedule":
      return "Điều chỉnh lịch làm việc";
    case "assignment":
      return "Thay đổi phân công";
    case "commitment":
      return "Điều chỉnh cam kết";
    default:
      return "Cần đối chiếu trong phiếu duyệt";
  }
}
function RunPanels({
  user,
  id,
  data,
}: {
  user: UserView;
  id: string;
  data: WorkspaceRunDetail;
}) {
  const panels = user.active ? runPanels(data, user.role, id) : [];
  if (!panels.length)
    return (
      <p role="status">Không thể xác minh kế hoạch trong phạm vi hiện tại.</p>
    );
  const completed = data.steps.filter(
    (step) => step.state === "COMMITTED",
  ).length;
  const current = data.steps.find((step) => step.state === "CURRENT");
  const titles = {
    trigger: "Kích hoạt",
    evaluation: "Đánh giá",
    proposal: "Đề xuất",
    decision: "Quyết định",
    effect: "Ghi nghiệp vụ",
    monitor: "Theo dõi",
  };
  const records = new Map(data.exceptions.map((item) => [item.id, item]));
  return (
    <div className="run-panels">
      {panels.map(([key, kind]) => {
        if (kind === "Plan")
          return (
            <section key={key} data-panel={kind}>
              <h4>Kế hoạch điều phối</h4>
              <p>
                Sự kiện lúc {runTime.format(new Date(data.run.occurred_at))}
              </p>
              {data.steps.length > 0 && (
                <>
                  <progress
                    aria-label="Số bước đã ghi nhận"
                    max={data.steps.length}
                    value={completed}
                  />
                  <p>
                    Đã ghi nhận {completed}/{data.steps.length} bước
                  </p>
                </>
              )}
              {current && (
                <p>
                  Đang ở bước <strong>{titles[current.key]}</strong>
                </p>
              )}
              <ol
                className="automation-stepper"
                aria-label="Các bước điều phối"
              >
                {data.steps.map((step) => (
                  <li
                    key={step.key}
                    data-stage={
                      {
                        COMMITTED: "committed",
                        CURRENT: "queued",
                        FUTURE: "future",
                        FAILED: "failed",
                        UNKNOWN: "approved",
                        NOT_APPLIED: "skipped",
                      }[step.state]
                    }
                  >
                    <strong>{titles[step.key]} </strong>
                    <p>
                      {
                        {
                          COMMITTED: "Đã ghi nhận",
                          CURRENT: "Bước hiện tại",
                          FUTURE: "Chưa đến bước",
                          FAILED: "Không thành công",
                          UNKNOWN: "Chưa xác nhận kết quả",
                          NOT_APPLIED: "Không áp dụng",
                        }[step.state]
                      }
                    </p>
                  </li>
                ))}
              </ol>
            </section>
          );
        const item = records.get(key.slice(key.indexOf("-") + 1));
        if (!item) return null;
        if (kind === "Candidate")
          return (
            <section key={key} data-panel={kind}>
              <h4>Ứng viên đề xuất · {item.id.slice(0, 8)}</h4>
              <p>
                {item.before_assignee_name ?? "Chưa xác định"} →{" "}
                <strong>{item.after_assignee_name ?? "Chưa xác định"}</strong>
              </p>
              {item.after_team_name && <p>Nhóm · {item.after_team_name}</p>}
              <p>
                {proposalReason(item.reason)} · {item.after.minutes} phút đề
                xuất
              </p>
              <p>
                {item.proposed_slots.length
                  ? item.proposed_slots.length + " khung giờ đề xuất"
                  : "Chưa có khung giờ đề xuất"}
              </p>
              {item.visible_open_tasks != null &&
              item.visible_remaining_minutes != null ? (
                <>
                  <dl>
                    <dt>Công việc đang mở</dt>
                    <dd>{item.visible_open_tasks}</dd>
                    <dt>Thời lượng còn lại</dt>
                    <dd>{item.visible_remaining_minutes} phút</dd>
                  </dl>
                  <small>
                    Chỉ tính kế hoạch đang hiệu lực trong phạm vi bạn được xem.
                    Cần kiểm tra lịch trước khi phân công.
                  </small>
                </>
              ) : (
                <small>Chưa có dữ liệu về tải hiện tại của ứng viên.</small>
              )}
            </section>
          );
        return (
          <section key={key} data-panel={kind}>
            <h4>Đề xuất ngoại lệ · {item.id.slice(0, 8)}</h4>
            <p>{proposalReason(item.reason)}</p>
            <dl>
              <dt>Nhóm hiện tại</dt>
              <dd>{item.before_team_name ?? "Chưa xác định"}</dd>
              <dt>Nhóm đề xuất</dt>
              <dd>{item.after_team_name ?? "Chưa xác định"}</dd>
              <dt>Thời lượng</dt>
              <dd>
                {item.before.minutes} → {item.after.minutes} phút
              </dd>
            </dl>
            <Link href={"/tickets/" + encodeURIComponent(item.ticket_id)}>
              Xem yêu cầu liên quan
            </Link>
            <p>Tác động · {item.impact}</p>
            {item.proposed_slots.length > 0 && (
              <details>
                <summary>
                  Khung giờ đề xuất ({item.proposed_slots.length}) · GMT+7
                </summary>
                <ul>
                  {item.proposed_slots.map((slot, i) => (
                    <li key={i}>
                      {[slot.starts_at, slot.ends_at]
                        .map((at) =>
                          new Date(at).toLocaleString("vi-VN", {
                            timeZone: "Asia/Ho_Chi_Minh",
                          }),
                        )
                        .join(" – ")}
                    </li>
                  ))}
                </ul>
              </details>
            )}
            <p>
              Quyết định · {statusLabel(item.decision_status)} · Thực thi ·{" "}
              {executionLabel(item.execution_status)}
            </p>
            <Link href={"/approvals?id=" + encodeURIComponent(item.id)}>
              Đối chiếu ngoại lệ {item.id.slice(0, 8)}
            </Link>
          </section>
        );
      })}
    </div>
  );
}
