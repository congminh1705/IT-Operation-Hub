"use client";

import { Distribution } from "@/components/layout/distribution";
import { useEffect, useState, type FormEvent } from "react";
import { Button } from "@/components/ui/button";
import type {
  AutomationPolicyPage,
  AutomationPolicyView,
  PolicyScope,
  WorkflowVersionPage,
  WorkflowVersionView,
} from "@/lib/api/contract.generated";
import type { UserView } from "@/lib/api/types";
import {
  AutomationCommandFooter,
  AutomationPaging,
  AutomationReadFeedback,
  automationGateway,
  useAutomationCommand,
  useAutomationRead,
} from "./real-automation-shared";
import { RealWorkflowEditor } from "./real-workflow-editor";
import "./automation.css";

function Publish({
  version,
  refresh,
}: {
  version: WorkflowVersionView;
  refresh: () => Promise<void>;
}) {
  const command = useAutomationCommand();
  return (
    <form
      className="automation-form"
      onSubmit={(event) => {
        event.preventDefault();
        void command.submit(
          {
            path: `/api/v1/automation/workflows/versions/${version.id}/publish`,
            method: "POST",
            body: { expectedVersion: version.version },
          },
          refresh,
        );
      }}
    >
      <p>
        Công bố v{version.version}; nội dung đã công bố được giữ để đối chiếu.
      </p>
      <AutomationCommandFooter command={command} label="Xem trước công bố" />
    </form>
  );
}
function PolicyForm({
  policy,
  workflows,
  teams,
  refresh,
}: {
  policy?: AutomationPolicyView;
  workflows: WorkflowVersionView[];
  teams: { id: string; name: string }[];
  refresh: () => Promise<void>;
}) {
  const command = useAutomationCommand();
  // Freeze the version being edited; a poll must not silently advance this command's base.
  const [base, setBase] = useState(policy);
  const [scope, setScope] = useState<PolicyScope>(
    base?.scope ?? {
      team_ids: [],
      priorities: ["P3"],
      actions: ["assign"],
      assignment_limit: 0,
      reminder_limit: 0,
      reminder_interval_minutes: null,
      reminder_recipient: null,
      publish_onboarding_clarification: false,
      activate_onboarding_plan: false,
    },
  );
  const [enabled, setEnabled] = useState(base?.enabled ?? true);
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const fields = new FormData(event.currentTarget);
    void command.submit(
      {
        path: base
          ? `/api/v1/automation/policies/${base.id}`
          : "/api/v1/automation/policies",
        method: base ? "PATCH" : "POST",
        body: base
          ? { expectedVersion: base.version, enabled, scope }
          : {
              ...scope,
              workflow_version_id: fields.get("workflow"),
              starts_at: `${fields.get("start")}:00+07:00`,
              expires_at: `${fields.get("end")}:00+07:00`,
            },
      },
      refresh,
    );
  }
  return (
    <form
      className="automation-form"
      onSubmit={submit}
      aria-label={base ? "Sửa chính sách" : "Tạo chính sách"}
    >
      <fieldset disabled={command.locked}>
        {!base && (
          <>
            <label>
              Phiên bản quy trình
              <select name="workflow" aria-label="Phiên bản quy trình" required>
                <option value="">Chọn phiên bản đã công bố</option>
                {workflows
                  .filter((version) => version.published_at)
                  .map((version) => (
                    <option key={version.id} value={version.id}>
                      {version.content.title} · v{version.version}
                    </option>
                  ))}
              </select>
            </label>
            <label>
              Bắt đầu hiệu lực (GMT+7)
              <input name="start" type="datetime-local" required />
            </label>
            <label>
              Hết hiệu lực (GMT+7)
              <input name="end" type="datetime-local" required />
            </label>
          </>
        )}
        {base && (
          <>
            <p>
              Đang sửa phiên bản {base.version}; người cấp quyền:{" "}
              {base.grantor_id}. Thời hạn giữ nguyên: {base.starts_at} →{" "}
              {base.expires_at}.
            </p>
            <label>
              Trạng thái
              <select
                aria-label="Trạng thái chính sách"
                value={enabled ? "enabled" : "disabled"}
                onChange={(event) =>
                  setEnabled(event.target.value === "enabled")
                }
              >
                <option value="enabled">Bật</option>
                <option value="disabled">Tắt</option>
              </select>
            </label>
          </>
        )}
        <label>
          Nhóm được cấp quyền
          <select
            aria-label="Nhóm được cấp quyền"
            multiple
            required
            value={scope.team_ids}
            onChange={(event) =>
              setScope({
                ...scope,
                team_ids: Array.from(
                  event.target.selectedOptions,
                  (option) => option.value,
                ),
              })
            }
          >
            {teams.map((team) => (
              <option key={team.id} value={team.id}>
                {team.name}
              </option>
            ))}
          </select>
        </label>
        <label>
          Mức ưu tiên
          <select
            aria-label="Mức ưu tiên"
            multiple
            required
            value={scope.priorities}
            onChange={(event) =>
              setScope({
                ...scope,
                priorities: Array.from(
                  event.target.selectedOptions,
                  (option) => option.value as PolicyScope["priorities"][number],
                ),
              })
            }
          >
            {["P1", "P2", "P3", "P4"].map((priority) => (
              <option key={priority}>{priority}</option>
            ))}
          </select>
        </label>
        <label>
          Thao tác được phép
          <select
            aria-label="Thao tác được phép"
            multiple
            required
            value={scope.actions}
            onChange={(event) =>
              setScope({
                ...scope,
                actions: Array.from(
                  event.target.selectedOptions,
                  (option) => option.value as PolicyScope["actions"][number],
                ),
              })
            }
          >
            <option value="assign">Phân công</option>
            <option value="reassign">Điều phối lại</option>
            <option value="deadline_reminder">Nhắc hạn</option>
          </select>
        </label>
        <label>
          Hạn mức phân công
          <input
            required
            type="number"
            min={0}
            max={2147483647}
            value={scope.assignment_limit}
            onChange={(event) =>
              setScope({
                ...scope,
                assignment_limit: Number(event.target.value),
              })
            }
          />
        </label>
        <label>
          Hạn mức nhắc hạn
          <input
            required
            type="number"
            min={0}
            max={2147483647}
            value={scope.reminder_limit}
            onChange={(event) =>
              setScope({ ...scope, reminder_limit: Number(event.target.value) })
            }
          />
        </label>
        <label>
          Khoảng cách nhắc (phút)
          <input
            type="number"
            min={1}
            required={scope.actions.includes("deadline_reminder")}
            value={scope.reminder_interval_minutes ?? ""}
            onChange={(event) =>
              setScope({
                ...scope,
                reminder_interval_minutes: event.target.value
                  ? Number(event.target.value)
                  : null,
              })
            }
          />
        </label>
        <label>
          Người nhận nhắc
          <select
            aria-label="Người nhận nhắc"
            required={scope.actions.includes("deadline_reminder")}
            value={scope.reminder_recipient ?? ""}
            onChange={(event) =>
              setScope({
                ...scope,
                reminder_recipient: (event.target.value ||
                  null) as PolicyScope["reminder_recipient"],
              })
            }
          >
            <option value="">Chưa chọn</option>
            <option value="assignee">Người được giao</option>
            <option value="manager">Trưởng phòng</option>
          </select>
        </label>
        <label>
          Cho tự động công bố câu hỏi onboarding
          <select
            value={scope.publish_onboarding_clarification ? "yes" : "no"}
            onChange={(event) =>
              setScope({
                ...scope,
                publish_onboarding_clarification: event.target.value === "yes",
              })
            }
          >
            <option value="no">Không</option>
            <option value="yes">Cho phép</option>
          </select>
        </label>
        <label>
          Cho tự động kích hoạt kế hoạch onboarding
          <select
            value={scope.activate_onboarding_plan ? "yes" : "no"}
            onChange={(event) =>
              setScope({
                ...scope,
                activate_onboarding_plan: event.target.value === "yes",
              })
            }
          >
            <option value="no">Không</option>
            <option value="yes">Cho phép</option>
          </select>
        </label>
      </fieldset>
      {policy && !command.locked && (
        <Button
          type="button"
          onClick={() => {
            setBase(policy);
            setScope(policy.scope);
            setEnabled(policy.enabled);
          }}
        >
          Đọc lại phiên bản hiện tại
        </Button>
      )}
      <AutomationCommandFooter
        command={command}
        label={
          base ? "Xem trước thay đổi chính sách" : "Xem trước tạo chính sách"
        }
      />
    </form>
  );
}

