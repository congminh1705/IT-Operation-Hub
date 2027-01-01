"use client";
import { reference } from "./surface-catalog";

import { Icon } from "@/components/layout/icon";
import { BusinessReply } from "./business-reply";
import { AssistantSurface } from "./assistant-surface";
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
import "./workspace-final.css";

export function RealAssistant({ user, id }: { user: UserView; id?: string }) {
  const [tab, setTab] = useState("chat");
  return (
    <div
      className="assistant-composition ai-final"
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
            <ChatHistory key={id ?? "new"} user={user} />
            <section
              className="automation-panel assistant-chat"
              aria-label="Hội thoại"
            >
              {id ? (
                <ChatThread key={id} user={user} id={id} />
              ) : (
                <NewConversation user={user} />
              )}
            </section>
            <div className="ai-toolbox">
              <section className="ai-tools">
                <header>
                  <Icon name="ai" />
                  <div>
                    <h2>Tiện ích trợ lý AI</h2>
                    <p>
                      {id
                        ? "Hội thoại riêng của bạn"
                        : "Mở nhanh các công cụ theo vai trò của bạn."}
                    </p>
                  </div>
                </header>
                {(!id || user.role !== "TECHNICIAN") && (
                  <Shortcuts
                    user={user}
                    showProgress={() => setTab("activity")}
                  />
                )}
              </section>
              <aside className="ai-resources">
                <h3>Nguồn và công việc</h3>
                <div>
                  <Link href="/knowledge">
                    <Icon name="folder" />
                    Kho kiến thức
                  </Link>
                  <Link href="/tickets?scope=mine">
                    <Icon name="inbox" />
                    Xem yêu cầu của tôi
                  </Link>
                  {user.role === "REQUESTER" && (
                    <Link href="/assets?scope=mine">
                      <Icon name="toolbox" />
                      Thiết bị của tôi
                    </Link>
                  )}
                  <Link href="/tickets/new">
                    <Icon name="ticket" />
                    Tạo yêu cầu bằng biểu mẫu
                  </Link>
                </div>
              </aside>
              <RealManagementForms user={user} />
              <p className="ai-permission-note">
                <Icon name="lock" />
                Chat không cấp thêm quyền hoặc quyền chạy nền.
              </p>
            </div>
          </div>
        </div>
        <RealAssistantActivity user={user} />
      </div>
      <Button
        className="ai-back"
        variant="secondary"
        onClick={() => setTab("chat")}
      >
        Về hội thoại
      </Button>
    </div>
  );
}
function Shortcuts({
  user,
  showProgress,
}: {
  user: UserView;
  showProgress: () => void;
}) {
  const links =
    user.role === "REQUESTER"
      ? ([
          ["ticket", "Tạo yêu cầu", "/tickets/new"],
          ["inbox", "Theo dõi yêu cầu", "#assistant-activity-pane"],
          ["users", "Trả lời IT", "/tickets?scope=mine"],
          ["folder", "Tìm hướng dẫn", "/knowledge"],
        ] as const)
      : user.role === "TECHNICIAN"
        ? ([
            ["inbox", "Yêu cầu nhóm", "/tickets?scope=work"],
            ["toolbox", "Việc được giao", "/work?scope=mine"],
            ["calendar", "Lịch của tôi", "/workforce?scope=mine"],
            ["folder", "Tìm hướng dẫn", "/knowledge"],
          ] as const)
        : ([
            ["toolbox", "Xem công việc", "/work?scope=work"],
            ["calendar", "Ghi nhận vắng mặt", "/workforce"],
            ["check-circle", "Xem ngoại lệ", "/approvals"],
            ["chart", "Xem báo cáo", "/reports"],
          ] as const);
  return (
    <nav className="assistant-shortcuts" aria-label="Lối tắt công việc">
      {links.map(([icon, label, href]) => (
        <Link
          key={label}
          href={href}
          onClick={href.startsWith("#") ? showProgress : undefined}
        >
          <span>
            <Icon name={icon} />
          </span>
          {label}
          <Icon name="arrow-right" />
        </Link>
      ))}
    </nav>
  );
}
function ChatHistory({ user }: { user: UserView }) {
  const [page, setPage] = useState(1);
  const result = usePrivateRead<ConversationPage>(
    user,
    `/api/v1/assistant/conversations?page=${page}&page_size=10`,
  );
  return (
    <details className="ai-history-menu">
      <summary>
        <Icon name="history" />
        Hội thoại của tôi
      </summary>
      <aside className="automation-panel assistant-history">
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
    </details>
  );
}
function ChatComposer({
  value,
  change,
  locked,
  blocked,
  busy,
  retry,
  showSuggestions = false,
  role,
}: {
  value: string;
  change: (value: string) => void;
  locked: boolean;
  blocked: boolean;
  busy: boolean;
  retry: boolean;
  showSuggestions?: boolean;
  role?: UserView["role"];
}) {
  const input = useRef<HTMLTextAreaElement>(null);
  const disabled = blocked || (!retry && !value.trim());
  return (
    <>
      <div className="chat-entry">
        <textarea
          ref={input}
          rows={2}
          aria-label="Nhắn cho Trợ lý AI"
          placeholder="Nhập câu hỏi của bạn…"
          maxLength={200}
          value={value}
          disabled={locked}
          onChange={(e) => change(e.target.value)}
          onKeyDown={(e) => {
            if (
              e.key !== "Enter" ||
              e.shiftKey ||
              e.nativeEvent.isComposing ||
              e.keyCode === 229
            )
              return;
            e.preventDefault();
            if (!disabled) e.currentTarget.form?.requestSubmit();
          }}
        />
        <div>
          <small>
            <span>Shift + Enter để xuống dòng · </span>
            {value.length}/200
          </small>
          <Button type="submit" disabled={disabled}>
            {busy
              ? "Đang gửi…"
              : retry
                ? "Kiểm tra lại kết quả"
                : "Gửi cho trợ lý"}
            <svg
              aria-hidden="true"
              width="18"
              height="18"
              viewBox="0 0 24 24"
              fill="none"
              stroke="currentColor"
              strokeWidth="2"
            >
              <path d="M12 20V4m-7 7 7-7 7 7" />
            </svg>
          </Button>
        </div>
      </div>
      {showSuggestions && !locked && !value && (
        <div className="chat-prompts">
          {[
            ...(role === "ADMIN" || role === "IT_MANAGER"
              ? [
                  ...(role === "ADMIN"
                    ? [["Quản trị", "Tổng quan hệ thống"]]
                    : []),
                  ["SLA hôm nay", "Hôm nay có bao nhiêu ticket quá hạn?"],
                  ["Tải công việc", "Ai đang quá tải?"],
                  ["Chờ duyệt", "Có đề xuất nào đang chờ duyệt?"],
                ]
              : role === "TECHNICIAN"
                ? [["Việc tiếp theo", "Công việc tiếp theo của tôi là gì?"]]
                : [
                    ["Yêu cầu của tôi", "Tôi đang có những ticket nào?"],
                    ["Tài sản", "Thiết bị của tôi"],
                  ]),
            ["Kết nối Wi-Fi", "Tôi cần làm gì để kết nối Wi-Fi công ty?"],
            ["Lỗi đăng nhập", "Hướng dẫn tôi xử lý khi không đăng nhập được."],
            [
              "Yêu cầu hỗ trợ",
              "Tôi cần chuẩn bị thông tin gì để tạo yêu cầu hỗ trợ IT?",
            ],
          ].map(([label, prompt]) => (
            <button
              key={label}
              type="button"
              onClick={() => {
                change(prompt);
                input.current?.focus();
              }}
            >
              {label}
            </button>
          ))}
        </div>
      )}
    </>
  );
}

