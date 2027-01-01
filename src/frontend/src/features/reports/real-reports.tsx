"use client";
import { reportLabels } from "../assistant/surface-catalog";
import { HostSurface } from "../assistant/assistant-surface";
import { Pagination } from "@/components/ui/pagination";
import "./coordination.css";
import { Department3DExplorer } from "./office/department-3d-explorer";

import { Icon } from "@/components/layout/icon";
import { MetricBars } from "./metric-bars";
import { MetricArt } from "@/components/layout/metric-art";
import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { ReportRecord } from "./report-record";
import { useRouter } from "next/navigation";
import type { WorkspaceSearch } from "@/components/layout/workspace-page";
import type { UserView } from "@/lib/api/types";
import type { TicketPath } from "@/lib/api/http-account";
import type {
  TicketMetricReport,
  WarrantyMetricReport,
  CoordinationReport,
  UsageReport,
  ReportFacts,
} from "@/lib/api/contract.generated";
import { usePrivateRead } from "@/features/assistant/real-private-read";
import {
  AutomationPaging,
  AutomationReadFeedback,
} from "@/features/automation/real-automation-shared";
import { SourceTime } from "./real-personal-dashboard";
import { Button } from "@/components/ui/button";
import "../automation/automation.css";
import "./reports.css";

import { metricLabels } from "./metric-labels";
export { metricLabels } from "./metric-labels";
type NativeReport =
  TicketMetricReport | WarrantyMetricReport | CoordinationReport | UsageReport;
const text = (search: WorkspaceSearch, key: string) =>
  typeof search[key] === "string" ? (search[key] as string) : "";
