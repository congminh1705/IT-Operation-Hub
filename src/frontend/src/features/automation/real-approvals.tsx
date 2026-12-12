"use client";

import { Distribution } from "@/components/layout/distribution";
import { useState } from "react";
import { Button } from "@/components/ui/button";
import type {
  ApprovalPage,
  ApprovalView,
  Impact,
} from "@/lib/api/contract.generated";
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

function Snapshot({
  title,
  impact,
  person,
  team,
}: {
  title: string;
  impact: Impact;
  person?: string | null;
  team?: string | null;
}) {
  return (
    <section>
      <h3>{title}</h3>
      <dl>
        <dt>Người thực hiện</dt>
        <dd>{person ?? impact.assignee_id ?? "Chưa phân công"}</dd>
        <dt>Nhóm phụ trách</dt>
        <dd>{team ?? impact.team_id}</dd>
        <dt>Khối lượng</dt>
        <dd>{impact.minutes} phút</dd>
      </dl>
    </section>
  );
}
function Decision({
  approval,
  refresh,
}: {
  approval: ApprovalView;
  refresh: () => Promise<void>;
}) {
  const command = useAutomationCommand();
  const [base, setBase] = useState(approval);
  return (
    <form
      className="automation-form"
      onSubmit={(event) => {
        event.preventDefault();
        const fields = new FormData(event.currentTarget);
        void command.submit(
          {
            path: `/api/v1/approvals/${base.id}/decisions`,
            method: "POST",
            body: {
              expectedVersion: base.version,
              decision: fields.get("decision"),
              reason: fields.get("reason"),
              snapshot_versions: base.snapshot_versions,
            },
          },
          refresh,
        );
      }}
    >
      <fieldset disabled={command.locked}>
        <p>
          Quyết định áp dụng cho snapshot phiên bản {base.version} hiển thị phía
          trên. Quyền, lịch và dữ liệu nguồn được kiểm tra lại khi xác nhận.
        </p>
        <label>
          Quyết định
          <select aria-label="Quyết định" name="decision">
            <option value="APPROVE">Phê duyệt</option>
            <option value="REJECT">Từ chối</option>
          </select>
        </label>
        <label>
          Lý do quyết định
          <textarea name="reason" required minLength={10} maxLength={500} />
        </label>
      </fieldset>
      {!command.locked && (
        <Button type="button" onClick={() => setBase(approval)}>
          Đọc lại snapshot hiện tại
        </Button>
      )}
      <AutomationCommandFooter command={command} label="Xem trước quyết định" />
    </form>
  );
}
export function RealApprovals({
  user,
  selected,
}: {
  user: UserView;
  selected?: string;
}) {
  const [page, setPage] = useState(1);
  const detail =
    selected && /^[\da-f]{8}(?:-[\da-f]{4}){3}-[\da-f]{12}$/i.test(selected)
      ? selected
      : undefined;
  const query = useAutomationRead<ApprovalPage | ApprovalView>(
    user,
    detail ? `/api/v1/approvals/${detail}` : `/api/v1/approvals?page=${page}`,
  );
  const data = query.state.status === "success" ? query.state.data : undefined;
  const items = data ? ("items" in data ? data.items : [data]) : [];
  return (
    <div className="automation">
      <section className="automation-notice">
        <strong>Phê duyệt và thực thi là hai kết quả riêng</strong>
        <p>
          Người quyết định: {user.display_name}. Chỉ trạng thái thực thi thành
          công mới xác nhận hiệu lực nghiệp vụ.
        </p>
      </section>
      <AutomationReadFeedback
        status={query.state.status}
        refresh={query.refresh}
      />
      {data && !items.length && (
        <section className="automation-panel">
          <h2>Hàng đợi phê duyệt</h2>
          <p>Không có đề xuất trong phạm vi của bạn.</p>
        </section>
      )}
      <Distribution
        title="Đề xuất"
        icon="check-circle"
        by="Quyết định"
        values={items.map((a) => a.decision_status)}
      />
      {items.map((approval) => (
        <section
          key={approval.id}
          className="automation-panel"
          aria-label="Đề xuất ngoại lệ"
        >
          <h2>{approval.impact}</h2>
          <p>Lý do đề xuất: {approval.reason}</p>
          <p>
            Quyết định:{" "}
            <strong
              className="automation-status"
              data-tone={automationTone(approval.decision_status)}
            >
              {approval.decision_status}
            </strong>{" "}
            · Thực thi:{" "}
            <strong
              className="automation-status"
              data-tone={automationTone(approval.execution_status)}
            >
              {approval.execution_status}
            </strong>
          </p>
          {approval.decision_status === "Approved" &&
            approval.execution_status !== "Succeeded" && (
              <p className="approval-lock" role="status">
                Đã phê duyệt; chưa xác nhận thực thi thành công.
              </p>
            )}
          <div className="approval-diff">
            <Snapshot
              title="Trước thay đổi"
              impact={approval.before}
              person={approval.before_assignee_name}
              team={approval.before_team_name}
            />
            <Snapshot
              title="Đề xuất thay đổi"
              impact={approval.after}
              person={approval.after_assignee_name}
              team={approval.after_team_name}
            />
          </div>
          <details>
            <summary>Nguồn và phiên bản đối chiếu</summary>
            <ul>
              {approval.sources.map((source) => (
                <li key={source.id}>
                  {source.id} · v{source.version}
                </li>
              ))}
            </ul>
            <ul>
              {Object.entries(approval.snapshot_versions).map(
                ([id, version]) => (
                  <li key={id}>
                    {id} · snapshot v{version}
                  </li>
                ),
              )}
            </ul>
          </details>
          {approval.decision_status === "Pending" && (
            <Decision
              key={approval.id}
              approval={approval}
              refresh={query.refresh}
            />
          )}
        </section>
      ))}
      {data && "items" in data && (
        <AutomationPaging
          page={page}
          total={data.total}
          size={data.page_size}
          onChange={setPage}
        />
      )}
    </div>
  );
}
