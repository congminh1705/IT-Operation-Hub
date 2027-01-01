import type {
  AssistantSurface as WireSurface,
  SurfaceNode,
  WorkspaceRunDetail,
} from "../../lib/api/contract.generated";
import type {
  AssistantResult,
  Citation,
} from "../../lib/api/contract.generated";
import type { Role } from "../../lib/api/types";
import { metricLabels } from "../reports/metric-labels";

export type Context = {
  role: Role;
  userId?: string;
  active: boolean;
  ticket?: string | null;
  demo?: boolean;
};
const uuid = /^[a-f0-9]{8}-(?:[a-f0-9]{4}-){3}[a-f0-9]{12}$/i;
export function reference(c: Citation) {
  const parts = c.source_reference.split("/");
  if (
    parts[0] !== "" ||
    parts[1] !== "api" ||
    parts[2] !== "v1" ||
    !uuid.test(parts[4] ?? "") ||
    !Number.isSafeInteger(c.source_version) ||
    c.source_version < 1
  )
    return null;
  const id = parts[4];
  if (parts.length === 5 && (parts[3] === "tickets" || parts[3] === "assets"))
    return { kind: parts[3], id };
  if (
    parts.length === 7 &&
    parts[3] === "knowledge" &&
    parts[5] === "versions" &&
    parts[6] === String(c.source_version)
  )
    return { kind: "knowledge", id };
  return null;
}
export function canDisplay(turn: AssistantResult, ctx: Context) {
  if (!ctx.active) return false;
  if (turn.business) {
    const { kind, rows = [], tasks = [], categories = [], at } = turn.business;
    if (
      !turn.surface ||
      ctx.demo ||
      ctx.ticket ||
      turn.report ||
      turn.citations.length ||
      turn.outcome !== "ANSWER" ||
      !businessKinds.includes(kind) ||
      !Number.isFinite(Date.parse(at))
    )
      return false;
    if (
      !Array.isArray(rows) ||
      !Array.isArray(tasks) ||
      !Array.isArray(categories) ||
      !rows.every((r) => uuid.test(r?.id)) ||
      !categories.every((r) => uuid.test(r?.id))
    )
      return false;
    if (["TaskQueue", "Dispatch"].includes(kind)) {
      if (rows.length !== tasks.length || !tasks.every((t) => uuid.test(t?.id)))
        return false;
    } else if (tasks.length) return false;
    if (kind === "AdminSummary") return ctx.role === "ADMIN";
    if (kind === "TaskQueue")
      return (
        ctx.role !== "REQUESTER" &&
        !!ctx.userId &&
        tasks.every((t) => t.assignee_id === ctx.userId)
      );
    return (
      ["TicketList", "AssetList"].includes(kind) ||
      ["ADMIN", "IT_MANAGER"].includes(ctx.role)
    );
  }
  if (isReport(turn))
    return !ctx.demo && (ctx.role === "ADMIN" || ctx.role === "IT_MANAGER");
  return true;
}
export function isReport(turn: AssistantResult) {
  return (
    !!turn.report ||
    turn.citations.some((c) =>
      /^\/api\/v1\/reports[/?]/.test(c.source_reference),
    )
  );
}

