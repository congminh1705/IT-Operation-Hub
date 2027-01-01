"use client";

import Link from "next/link";
import { useState } from "react";
import type {
  BusinessCard,
  BusinessRow,
  TaskView,
} from "@/lib/api/contract.generated";
import type { UserView } from "@/lib/api/types";
import { Button } from "@/components/ui/button";
import { TaskCommands } from "../work/real-work-board";
import { RealTaskAssignment } from "../work/real-task-assignment";
import { statusLabel } from "./surface-catalog";

const sla = [
  ["BREACHED", "Quá hạn"],
  ["AT_RISK", "Nguy cơ"],
  ["WITHIN_TARGET", "Trong hạn"],
] as const;
function time(at: string) {
  return new Date(at).toLocaleString("vi-VN", {
    timeZone: "Asia/Ho_Chi_Minh",
    dateStyle: "short",
    timeStyle: "short",
  });
}
type Props = {
  data: BusinessCard;
  user: UserView;
  refresh: () => Promise<void>;
  latest: boolean;
  followup?: (prompt: string) => void;
};

function remaining(seconds: number) {
  const amount = Math.abs(seconds);
  const duration =
    amount < 60
      ? amount + " giây"
      : Math.floor(amount / 60).toLocaleString("vi-VN") + " phút";
  return seconds > 0
    ? "Còn " + duration
    : seconds < 0
      ? "Quá " + duration
      : "Đến hạn";
}
function TaskItem({
  task,
  row,
  user,
  refresh,
  dispatch,
  recommend,
}: {
  task: TaskView;
  row: BusinessRow;
  dispatch: boolean;
  recommend: boolean;
} & Pick<Props, "user" | "refresh">) {
  const [target, setTarget] = useState<
    "In Progress" | "Blocked" | "progress" | null
  >(null);
  const [expanded, setExpanded] = useState(true);
  return (
    <article className="biz-task">
      <div>
        <span className="biz-badge" data-level={row.pressure}>
          {row.priority} ·{" "}
          {sla.find(([key]) => key === row.pressure)?.[1] ?? "Chưa rõ SLA"}
        </span>{" "}
        · {statusLabel(task.status)}
      </div>
      <h4>{task.title}</h4>
      <dl>
        {row.response_remaining_seconds != null && (
          <>
            <dt>SLA phản hồi</dt>
            <dd>{remaining(row.response_remaining_seconds)}</dd>
          </>
        )}
        {row.resolution_remaining_seconds != null && (
          <>
            <dt>SLA xử lý</dt>
            <dd>
              {remaining(row.resolution_remaining_seconds)}
              {row.resolution_paused ? " · Tạm dừng" : ""}
            </dd>
          </>
        )}
      </dl>
      <Link href={"/tickets/" + row.id}>
        {row.label} · {row.detail}
      </Link>
      <p>
        Còn {task.remaining_minutes} phút công việc · Hạn {time(task.ends_at)}{" "}
        GMT+7
      </p>
      {dispatch ? (
        <RealTaskAssignment
          recommend={recommend}
          task={task}
          refresh={refresh}
        />
      ) : (
        <>
          {!target && (
            <div className="biz-actions">
              {task.status === "Ready" ? (
                <Button onClick={() => setTarget("In Progress")}>
                  Bắt đầu
                </Button>
              ) : (
                <Button onClick={() => setTarget("progress")}>
                  Cập nhật tiến độ
                </Button>
              )}
              <Button variant="secondary" onClick={() => setTarget("Blocked")}>
                Báo bị chặn
              </Button>
            </div>
          )}
          {target && (
            <TaskCommands
              task={task}
              user={user}
              refresh={refresh}
              initialTarget={target}
              expanded={expanded}
              onExpandedChange={setExpanded}
            />
          )}
        </>
      )}
    </article>
  );
}
function Bars({
  rows,
  followup,
}: {
  rows: BusinessRow[];
  followup?: Props["followup"];
}) {
  const max = rows.reduce((n, r) => Math.max(n, r.value ?? 0), 1);
  return (
    <figure>
      <figcaption>Quá hạn theo danh mục</figcaption>
      {rows.map((row) => (
        <div key={row.id}>
          {followup && row.label.length < 175 ? (
            <button
              type="button"
              onClick={() => followup("Chỉ xem danh mục " + row.label)}
            >
              {row.label}
            </button>
          ) : (
            <span>{row.label}</span>
          )}
          <meter
            aria-label={row.label}
            max={max}
            min={0}
            value={row.value ?? 0}
          />
          <b>{row.value}</b>
        </div>
      ))}
    </figure>
  );
}

