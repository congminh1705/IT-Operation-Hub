"use client";

import { PriorityBadge, PrioritySummary } from "@/components/ui/priority-badge";
import { useEffect, useMemo, useRef, useState, type FormEvent } from "react";
import { useQueryClient, useQueryState } from "@/app/providers";
import { Feedback } from "@/components/feedback/feedback";
import { Button } from "@/components/ui/button";
import type { TicketStatus, TicketView } from "@/lib/api/contract.generated";
import { createHttpAccountGateway } from "@/lib/api/http-account";
import { queryKey } from "@/lib/api/query-keys";
import type { UserView } from "@/lib/api/types";
import { RealTicketAttachments } from "./real-ticket-attachments";
import { RealDraftHandoff } from "@/features/assistant/real-draft-handoff";
import { RealTicketPlans } from "@/features/work/real-ticket-plans";
import "./ticket-detail.css";

const gateway = createHttpAccountGateway();
type CommentPage = {
  items: {
    id: string;
    author_id: string;
    content: string;
    visibility: "PUBLIC" | "INTERNAL";
    created_at: string;
  }[];
};
type Action = "comments" | "assignment" | "priority" | "transitions";
type RoutingOptions = {
  teams: { id: string; name: string }[];
  members: { id: string; name: string; team_id: string }[];
};
type Events = {
  items: {
    id: string;
    safe_summary: string;
    occurred_at: string;
    visibility: "PUBLIC" | "INTERNAL";
  }[];
};
const clockLabels = {
  within_target: "Trong hạn",
  at_risk: "Sắp tới hạn",
  breached: "Quá hạn",
  paused: "Tạm dừng",
  responded: "Đã phản hồi",
  resolved: "Đã giải quyết",
  stopped: "Đã dừng",
};

const ticketStates: Record<TicketStatus, string> = {
  New: "Mới",
  Open: "Đã mở",
  "In Progress": "Đang xử lý",
  Pending: "Đang chờ",
  Resolved: "Đã giải quyết",
  Closed: "Đã đóng",
  Cancelled: "Đã hủy",
};
function TicketContext({ value }: { value: string }) {
  const match = /^Impact: (LOW|MEDIUM|HIGH); Urgency: (LOW|MEDIUM|HIGH)$/.exec(
    value,
  );
  if (!match) return <p>{value}</p>;
  const levels: Record<string, string> = {
    LOW: "Thấp",
    MEDIUM: "Trung bình",
    HIGH: "Cao",
  };
  return (
    <dl className="ticket-levels">
      <div>
        <dt>Ảnh hưởng</dt>
        <dd>{levels[match[1]]}</dd>
      </div>
      <div>
        <dt>Khẩn cấp</dt>
        <dd>{levels[match[2]]}</dd>
      </div>
    </dl>
  );
}

function transitionOptions(row: TicketView, user: UserView): TicketStatus[] {
  const internal = "assignee_id" in row;
  const owner = row.requester_id === user.id;
  const manager = user.role === "ADMIN" || user.role === "IT_MANAGER";
  const worker =
    internal &&
    Boolean(row.assignee_id) &&
    (manager || row.assignee_id === user.id);
  const options: TicketStatus[] = [];
  if (row.status === "New" && internal) options.push("Open");
  if (
    ["New", "Open", "In Progress", "Pending"].includes(row.status) &&
    (manager || (row.status === "New" && owner))
  )
    options.push("Cancelled");
  if ((row.status === "Open" || row.status === "Pending") && worker)
    options.push("In Progress");
  if (row.status === "In Progress" && worker)
    options.push("Pending", "Resolved");
  if (row.status === "Resolved") {
    if (owner) options.push("Closed");
    if (owner || manager) options.push("In Progress");
  }
  if (row.status === "Closed" && manager) options.push("In Progress");
  return options;
}