export function ticketLabel(value: string) {
  return value === "Pending" ? "Chờ phản hồi" : statusLabel(value);
}
const labels: Record<string, string> = {
  note: "Ghi chú nội bộ",
  reply: "Gửi phản hồi",
  accept: "Chấp nhận hoàn tất",
  reopen: "Mở lại",
  cancel: "Hủy yêu cầu",
  wait: "Chờ phản hồi",
  resolve: "Đề nghị hoàn tất",
  start: "Bắt đầu",
  block: "Báo bị chặn",
  progress: "Cập nhật thời lượng",
  result: "Ghi kết quả",
  done: "Hoàn thành",
  Conflict: "Xung đột",
  NotRequired: "Không yêu cầu",
  Pending: "Chờ phê duyệt",
  Approved: "Đã phê duyệt",
  Rejected: "Đã từ chối",
  Expired: "Đã hết hạn",
  Superseded: "Đã được thay thế",
  Draft: "Bản nháp",
  AwaitingApproval: "Chờ phê duyệt",
  Queued: "Đang chờ thực thi",
  Succeeded: "Thành công",
  Failed: "Thất bại",
  Cancelled: "Đã hủy",
  NotApplied: "Chưa áp dụng",
  NotStarted: "Chưa bắt đầu",
  Skipped: "Đã bỏ qua",
  Running: "Đang thực hiện",
  SUCCESS: "Thành công",
  FAILURE: "Thất bại",
  CONFLICT: "Xung đột",
  Unknown: "Chưa xác định",
  New: "Mới",
  Open: "Đang mở",
  Assigned: "Đã phân công",
  Resolved: "Đã giải quyết",
  Closed: "Đã đóng",
  Waiting: "Đang chờ",
  "In Progress": "Đang thực hiện",
  "To Do": "Cần làm",
  Ready: "Sẵn sàng",
  Blocked: "Bị chặn",
  Done: "Hoàn thành",
  "Waiting for Requester": "Chờ người yêu cầu",
  P1: "P1",
  P2: "P2",
  P3: "P3",
  P4: "P4",
  EXPIRING: "Sắp hết hạn",
  EXPIRED: "Đã hết hạn",
  UNKNOWN: "Chưa xác định",
};
export function statusLabel(key: string) {
  return Object.hasOwn(labels, key) ? labels[key] : "Chưa xác định";
}
function record(value: unknown): Record<string, unknown> {
  return value && typeof value === "object" && !Array.isArray(value)
    ? (value as Record<string, unknown>)
    : {};
}
function count(value: unknown) {
  return typeof value === "number" && Number.isSafeInteger(value) && value >= 0
    ? value
    : null;
}
function display(value: unknown, unit = "") {
  return typeof value === "number" && Number.isFinite(value) && value >= 0
    ? value.toLocaleString("vi-VN", { maximumFractionDigits: 6 }) + unit
    : "Chưa biết";
}
function bars(value: unknown) {
  return Object.entries(record(value)).flatMap(([key, v]) => {
    const total = count(v);
    return total === null ? [] : [{ key: statusLabel(key), total }];
  });
}
export function reportLabels(r: { scope: string; source: string }) {
  const scope = (
    {
      ORGANIZATION: "Toàn tổ chức",
      VISIBLE_TEAMS: "Các nhóm được phép xem",
      SHARED_PROVIDER_LEDGER: "Hạn mức dùng chung",
    } as Record<string, string>
  )[r.scope];
  const source = (
    {
      MANAGEMENT_TICKET_REPORT: "Báo cáo yêu cầu",
      ASSET_WARRANTY_REPORT: "Bảo hành tài sản",
      COORDINATION_REPORT: "Báo cáo điều phối",
      SHARED_PROVIDER_QUOTA_LEDGER: "Sổ hạn mức nhà cung cấp",
    } as Record<string, string>
  )[r.source];
  return { scope, source };
}
export function snapshot(turn: AssistantResult, ctx: Context) {
  const r = turn.report;
  const metric = r?.metric_id;
  if (
    !r ||
    !metric ||
    !canDisplay(turn, ctx) ||
    turn.outcome !== "ANSWER" ||
    metric !== turn.question ||
    !Object.hasOwn(metricLabels, metric) ||
    turn.citations.length !== 1 ||
    turn.citations[0].source_reference !== r.report_path ||
    !/^\/api\/v1\/reports(?:\/(?:usage|coordination))?\?/.test(r.report_path)
  )
    return null;
  const facts = record(r.facts),
    filters = record(facts.filters);
  const at = facts.as_of;
  if (
    typeof at !== "string" ||
    !Number.isFinite(Date.parse(at)) ||
    (filters.metric_id && filters.metric_id !== metric)
  )
    return null;
  const days: { key: string; total: number }[] =
    Array.isArray(facts.days) &&
    facts.days.length <= 366 &&
    facts.days.every(
      (d) => typeof d?.key === "string" && count(d.total) !== null,
    )
      ? facts.days
      : [];
  const total = count(facts.total);
  const stats: [string, string][] = [];
  const charts = [{ label: "Số lượng theo ngày", rows: days }];
  const approvals = record(facts.approvals),
    usage = record(facts.totals),
    capacity = record(facts.capacity),
    assignments = record(facts.assignments);
  switch (metric) {
    case "MET08":
      stats.push(
        ["Trung bình", display(facts.mean_active_seconds, " giây")],
        ["Số mẫu", display(facts.sample_count)],
      );
      break;
    case "MET17":
      stats.push(
        [
          "Công suất đã biết",
          display(capacity.known_capacity_minutes, " phút"),
        ],
        ["Đã phân bổ", display(capacity.allocated_minutes, " phút")],
        ["Còn trống", display(capacity.free_minutes, " phút")],
        ["Ngày thiếu dữ liệu", display(capacity.unknown_days)],
      );
      break;
    case "MET19":
      stats.push(
        ["Chờ duyệt", display(approvals.current_pending)],
        ["Bản nháp", display(approvals.drafts)],
      );
      charts.push(
        { label: "Quyết định", rows: bars(approvals.decisions) },
        { label: "Thực thi", rows: bars(approvals.executions) },
      );
      break;
    case "MET21":
      stats.push(
        ["Trung vị", display(assignments.median_seconds, " giây")],
        ["Phân vị 95", display(assignments.p95_seconds, " giây")],
        ["Số mẫu", display(assignments.samples)],
      );
      break;
    case "MET22": {
      const cost = count(usage.estimated_cost_microusd);
      stats.push(
        ["Lượt tính hạn mức", display(usage.charged_requests)],
        ["Token tính hạn mức", display(usage.charged_tokens)],
        ["Token đầu vào", display(usage.measured_input_tokens)],
        ["Token đầu ra", display(usage.measured_output_tokens)],
        [
          "Chi phí ước tính",
          cost === null ? "Chưa biết" : display(cost / 1000000, " USD"),
        ],
      );
      break;
    }
    case "MET05": {
      const group = record(facts.groups);
      for (const [key, label] of [
        ["state", "Trạng thái"],
        ["priority", "Ưu tiên"],
      ]) {
        const entries = group[key];
        if (Array.isArray(entries))
          charts.push({
            label,
            rows: entries.flatMap((e) =>
              typeof e?.key === "string" ? bars({ [e.key]: e.total }) : [],
            ),
          });
      }
      break;
    }
  }
  if (["MET16", "MET18", "MET20"].includes(metric))
    charts.push({
      label: metric === "MET20" ? "Kết quả hành động" : "Trạng thái công việc",
      rows: bars(facts.counts),
    });
  const params = new URLSearchParams({ metric });
  const details: [string, string][] = [];
  for (const [key, label] of Object.entries({
    from_date: "Từ ngày",
    to_date: "Đến ngày",
    day: "Ngày",
    team_id: "Nhóm",
    priority: "Ưu tiên",
    state: "Trạng thái",
    assignee: "Phụ trách",
    warranty_bucket: "Bảo hành",
  })) {
    const value = filters[key];
    if (typeof value !== "string" || !value) continue;
    params.set(key, value);
    details.push([
      label,
      ["state", "warranty_bucket"].includes(key)
        ? ticketLabel(value)
        : value === "unassigned"
          ? "Chưa phân công"
          : value,
    ]);
  }
  const { source, scope } = reportLabels(r);
  if (typeof source !== "string" || typeof scope !== "string") return null;
  return {
    title: metricLabels[metric],
    at,
    total,
    days,
    stats,
    charts: charts.filter((c) => c.rows.length),
    details,
    scope,
    source,
    href: "/reports?" + params,
  };
}