const followups: Partial<Record<BusinessCard["kind"], string[]>> = {
  TaskQueue: ["Đang làm", "Sẵn sàng", "Việc quá hạn", "Bỏ lọc"],
  TicketList: ["Chỉ quá hạn", "Chỉ P1", "Bỏ lọc"],
  Workload: ["Chỉ người quá tải", "Chỉ người còn trống", "Bỏ lọc"],
  AssetList: ["Còn bảo hành", "Hết bảo hành", "Chưa rõ", "Bỏ lọc"],
  ApprovalList: ["Làm mới"],
  AdminSummary: ["Hạn mức AI"],
};
export function BusinessReply({
  data,
  user,
  refresh,
  followup,
  latest,
}: Props) {
  const {
    kind,
    at,
    rows = [],
    tasks = [],
    categories = [],
    counts = {},
    scope,
    total = 0,
  } = data;
  const queue = kind === "TaskQueue" || kind === "Dispatch";
  const overview = kind === "SlaOverview";
  return (
    <section
      className="business-reply chat-metric"
      data-kind={kind}
      aria-label={data.title}
    >
      <small>
        <time dateTime={at}>{time(at)} GMT+7</time>
        {scope ? " · " + scope : null}
      </small>
      {overview && (
        <>
          <div className="biz-grid">
            {sla.map(([key, label]) => (
              <div key={key} data-level={key}>
                <b>{counts[key] ?? "—"}</b>
                {label}
              </div>
            ))}
          </div>
          {categories.length > 0 && (
            <Bars rows={categories} followup={followup} />
          )}
          {!rows.length && (
            <p>Hiện không có yêu cầu quá hạn trong phạm vi này.</p>
          )}
          {!!rows.length && (
            <details>
              <summary>
                Xem danh sách quá hạn ({rows.length}/{counts.BREACHED})
              </summary>
              <ul>
                {rows.map((row) => (
                  <li key={row.id}>
                    <Link href={"/tickets/" + row.id}>
                      {row.priority} · {row.label} · {row.detail}
                    </Link>
                  </li>
                ))}
              </ul>
            </details>
          )}
          <div className="biz-actions">
            {scope === "Tất cả danh mục" ? (
              <Link href="/reports?metric=MET04">Xem báo cáo quá hạn</Link>
            ) : (
              followup && (
                <Button variant="secondary" onClick={() => followup("Bỏ lọc")}>
                  Tất cả danh mục
                </Button>
              )
            )}
            {followup && !!rows.length && (
              <Button onClick={() => followup("Đề xuất điều phối")}>
                Đề xuất điều phối
              </Button>
            )}
          </div>
        </>
      )}
      {queue && (
        <>
          {!tasks.length && (
            <p>
              {kind === "Dispatch"
                ? "Chưa có công việc có thể điều phối cho các yêu cầu quá hạn. Kiểm tra kế hoạch và các phụ thuộc."
                : "Chưa có việc được giao đang thực hiện hoặc sẵn sàng bắt đầu."}
            </p>
          )}
          {tasks.map((task, i) => (
            <TaskItem
              key={task.id + ":" + task.version}
              row={rows[i]}
              task={task}
              dispatch={kind === "Dispatch"}
              recommend={i === 0 && latest}
              user={user}
              refresh={refresh}
            />
          ))}
          <Link href={kind === "Dispatch" ? "/work" : "/work?scope=mine"}>
            Xem bảng công việc
          </Link>
        </>
      )}
      {kind === "AdminSummary" && (
        <>
          <div className="biz-grid">
            <div>
              <b>{counts.active}</b>Đang hoạt động
            </div>
            <div>
              <b>{counts.inactive}</b>Vô hiệu hóa
            </div>
            <div>
              <b>{counts.policies}</b>Chính sách
            </div>
          </div>
          <div className="biz-actions">
            <Link href="/admin/users">Tài khoản</Link>
            <Link href="/automation/policies">Chính sách</Link>
            <Link href="/reports?metric=MET22">Hạn mức AI</Link>
          </div>
        </>
      )}
      {!queue && !overview && kind !== "AdminSummary" && (
        <>
          <p>
            {total === 0
              ? "Chưa có dữ liệu trong phạm vi này."
              : "Hiển thị " + rows.length + "/" + total}
          </p>
          <ul>
            {rows.map((row) => (
              <li key={row.id}>
                {kind === "Workload" ? (
                  <>
                    <b>{row.label}</b> · {row.detail} · Đã phân bổ {row.value}{" "}
                    phút
                  </>
                ) : (
                  <Link
                    href={
                      kind === "TicketList"
                        ? "/tickets/" + row.id
                        : kind === "AssetList"
                          ? "/assets?scope=mine&id=" + row.id
                          : "/approvals?id=" + row.id
                    }
                  >
                    {row.priority ? row.priority + " · " : null}
                    {row.label} · {row.detail}
                  </Link>
                )}
              </li>
            ))}
          </ul>
          <Link
            href={
              {
                TicketList: "/tickets?scope=mine",
                AssetList: "/assets?scope=mine",
                ApprovalList: "/approvals",
                Workload: "/workforce",
              }[kind]
            }
          >
            Xem chi tiết
          </Link>
        </>
      )}
      {followup && followups[kind] && (
        <div className="biz-actions" aria-label="Câu hỏi tiếp theo">
          {followups[kind]?.map((prompt) => (
            <Button
              key={prompt}
              variant="secondary"
              onClick={() => followup(prompt)}
            >
              {prompt}
            </Button>
          ))}
        </div>
      )}
    </section>
  );
}
