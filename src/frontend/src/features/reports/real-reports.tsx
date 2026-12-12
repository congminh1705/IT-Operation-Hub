"use client";
import { MetricArt } from "@/components/layout/metric-art";
import { useState } from "react";
import Link from "next/link";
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
import { RealRecordChoices } from "@/features/assistant/real-record-choices";
import { AutomationReadFeedback } from "@/features/automation/real-automation-shared";
import { SourceTime } from "./real-personal-dashboard";
import { Button } from "@/components/ui/button";
import "../automation/automation.css";
import "./reports.css";

export const metricLabels: Record<string, string> = {
  MET01: "Yêu cầu chưa hoàn tất",
  MET02: "Chưa có người phụ trách",
  MET03: "SLA có nguy cơ trễ",
  MET04: "SLA đã quá hạn",
  MET05: "Phân nhóm ticket tạo trong kỳ",
  MET06: "Tạo trong kỳ",
  MET07: "Giải quyết mới nhất trong kỳ",
  MET08: "Thời gian xử lý chủ động trung bình",
  MET09: "Ticket theo người phụ trách",
  MET10: "Bảo hành thiết bị",
  MET15: "Vi phạm SLA đã ghi nhận",
  MET16: "Công việc chưa hoàn tất",
  MET17: "Tải và công suất",
  MET18: "Công việc có rủi ro",
  MET19: "Quyết định và kết quả duyệt",
  MET20: "Kết quả hành động trong kỳ",
  MET21: "Tiếp nhận đến phân công đủ",
  MET22: "Sử dụng nhà cung cấp",
};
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
function uiHref(search: WorkspaceSearch, metric: string, page = 1) {
  const p = params(search, metric, page);
  p.delete("metric_id");
  p.set("metric", metric);
  return "/reports?" + p;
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
  const requested = text(search, "metric");
  const metric = Object.hasOwn(metricLabels, requested) ? requested : "MET01";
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
            router.push("/reports?" + p);
          }}
        >
          <label>
            Chỉ số
            <select name="metric" defaultValue={metric}>
              {Object.entries(metricLabels)
                .filter(([id]) => id !== "MET22" || user.role === "ADMIN")
                .map(([id, label]) => (
                  <option key={id} value={id}>
                    {id} · {label}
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
          <details className="report-team-picker">
            <summary>Nhóm hỗ trợ</summary>
            <RealRecordChoices
              user={user}
              path="/api/v1/lookups?kind=automation_teams"
              name="team_id"
              label="Nhóm hỗ trợ"
              initialId={text(search, "team_id")}
            />
          </details>
          <Button type="submit">Áp dụng bộ lọc</Button>
          <Link href="/reports">Xóa bộ lọc</Link>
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
      <NativeMetric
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
          <small>{metric}</small>
          <SourceTime at={data.as_of} />
        </>
      )}
    </section>
  );
}
function NativeMetric({
  user,
  search,
  metric,
}: {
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
      <h2>
        {metric} · {metricLabels[metric]}
      </h2>
      <AutomationReadFeedback
        status={result.state.status}
        refresh={result.refresh}
      />
      {data && (
        <>
          <SourceTime at={data.as_of} />
          <p data-report-total>Tổng {data.total}</p>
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
              <p>
                Sắp hết: {data.expiring_total} · Đã hết: {data.expired_total} ·
                Chưa biết: {data.unknown_total}
              </p>
              <nav className="automation-actions">
                {["EXPIRING", "EXPIRED", "UNKNOWN"].map((bucket) => (
                  <Link
                    key={bucket}
                    href={uiHref(
                      { ...search, warranty_bucket: bucket },
                      metric,
                    )}
                  >
                    {bucket}
                  </Link>
                ))}
              </nav>
            </>
          )}
          {"totals" in data && (
            <>
              <p>Nguồn {data.source}</p>
              <Facts values={data.totals} />
            </>
          )}
          {"counts" in data && <Facts values={data.counts} />}{" "}
          {"capacity" in data && data.capacity && (
            <Facts values={data.capacity} />
          )}{" "}
          {"approvals" in data && data.approvals && (
            <>
              <p>
                Bản nháp: {data.approvals.drafts} · Đang chờ hợp lệ:{" "}
                {data.approvals.current_pending}
              </p>
              <h3>Quyết định</h3>
              <Facts values={data.approvals.decisions} />
              <h3>Kết quả thực thi</h3>
              <Facts values={data.approvals.executions} />
            </>
          )}
          {"assignments" in data && data.assignments && (
            <Facts values={data.assignments} />
          )}{" "}
          {"groups" in data &&
            data.groups &&
            Object.entries(data.groups).map(([key, groups]) => (
              <section key={key}>
                <h3>{key}</h3>
                <ul>
                  {(groups as { key: string; total: number }[]).map((g) => (
                    <li key={g.key}>
                      {g.key} · {g.total}
                    </li>
                  ))}
                </ul>
              </section>
            ))}
          {"days" in data && data.days && data.days.length > 0 && (
            <ul>
              {data.days.map((day) => (
                <li key={day.key}>
                  <Link href={uiHref({ ...search, day: day.key }, metric)}>
                    {day.key} · {day.total}
                  </Link>
                </li>
              ))}
            </ul>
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
          <nav className="automation-actions" aria-label="Phân trang báo cáo">
            {page > 1 && (
              <Link href={uiHref(search, metric, page - 1)}>Trang trước</Link>
            )}
            <span>Trang {page}</span>
            {page * 20 < data.total && (
              <Link href={uiHref(search, metric, page + 1)}>Trang sau</Link>
            )}
          </nav>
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
            <Link
              href={
                "title" in item
                  ? `/tickets/${item.id}`
                  : `/assets?id=${item.id}`
              }
            >
              {item.code}
              {"title" in item ? ` · ${item.title}` : ""}
            </Link>
          ) : "ticket_id" in item ? (
            <Link href={`/tickets/${item.ticket_id}`}>
              Mở ticket {item.ticket_id.slice(0, 8)}
            </Link>
          ) : "task_id" in item ? (
            <Link href={`/work?scope=work&task=${item.task_id}`}>
              Mở công việc
            </Link>
          ) : null}
          {"status" in item && <p>{item.status}</p>}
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
            {metricLabels[metric]} · {data.scope} · {data.source}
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
            <p>
              Usage và chi phí chưa đo được giữ là chưa biết; không suy ra từ số
              token dự trữ.
            </p>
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
                  factObject(factObject(data.facts.approvals)?.decisions) ?? {}
                }
              />
              <h3>Kết quả thực thi</h3>
              <Facts
                values={
                  factObject(factObject(data.facts.approvals)?.executions) ?? {}
                }
              />
            </>
          )}
          <p>
            Cùng truy vấn nghiệp vụ với báo cáo nguồn, làm mới theo quyền hiện
            tại; không cố định dữ liệu tại thời điểm mở link và không gọi model
            chỉ để hiển thị số liệu.
          </p>
          <Link href={uiHref(search, metric)}>
            Mở báo cáo nguồn cùng kỳ/nhóm
          </Link>
        </>
      )}
    </section>
  );
}

