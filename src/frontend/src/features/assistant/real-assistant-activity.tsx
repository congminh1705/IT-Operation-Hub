"use client";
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
import {
  AutomationReadFeedback,
  AutomationPaging,
  automationTone,
} from "@/features/automation/real-automation-shared";

export function RealAssistantActivity({ user }: { user: UserView }) {
  const [page, setPage] = useState(1);
  const [run, setRun] = useState("");
  const result = usePrivateRead<WorkspaceActivity>(
    user,
    `/api/v1/assistant/workspace/activity?page=${page}&page_size=10`,
  );
  return (
    <section
      className="assistant-activity-pane"
      id="assistant-activity-pane"
      aria-label="Hoạt động điều phối độc lập"
    >
      <h2>Hoạt động điều phối</h2>
      <p>
        Đọc trạng thái nghiệp vụ theo quyền hiện tại; đóng hoặc xóa chat không
        dừng automation.
      </p>
      <AutomationReadFeedback
        status={result.state.status}
        refresh={result.refresh}
      />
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
              <section className="automation-panel">
                <h3>Công việc được phép</h3>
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
                  <section className="automation-panel">
                    <h3>Lượt chạy nền</h3>
                    <ul>
                      {result.state.data.runs.items.map((r) => (
                        <li key={r.id}>
                          <Button
                            variant="secondary"
                            onClick={() => setRun(r.id)}
                          >
                            Xem lượt chạy {r.id.slice(0, 8)}
                          </Button>
                          <span
                            className="automation-status"
                            data-tone={automationTone(r.status)}
                          >
                            {r.status}
                          </span>
                        </li>
                      ))}
                    </ul>
                    <p>
                      Processed là đã xử lý sự kiện; chỉ effect đã commit mới
                      được nhận là thay đổi nghiệp vụ.
                    </p>
                    <AutomationPaging
                      page={page}
                      total={result.state.data.runs.total}
                      size={10}
                      onChange={setPage}
                    />
                  </section>
                  <section className="automation-panel">
                    <h3>Ngoại lệ cần đối chiếu</h3>
                    <ul>
                      {result.state.data.approvals.items.map((a) => (
                        <li key={a.id}>
                          <Link href={`/approvals?id=${a.id}`}>
                            {a.decision_status} ? {a.execution_status} ·{" "}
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
      {run && <RunDetail key={run} user={user} id={run} />}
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
      <h3>Chi tiết thực thi</h3>
      <AutomationReadFeedback
        status={result.state.status}
        refresh={result.refresh}
      />
      {(result.state.status === "success" ||
        result.state.status === "empty") && (
        <>
          <ol>
            {result.state.data.steps.map((step) => (
              <li key={step.key}>
                {step.key} · {step.state}
              </li>
            ))}
          </ol>
          <ul>
            {result.state.data.exceptions.map((item) => (
              <li key={item.id}>
                <Link href={`/approvals?id=${item.id}`}>
                  Đối chiếu ngoại lệ {item.id.slice(0, 8)}
                </Link>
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