function params(search: WorkspaceSearch, metric: string, page = 1) {
  const p = new URLSearchParams({
    metric_id: metric,
    page: String(page),
    page_size: "20",
  });
  for (const key of ["from_date", "to_date", "team_id"])
    if (text(search, key)) p.set(key, text(search, key));
  if (
    !["MET16", "MET17", "MET18", "MET19", "MET20", "MET21", "MET22"].includes(
      metric,
    )
  )
    for (const key of [
      "day",
      "state",
      "priority",
      "assignee",
      "warranty_bucket",
    ])
      if (text(search, key)) p.set(key, text(search, key));
  if (metric === "MET22") {
    p.delete("metric_id");
    p.delete("team_id");
  }
  return p;
}
function uiHref(
  search: WorkspaceSearch,
  metric: string,
  page = 1,
  path = "/reports",
) {
  const p = params(search, metric, page);
  p.delete("metric_id");
  p.set("metric", metric);
  return path + "?" + p;
}
export function RealReports({
  user,
  search,
  dashboard = false,
}: {
  user: UserView;
  search: WorkspaceSearch;
  dashboard?: boolean;
}) {
  const router = useRouter();
  const filterPath = dashboard ? "/dashboard" : "/reports";
  const [resetVersion, setResetVersion] = useState(0);
  const requested = text(search, "metric");
  const metric =
    Object.hasOwn(metricLabels, requested) &&
    (requested !== "MET22" || user.role === "ADMIN")
      ? requested
      : "MET01";
  return (
    <div className="automation reports-view" data-dashboard={dashboard}>
      <section className="report-hero">
        <h2>{dashboard ? "Nhịp vận hành hôm nay" : "Báo cáo vận hành"}</h2>
        <Link className="ui-button" href="/tickets?scope=work">
          Xem hàng đợi
        </Link>
      </section>
      {dashboard && (
        <div className="report-kpis">
          {["MET01", "MET02", "MET03", "MET04"].map((id) => (
            <RealMetricCard key={id} user={user} search={search} metric={id} />
          ))}
        </div>
      )}
      {dashboard && <Coordination user={user} search={search} />}
      <section className="automation-panel" aria-label="Bộ lọc báo cáo">
        {!dashboard && (
          <nav className="report-categories" aria-label="Nhóm báo cáo">
            {[
              {
                name: "Ticket",
                ids: [
                  "MET01",
                  "MET02",
                  "MET05",
                  "MET06",
                  "MET07",
                  "MET08",
                  "MET09",
                ],
              },
              { name: "SLA", ids: ["MET03", "MET04", "MET15"] },
              {
                name: "Khối lượng công việc",
                ids: ["MET17", "MET16", "MET18", "MET19", "MET20", "MET21"],
              },
              { name: "Bảo hành", ids: ["MET10"] },
              ...(user.role === "ADMIN"
                ? [{ name: "Sử dụng AI", ids: ["MET22"] }]
                : []),
            ].map(({ name, ids }) => (
              <Link
                key={name}
                aria-current={ids.includes(metric) ? "page" : undefined}
                href={uiHref(
                  {
                    from_date: search.from_date,
                    to_date: search.to_date,
                    team_id: search.team_id,
                  },
                  ids[0],
                )}
              >
                {name}
              </Link>
            ))}
          </nav>
        )}
        <form
          className="report-filters"
          key={[
            resetVersion,
            metric,
            text(search, "from_date"),
            text(search, "to_date"),
            text(search, "team_id"),
          ].join(":")}
          onSubmit={(e) => {
            e.preventDefault();
            const f = new FormData(e.currentTarget);
            const p = new URLSearchParams();
            for (const key of ["from_date", "to_date", "team_id"])
              if (f.get(key)) p.set(key, String(f.get(key)));
            p.set("metric", String(f.get("metric")));
            router.push(filterPath + "?" + p, { scroll: false });
          }}
        >
          <label>
            Chỉ số
            <select name="metric" defaultValue={metric}>
              {Object.entries(metricLabels)
                .filter(([id]) => id !== "MET22" || user.role === "ADMIN")
                .map(([id, label]) => (
                  <option key={id} value={id}>
                    {label}
                  </option>
                ))}
            </select>
          </label>
          <label>
            Từ ngày
            <input
              name="from_date"
              type="date"
              defaultValue={text(search, "from_date")}
            />
          </label>
          <label>
            Đến ngày
            <input
              name="to_date"
              type="date"
              defaultValue={text(search, "to_date")}
            />
          </label>
          <ReportTeamPicker user={user} initialId={text(search, "team_id")} />
          <Button type="submit">Áp dụng bộ lọc</Button>
          <button
            type="button"
            className="ui-button"
            data-variant="danger"
            onClick={() => {
              setResetVersion((version) => version + 1);
              router.push(filterPath, { scroll: false });
            }}
          >
            Xóa bộ lọc
          </button>
        </form>
        <p>
          Kỳ tối đa 31 ngày, theo GMT+7. Hàng đợi/công việc là hiện tại; kết quả
          theo kỳ trả về của nguồn.
        </p>
        {metric === "MET22" && (
          <p>
            Số liệu sử dụng AI dành cho quản trị viên và không hỗ trợ lọc theo
            nhóm.
          </p>
        )}
      </section>
      {(dashboard ||
        [
          "MET01",
          "MET02",
          "MET05",
          "MET06",
          "MET07",
          "MET08",
          "MET09",
        ].includes(metric)) && <TicketTrend user={user} search={search} />}
      <NativeMetric
        filterPath={filterPath}
        key={new URLSearchParams(
          params(search, metric, Number(text(search, "page")) || 1),
        ).toString()}
        user={user}
        search={search}
        metric={metric}
      />
    </div>
  );
}
function RealMetricCard({
  user,
  search,
  metric,
}: {
  user: UserView;
  search: WorkspaceSearch;
  metric: string;
}) {
  const result = usePrivateRead<TicketMetricReport>(
    user,
    `/api/v1/reports?${params(search, metric)}`,
  );
  const data =
    result.state.status === "success" || result.state.status === "empty"
      ? result.state.data
      : null;
  return (
    <section className="report-kpi metric-tile" data-metric={metric}>
      <Link href={uiHref(search, metric)}>
        <MetricArt
          linked
          index={Number(metric.slice(3)) - 1}
          icon={
            metric === "MET01"
              ? "ticket"
              : metric === "MET02"
                ? "users"
                : metric === "MET03"
                  ? "clock"
                  : "history"
          }
        />
        {metricLabels[metric]}
      </Link>
      <AutomationReadFeedback
        status={result.state.status}
        refresh={result.refresh}
      />
      {data && (
        <>
          <strong>{data.total}</strong>

          <SourceTime at={data.as_of} />
        </>
      )}
    </section>
  );
}
function NativeMetric({
  filterPath,
  user,
  search,
  metric,
}: {
  filterPath: string;
  user: UserView;
  search: WorkspaceSearch;
  metric: string;
}) {
  const page = Math.max(1, Math.trunc(Number(text(search, "page")) || 1));
  const query = params(search, metric, page);
  const endpoint =
    metric === "MET22"
      ? "/api/v1/reports/usage"
      : Number(metric.slice(3)) >= 16
        ? "/api/v1/reports/coordination"
        : "/api/v1/reports";
  const result = usePrivateRead<NativeReport>(
    user,
    `${endpoint}?${query}` as TicketPath,
  );
  const data =
    result.state.status === "success" || result.state.status === "empty"
      ? result.state.data
      : null;
  const source = new URLSearchParams();
  source.set("source", "report");
  source.set("metric", metric);
  for (const key of [
    "from_date",
    "to_date",
    "team_id",
    "day",
    "state",
    "priority",
    "assignee",
    "warranty_bucket",
  ])
    if (query.has(key)) source.set(key, query.get(key)!);
  return (
    <section
      className="automation-panel"
      aria-label={metricLabels[metric]}
      data-report-metric={metric}
    >
      <div className="report-heading">
        <h2>{metricLabels[metric]}</h2>
        {data && <p data-report-total>Tổng {data.total}</p>}
      </div>
      <AutomationReadFeedback
        status={result.state.status}
        refresh={result.refresh}
      />
      {data && (
        <>
          <SourceTime at={data.as_of} />
          {"window" in data && data.window && (
            <p>
              {data.window.from_date} → {data.window.to_date} ·{" "}
              {data.window.timezone} · đến trước {data.window.end_before}
            </p>
          )}
          {"mean_active_seconds" in data && metric === "MET08" && (
            <p data-report-mean>
              Trung bình:{" "}
              {data.mean_active_seconds === null
                ? "—"
                : `${data.mean_active_seconds} giây`}{" "}
              · n={data.sample_count ?? 0}
            </p>
          )}
          {"unknown_total" in data && (
            <>
              <p>
                {data.today} → {data.through} · {data.timezone}
              </p>
              <MetricBars
                title="Thiết bị theo hạn bảo hành"
                rows={[
                  {
                    label: "Sắp hết hạn",
                    value: data.expiring_total,
                    bucket: "EXPIRING",
                  },
                  {
                    label: "Đã hết hạn",
                    value: data.expired_total,
                    bucket: "EXPIRED",
                  },
                  {
                    label: "Chưa biết",
                    value: data.unknown_total,
                    bucket: "UNKNOWN",
                  },
                ].map(({ label, value, bucket }) => ({
                  label,
                  value,
                  href: uiHref({ ...search, warranty_bucket: bucket }, metric),
                }))}
              />
            </>
          )}
          {"totals" in data && (
            <>
              <p>Nguồn {data.source}</p>
              <Facts values={data.totals} />
            </>
          )}
          {"counts" in data && (
            <MetricBars
              title="Phân bố theo trạng thái"
              rows={Object.entries(data.counts).map(([key, value]) => ({
                label: fieldLabels[key] ?? key,
                value,
              }))}
            />
          )}{" "}
          {"capacity" in data && data.capacity && (
            <Facts values={data.capacity} />
          )}{" "}
          {"approvals" in data && data.approvals && (
            <>
              <MetricBars
                title="Đề xuất"
                rows={[
                  { label: "Bản nháp", value: data.approvals.drafts },
                  {
                    label: "Đang chờ hợp lệ",
                    value: data.approvals.current_pending,
                  },
                ]}
              />
              <MetricBars
                title="Quyết định"
                rows={Object.entries(data.approvals.decisions).map(
                  ([label, value]) => ({ label, value }),
                )}
              />
              <MetricBars
                title="Kết quả thực thi"
                rows={Object.entries(data.approvals.executions).map(
                  ([label, value]) => ({ label, value }),
                )}
              />
            </>
          )}
          {"assignments" in data && data.assignments && (
            <Facts values={data.assignments} />
          )}{" "}
          {"groups" in data &&
            data.groups &&
            Object.entries(data.groups).map(([key, groups]) => (
              <section key={key}>
                <MetricBars
                  title={fieldLabels[key] ?? key}
                  rows={(groups as { key: string; total: number }[]).map(
                    (g) => ({ label: g.key, value: g.total }),
                  )}
                />
              </section>
            ))}
          {"days" in data && data.days && data.days.length > 0 && (
            <MetricBars
              title="Số lượng theo ngày"
              rows={data.days.map((day) => ({
                label: day.key,
                value: day.total,
                href: uiHref({ ...search, day: day.key }, metric),
              }))}
            />
          )}
          {"workload" in data && data.workload && data.workload.length > 0 && (
            <section>
              <h3>Theo người phụ trách</h3>
              {data.workload.map((item, i) => (
                <Facts key={i} values={item} />
              ))}
            </section>
          )}
          <NativeRows items={data.items} />
          {data.total === 0 && (
            <p>Không có dữ liệu trong phạm vi và bộ lọc này.</p>
          )}
          <Pagination
            page={page}
            total={data.total}
            size={20}
            href={(n) => uiHref(search, metric, n, filterPath)}
            label="Phân trang báo cáo"
          />
          <Link href={"/assistant?" + source}>
            Giải thích số liệu theo nguồn
          </Link>
        </>
      )}
    </section>
  );
}
const fieldLabels: Record<string, string> = {
  charged_requests: "Lượt được tính",
  charged_tokens: "Token được tính",
  measured_attempts: "Lượt đo được",
  measured_input_tokens: "Token đầu vào đã đo",
  measured_output_tokens: "Token đầu ra đã đo",
  reserved_attempts: "Lượt đang dự trữ",
  reserved_tokens: "Token đang dự trữ",
  unknown_attempts: "Lượt chưa rõ kết quả",
  unknown_held_tokens: "Token giữ cho kết quả chưa rõ",
  released_attempts: "Lượt đã giải phóng",
  provider_wait_samples: "Mẫu thời gian chờ",
  provider_wait_total_ms: "Tổng chờ provider (ms)",
  verified_free_cost_samples: "Mẫu chi phí Free đã xác minh",
  verified_free_cost_microusd: "Chi phí Free đã xác minh (microUSD)",
  estimated_cost_microusd: "Chi phí ước tính (microUSD)",
  known_capacity_minutes: "Công suất đã biết (phút)",
  allocated_minutes: "Đã phân bổ (phút)",
  free_minutes: "Còn khả dụng (phút)",
  unknown_days: "Ngày chưa biết lịch",
  unallocated_tasks: "Task chưa phân bổ",
  unallocated_minutes: "Phút chưa phân bổ",
  sample_count: "Số mẫu",
  mean_seconds: "Trung bình (giây)",
  median_seconds: "Trung vị (giây)",
  assignee_id: "Người phụ trách",
  total: "Tổng",
  in_progress: "Đang xử lý",
  pending: "Chờ phản hồi",
  overdue: "Quá hạn",
};
function Facts({ values }: { values: object }) {
  return (
    <dl className="automation-facts">
      {Object.entries(values)
        .filter(([, v]) => typeof v !== "object" || v === null)
        .map(([key, value]) => (
          <div key={key}>
            <dt>{fieldLabels[key] ?? key}</dt>
            <dd>
              {value === null
                ? "Chưa biết"
                : typeof value === "boolean"
                  ? value
                    ? "Có"
                    : "Không"
                  : String(value)}
            </dd>
          </div>
        ))}
    </dl>
  );
}
function NativeRows({ items }: { items: NativeReport["items"] }) {
  return (
    <ul className="report-list">
      {items.map((item, index) => (
        <li key={index}>
          {"code" in item ? (
            <ReportRecord
              href={
                "title" in item
                  ? `/tickets/${item.id}`
                  : `/assets?id=${item.id}`
              }
              code={item.code}
              title={
                "title" in item
                  ? item.title
                  : "asset_type" in item
                    ? String(item.asset_type)
                    : undefined
              }
              status={"status" in item ? item.status : undefined}
            />
          ) : "ticket_id" in item ? (
            <Link href={`/tickets/${item.ticket_id}`}>
              Mở ticket {item.ticket_id.slice(0, 8)}
            </Link>
          ) : "task_id" in item ? (
            <Link href={`/work?scope=work&task=${item.task_id}`}>
              Mở công việc
            </Link>
          ) : null}
          {"status" in item && !("code" in item) && <p>{item.status}</p>}
          {"decision_status" in item && (
            <p>
              Quyết định: {item.decision_status} · Thực thi:{" "}
              {item.execution_status} · Chờ hợp lệ:{" "}
              {item.current_pending ? "Có" : "Không"}
            </p>
          )}
          {"outcome" in item && (
            <p>
              {item.outcome} · {item.source} · {item.at}
            </p>
          )}
          {"remaining_minutes" in item && (
            <p>
              Còn {item.remaining_minutes} phút · {item.ends_at} ·{" "}
              {item.risk_reasons.join(" · ")}
            </p>
          )}
          {"capacity_minutes" in item && (
            <p>
              {item.account_id} · {item.local_date} · Công suất{" "}
              {item.capacity_minutes ?? "Chưa biết"} phút · Phân bổ{" "}
              {item.allocated_minutes} · Còn {item.free_minutes ?? "Chưa biết"}
            </p>
          )}
          {"elapsed_seconds" in item && (
            <p>
              Tiếp nhận {item.created_at} · Phân công đủ{" "}
              {item.first_complete_assignment_at ?? "Chưa có"} ·{" "}
              {item.elapsed_seconds ?? "Chưa biết"} giây
            </p>
          )}
          {"totals" in item && (
            <>
              <p>
                {item.requested_model} ·{" "}
                {item.observed_model ?? "Model thực tế chưa biết"} · {item.mode}
                /{item.operation}
              </p>
              <Facts values={item.totals} />
            </>
          )}
        </li>
      ))}
    </ul>
  );
}
function factObject(value: unknown): Record<string, unknown> | null {
  return value !== null && typeof value === "object" && !Array.isArray(value)
    ? (value as Record<string, unknown>)
    : null;
}
export function RealReportExplanation({
  user,
  search,
}: {
  user: UserView;
  search: WorkspaceSearch;
}) {
  const metric = Object.hasOwn(metricLabels, text(search, "metric"))
    ? text(search, "metric")
    : "MET01";
  const query = params(search, metric);
  query.set("metric_id", metric);
  const result = usePrivateRead<ReportFacts>(
    user,
    `/api/v1/assistant/report-facts?${query}`,
  );
  const data =
    result.state.status === "success" || result.state.status === "empty"
      ? result.state.data
      : null;
  return (
    <HostSurface kind="ReportExplanation">
      <section
        className="automation automation-panel report-explanation"
        aria-label="Giải thích báo cáo"
      >
        <h2>Giải thích số liệu từ nguồn hiện tại</h2>
        <AutomationReadFeedback
          status={result.state.status}
          refresh={result.refresh}
        />
        {data && (
          <>
            <p>
              {metricLabels[metric]} · {reportLabels(data).scope} ·{" "}
              {reportLabels(data).source}
            </p>
            {typeof data.facts.as_of === "string" && (
              <SourceTime at={data.facts.as_of} />
            )}
            <p>
              Tổng:{" "}
              {typeof data.facts.total === "number"
                ? data.facts.total
                : "Chưa biết"}
            </p>
            {metric === "MET08" && (
              <p>
                Trung bình:{" "}
                {typeof data.facts.mean_active_seconds === "number"
                  ? `${data.facts.mean_active_seconds} giây`
                  : "—"}{" "}
                · n=
                {typeof data.facts.sample_count === "number"
                  ? data.facts.sample_count
                  : 0}
              </p>
            )}
            {metric === "MET22" && (
              <p>Mức sử dụng và chi phí chưa đo được hiển thị là chưa biết.</p>
            )}
            {["counts", "capacity", "assignments", "totals"].map((key) => {
              const values = factObject(data.facts[key]);
              return values ? <Facts key={key} values={values} /> : null;
            })}
            {factObject(data.facts.approvals) && (
              <>
                <Facts values={factObject(data.facts.approvals)!} />
                <h3>Quyết định</h3>
                <Facts
                  values={
                    factObject(factObject(data.facts.approvals)?.decisions) ??
                    {}
                  }
                />
                <h3>Kết quả thực thi</h3>
                <Facts
                  values={
                    factObject(factObject(data.facts.approvals)?.executions) ??
                    {}
                  }
                />
              </>
            )}
            <p>
              Cùng truy vấn nghiệp vụ với báo cáo nguồn, làm mới theo quyền hiện
              tại; không cố định dữ liệu tại thời điểm mở link và không gọi
              model chỉ để hiển thị số liệu.
            </p>
            <Link href={uiHref(search, metric)}>
              Mở báo cáo nguồn cùng kỳ/nhóm
            </Link>
          </>
        )}
      </section>
    </HostSurface>
  );
}