const resultTitles = {
  ANSWER: "Trợ lý AI",
  DRAFT: "Bản nháp phản hồi",
  REFUSED: "Không thể thực hiện",
  NEEDS_INFORMATION: "Cần thêm thông tin",
} satisfies Record<AssistantResult["outcome"], string>;

const businessKinds = [
  "AdminSummary",
  "SlaOverview",
  "TaskQueue",
  "TicketList",
  "AssetList",
  "ApprovalList",
  "Workload",
  "Dispatch",
] as const;
const slots = [
  ...businessKinds,
  "Sources",
  "Report",
  "Clarify",
  "Knowledge",
  "Draft",
  "Users",
  "Confirmation",
  "ActionForm",
  "TicketDraft",
  "TicketCommand",
  "TaskCommand",
  "Proposal",
  "Plan",
  "Candidate",
  "Run",
  "Management",
  "ReportExplanation",
] as const;
export type Slot = (typeof slots)[number];
export type Component =
  | { id: string; component: Slot }
  | { id: string; component: "Column"; children: string[] }
  | { id: string; component: "Card"; child: string }
  | { id: string; component: "Text"; text: string };

const catalogId = "urn:itoh:a2ui:assistant:1";
export function surface(surfaceId: string, components: Component[]) {
  return {
    version: "1.0",
    createSurface: { surfaceId, catalogId, components },
  };
}
export function validatedNodes(
  message: ReturnType<typeof surface>,
  allowed: ReadonlySet<Slot>,
) {
  const { components, catalogId: id, surfaceId } = message.createSurface;
  if (
    message.version !== "1.0" ||
    id !== catalogId ||
    !surfaceId ||
    components.length > 512
  )
    return null;
  const nodes = new Map(components.map((n) => [n.id, n]));
  const seen = new Set<string>();
  function visit(key: string, depth: number): boolean {
    const n = nodes.get(key);
    if (
      !n ||
      typeof key !== "string" ||
      !key ||
      seen.has(key) ||
      depth > 8 ||
      Object.keys(n).length !== (slots.includes(n.component as Slot) ? 2 : 3)
    )
      return false;
    seen.add(key);
    switch (n.component) {
      case "Text":
        return typeof n.text === "string";
      case "Card":
        return visit(n.child, depth + 1);
      case "Column":
        return (
          Array.isArray(n.children) &&
          n.children.every((child) => visit(child, depth + 1))
        );
      default:
        return (
          slots.includes(n.component) &&
          allowed.has(n.component) &&
          key === n.component
        );
    }
  }
  return visit("root", 0) && seen.size === components.length ? nodes : null;
}
export function turnSlots(
  turn: AssistantResult,
  ctx: Context,
  report = snapshot(turn, ctx),
) {
  const allowed = new Set<Slot>();
  if (!canDisplay(turn, ctx) || ctx.demo) return allowed;
  if (turn.business) {
    allowed.add(turn.business.kind);
    return allowed;
  }
  if (turn.outcome === "NEEDS_INFORMATION") allowed.add("Clarify");
  if (turn.outcome === "REFUSED") allowed.add("Knowledge");
  if (
    turn.outcome === "DRAFT" &&
    ctx.ticket &&
    uuid.test(ctx.ticket) &&
    turn.citations.some((c) => {
      const r = reference(c);
      return r?.kind === "tickets" && r.id === ctx.ticket;
    })
  )
    allowed.add("Draft");
  if (
    turn.outcome === "ANSWER" &&
    ctx.role === "ADMIN" &&
    !turn.citations.length &&
    /cấp quyền|phân quyền|tạo người dùng/i.test(turn.question ?? "")
  )
    allowed.add("Users");
  if (report) allowed.add("Report");
  else if (
    turn.citations.length &&
    (turn.outcome === "ANSWER" || turn.outcome === "DRAFT")
  )
    allowed.add("Sources");
  return allowed;
}