export function RealAutomationPolicies({ user }: { user: UserView }) {
  const [page, setPage] = useState(1);
  const [workflowPage, setWorkflowPage] = useState(1);
  const [base, setBase] = useState<WorkflowVersionView>();
  const [teams, setTeams] = useState<{ id: string; name: string }[]>([]);
  const policies = useAutomationRead<AutomationPolicyPage>(
    user,
    `/api/v1/automation/policies?page=${page}`,
  );
  const workflows = useAutomationRead<WorkflowVersionPage>(
    user,
    `/api/v1/automation/workflows?page=${workflowPage}`,
  );
  useEffect(() => {
    const controller = new AbortController();
    void (async () => {
      const items: typeof teams = [];
      for (let page = 1; ; page++) {
        const result = await automationGateway.readTicket<{
          items: typeof teams;
          total: number;
        }>(
          `/api/v1/lookups?kind=automation_teams&page_size=100&page=${page}`,
          controller.signal,
        );
        if (controller.signal.aborted || result.kind !== "success") return;
        items.push(...result.data.items);
        if (items.length >= result.data.total || !result.data.items.length)
          break;
      }
      if (!controller.signal.aborted) setTeams(items);
    })();
    return () => controller.abort();
  }, [user.id, user.role, user.version]);
  return (
    <div className="automation policy-overview">
      <section className="automation-notice">
        <strong>Quyền tự động hóa theo chính sách đã cấp</strong>
        <p>
          Tác nhân thao tác: {user.display_name}. Quyền của người cấp, phiên bản
          quy trình và hiệu lực chính sách được kiểm tra lại trên server. Tình
          trạng AI tương tác được hiển thị riêng.
        </p>
      </section>
      <section className="automation-panel" aria-label="Phiên bản quy trình">
        <h2>Quy trình và phiên bản</h2>
        <AutomationReadFeedback
          status={workflows.state.status}
          refresh={workflows.refresh}
        />
        {workflows.state.status === "success" && (
          <>
            {!workflows.state.data.items.length && (
              <p>Chưa có phiên bản quy trình.</p>
            )}
            <Distribution
              title="Phiên bản"
              icon="folder"
              by="Công bố"
              values={workflows.state.data.items.map((item) =>
                item.published_at ? "Đã công bố" : "Bản nháp",
              )}
            />
            {workflows.state.data.items.map((version) => (
              <details key={version.id}>
                <summary>
                  {version.content.title} · v{version.version} ·{" "}
                  {version.published_at ? "Đã công bố" : "Bản nháp"}
                </summary>
                <ol className="automation-steps">
                  {version.content.steps.map((step, index) => (
                    <li key={index}>
                      <strong>{step.title}</strong>
                      <p>
                        {step.estimated_minutes} phút · Nguồn:{" "}
                        {step.effort_evidence_ref} v
                        {step.effort_evidence_version}
                      </p>
                      <p>
                        Phụ thuộc:{" "}
                        {version.content.dependencies
                          ?.filter((edge) => edge.task_index === index)
                          .map(
                            (edge) =>
                              version.content.steps[edge.predecessor_index]
                                ?.title,
                          )
                          .join(", ") || "Không"}
                      </p>
                    </li>
                  ))}
                </ol>
                {!version.published_at && (
                  <Publish version={version} refresh={workflows.refresh} />
                )}
                <Button onClick={() => setBase(version)}>
                  Tạo phiên bản mới từ v{version.version}
                </Button>
              </details>
            ))}
            <AutomationPaging
              page={workflowPage}
              total={workflows.state.data.total}
              size={workflows.state.data.page_size}
              onChange={setWorkflowPage}
            />
          </>
        )}
        <details>
          <summary>Soạn bản nháp quy trình</summary>
          <Button onClick={() => setBase(undefined)}>Quy trình mới</Button>
          <RealWorkflowEditor
            key={base?.id ?? "new"}
            base={base}
            refresh={workflows.refresh}
          />
        </details>
      </section>
      <section className="automation-panel" aria-label="Chính sách tự động hóa">
        <h2>Chính sách tự động hóa</h2>
        <AutomationReadFeedback
          status={policies.state.status}
          refresh={policies.refresh}
        />
        {policies.state.status === "success" && (
          <>
            {!policies.state.data.items.length && (
              <p>Chưa có chính sách trong phạm vi của bạn.</p>
            )}
            <Distribution
              title="Chính sách"
              icon="settings"
              by="Hiệu lực"
              values={policies.state.data.items.map((item) =>
                item.available ? "Đang có hiệu lực" : "Chưa khả dụng",
              )}
            />
            {policies.state.data.items.map((policy) => (
              <details key={policy.id}>
                <summary>
                  Chính sách v{policy.version} ·{" "}
                  {policy.enabled ? "Bật" : "Tắt"} ·{" "}
                  {policy.available ? "Đang có hiệu lực" : "Chưa khả dụng"}
                </summary>
                <p>
                  AI tương tác:{" "}
                  {policy.assistant_available ? "Khả dụng" : "Chưa khả dụng"}.
                  Trạng thái này không thay thế quyền của chính sách nền.
                </p>
                <PolicyForm
                  policy={policy}
                  teams={teams}
                  workflows={[]}
                  refresh={policies.refresh}
                />
              </details>
            ))}
            <AutomationPaging
              page={page}
              total={policies.state.data.total}
              size={policies.state.data.page_size}
              onChange={setPage}
            />
          </>
        )}
        <details>
          <summary>Tạo chính sách tự động hóa</summary>
          <p>
            Danh sách quy trình chọn bên dưới thuộc trang phiên bản đang xem ở
            trong mục Quy trình và phiên bản. Chính sách mới mặc định tắt; cần
            bật bằng một thao tác xác nhận riêng.
          </p>
          <PolicyForm
            teams={teams}
            workflows={
              workflows.state.status === "success"
                ? workflows.state.data.items
                : []
            }
            refresh={policies.refresh}
          />
        </details>
      </section>
    </div>
  );
}