const queueMetrics = ["MET16", "MET18", "MET19", "MET20"] as const;
const layers = { MET01: "Yêu cầu", MET16: "Nhiệm vụ", MET03: "SLA có nguy cơ" };

function RoomValue({
  user,
  search,
  metric,
}: {
  user: UserView;
  search: WorkspaceSearch;
  metric: string;
}) {
  const query = params(search, metric);
  query.set("page_size", "1");
  const endpoint = Number(metric.slice(3)) >= 16 ? "/coordination" : "";
  const { state } = usePrivateRead<CoordinationReport | TicketMetricReport>(
    user,
    `/api/v1/reports${endpoint}?${query}` as TicketPath,
  );
  if (state.status === "success" || state.status === "empty")
    return <b>{state.data.total.toLocaleString("vi-VN")}</b>;
  const waiting = state.status === "pending" || state.status === "idle";
  return (
    <b aria-label={waiting ? "Đang tải" : "Chưa có số liệu"}>
      {waiting ? "…" : "—"}
    </b>
  );
}

function Coordination({
  user,
  search,
}: {
  user: UserView;
  search: WorkspaceSearch;
}) {
  const [mode, setMode] = useState<"areas" | "teams" | "departments">("areas");
  const [listView, setListView] = useState(false);
  const departmentMode = mode === "departments";
  const [layer, setLayer] = useState<keyof typeof layers>("MET01");
  const result = usePrivateRead<CoordinationReport>(
    user,
    `/api/v1/reports/coordination?${params(search, "MET17")}`,
  );
  const report =
    result.state.status === "success" || result.state.status === "empty"
      ? result.state.data
      : null;
  const capacity = report?.capacity;
  return (
    <div className="report-columns ops-dashboard">
      <section className="coordination" aria-label="Không gian điều phối">
        <div className="ops-city">
          <div className="ops-heading">
            <h2>Không gian điều phối</h2>
            <Link href="/assistant">
              Mở hoạt động điều phối <Icon name="arrow-right" />
            </Link>
          </div>
          <div className="ops-layers" aria-label="Lớp dữ liệu">
            <button
              type="button"
              aria-pressed={mode === "areas"}
              onClick={() => {
                setMode("areas");
                setLayer("MET01");
              }}
            >
              Nhóm hỗ trợ nội bộ
            </button>
            {(Object.keys(layers) as (keyof typeof layers)[]).map((id) => (
              <button
                key={id}
                type="button"
                aria-pressed={mode === "teams" && id === layer}
                onClick={() => {
                  setMode("teams");
                  setLayer(id);
                }}
              >
                {layers[id]}
              </button>
            ))}
            {user.role === "ADMIN" && (
              <button
                type="button"
                aria-pressed={departmentMode}
                onClick={() => setMode("departments")}
              >
                Phòng ban
              </button>
            )}
          </div>
          <Department3DExplorer
            list={listView}
            setList={setListView}
            key={JSON.stringify([
              user.id,
              user.role,
              user.version,
              mode,
              text(search, "team_id"),
            ])}
            user={user}
            department={departmentMode && user.role === "ADMIN"}
            areas={mode === "areas"}
            teamId={text(search, "team_id")}
            metric={mode === "areas" ? "Yêu cầu đang mở" : metricLabels[layer]}
            href={(id) =>
              uiHref(id ? { ...search, team_id: id } : search, layer)
            }
          />
        </div>
      </section>
      <aside className="automation-panel ops-capacity">
        <h2>Khả năng tiếp nhận</h2>
        <p className="ops-period">Thời gian làm việc trong kỳ đã chọn</p>
        <AutomationReadFeedback
          status={result.state.status}
          refresh={result.refresh}
        />
        {capacity ? (
          <>
            <MetricBars
              title="Thời lượng (phút)"
              rows={[
                {
                  label: "Công suất đã biết",
                  value: capacity.known_capacity_minutes,
                },
                { label: "Đã phân bổ", value: capacity.allocated_minutes },
                ...(capacity.free_minutes === null
                  ? []
                  : [{ label: "Còn trống", value: capacity.free_minutes }]),
              ]}
            />
            {capacity.free_minutes === null && <p>Còn trống · Chưa biết</p>}
          </>
        ) : (
          report && <p>Chưa có dữ liệu công suất.</p>
        )}
        {capacity && capacity.unknown_days > 0 && (
          <p className="ops-unknown">
            <Icon name="clock" />
            <span>
              {capacity.unknown_days} ngày chưa rõ lịch.
              {capacity.free_minutes === null &&
                " Chưa đủ dữ liệu để tính thời gian còn trống."}
            </span>
          </p>
        )}
        <Link href={uiHref(search, "MET17")}>
          Xem tải và công suất <Icon name="arrow-right" />
        </Link>
        <div className="ops-queue-list">
          <h2>Hàng đợi điều phối</h2>
          <nav aria-label="Hàng đợi điều phối">
            {queueMetrics.map((id) => (
              <Link key={id} href={uiHref(search, id)}>
                {metricLabels[id]}{" "}
                <RoomValue user={user} search={search} metric={id} />{" "}
                <Icon name="arrow-right" />
              </Link>
            ))}
          </nav>
        </div>
      </aside>
    </div>
  );
}