export function RealTicketDetail({
  id,
  user,
  assistantDraft,
}: {
  id: string;
  user: UserView;
  assistantDraft?: { chatId: string; turnId: string };
}) {
  const client = useQueryClient();
  const path = `/api/v1/tickets/${encodeURIComponent(id)}` as const;
  const keys = useMemo(() => {
    const identity = {
      userId: user.id,
      scope: `real:${user.role}:${user.version}`,
    };
    return {
      ticket: queryKey(identity, "ticket-detail", { id }),
      comments: queryKey(identity, "ticket-comments", { id }),
      events: queryKey(identity, "ticket-events", { id }),
      routing: queryKey(identity, "ticket-routing", { id }),
    };
  }, [id, user]);
  const ticket = useQueryState<TicketView>(keys.ticket);
  const comments = useQueryState<CommentPage>(keys.comments);
  const events = useQueryState<Events>(keys.events);
  const routing = useQueryState<RoutingOptions>(keys.routing);
  const [teamId, setTeamId] = useState("");
  const manager = user.role === "ADMIN" || user.role === "IT_MANAGER";
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const [audience, setAudience] = useState<"PUBLIC" | "INTERNAL" | "history">(
    "PUBLIC",
  );
  const [drafts, setDrafts] = useState({ PUBLIC: "", INTERNAL: "" });
  const [preview, setPreview] = useState<"PUBLIC" | "INTERNAL" | null>(null);
  const pending = useRef<{ hash: string; key: string } | null>(null);
  const mounted = useRef(false);

  useEffect(() => {
    mounted.current = true;
    const detail = (signal: AbortSignal) =>
      gateway.readTicket<TicketView>(path, signal);
    const thread = (signal: AbortSignal) =>
      gateway.readTicket<CommentPage>(`${path}/comments`, signal);
    const timeline = (signal: AbortSignal) =>
      gateway.readTicket<Events>(`${path}/events`, signal);
    void client.fetch(keys.ticket, detail);
    void client.fetch(keys.comments, thread);
    void client.fetch(keys.events, timeline);
    if (manager)
      void client.fetch(keys.routing, (signal) =>
        gateway.readTicket<RoutingOptions>(
          `${path}/assignment-options`,
          signal,
        ),
      );
    const stopDetail = client.poll(keys.ticket, detail);
    const stopThread = client.poll(keys.comments, thread);
    const stopTimeline = client.poll(keys.events, timeline);
    return () => {
      mounted.current = false;
      stopDetail();
      stopThread();
      stopTimeline();
    };
  }, [client, keys, path, manager]);

  async function command(
    event: FormEvent<HTMLFormElement>,
    action: Action,
    body: Record<string, unknown>,
  ) {
    event.preventDefault();
    if (busy) return;
    const form = event.currentTarget;
    const hash = JSON.stringify([action, body]);
    const key =
      pending.current?.hash === hash
        ? pending.current.key
        : crypto.randomUUID();
    pending.current = { hash, key };
    setBusy(true);
    setMessage("");
    const result = await gateway.ticket(`${path}/${action}`, {
      method: "POST",
      body,
      key,
    });
    if (!mounted.current) return;
    setBusy(false);
    if (result.kind === "success") {
      pending.current = null;
      form.reset();
      if (action === "comments") {
        const sentTo = body.visibility === "INTERNAL" ? "INTERNAL" : "PUBLIC";
        setDrafts((current) => ({ ...current, [sentTo]: "" }));
        setPreview(null);
      }
      setMessage("Đã lưu thay đổi.");
    } else if (
      result.kind === "unknown" ||
      result.kind === "pending" ||
      result.kind === "unavailable"
    ) {
      setMessage(
        "Chưa xác nhận kết quả. Kiểm tra dữ liệu trước khi thử lại cùng nội dung.",
      );
    } else {
      pending.current = null;
      setMessage(`Không thể lưu thay đổi (${result.error.code}).`);
    }
    void client.fetch(keys.ticket, (signal) =>
      gateway.readTicket<TicketView>(path, signal),
    );
    void client.fetch(keys.comments, (signal) =>
      gateway.readTicket<CommentPage>(`${path}/comments`, signal),
    );
    void client.fetch(keys.events, (signal) =>
      gateway.readTicket<Events>(`${path}/events`, signal),
    );
    client.invalidate("notifications");
    client.invalidate("tickets");
  }

  if (ticket.status === "idle" || ticket.status === "pending")
    return <Feedback kind="loading" />;
  if (ticket.status !== "success") return <Feedback kind="error" />;
  const row = ticket.data;
  const internal = "internal_context" in row;
  const visibleAudience =
    internal && audience === "INTERNAL" ? "INTERNAL" : "PUBLIC";
  const showingHistory = audience === "history";
  const confirmingReply = preview === visibleAudience;
  const isOwner = row.requester_id === user.id;
  const transitions = transitionOptions(row, user);
  return (
    <div className="ticket-detail-grid">
      {isOwner && (row.status === "Pending" || row.status === "Resolved") && (
        <section className="ticket-next-action">
          <h2>
            {row.status === "Pending"
              ? "Yêu cầu đang chờ phản hồi"
              : "Kiểm tra kết quả xử lý"}
          </h2>
          {row.status === "Pending" ? (
            <p>
              Xem trao đổi mới nhất và bổ sung thông tin trong{" "}
              <a href="#ticket-reply">phần trao đổi</a>.
            </p>
          ) : (
            <p>
              Nếu vấn đề đã được giải quyết, chọn Closed. Nếu cần hỗ trợ thêm,
              chọn In Progress trong <a href="#ticket-actions">phần thao tác</a>
              .
            </p>
          )}
        </section>
      )}
      <div className="ticket-detail-stack">
        <section
          className="directory-panel directory-card"
          aria-label="Thông tin yêu cầu"
        >
          <h2>
            {row.code} · {row.title}
          </h2>
          <p className="ticket-detail-badges" data-status={row.status}>
            <span data-status={row.status}>{ticketStates[row.status]}</span>
            <PriorityBadge value={row.priority} />
          </p>
          <p className="ticket-draft-description">{row.description}</p>
          {internal && row.internal_context && (
            <TicketContext value={row.internal_context} />
          )}
          <RealTicketAttachments
            id={id}
            user={user}
            canUpload={isOwner || internal}
          />
        </section>
        <section
          id="ticket-reply"
          className="directory-panel directory-card ticket-reply"
        >
          <h3>Trao đổi</h3>
          <div
            className="ticket-history-controls"
            aria-label="Phạm vi trao đổi"
          >
            <Button
              type="button"
              variant="secondary"
              aria-pressed={!showingHistory && visibleAudience === "PUBLIC"}
              disabled={busy}
              onClick={() => setAudience("PUBLIC")}
            >
              Trao đổi công khai
            </Button>
            {internal && (
              <Button
                type="button"
                variant="secondary"
                aria-pressed={visibleAudience === "INTERNAL"}
                disabled={busy}
                onClick={() => setAudience("INTERNAL")}
              >
                Ghi chú nội bộ
              </Button>
            )}
            <Button
              type="button"
              variant="secondary"
              aria-pressed={showingHistory}
              disabled={busy}
              onClick={() => setAudience("history")}
            >
              Lịch sử
            </Button>
          </div>
          <p role="status">{message}</p>
          {showingHistory ? (
            events.status === "success" ? (
              <ol className="ticket-history-events">
                {events.data.items
                  .filter((item) => internal || item.visibility === "PUBLIC")
                  .map((item) => (
                    <li key={item.id}>
                      <time dateTime={item.occurred_at}>
                        {new Date(item.occurred_at).toLocaleString("vi-VN")}
                      </time>{" "}
                      <PrioritySummary text={item.safe_summary} />
                    </li>
                  ))}
              </ol>
            ) : (
              <Feedback
                kind={events.status === "error" ? "error" : "loading"}
              />
            )
          ) : (
            <>
              {comments.status === "success" && (
                <ul className="ticket-history-events">
                  {comments.data.items
                    .filter((comment) => comment.visibility === visibleAudience)
                    .map((comment) => (
                      <li key={comment.id}>
                        {comment.visibility === "INTERNAL" && (
                          <strong>Nội bộ · </strong>
                        )}
                        {comment.content}
                        <RealTicketAttachments
                          id={id}
                          commentId={comment.id}
                          user={user}
                          canUpload={comment.author_id === user.id}
                        />
                      </li>
                    ))}
                </ul>
              )}
              {comments.status === "error" && <Feedback kind="error" />}
              <form
                onSubmit={(event) => {
                  if (!confirmingReply) {
                    event.preventDefault();
                    if (drafts[visibleAudience].trim())
                      setPreview(visibleAudience);
                    return;
                  }
                  void command(event, "comments", {
                    content: drafts[visibleAudience],
                    visibility: visibleAudience,
                  });
                }}
              >
                {confirmingReply ? (
                  <section aria-label="Xem trước phản hồi">
                    <h4>
                      {visibleAudience === "INTERNAL"
                        ? "Ghi chú nội bộ"
                        : "Phản hồi công khai"}
                    </h4>
                    <p className="ticket-reply-preview">
                      {drafts[visibleAudience]}
                    </p>
                    <Button
                      type="button"
                      variant="secondary"
                      disabled={busy}
                      onClick={() => setPreview(null)}
                    >
                      Quay lại chỉnh sửa
                    </Button>
                  </section>
                ) : (
                  <label>
                    Phản hồi
                    <textarea
                      className="ticket-reply-input"
                      name="content"
                      required
                      maxLength={10000}
                      disabled={busy}
                      value={drafts[visibleAudience]}
                      onChange={(event) =>
                        setDrafts({
                          ...drafts,
                          [visibleAudience]: event.target.value,
                        })
                      }
                    />
                  </label>
                )}
                {assistantDraft && !confirmingReply && (
                  <RealDraftHandoff
                    ticketId={id}
                    chatId={assistantDraft.chatId}
                    turnId={assistantDraft.turnId}
                    visibility={visibleAudience}
                    composerText={drafts[visibleAudience]}
                    onInsert={(content) =>
                      setDrafts((current) =>
                        current[visibleAudience]
                          ? current
                          : { ...current, [visibleAudience]: content },
                      )
                    }
                  />
                )}
                <Button type="submit" disabled={busy}>
                  {confirmingReply ? "Xác nhận gửi" : "Xem trước phản hồi"}
                </Button>
              </form>
            </>
          )}
        </section>
      </div>
      <aside className="ticket-detail-stack">
        {internal && (
          <RealTicketPlans
            id={id}
            user={user}
            ticketVersion={row.version}
            onActivate={() =>
              client.refresh(keys.ticket, (signal) =>
                gateway.readTicket<TicketView>(path, signal),
              )
            }
          />
        )}
        <section
          className="directory-panel directory-card ticket-sla"
          aria-label="Cam kết hỗ trợ"
        >
          <h3>Cam kết hỗ trợ</h3>
          {(
            [
              ["Phản hồi đầu", row.sla.response],
              ["Giải quyết", row.sla.resolution],
            ] as const
          ).map(([name, clock]) => (
            <section
              key={name}
              className="ticket-sla-clock"
              data-status={clock.label === "at_risk" ? "risk" : clock.label}
            >
              <h4>{name}</h4>
              <strong>{clockLabels[clock.label]}</strong>
              <p>
                {Math.floor(clock.elapsed_seconds / 60)} /{" "}
                {Math.floor(clock.budget_seconds / 60)} phút
              </p>
              {clock.breached && (
                <p className="ticket-sla-breach">Đã ghi nhận quá hạn</p>
              )}
            </section>
          ))}
          {row.sla.breach_history.length > 0 && (
            <div>
              <h4>Lịch sử quá hạn</h4>
              <ul className="ticket-history-events">
                {row.sla.breach_history.map((breach) => (
                  <li
                    key={`${breach.clock_type}:${breach.adjustment_revision}`}
                  >
                    {breach.clock_type === "response"
                      ? "Phản hồi đầu"
                      : "Giải quyết"}{" "}
                    ·{" "}
                    <time dateTime={breach.crossed_at ?? breach.detected_at}>
                      {new Date(
                        breach.crossed_at ?? breach.detected_at,
                      ).toLocaleString("vi-VN")}
                    </time>
                  </li>
                ))}
              </ul>
            </div>
          )}
        </section>
        <section
          className="directory-panel directory-card"
          aria-label="Thao tác"
          id="ticket-actions"
        >
          <h3>Thao tác</h3>
          {internal &&
            !manager &&
            row.assignee_id === null &&
            (row.status === "New" || row.status === "Open") && (
              <form
                onSubmit={(event) =>
                  void command(event, "assignment", {
                    expectedVersion: row.version,
                    team_id: row.team_id,
                    assignee_id: user.id,
                  })
                }
              >
                <Button type="submit" disabled={busy}>
                  Nhận yêu cầu
                </Button>
              </form>
            )}
          {manager && internal && (
            <form
              onSubmit={(event) => {
                const fields = new FormData(event.currentTarget);
                void command(event, "priority", {
                  ...Object.fromEntries(fields),
                  expectedVersion: row.version,
                });
              }}
            >
              <label>
                Ưu tiên
                <select name="priority" defaultValue={row.priority}>
                  {["P1", "P2", "P3", "P4"].map((value) => (
                    <option key={value} data-priority={value}>
                      {value}
                    </option>
                  ))}
                </select>
              </label>
              <label>
                Lý do
                <input name="reason" required minLength={10} />
              </label>
              <Button type="submit" disabled={busy}>
                Lưu ưu tiên
              </Button>
            </form>
          )}
          {manager &&
            internal &&
            routing.status === "success" &&
            row.status !== "Cancelled" && (
              <form
                onSubmit={(event) => {
                  const fields = new FormData(event.currentTarget);
                  void command(event, "assignment", {
                    team_id: fields.get("team_id"),
                    assignee_id: fields.get("assignee_id") || null,
                    reason: fields.get("reason"),
                    expectedVersion: row.version,
                  });
                }}
              >
                <label>
                  Nhóm phụ trách
                  <select
                    name="team_id"
                    value={teamId || row.team_id}
                    onChange={(event) => setTeamId(event.target.value)}
                    required
                  >
                    {routing.data.teams.map((team) => (
                      <option key={team.id} value={team.id}>
                        {team.name}
                      </option>
                    ))}
                  </select>
                </label>
                <label>
                  Người phụ trách
                  <select
                    name="assignee_id"
                    key={teamId || row.team_id}
                    defaultValue={
                      (teamId || row.team_id) === row.team_id
                        ? (row.assignee_id ?? "")
                        : ""
                    }
                  >
                    <option value="">Chưa phân công</option>
                    {routing.data.members
                      .filter(
                        (member) => member.team_id === (teamId || row.team_id),
                      )
                      .map((member) => (
                        <option key={member.id} value={member.id}>
                          {member.name}
                        </option>
                      ))}
                  </select>
                </label>
                <label>
                  Lý do phân công
                  <input name="reason" required minLength={10} />
                </label>
                <Button type="submit" disabled={busy}>
                  Lưu phân công
                </Button>
              </form>
            )}
          {transitions.length > 0 && (
            <form
              onSubmit={(event) => {
                const fields = new FormData(event.currentTarget);
                void command(event, "transitions", {
                  ...Object.fromEntries(fields),
                  expectedVersion: row.version,
                });
              }}
            >
              <label>
                Trạng thái
                <select name="target_status">
                  {transitions.map((value) => (
                    <option key={value}>{value}</option>
                  ))}
                </select>
              </label>
              <label>
                Lý do
                <input name="reason" />
              </label>
              <label>
                Ghi chú công khai
                <textarea
                  className="ticket-reply-input"
                  name="public_message"
                />
              </label>
              <Button type="submit" disabled={busy}>
                Cập nhật trạng thái
              </Button>
            </form>
          )}
        </section>
      </aside>
    </div>
  );
}
