"use client";
import { Icon } from "@/components/layout/icon";
import Link from "next/link";
import { useState } from "react";
import { Button } from "@/components/ui/button";
import type { UserView } from "@/lib/api/types";
import type {
  WorkspaceActivity,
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

export function RealAssistantActivity({ user }: { user: UserView }) {
  const manager = user.role === "ADMIN" || user.role === "IT_MANAGER";
  const [page, setPage] = useState(1);
  const [run, setRun] = useState("");
  const [ticket, setTicket] = useState("");
  const result = usePrivateRead<WorkspaceActivity>(
    user,
    `/api/v1/assistant/workspace/activity?page=${page}&page_size=10${user.role === "REQUESTER" && ticket ? `&ticket_id=${encodeURIComponent(ticket)}` : ""}`,
  );
  return (
    <section
      className="assistant-activity-pane"
      id="assistant-activity-pane"
      aria-label="Hoạt động điều phối độc lập"
    >
      <header className="automation-panel ai-status">
        <h2>
          <Icon name="clock" />
          {user.role === "ADMIN" || user.role === "IT_MANAGER"
            ? "Điều phối tự động"
            : "Cập nhật tự động"}
        </h2>
        <p>
          {manager
            ? "Theo sự kiện và chính sách đã bật."
            : "Theo dõi tiến độ trong phạm vi bạn được phép xem."}
        </p>
        {manager && (
          <span className="automation-status">Tự động · theo chính sách</span>
        )}
        {(result.state.status === "success" ||
          result.state.status === "empty") &&
          ("approvals" in result.state.data ? (
            <Link
              href="/approvals"
              className="automation-status ai-exception-count"
              data-tone={result.state.data.approvals.total ? "waiting" : "done"}
            >
              {result.state.data.approvals.total
                ? result.state.data.approvals.total + " ngoại lệ trong phạm vi"
                : "Không có ngoại lệ trong phạm vi"}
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
                {result.state.data.ticket?.status ??
                  "Chọn yêu cầu trong danh sách để xem tiến độ theo quyền của bạn."}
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
                        {t.title} · {t.status}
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
                    <h3>Lượt chạy nền</h3>
                    {result.state.data.runs.items.length === 0 && (
                      <p>Chưa có lượt chạy trên trang này.</p>
                    )}
                    <ul>
                      {result.state.data.runs.items.map((r) => (
                        <li key={r.id}>
                          <Button
                            variant="secondary"
                            aria-expanded={run === r.id}
                            onClick={() => setRun(run === r.id ? "" : r.id)}
                          >
                            Xem lượt chạy {r.id.slice(0, 8)}
                          </Button>
                          <span
                            className="automation-status"
                            data-tone={automationTone(r.status)}
                          >
                            {r.status}
                          </span>
                          {run === r.id && <RunDetail user={user} id={run} />}
                        </li>
                      ))}
                    </ul>
                    <p>
                      Trạng thái Processed cho biết hệ thống đã xử lý sự kiện.
                      Mở chi tiết để kiểm tra thay đổi đã được lưu hay chưa.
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
                          <p>{a.reason}</p>
                          <Link href={`/approvals?id=${a.id}`}>
                            {a.decision_status} · {a.execution_status} ·{" "}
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
    <section className="automation-panel">
      <h3>Chi tiết thực thi · {id.slice(0, 8)}</h3>
      <AutomationReadFeedback
        status={result.state.status}
        refresh={result.refresh}
      />
      {(result.state.status === "success" ||
        result.state.status === "empty") && (
        <>
          <ol className="automation-stepper" aria-label="Các bước điều phối">
            {result.state.data.steps.map((step) => (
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
                <strong>
                  {
                    {
                      trigger: "Kích hoạt",
                      evaluation: "Đánh giá",
                      proposal: "Đề xuất",
                      decision: "Quyết định",
                      effect: "Ghi nghiệp vụ",
                      monitor: "Theo dõi",
                    }[step.key]
                  }
                </strong>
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
          <ul>
            {result.state.data.exceptions.map((item) => (
              <li key={item.id}>
                <Link href={`/approvals?id=${item.id}`}>
                  Đối chiếu ngoại lệ {item.id.slice(0, 8)}
                </Link>
                <p>
                  Quyết định: {item.decision_status} · Kết quả thực thi:{" "}
                  {item.execution_status}
                </p>
              </li>
            ))}
          </ul>
        </>
      )}
    </section>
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
    <section className="automation-panel" aria-label="Biểu mẫu quản lý an toàn">
      <h3>Biểu mẫu quản lý</h3>
      <p>
        Chỉ gửi tên thao tác để xác minh quyền mở form. Thông tin tài khoản, mật
        khẩu và trường quản trị nhập trực tiếp ở màn bảo mật.
      </p>
      <label>
        Biểu mẫu
        <select
          value={intent}
          disabled={busy}
          onChange={(e) => {
            setIntent(e.target.value);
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
      </label>
      <Button disabled={busy} onClick={() => void resolve()}>
        Kiểm tra quyền mở biểu mẫu
      </Button>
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
  );
}