function ReportTeamPicker({
  user,
  initialId,
}: {
  user: UserView;
  initialId?: string;
}) {
  const ref = useRef<HTMLDetailsElement>(null);
  const [page, setPage] = useState(1);
  const [team, setTeam] = useState({ id: initialId ?? "", name: "" });
  const { state, refresh } = usePrivateRead<{
    items: { id: string; name: string }[];
    total: number;
  }>(user, `/api/v1/lookups?kind=automation_teams&page=${page}&page_size=20`);
  const data =
    state.status === "success" || state.status === "empty" ? state.data : null;
  const selected = team.id
    ? data?.items.find((item) => item.id === team.id)?.name ||
      team.name ||
      "Nhóm đã chọn"
    : "Tất cả nhóm";

  useEffect(() => {
    function outside(e: PointerEvent) {
      const picker = ref.current;
      if (
        picker?.open &&
        e.target instanceof Node &&
        !picker.contains(e.target)
      )
        picker.open = false;
    }
    document.addEventListener("pointerdown", outside);
    return () => document.removeEventListener("pointerdown", outside);
  }, []);
  function close() {
    const picker = ref.current;
    if (!picker) return;
    picker.open = false;
    picker.querySelector("summary")?.focus({ preventScroll: true });
  }
  function option(id: string, name: string) {
    return (
      <button
        type="button"
        key={id}
        className="team-choice"
        aria-pressed={id === team.id}
        onClick={() => {
          setTeam({ id, name });
          close();
        }}
      >
        {name}
        {id === team.id && <Icon name="check-circle" />}
      </button>
    );
  }
  return (
    <div className="report-team-field">
      <span>Nhóm hỗ trợ</span>
      <input type="hidden" name="team_id" value={team.id} />
      <details
        ref={ref}
        className="report-team-picker"
        onKeyDown={(e) => {
          if (e.key === "Tab") {
            const picker = e.currentTarget;
            requestAnimationFrame(() => {
              if (!picker.contains(document.activeElement)) picker.open = false;
            });
          }
          if (e.key === "Escape" && e.currentTarget.open) {
            e.preventDefault();
            close();
          }
        }}
      >
        <summary aria-label={`Nhóm hỗ trợ, ${selected}`} title={selected}>
          <span>{selected}</span>
        </summary>
        <div
          className="team-options"
          role="group"
          aria-label="Chọn nhóm hỗ trợ"
        >
          {option("", "Tất cả nhóm")}
          <AutomationReadFeedback status={state.status} refresh={refresh} />
          {data && (
            <>
              {data.items.map((item) => option(item.id, item.name))}
              <AutomationPaging
                page={page}
                total={data.total}
                size={20}
                onChange={setPage}
              />
            </>
          )}
        </div>
      </details>
    </div>
  );
}

