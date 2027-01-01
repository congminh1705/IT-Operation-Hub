import Link from "next/link";
import type { ReactNode } from "react";
import type { AssistantResult } from "@/lib/api/contract.generated";
import { Icon } from "@/components/layout/icon";

import { Fragment } from "react";
import {
  surface,
  validatedNodes,
  turnSurface,
  turnSlots,
  replyPanels,
  canDisplay,
  isReport,
  snapshot,
  type Slot,
  type Context,
} from "./surface-catalog";

function renderSurface(
  message: ReturnType<typeof surface>,
  allowed: Set<Slot>,
  bindings: Partial<Record<Slot, ReactNode>>,
  fallback: ReactNode,
  outcome?: AssistantResult["outcome"],
) {
  const nodes = validatedNodes(message, allowed);
  if (!nodes) return fallback;
  function renderNode(id: string): ReactNode {
    const node = nodes!.get(id);
    if (!node) return null;
    switch (node.component) {
      case "Column":
        if (!outcome)
          return <Fragment key={id}>{node.children.map(renderNode)}</Fragment>;
        if (id === "steps")
          return (
            <ol key={id} className="chat-steps">
              {node.children.map(renderNode)}
            </ol>
          );
        return <div key={id}>{node.children.map(renderNode)}</div>;
      case "Card":
        if (id !== "reply") return <li key={id}>{renderNode(node.child)}</li>;
        return (
          <div key={id} className="chat-answer" data-outcome={outcome}>
            {renderNode(node.child)}
          </div>
        );
      default:
        return <Fragment key={id}>{bindings[node.component]}</Fragment>;
      case "Text":
        return id === "title" ? (
          <strong key={id}>
            <Icon name="ai" />
            {node.text}
          </strong>
        ) : (
          <p
            key={id}
            className={
              id === "question"
                ? "chat-question"
                : id === "note"
                  ? "chat-note"
                  : undefined
            }
          >
            {node.text}
          </p>
        );
    }
  }
  return renderNode("root");
}

export function HostSurface({
  kind,
  children,
}: {
  kind: Extract<
    Slot,
    | "Proposal"
    | "Run"
    | "ActionForm"
    | "Confirmation"
    | "Management"
    | "ReportExplanation"
  >;
  children: ReactNode;
}) {
  const message = surface(kind, [
    { id: "root", component: "Column", children: [kind] },
    { id: kind, component: kind },
  ]);
  return renderSurface(message, new Set([kind]), { [kind]: children }, null);
}

export function AssistantSurface({
  turn,
  context,
  bindings = {},
}: {
  turn: AssistantResult;
  context: Context;
  bindings?: Partial<Record<Slot, ReactNode>>;
}) {
  if (!canDisplay(turn, context))
    return <p>Không thể hiển thị với quyền hiện tại.</p>;
  const report = snapshot(turn, context);
  const allowed = replyPanels(turn, turnSlots(turn, context, report));
  if (isReport(turn) && (!report || !allowed))
    return (
      <p role="status">
        Không thể xác minh số liệu. <Link href="/reports">Mở báo cáo</Link>
      </p>
    );
  if (!allowed)
    return (
      <>
        <p>{turn.question}</p>
        <p>{turn.content}</p>
        <small>Không thể xác minh bố cục. Các thao tác đã được ẩn.</small>
      </>
    );
  return renderSurface(
    turnSurface(turn, context, allowed),
    allowed,
    {
      ...bindings,
      Report: report && (
        <section className="chat-metric">
          <strong>{report.title}</strong>
          <p>
            Thời điểm dữ liệu ·{" "}
            <time dateTime={report.at}>
              {new Date(report.at).toLocaleString("vi-VN", {
                timeZone: "Asia/Ho_Chi_Minh",
              })}{" "}
              GMT+7
            </time>
          </p>
          <dl>
            {report.stats.map(([label, value]) => (
              <Fragment key={label}>
                <dt>{label}</dt>
                <dd>{value}</dd>
              </Fragment>
            ))}
            <dt>Tổng số bản ghi hoặc nhóm</dt>
            <dd>{report.total?.toLocaleString("vi-VN") ?? "Chưa biết"}</dd>
          </dl>
          {report.total === 0 && <p>Không có dữ liệu cho bộ lọc này.</p>}
          {report.charts.map(({ label, rows }) => {
            const peak = rows.reduce((max, row) => Math.max(max, row.total), 1);
            return (
              <figure key={label}>
                <figcaption>{label}</figcaption>
                {rows.map((row, i) => (
                  <div key={i}>
                    <span>{row.key}</span>
                    <meter
                      aria-label={row.key}
                      min={0}
                      max={peak}
                      value={row.total}
                    />
                    <b>{row.total}</b>
                  </div>
                ))}
              </figure>
            );
          })}
          <details>
            <summary>Nguồn và bộ lọc</summary>
            <dl>
              <dt>Nguồn</dt>
              <dd>{report.source}</dd>
              <dt>Phạm vi</dt>
              <dd>{report.scope}</dd>
              {report.details.map(([label, value]) => (
                <Fragment key={label}>
                  <dt>{label}</dt>
                  <dd>{value}</dd>
                </Fragment>
              ))}
            </dl>
            <Link href={report.href}>Mở báo cáo gốc</Link>
          </details>
        </section>
      ),
    },
    <>
      <p>{turn.question}</p>
      <p>{turn.content}</p>
    </>,
    turn.outcome,
  );
}

export function CommandSurface({
  options,
  selected,
  forms,
}: {
  options: ReadonlyMap<Slot, string>;
  selected: string;
  forms: Record<"TicketDraft" | "TicketCommand" | "TaskCommand", ReactNode>;
}) {
  const key = Array.from(options.keys()).find((name) => name === selected);
  if (!key) return <p>Thao tác không còn khả dụng với quyền hiện tại.</p>;
  return renderSurface(
    surface("command", [
      { id: "root", component: "Column", children: [key] },
      { id: key, component: key },
    ]),
    new Set(options.keys()),
    forms,
    null,
  );
}