// Model output stays literal text, never a component, URL or action.
export function turnSurface(
  turn: AssistantResult,
  ctx: Context,
  allowed = turnSlots(turn, ctx),
) {
  const body = ["title"];
  const components: Component[] = [
    {
      id: "root",
      component: "Column",
      children: turn.question ? ["question", "reply"] : ["reply"],
    },
    { id: "reply", component: "Card", child: "body" },
    { id: "body", component: "Column", children: body },
    {
      id: "title",
      component: "Text",
      text: ctx.demo ? "Trợ lý DEMO" : resultTitles[turn.outcome],
    },
  ];
  if (allowed.has("Report") && turn.question) {
    components.push({
      id: "question",
      component: "Text",
      text: metricLabels[turn.question],
    });
  } else {
    const lines = turn.content.trim().split(/\r?\n/);
    const start = lines.findIndex((line) => /^1[.)]\s+/.test(line));
    const steps: string[] = [];
    if (turn.outcome === "ANSWER" && start >= 0) {
      for (const line of lines.slice(start)) {
        const match = line.match(/^(\d+)[.)]\s+(.+)$/);
        if (!match || Number(match[1]) !== steps.length + 1) break;
        steps.push(match[2]);
      }
    }
    function addText(id: string, text: string) {
      if (!text.trim()) return;
      body.push(id);
      components.push({ id, component: "Text", text });
    }
    if (steps.length >= 2) {
      addText("intro", lines.slice(0, start).join("\n"));
      body.push("steps");
      const ids = steps.map((_, i) => "step-" + (i + 1));
      components.push({ id: "steps", component: "Column", children: ids });
      steps.forEach((text, i) => {
        const id = ids[i];
        components.push(
          { id, component: "Card", child: id + "-label" },
          { id: id + "-label", component: "Text", text },
        );
      });
      addText("note", lines.slice(start + steps.length).join("\n"));
    } else addText("answer", turn.content);

    if (turn.question)
      components.push({
        id: "question",
        component: "Text",
        text: turn.question,
      });
  }
  for (const component of allowed) {
    body.push(component);
    components.push({ id: component, component });
  }
  return surface(turn.conversation_id + "-" + turn.message_id, components);
}