function TicketTrend({
  user,
  search,
}: {
  user: UserView;
  search: WorkspaceSearch;
}) {
  const scope = {
    from_date: search.from_date,
    to_date: search.to_date,
    team_id: search.team_id,
  };
  function path(id: string): TicketPath {
    const query = params(scope, id);
    query.set("page_size", "1");
    return `/api/v1/reports?${query}`;
  }
  const created = usePrivateRead<TicketMetricReport>(user, path("MET06"));
  const resolved = usePrivateRead<TicketMetricReport>(user, path("MET07"));
  const a = created.state,
    b = resolved.state;
  if (a.status !== "success" && a.status !== "empty")
    return (
      <AutomationReadFeedback status={a.status} refresh={created.refresh} />
    );
  if (b.status !== "success" && b.status !== "empty")
    return (
      <AutomationReadFeedback status={b.status} refresh={resolved.refresh} />
    );
  const days = a.data.days ?? [];
  const counts = new Map(b.data.days?.map((d) => [d.key, d.total]));
  if (
    !days.length ||
    days.length !== counts.size ||
    days.some((d) => !counts.has(d.key))
  )
    return <p>Chưa có đủ dữ liệu để so sánh theo ngày.</p>;
  const max = Math.max(1, ...days.map((d) => d.total), ...counts.values());
  return (
    <section className="ticket-trend" aria-label="Xu hướng yêu cầu">
      <h3>Xu hướng yêu cầu</h3>
      <p>
        <span>Tạo mới</span>
        <span>Giải quyết gần nhất</span>
      </p>
      <div
        className="trend-scroll"
        tabIndex={0}
        role="group"
        aria-label="So sánh theo ngày, chọn cột để xem yêu cầu"
      >
        {days.map((day) => (
          <div key={day.key} className="trend-day">
            {(["MET06", "MET07"] as const).map((id) => {
              const total = id === "MET06" ? day.total : counts.get(day.key)!;
              const label = `${metricLabels[id]}, ${day.key}: ${total}`;
              return (
                <Link
                  key={id}
                  href={uiHref({ ...scope, day: day.key }, id)}
                  aria-label={label}
                  title={label}
                >
                  {total}
                  <i style={{ height: `${(total / max) * 72}%` }} />
                </Link>
              );
            })}
            <time dateTime={day.key}>
              {day.key.slice(5).split("-").reverse().join("/")}
            </time>
          </div>
        ))}
      </div>
    </section>
  );
}