const layers = { MET01: "Yêu cầu", MET16: "Nhiệm vụ", MET03: "SLA có nguy cơ" };

function Coordination({
  user,
  search,
}: {
  user: UserView;
  search: WorkspaceSearch;
}) {
  const [layer, setLayer] = useState<keyof typeof layers>("MET01");
  const [page, setPage] = useState(1);
  const teams = usePrivateRead<{
    items: { id: string; name: string }[];
    total: number;
  }>(user, `/api/v1/lookups?kind=automation_teams&page=${page}&page_size=4`);
  const groups =
    teams.state.status === "success" || teams.state.status === "empty"
      ? teams.state.data
      : null;
  const result = usePrivateRead<CoordinationReport>(
    user,
    `/api/v1/reports/coordination?${params(search, "MET17")}`,
  );
  const report =
    result.state.status === "success" || result.state.status === "empty"
      ? result.state.data
      : null;
  const capacity = report?.capacity;
  const destinations = groups?.items.length
    ? groups.items
    : [{ id: "", name: "Phạm vi hiện tại" }];
  return (
    <div className="report-columns">
      <section aria-label="Không gian điều phối">
        <div className="report-hero">
          <h2>Không gian điều phối</h2>
          <Link href="/assistant">Mở hoạt động điều phối</Link>
        </div>
        <div className="ops-city">
          <div className="ops-layers" aria-label="Lớp dữ liệu">
            {(Object.keys(layers) as (keyof typeof layers)[]).map((id) => (
              <button
                key={id}
                type="button"
                aria-pressed={id === layer}
                onClick={() => setLayer(id)}
              >
                {layers[id]}
              </button>
            ))}
          </div>
          <AutomationReadFeedback
            status={teams.state.status}
            refresh={teams.refresh}
          />
          {groups && !groups.items.length && (
            <p>Chưa có nhóm hỗ trợ trong phạm vi của bạn.</p>
          )}
          {groups && (
            <div className="ops-map">
              {destinations.map((group, index) => (
                <Link
                  key={group.id}
                  href={uiHref(
                    group.id ? { ...search, team_id: group.id } : search,
                    layer,
                  )}
                  aria-label={layers[layer] + " · " + group.name}
                >
                  <svg viewBox="0 0 180 160" aria-hidden="true">
                    <path
                      fill="#182e49"
                      stroke="currentColor"
                      strokeOpacity=".45"
                      d="M5 113 90 70 175 113 90 156Z"
                    />
                    <path fill="#26435d" d="M55 34 90 16 125 34 90 52Z" />
                    <path fill="#1e3650" d="M55 34 90 52V132L55 114Z" />
                    <path fill="#10243b" d="M90 52 125 34V114L90 132Z" />
                    {[0, 1, 2, 3, 4].map((row) => (
                      <g key={row} transform={`translate(0 ${row * 13})`}>
                        {[0, 1, 2, 3].map((col) => (
                          <g
                            key={col}
                            fill="currentColor"
                            opacity={(row + col + index) % 3 === 0 ? 1 : 0.24}
                          >
                            <rect
                              x={60 + col * 7}
                              y={46 + col * 3.5}
                              width="3"
                              height="5"
                            />
                            <rect
                              x={96 + col * 7}
                              y={57 - col * 3.5}
                              width="3"
                              height="5"
                            />
                          </g>
                        ))}
                      </g>
                    ))}
                  </svg>
                  <span>{group.name}</span>
                </Link>
              ))}
            </div>
          )}
          {groups && groups.total > 4 && (
            <div className="ops-layers">
              <button disabled={page === 1} onClick={() => setPage(page - 1)}>
                Nhóm trước
              </button>
              <button
                disabled={page * 4 >= groups.total}
                onClick={() => setPage(page + 1)}
              >
                Nhóm sau
              </button>
            </div>
          )}
          {groups && (
            <p>
              {groups.items.length ? "Chọn nhóm" : "Chọn phạm vi hiện tại"} để
              xem {layers[layer].toLowerCase()}.
            </p>
          )}
        </div>
      </section>
      <aside className="automation-panel ops-capacity">
        <h2>Khả năng tiếp nhận</h2>
        <AutomationReadFeedback
          status={result.state.status}
          refresh={result.refresh}
        />
        {capacity ? (
          <dl>
            {[
              ["Công suất đã biết", capacity.known_capacity_minutes],
              ["Đã phân bổ", capacity.allocated_minutes],
              ["Còn trống", capacity.free_minutes],
            ].map(([label, minutes]) => (
              <div key={label}>
                <dt>{label}</dt>
                <dd>{minutes === null ? "Chưa biết" : minutes + " phút"}</dd>
              </div>
            ))}
          </dl>
        ) : (
          report && <p>Chưa có dữ liệu công suất.</p>
        )}
        {capacity && capacity.unknown_days > 0 && (
          <p>{capacity.unknown_days} ngày chưa rõ lịch.</p>
        )}
        <Link href={uiHref(search, "MET17")}>Xem tải và công suất</Link>
        <h2>Hàng đợi điều phối</h2>
        <nav>
          {["MET16", "MET18", "MET19", "MET20"].map((id) => (
            <Link key={id} href={uiHref(search, id)}>
              {metricLabels[id]}
            </Link>
          ))}
        </nav>
      </aside>
    </div>
  );
}