export function formOptions(ctx: Context, internal: boolean) {
  const options = new Map<Slot, string>();
  if (!ctx.active || ctx.demo) return options;
  options.set("TicketDraft", "Tạo yêu cầu");
  if (ctx.ticket && uuid.test(ctx.ticket))
    options.set("TicketCommand", "Thao tác ticket liên quan");
  if (ctx.role !== "REQUESTER" && internal)
    options.set("TaskCommand", "Công việc IT trong ticket");
  return options;
}

type Panel = Exclude<SurfaceNode["component"], "Column">;
type Entry = [string, Panel];

// Bind only response-owned records. No URL, text or executable action is read from the layout.
function readPanels(
  wire: WireSurface,
  identifier: string,
  expected: Entry[],
): Entry[] | null {
  const body = wire?.createSurface;
  if (
    wire?.version !== "1.0" ||
    Object.keys(wire).length !== 2 ||
    body?.catalogId !== catalogId ||
    Object.keys(body).length !== 3 ||
    body.surfaceId !== identifier ||
    !Array.isArray(body.components) ||
    body.components.length !== expected.length + 1
  )
    return null;
  const [root, ...children] = body.components;
  if (
    root?.id !== "root" ||
    Object.keys(root).length !== 3 ||
    root.component !== "Column" ||
    !Array.isArray(root.children) ||
    root.children.length !== expected.length ||
    new Set(root.children).size !== expected.length
  )
    return null;
  const byId = new Map(children.map((n) => [n?.id, n]));
  const allowed = new Map(expected);
  const result: Entry[] = [];
  for (const key of root.children) {
    const node = byId.get(key);
    const panel = allowed.get(key);
    if (
      !panel ||
      node?.component !== panel ||
      node.children != null ||
      Object.keys(node).some(
        (k) => !["id", "component", "children"].includes(k),
      )
    )
      return null;
    result.push([key, panel]);
  }
  return result;
}

export function replyPanels(turn: AssistantResult, allowed: Set<Slot>) {
  if (turn.surface == null) return allowed;
  const expected: Entry[] = [["Message", "Message"]];
  if (turn.business) expected.push([turn.business.kind, turn.business.kind]);
  if (turn.outcome === "REFUSED") expected.push(["Knowledge", "Knowledge"]);
  if (turn.outcome === "DRAFT") expected.push(["Draft", "Draft"]);
  if (turn.outcome === "NEEDS_INFORMATION")
    expected.push(["Clarify", "Clarify"]);
  if (turn.citations.length && ["ANSWER", "DRAFT"].includes(turn.outcome))
    expected.push(["Sources", "Sources"]);
  const panels = readPanels(
    turn.surface,
    turn.conversation_id + "-" + turn.message_id,
    expected,
  );
  if (!panels || panels[0][1] !== "Message") return null;
  const slots = new Set<Slot>();
  for (const [, panel] of panels) {
    if (panel === "Message") {
      if (allowed.has("Users")) slots.add("Users");
      if (allowed.has("Report")) slots.add("Report");
    } else if (allowed.has(panel)) slots.add(panel);
  }
  return slots;
}

export function runPanels(data: WorkspaceRunDetail, role: Role, id: string) {
  if (!["ADMIN", "IT_MANAGER"].includes(role) || data.run.id !== id) return [];
  const entries: Entry[] = [["Plan", "Plan"]];
  for (const item of data.exceptions) {
    entries.push(["proposal-" + item.id, "Proposal"]);
    if (item.after_assignee_name || item.after_team_name)
      entries.push(["candidate-" + item.id, "Candidate"]);
  }
  return data.surface == null
    ? entries
    : (readPanels(data.surface, id, entries) ?? []);
}
