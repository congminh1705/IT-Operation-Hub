"use client";

import Link from "next/link";
import { RealConfirmedActions } from "./real-confirmed-actions";
import {
  RealAssistantActivity,
  RealManagementForms,
} from "./real-assistant-activity";
import { RealRecordChoices } from "./real-record-choices";
import { useEffect, useRef, useState, type FormEvent } from "react";
import { useRouter } from "next/navigation";
import { Button } from "@/components/ui/button";
import type { UserView } from "@/lib/api/types";
import type {
  AssistantResult,
  ConversationView,
  ConversationPage,
  AssistantSettings,
} from "@/lib/api/contract.generated";
import { usePrivateTransport, usePrivateRead } from "./real-private-read";
import {
  useAutomationCommand,
  AutomationCommandFooter,
  AutomationReadFeedback,
  AutomationPaging,
} from "@/features/automation/real-automation-shared";
import "../automation/automation.css";
import "./assistant.css";

export function RealAssistant({ user, id }: { user: UserView; id?: string }) {
  const [tab, setTab] = useState("chat");
  return (
    <div
      className="assistant-composition"
      data-tab={tab}
      data-has-activity={true}
    >
      <nav
        className="assistant-mobile-switch automation-actions"
        aria-label="Vùng làm việc AI"
      >
        <Button aria-pressed={tab === "chat"} onClick={() => setTab("chat")}>
          Hội thoại
        </Button>
        <Button
          aria-pressed={tab === "activity"}
          onClick={() => setTab("activity")}
        >
          Hoạt động
        </Button>
      </nav>
      <div className="assistant-composition-grid">
        <div className="assistant-chat-pane" id="assistant-chat-pane">
          <div className="automation assistant-workspace">
            <ChatHistory user={user} />
            <section className="automation-panel assistant-chat">
              <h2>Trợ lý AI</h2>
              <p>
                Hội thoại riêng của bạn; luôn xác nhận trước khi ghi nghiệp vụ.
              </p>
              {id ? (
                <ChatThread key={id} user={user} id={id} />
              ) : (
                <>
                  <nav
                    className="assistant-shortcuts"
                    aria-label="Lối tắt công việc"
                  >
                    <Link href="/tickets?scope=mine">Xem yêu cầu của tôi</Link>
                    <Link href="/tickets/new">Tạo yêu cầu</Link>
                    <Link href="/knowledge">Tìm hướng dẫn</Link>
                    {user.role === "REQUESTER" ? (
                      <Link href="/assets?scope=mine">Thiết bị của tôi</Link>
                    ) : user.role === "TECHNICIAN" ? (
                      <Link href="/work?scope=mine">Việc được giao</Link>
                    ) : (
                      <Link href="/reports">Xem báo cáo</Link>
                    )}
                  </nav>
                  <NewConversation user={user} />
                </>
              )}
            </section>
            <aside className="automation-panel assistant-context">
              <h3>Nguồn và công việc</h3>
              <Link href="/knowledge">Kho kiến thức</Link>
              <Link href="/tickets/new">Tạo yêu cầu bằng biểu mẫu</Link>
              <p>Chat không cấp thêm quyền hoặc quyền chạy nền.</p>
            </aside>
          </div>
          <RealManagementForms user={user} />
        </div>
        <RealAssistantActivity user={user} />
      </div>
      <Button variant="secondary" onClick={() => setTab("chat")}>
        Về hội thoại
      </Button>
    </div>
  );
}
function ChatHistory({ user }: { user: UserView }) {
  const [page, setPage] = useState(1);
  const result = usePrivateRead<ConversationPage>(
    user,
    `/api/v1/assistant/conversations?page=${page}&page_size=10`,
  );
  return (
    <aside className="automation-panel assistant-history">
      <h2>Hội thoại của tôi</h2>
      <Link className="ui-button" href="/assistant">
        Hội thoại mới
      </Link>
      <AutomationReadFeedback
        status={result.state.status}
        refresh={result.refresh}
      />
      {(result.state.status === "success" ||
        result.state.status === "empty") && (
        <>
          <ul>
            {result.state.data.items.map((c) => (
              <li key={c.id}>
                <Link href={`/assistant?id=${c.id}`}>
                  {c.visibility === "INTERNAL" ? "Nội bộ" : "Cá nhân"} ·{" "}
                  {c.id.slice(0, 8)}
                </Link>
              </li>
            ))}
          </ul>
          <AutomationPaging
            page={page}
            total={result.state.data.total}
            size={10}
            onChange={setPage}
          />
        </>
      )}
    </aside>
  );
}
function NewConversation({ user }: { user: UserView }) {
  const privateGateway = usePrivateTransport();
  const router = useRouter();
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const [locked, setLocked] = useState(false);
  const active = useRef(false);
  useEffect(() => {
    active.current = true;
    return () => {
      active.current = false;
    };
  }, []);
  const receipt = useRef<{ key: string; body: Record<string, unknown> } | null>(
    null,
  );
  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (busy) return;
    const values = Object.fromEntries(new FormData(e.currentTarget));
    receipt.current ??= {
      key: crypto.randomUUID(),
      body: {
        visibility: values.visibility,
        ...(values.ticket_id ? { ticket_id: values.ticket_id } : {}),
      },
    };
    setLocked(true);
    setBusy(true);
    const result = await privateGateway.ticket<ConversationView>(
      "/api/v1/assistant/conversations",
      { method: "POST", ...receipt.current },
    );
    if (!active.current) return;
    setBusy(false);
    if (result.kind === "success") {
      router.push(`/assistant?id=${result.data.id}`);
    } else if (["unknown", "pending", "unavailable"].includes(result.kind))
      setMessage("Chưa xác nhận kết quả. Thử lại cùng nội dung.");
    else {
      receipt.current = null;
      setLocked(false);
      setMessage("Không thể mở hội thoại trong phạm vi hiện tại.");
    }
  }
  return (
    <form className="assistant-start" onSubmit={submit}>
      <div className="assistant-welcome">
        <svg
          aria-hidden="true"
          viewBox="0 0 32 32"
          width="40"
          height="40"
          fill="none"
          stroke="currentColor"
          strokeWidth="1.6"
        >
          <path d="M14 5Q15 17 26 18Q15 19 14 30Q13 19 2 18Q13 17 14 5ZM25 2V12M20 7H30" />
        </svg>
        <h3>Tôi có thể giúp gì cho bạn?</h3>
      </div>
      <fieldset disabled={busy || locked}>
        <label>
          Phạm vi
          <select name="visibility">
            <option value="PUBLIC">Cá nhân</option>
            {user.role !== "REQUESTER" && (
              <option value="INTERNAL">Nội bộ ticket được phép</option>
            )}
          </select>
        </label>
        <RealRecordChoices
          user={user}
          path="/api/v1/tickets"
          name="ticket_id"
          label="Ticket liên quan (không bắt buộc cho cá nhân)"
        />
      </fieldset>
      <p role="status">{message}</p>
      <Button type="submit" disabled={busy}>
        Mở hội thoại
      </Button>
    </form>
  );
}
function ChatThread({ user, id }: { user: UserView; id: string }) {
  const privateGateway = usePrivateTransport();
  const router = useRouter();
  const active = useRef(false);
  useEffect(() => {
    active.current = true;
    return () => {
      active.current = false;
    };
  }, []);
  const path =
    `/api/v1/assistant/conversations/${encodeURIComponent(id)}` as const;
  const conversation = usePrivateRead<ConversationView>(user, path);
  const [page, setPage] = useState(1);
  const [cards, setCards] = useState<ConversationView | null>(null);
  const history = usePrivateRead<{ items: AssistantResult[]; total: number }>(
    user,
    `${path}/messages?page=${page}&page_size=10`,
  );
  const availability = usePrivateRead<{ enabled: boolean; available: boolean }>(
    user,
    "/api/v1/assistant/availability",
  );
  const [text, setText] = useState("");
  const [intent, setIntent] = useState("answer");
  const [busy, setBusy] = useState(false);
  const [unknown, setUnknown] = useState(false);
  const [message, setMessage] = useState("");
  const [confirmDelete, setConfirmDelete] = useState(false);
  const receipt = useRef<{ key: string; body: Record<string, unknown> } | null>(
    null,
  );
  const deleteKey = useRef("");
  const authorized =
    (conversation.state.status === "success" ||
      conversation.state.status === "empty") &&
    (history.state.status === "success" || history.state.status === "empty");
  async function send(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (busy || !authorized) return;
    if (!receipt.current) {
      if (
        conversation.state.status !== "success" &&
        conversation.state.status !== "empty"
      )
        return;
      receipt.current = {
        key: crypto.randomUUID(),
        body: {
          content: text,
          expectedVersion: conversation.state.data.version,
          ...(intent !== "answer" && conversation.state.data.ticket_id
            ? { ticket_action: intent }
            : {}),
        },
      };
    }
    setBusy(true);
    const result = await privateGateway.ticket<AssistantResult>(
      `${path}/messages`,
      { method: "POST", ...receipt.current },
    );
    if (!active.current) return;
    if (result.kind === "success") {
      receipt.current = null;
      setUnknown(false);
      setText("");
      setMessage(
        "Đã nhận kết quả; đang kiểm tra lại lịch sử và nguồn hiện tại.",
      );
    } else if (["unknown", "pending", "unavailable"].includes(result.kind)) {
      setUnknown(true);
      setMessage(
        "Chưa xác nhận kết quả. Nội dung và mã gửi được giữ nguyên; biểu mẫu thủ công vẫn sử dụng được.",
      );
    } else {
      receipt.current = null;
      setUnknown(false);
      setMessage(`Không thể gửi (${result.kind}). Bản nháp được giữ lại.`);
    }
    await Promise.all([conversation.refresh(), history.refresh()]);
    setBusy(false);
  }
  async function remove() {
    if (busy) return;
    if (!confirmDelete) {
      setConfirmDelete(true);
      return;
    }
    setBusy(true);
    deleteKey.current ||= crypto.randomUUID();
    const result = await privateGateway.ticket(path, {
      method: "DELETE",
      key: deleteKey.current,
    });
    if (!active.current) return;
    if (result.kind === "success") router.push("/assistant");
    else {
      setMessage(
        "Chưa xác nhận đã xóa. Thử lại cùng thao tác; không ảnh hưởng ticket hoặc automation.",
      );
      setBusy(false);
    }
  }
  return (
    <>
      <AutomationReadFeedback
        status={conversation.state.status}
        refresh={conversation.refresh}
      />
      <AutomationReadFeedback
        status={history.state.status}
        refresh={history.refresh}
      />
      {authorized && (
        <>
          <p>
            Phiên bản hội thoại{" "}
            {(conversation.state.status === "success" ||
              conversation.state.status === "empty") &&
              conversation.state.data.version}
          </p>
          <ul className="assistant-messages">
            {(history.state.status === "success" ||
              history.state.status === "empty") &&
              history.state.data.items.map((m) => (
                <li key={m.message_id}>
                  <p>{m.content}</p>
                  {m.question && <p>{m.question}</p>}
                  <p>{m.outcome}</p>
                  {m.outcome === "DRAFT" &&
                    (conversation.state.status === "success" ||
                      conversation.state.status === "empty") &&
                    conversation.state.data.ticket_id && (
                      <Link
                        href={`/tickets/${conversation.state.data.ticket_id}?assistant_chat=${id}&assistant_turn=${m.message_id}`}
                      >
                        Mở ô phản hồi và kiểm tra bản nháp
                      </Link>
                    )}
                  <ul>
                    {m.citations.map((c) => (
                      <li key={c.source_reference}>
                        <VerifiedCitation user={user} citation={c} />
                      </li>
                    ))}
                  </ul>
                </li>
              ))}
          </ul>
          {(history.state.status === "success" ||
            history.state.status === "empty") && (
            <AutomationPaging
              page={page}
              total={history.state.data.total}
              size={10}
              onChange={setPage}
            />
          )}
        </>
      )}
      <form onSubmit={send}>
        <p>Không nhập mật khẩu, API key hoặc thông tin bí mật vào hội thoại.</p>
        {authorized &&
          (conversation.state.status === "success" ||
            conversation.state.status === "empty") &&
          conversation.state.data.ticket_id && (
            <label>
              Hỗ trợ theo ticket
              <select
                value={intent}
                disabled={busy || unknown}
                onChange={(e) => setIntent(e.target.value)}
              >
                <option value="answer">Tra cứu kiến thức</option>
                <option value="summary">Tóm tắt ticket theo quyền</option>
                {user.role !== "REQUESTER" && (
                  <option value="reply_draft">Soạn bản nháp phản hồi</option>
                )}
              </select>
            </label>
          )}
        <label>
          Nhắn cho Trợ lý AI
          <textarea
            value={text}
            onChange={(e) => setText(e.target.value)}
            required
            maxLength={200}
            disabled={busy || unknown}
          />
        </label>
        <p role="status">{message}</p>
        <p>
          {availability.state.status === "success" ||
          availability.state.status === "empty"
            ? availability.state.data.available
              ? "Trợ lý sẵn sàng"
              : "Trợ lý chưa khả dụng. Bạn vẫn có thể dùng biểu mẫu thủ công."
            : "Chưa xác minh trạng thái trợ lý."}
        </p>
        <Button
          type="submit"
          disabled={
            busy ||
            !authorized ||
            (!unknown &&
              (!(
                availability.state.status === "success" ||
                availability.state.status === "empty"
              ) ||
                !availability.state.data.available))
          }
        >
          {unknown ? "Kiểm tra lại kết quả" : "Gửi cho trợ lý"}
        </Button>
      </form>
      {authorized &&
        (conversation.state.status === "success" ||
          conversation.state.status === "empty") && (
          <Button
            variant="secondary"
            onClick={() =>
              setCards(
                conversation.state.status === "success" ||
                  conversation.state.status === "empty"
                  ? conversation.state.data
                  : null,
              )
            }
          >
            Mở thẻ hành động có xác nhận
          </Button>
        )}
      {cards && (
        <fieldset disabled={!authorized}>
          <RealConfirmedActions
            user={user}
            conversation={cards}
            readable={authorized}
          />
        </fieldset>
      )}
      <Link className="ui-button" href="/tickets/new">
        Tạo yêu cầu bằng biểu mẫu
      </Link>
      <Button
        variant="danger"
        disabled={busy || unknown}
        onClick={() => void remove()}
      >
        {confirmDelete ? "Xác nhận xóa hội thoại" : "Xóa hội thoại"}
      </Button>
    </>
  );
}
function VerifiedCitation({
  user,
  citation,
}: {
  user: UserView;
  citation: AssistantResult["citations"][number];
}) {
  const match = /^\/api\/v1\/knowledge\/([0-9a-f-]{36})\/versions\/(\d+)$/.exec(
    citation.source_reference,
  );
  return match ? (
    <VerifiedKnowledgeLink
      user={user}
      id={match[1]}
      version={Number(match[2])}
    />
  ) : (
    <span>Nguồn cần mở lại trong chức năng gốc để kiểm tra quyền.</span>
  );
}
function VerifiedKnowledgeLink({
  user,
  id,
  version,
}: {
  user: UserView;
  id: string;
  version: number;
}) {
  const source = usePrivateRead<{ title: string }>(
    user,
    `/api/v1/knowledge/${id}/versions/${version}`,
  );
  return source.state.status === "success" ||
    source.state.status === "empty" ? (
    <Link href={`/knowledge?id=${id}&version=${version}`}>
      {source.state.data.title} · v{version}
    </Link>
  ) : (
    <span>Nguồn không còn khả dụng hoặc chưa xác minh được.</span>
  );
}
export function RealAssistantSettings({ user }: { user: UserView }) {
  const result = usePrivateRead<AssistantSettings>(
    user,
    "/api/v1/admin/assistant",
  );
  const [snapshot, setSnapshot] = useState<AssistantSettings | null>(null);
  return (
    <div className="automation">
      <AutomationReadFeedback
        status={result.state.status}
        refresh={result.refresh}
      />
      {(result.state.status === "success" ||
        result.state.status === "empty") && (
        <div className="assistant-settings">
          <section className="automation-panel">
            <h2>Cấu hình trợ lý</h2>
            <p>
              {result.state.data.enabled ? "Đã bật" : "Đã tắt"} ·{" "}
              {result.state.data.available ? "Khả dụng" : "Chưa khả dụng"}
            </p>
            <p>
              {result.state.data.provider_configured
                ? "Nhà cung cấp đã được xác minh"
                : "Chưa xác minh nhà cung cấp; không thể nhận là trợ lý đang hoạt động."}
            </p>
            <Button
              onClick={() =>
                setSnapshot(
                  result.state.status === "success" ||
                    result.state.status === "empty"
                    ? result.state.data
                    : null,
                )
              }
            >
              Thay đổi cấu hình
            </Button>
          </section>
          <aside className="automation-panel">
            <h2>Phạm vi truy xuất</h2>
            <p>Trợ lý chỉ sử dụng nguồn mà người hỏi có quyền đọc.</p>
            <p>
              Bật trợ lý không thay đổi quyền truy cập ticket hoặc quyền phê
              duyệt.
            </p>
          </aside>
        </div>
      )}
      {snapshot && (
        <SettingsCommand
          key={snapshot.version}
          snapshot={snapshot}
          refresh={result.refresh}
        />
      )}
    </div>
  );
}
function SettingsCommand({
  snapshot,
  refresh,
}: {
  snapshot: AssistantSettings;
  refresh: () => Promise<void>;
}) {
  const command = useAutomationCommand();
  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const data = new FormData(e.currentTarget);
    await command.submit(
      {
        path: "/api/v1/admin/assistant",
        method: "PATCH",
        body: {
          expectedVersion: snapshot.version,
          enabled: data.get("enabled") === "on",
          reason: data.get("reason"),
        },
      },
      refresh,
    );
  }
  return (
    <form onSubmit={submit} className="automation-panel">
      <fieldset disabled={command.locked}>
        <label>
          <input
            name="enabled"
            type="checkbox"
            defaultChecked={snapshot.enabled}
          />
          Bật trợ lý
        </label>
        <label>
          Lý do
          <textarea name="reason" required minLength={10} maxLength={500} />
        </label>
      </fieldset>
      <AutomationCommandFooter command={command} label="Xem trước cấu hình" />
    </form>
  );
}