function NewConversation({ user }: { user: UserView }) {
  const privateGateway = usePrivateTransport();
  const router = useRouter();
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const [locked, setLocked] = useState(false);
  const [scope, setScope] = useState("Cá nhân");
  const [ticket, setTicket] = useState("");
  const [draft, setDraft] = useState("");
  const availability = usePrivateRead<{ available: boolean }>(
    user,
    "/api/v1/assistant/availability",
  );
  const available =
    (availability.state.status === "success" ||
      availability.state.status === "empty") &&
    availability.state.data.available;
  const [created, setCreated] = useState<ConversationView | null>(null);
  const [firstMessage, setFirstMessage] = useState<{
    key: string;
    body: { content: string; expectedVersion: number };
  } | null>(null);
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
    let chat = created;
    if (!chat) {
      const result = await privateGateway.ticket<ConversationView>(
        "/api/v1/assistant/conversations",
        { method: "POST", ...receipt.current },
      );
      if (!active.current) return;
      if (result.kind !== "success") {
        setBusy(false);
        if (["unknown", "pending", "unavailable"].includes(result.kind))
          setMessage("Chưa xác nhận kết quả. Thử lại cùng nội dung.");
        else {
          receipt.current = null;
          setLocked(false);
          setMessage("Không thể mở hội thoại trong phạm vi hiện tại.");
        }
        return;
      }
      chat = result.data;
      setCreated(chat);
    }

    if (draft.trim()) {
      const request = firstMessage ?? {
        key: crypto.randomUUID(),
        body: { content: draft, expectedVersion: chat.version },
      };
      setFirstMessage(request);
      const response = await privateGateway.ticket<AssistantResult>(
        `/api/v1/assistant/conversations/${chat.id}/messages`,
        { method: "POST", ...request },
      );
      if (!active.current) return;
      if (response.kind !== "success") {
        if (
          response.kind === "unavailable" &&
          response.error.code === "ASSISTANT_UNAVAILABLE"
        ) {
          setFirstMessage(null);
          setMessage(
            "Chưa thể tạo câu trả lời. Bạn có thể đổi câu hỏi để tra cứu dữ liệu nghiệp vụ.",
          );
        } else if (
          ["unknown", "pending", "unavailable"].includes(response.kind)
        )
          setMessage("Chưa xác nhận kết quả. Kiểm tra lại bằng cùng mã gửi.");
        else {
          setFirstMessage(null);
          setMessage(
            "Không thể gửi. Bản nháp được giữ lại trong hội thoại này.",
          );
        }
        setBusy(false);
        return;
      }
    }
    router.push(`/assistant?id=${chat.id}`);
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
        <h2>Tôi có thể giúp gì cho bạn?</h2>
        <p>Hỏi về hướng dẫn IT hoặc mô tả sự cố bạn gặp.</p>
      </div>
      <div className="ai-composer">
        <ChatComposer
          showSuggestions
          role={user.role}
          value={draft}
          change={setDraft}
          locked={busy || !!firstMessage || (!created && locked)}
          blocked={busy}
          busy={busy}
          retry={!!firstMessage}
        />
        <p>Bạn kiểm tra và xác nhận trước khi gửi hoặc lưu vào nghiệp vụ.</p>
        {!available && (
          <p role="status">
            {availability.state.status === "pending"
              ? "Đang kiểm tra trạng thái trợ lý…"
              : "Bạn vẫn có thể tra cứu dữ liệu nghiệp vụ theo quyền. Tạo câu trả lời bằng mô hình đang tạm dừng."}
          </p>
        )}
      </div>
      <p role="status">{message}</p>
      <details className="ai-scope">
        <summary>
          Phạm vi · {scope} · {ticket || "Chọn ticket liên quan"}
        </summary>
        <fieldset
          disabled={busy || locked}
          onChange={(event) => {
            const target = event.target;
            if (target instanceof HTMLSelectElement)
              setScope(target.selectedOptions[0].text);
            if (target instanceof HTMLInputElement && target.type === "radio")
              setTicket(target.labels?.[0]?.textContent?.trim() ?? "");
          }}
        >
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
      </details>
      <Button
        variant="secondary"
        type="submit"
        disabled={busy || !!draft.trim()}
      >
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
  const [cardsOpen, setCardsOpen] = useState(false);
  const [cardsLocked, setCardsLocked] = useState(false);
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
  const lastSent = useRef("");
  const deleteKey = useRef("");
  const authorized =
    (conversation.state.status === "success" ||
      conversation.state.status === "empty") &&
    (history.state.status === "success" || history.state.status === "empty");
  async function send(e?: FormEvent<HTMLFormElement>, followup?: string) {
    e?.preventDefault();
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
          content: followup ?? text,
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
      lastSent.current = result.data.message_id;
      if (!followup) setText("");
      if (
        history.state.status === "success" ||
        history.state.status === "empty"
      )
        setPage(Math.floor(history.state.data.total / 10) + 1);
      setMessage(
        "Đã nhận kết quả; đang kiểm tra lại lịch sử và nguồn hiện tại.",
      );
    } else if (
      result.kind === "unavailable" &&
      result.error.code === "ASSISTANT_UNAVAILABLE"
    ) {
      receipt.current = null;
      setUnknown(false);
      setMessage(
        "Chưa thể tạo câu trả lời. Hãy thử câu hỏi nghiệp vụ hoặc dùng biểu mẫu.",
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
              history.state.data.items.map((m, index) => (
                <li
                  key={m.message_id}
                  ref={(el) => {
                    if (el && lastSent.current === m.message_id) {
                      lastSent.current = "";
                      el.scrollIntoView({ block: "nearest" });
                    }
                  }}
                >
                  <AssistantSurface
                    turn={m}
                    context={{
                      role: user.role,
                      active: user.active,
                      userId: user.id,
                      ticket:
                        conversation.state.status === "success" ||
                        conversation.state.status === "empty"
                          ? conversation.state.data.ticket_id
                          : null,
                    }}
                    bindings={{
                      ...(m.business
                        ? {
                            [m.business.kind]: (
                              <BusinessReply
                                latest={
                                  (history.state.status === "success" ||
                                    history.state.status === "empty") &&
                                  (page - 1) * 10 + index + 1 ===
                                    history.state.data.total
                                }
                                data={m.business}
                                user={user}
                                refresh={async () => {
                                  await history.refresh();
                                }}
                                followup={
                                  !busy &&
                                  !unknown &&
                                  !text.trim() &&
                                  (history.state.status === "success" ||
                                    history.state.status === "empty") &&
                                  (page - 1) * 10 + index + 1 ===
                                    history.state.data.total
                                    ? (prompt) => void send(undefined, prompt)
                                    : undefined
                                }
                              />
                            ),
                          }
                        : {}),
                      Users: (
                        <nav
                          aria-label="Quản lý quyền"
                          className="chat-destinations"
                        >
                          <Link href="/admin/users">
                            Mở danh sách người dùng →
                          </Link>
                          <Link href="/admin/users/new">＋ Tạo người dùng</Link>
                        </nav>
                      ),
                      Clarify: (
                        <button
                          type="button"
                          disabled={busy || unknown}
                          onClick={(e) =>
                            e.currentTarget
                              .closest(".assistant-chat")
                              ?.querySelector<HTMLTextAreaElement>(
                                ".chat-entry textarea",
                              )
                              ?.focus()
                          }
                        >
                          Bổ sung thông tin
                        </button>
                      ),
                      Knowledge: (
                        <Link href="/knowledge">Tra cứu kho kiến thức</Link>
                      ),
                      Draft: (conversation.state.status === "success" ||
                        conversation.state.status === "empty") &&
                        conversation.state.data.ticket_id && (
                          <Link
                            href={`/tickets/${conversation.state.data.ticket_id}?assistant_chat=${id}&assistant_turn=${m.message_id}`}
                          >
                            Mở ô phản hồi và kiểm tra bản nháp
                          </Link>
                        ),
                      Sources: (
                        <>
                          <h4>Nguồn tham khảo</h4>
                          <ul>
                            {m.citations.map((c) => (
                              <li key={c.source_reference}>
                                <VerifiedCitation user={user} citation={c} />
                              </li>
                            ))}
                          </ul>
                        </>
                      ),
                    }}
                  />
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
            <>
              {user.role === "TECHNICIAN" && (
                <nav
                  className="assistant-shortcuts"
                  aria-label="Công cụ ticket"
                >
                  <Button
                    type="button"
                    variant="secondary"
                    disabled={busy || unknown}
                    aria-pressed={intent === "summary"}
                    onClick={() => setIntent("summary")}
                  >
                    <Icon name="ticket" />
                    Tóm tắt ticket
                  </Button>
                  <Button
                    type="button"
                    variant="secondary"
                    disabled={busy || unknown}
                    aria-pressed={intent === "reply_draft"}
                    onClick={() => setIntent("reply_draft")}
                  >
                    <Icon name="inbox" />
                    Soạn phản hồi
                  </Button>
                  <Link href="/work?scope=mine">
                    <Icon name="toolbox" />
                    Cập nhật tiến độ
                  </Link>
                  <Link href="/knowledge">
                    <Icon name="folder" />
                    Tìm hướng dẫn
                  </Link>
                </nav>
              )}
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
            </>
          )}
        <ChatComposer
          value={text}
          change={setText}
          locked={busy || unknown}
          blocked={busy || !authorized}
          busy={busy}
          retry={!!unknown}
        />
        <p role="status">{message}</p>
        <p>
          {availability.state.status === "success" ||
          availability.state.status === "empty"
            ? availability.state.data.available
              ? "Trợ lý sẵn sàng"
              : "Bạn vẫn có thể tra cứu dữ liệu nghiệp vụ theo quyền. Tạo câu trả lời bằng mô hình đang tạm dừng."
            : "Chưa xác minh trạng thái trợ lý."}
        </p>
      </form>
      <div
        className="chat-actions"
        role="group"
        aria-label="Thao tác hội thoại"
      >
        {confirmDelete ? (
          <strong className="chat-delete-question" role="status">
            Xóa hội thoại này?
          </strong>
        ) : (
          <div className="chat-actions-main">
            {authorized &&
              (conversation.state.status === "success" ||
                conversation.state.status === "empty") && (
                <Button
                  variant="secondary"
                  aria-expanded={cardsOpen}
                  aria-controls={cards ? "assistant-action-form" : undefined}
                  disabled={cardsLocked}
                  onClick={() => {
                    if (
                      !cards &&
                      (conversation.state.status === "success" ||
                        conversation.state.status === "empty")
                    )
                      setCards(conversation.state.data);
                    setCardsOpen(!cardsOpen);
                  }}
                >
                  {cardsOpen
                    ? "Thu gọn thẻ hành động"
                    : "Mở thẻ hành động có xác nhận"}
                </Button>
              )}
            <Link className="ui-button" href="/tickets/new">
              Tạo yêu cầu bằng biểu mẫu
            </Link>
          </div>
        )}
        <div className="chat-actions-delete">
          {confirmDelete && (
            <Button
              variant="secondary"
              disabled={busy || unknown}
              onClick={() => setConfirmDelete(false)}
            >
              Hủy xóa
            </Button>
          )}
          <Button
            variant="danger"
            data-confirming={confirmDelete}
            disabled={busy || unknown}
            onClick={() => void remove()}
          >
            {confirmDelete ? "Xác nhận xóa hội thoại" : "Xóa hội thoại"}
          </Button>
        </div>
      </div>
      {cards && (
        <fieldset
          id="assistant-action-form"
          hidden={!cardsOpen}
          disabled={!authorized || !cardsOpen}
        >
          <RealConfirmedActions
            user={user}
            conversation={cards}
            locked={cardsLocked}
            setLocked={setCardsLocked}
            readable={authorized}
          />
        </fieldset>
      )}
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
  const r = reference(citation);
  if (r?.kind === "knowledge")
    return (
      <VerifiedKnowledgeLink
        user={user}
        id={r.id}
        version={citation.source_version}
      />
    );
  if (r?.kind === "tickets")
    return (
      <Link href={"/tickets/" + r.id}>
        Ticket · {r.id.slice(0, 8)} · v{citation.source_version}
      </Link>
    );
  if (r?.kind === "assets")
    return (
      <Link
        href={
          "/assets?scope=" +
          (user.role === "REQUESTER" ? "mine" : "work") +
          "&id=" +
          r.id
        }
      >
        Tài sản · {r.id.slice(0, 8)} · v{citation.source_version}
      </Link>
    );
  return <span>Nguồn cần mở lại trong chức năng gốc để kiểm tra quyền.</span>;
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
