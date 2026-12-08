"use client";

import Link from "next/link";
import { useState } from "react";
import type { RunView, RunViewPage } from "@/lib/api/contract.generated";
import type { UserView } from "@/lib/api/types";
import {
  AutomationCommandFooter,
  AutomationPaging,
  AutomationReadFeedback,
  useAutomationCommand,
  useAutomationRead,
  automationTone,
} from "./real-automation-shared";
import "./automation.css";

function Recovery({
  run,
  refresh,
}: {
  run: RunView;
  refresh: () => Promise<void>;
}) {
  const command = useAutomationCommand();
  const [base] = useState(run);
  return (
    <form
      className="automation-form"
      onSubmit={(event) => {
        event.preventDefault();
        const fields = new FormData(event.currentTarget);
        void command.submit(
          {
            path: `/api/v1/automation/runs/${base.id}/retry`,
            method: "POST",
            body: { expectedVersion: base.version, mode: fields.get("mode") },
          },
          refresh,
        );
      }}
    >
      <fieldset disabled={command.locked}>
        <p>
          Phục hồi run phiên bản {base.version}; server kiểm tra quyền, phiên
          bản nguồn và ý định đã thành công trước khi tiếp nhận.
        </p>
        <label>
          Cách phục hồi
          <select aria-label="Cách phục hồi" name="mode">
            <option value="RETRY">Thử lại nguồn hiện tại</option>
            <option value="RE_EVALUATE">Đánh giá lại nguồn đã đổi</option>
          </select>
        </label>
      </fieldset>
      <AutomationCommandFooter command={command} label="Xem trước phục hồi" />
    </form>
  );
}
export function RealAutomationRuns({ user }: { user: UserView }) {
  const [page, setPage] = useState(1);
  const { state, refresh } = useAutomationRead<RunViewPage>(
    user,
    `/api/v1/automation/runs?page=${page}`,
  );
  return (
    <div className="automation">
      <section className="automation-notice">
        <strong>Hoạt động điều phối độc lập</strong>
        <p>
          Màn hình chỉ đọc trạng thái đã lưu. Việc mở màn hình hoặc polling
          không tạo lệnh điều phối.
        </p>
      </section>
      <AutomationReadFeedback status={state.status} refresh={refresh} />
      {state.status === "success" && (
        <>
          {!state.data.items.length && (
            <p>Chưa có hoạt động trong phạm vi của bạn.</p>
          )}
          {state.data.items.map((run) => (
            <section
              key={run.id}
              className="automation-panel"
              aria-label="Lần điều phối"
            >
              <h2>{run.event_type}</h2>
              <p>
                Trạng thái:{" "}
                <strong
                  className="automation-status"
                  data-tone={automationTone(run.status)}
                >
                  {run.status}
                </strong>{" "}
                · phiên bản {run.version}
              </p>
              <p>
                Sự kiện {run.event_id} ·{" "}
                {new Date(run.occurred_at).toLocaleString("vi-VN", {
                  timeZone: "Asia/Ho_Chi_Minh",
                })}{" "}
                (GMT+7)
              </p>
              {run.error_code && <p role="alert">Lỗi: {run.error_code}</p>}
              <p>
                Chi phí:{" "}
                {run.usage_cost_usd == null
                  ? "Chưa có dữ liệu đối chiếu cho run này"
                  : `${run.usage_cost_usd} USD`}
              </p>
              <details>
                <summary>Phiên bản nguồn</summary>
                <ul>
                  {Object.entries(run.source_versions).map(([id, version]) => (
                    <li key={id}>
                      {id} · v{version}
                    </li>
                  ))}
                </ul>
              </details>
              <h3>Tác động đã ghi nhận ({run.action_count})</h3>
              {!run.actions.length && <p>Chưa có tác động được ghi nhận.</p>}
              <ol className="automation-steps">
                {run.actions.map((action) => (
                  <li key={action.id}>
                    <strong>
                      {action.type} · {action.execution_status}
                    </strong>
                    <p>Đối tượng: {action.target_id}</p>
                    {action.policy_id && (
                      <p>
                        Chính sách {action.policy_id} v{action.policy_version} ·
                        Người cấp: {action.grantor_id}
                      </p>
                    )}
                    {action.error_code && (
                      <p role="alert">{action.error_code}</p>
                    )}
                  </li>
                ))}
              </ol>
              {run.action_count > run.actions.length && (
                <p>
                  Đang hiển thị {run.actions.length} / {run.action_count} tác
                  động.
                </p>
              )}
              <ul>
                {run.approvals.map((approval) => (
                  <li key={approval.id}>
                    <Link href={`/approvals?id=${approval.id}`}>
                      Xem đề xuất ngoại lệ
                    </Link>{" "}
                    · Quyết định {approval.decision_status} · Thực thi{" "}
                    {approval.execution_status}
                  </li>
                ))}
              </ul>
              {run.status === "Failed" && (
                <Recovery key={run.id} run={run} refresh={refresh} />
              )}
            </section>
          ))}
          <AutomationPaging
            page={page}
            total={state.data.total}
            size={state.data.page_size}
            onChange={setPage}
          />
        </>
      )}
    </div>
  );
}
