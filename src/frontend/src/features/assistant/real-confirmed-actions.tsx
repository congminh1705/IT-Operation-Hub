"use client";
import { formOptions, ticketLabel, statusLabel } from "./surface-catalog";
import { HostSurface, CommandSurface } from "../assistant/assistant-surface";

import { PriorityBadge } from "@/components/ui/priority-badge";
import Link from "next/link";
import {
  createContext,
  useContext,
  useEffect,
  useRef,
  useState,
  type FormEvent,
} from "react";
import { Button } from "@/components/ui/button";
import type { UserView } from "@/lib/api/types";
import type { TicketPath } from "@/lib/api/http-account";
import type {
  ConversationView,
  TaskView,
  TicketView,
} from "@/lib/api/contract.generated";
import {
  categoryPath,
  readCategories,
} from "../tickets/intake/read-categories";
import { usePrivateTransport, usePrivateRead } from "./real-private-read";
import {
  AutomationReadFeedback,
  AutomationPaging,
} from "@/features/automation/real-automation-shared";
import { RealTicketAssetPicker } from "@/features/assets/real-ticket-asset-picker";
import { TicketAttachmentPicker } from "@/features/tickets/intake/ticket-attachment-picker";
import { encodeTicketAttachment } from "@/features/tickets/intake/real-ticket-attachments";

const CommandLock = createContext<(locked: boolean) => void>(() => {});
const CurrentAuthority = createContext(true);
type Preview = {
  id: string;
  version: number;
  preview_digest: string;
  expires_at: string;
  ticket?: Record<string, unknown>;
  priority?: string;
  files?: { filename: string; size_bytes: number; sha256: string }[];
  text?: string | null;
  reason?: string | null;
  result?: string | null;
  remaining_minutes?: number | null;
  kind?: string;
};
type Intent = {
  path: TicketPath;
  method: "POST" | "PATCH";
  body: Record<string, unknown>;
  key: string;
};
type FileBody = Awaited<ReturnType<typeof encodeTicketAttachment>>;
function useConfirmedPreview(base: TicketPath, identity: string) {
  const privateGateway = usePrivateTransport();
  const publishLock = useContext(CommandLock);
  const [preview, setPreview] = useState<Preview | null>(null);
  const [busy, setBusy] = useState(false);
  const [unknown, setUnknown] = useState(false);
  const [editing, setEditing] = useState(true);
  const [message, setMessage] = useState("");
  const [outcome, setOutcome] = useState<Record<string, unknown> | null>(null);
  useEffect(() => {
    publishLock(busy || unknown);
    return () => publishLock(false);
  }, [publishLock, busy, unknown]);
  const pending = useRef<Intent | null>(null);
  const frozenFiles = useRef<FileBody[]>([]);
  const active = useRef(false);
  useEffect(() => {
    active.current = true;
    return () => {
      active.current = false;
    };
  }, [identity]);
  async function prepare(
    body: Record<string, unknown>,
    files: FileBody[] = [],
  ) {
    if (busy) return;
    pending.current ??= {
      path: preview ? (`${base}/${preview.id}` as TicketPath) : base,
      method: preview ? "PATCH" : "POST",
      body: preview ? { ...body, expectedVersion: preview.version } : body,
      key: crypto.randomUUID(),
    };
    if (!unknown) frozenFiles.current = structuredClone(files);
    setBusy(true);
    setMessage("");
    const result = await privateGateway.ticket<Preview>(
      pending.current.path,
      pending.current,
    );
    if (!active.current) return;
    setBusy(false);
    if (result.kind === "success") {
      pending.current = null;
      setPreview(result.data);
      setUnknown(false);
      setEditing(false);
      setOutcome(null);
    } else if (["unknown", "pending", "unavailable"].includes(result.kind)) {
      setUnknown(true);
      setMessage(
        "Chưa xác nhận bản xem trước. Thử lại cùng nội dung và mã thao tác.",
      );
    } else {
      pending.current = null;
      setUnknown(false);
      setMessage(
        `Không thể tạo bản xem trước (${"error" in result ? result.error.code : result.kind}). Bản nháp vẫn còn.`,
      );
    }
  }
  async function confirm() {
    if (!preview || busy) return;
    pending.current ??= {
      path: `${base}/${preview.id}/confirm` as TicketPath,
      method: "POST",
      body: {
        expectedVersion: preview.version,
        preview_digest: preview.preview_digest,
        confirmed: true,
        ...(base.endsWith("ticket-drafts")
          ? { files: frozenFiles.current }
          : {}),
      },
      key: crypto.randomUUID(),
    };
    setBusy(true);
    const result = await privateGateway.ticket<Record<string, unknown>>(
      pending.current.path,
      pending.current,
    );
    if (!active.current) return;
    setBusy(false);
    if (result.kind === "success") {
      pending.current = null;
      setUnknown(false);
      setOutcome(result.data);
      setMessage("Đã xác nhận kết quả ghi từ API nghiệp vụ.");
    } else if (["unknown", "pending", "unavailable"].includes(result.kind)) {
      setUnknown(true);
      setMessage(
        "Chưa xác nhận kết quả ghi. Không tạo thao tác mới; kiểm tra lại cùng mã hoặc đọc kết quả đã lưu.",
      );
    } else {
      pending.current = null;
      setUnknown(false);
      setMessage(
        `Không thể xác nhận (${"error" in result ? result.error.code : result.kind}). Đối chiếu nguồn hiện tại và tạo lại bản xem trước.`,
      );
    }
  }
  async function readOutcome() {
    if (!preview || busy) return;
    setBusy(true);
    const result = await privateGateway.readTicket<Record<string, unknown>>(
      `${base}/${preview.id}/outcome` as TicketPath,
    );
    if (!active.current) return;
    setBusy(false);
    if (result.kind === "success") {
      setOutcome(result.data);
      pending.current = null;
      setUnknown(false);
      setMessage("Đã đọc kết quả đã lưu; không thực hiện thêm thao tác.");
    } else
      setMessage(
        "Chưa đọc được kết quả đã lưu. Không coi đây là thành công hoặc tự tạo lệnh mới.",
      );
  }
  return {
    preview,
    busy,
    unknown,
    editing,
    message,
    outcome,
    prepare,
    confirm,
    readOutcome,
    edit: () => {
      if (busy || unknown) return;
      setEditing(true);
      setOutcome(null);
    },
    locked: busy || unknown || !editing,
  };
}
function PreviewReceipt({
  command,
  readable = true,
}: {
  command: ReturnType<typeof useConfirmedPreview>;
  readable?: boolean;
}) {
  const currentAuthority = useContext(CurrentAuthority);
  const [ack, setAck] = useState(false);
  const p = command.preview;
  const [expired, setExpired] = useState(() =>
    p ? Date.parse(p.expires_at) <= Date.now() : false,
  );
  useEffect(() => {
    if (!p) return;
    const timer = setTimeout(
      () => setExpired(true),
      Math.max(0, Date.parse(p.expires_at) - Date.now()),
    );
    return () => clearTimeout(timer);
  }, [p]);
  if (!readable || !currentAuthority)
    return (
      <p>
        Chưa xác minh quyền hiện tại. Bản đang soạn được giữ lại, không hiển thị
        kết quả server cũ.
      </p>
    );
  return (
    <>
      <p role="status">{command.message}</p>
      {p && !command.editing && (
        <HostSurface kind="Confirmation">
          <section
            className="automation-notice"
            aria-label="Bản xem trước đã xác minh"
          >
            <h3>Xác nhận nội dung sẽ ghi</h3>
            {p.ticket && (
              <>
                <p>{String(p.ticket.title)}</p>
                <p>{String(p.ticket.description)}</p>
                <p>
                  Ưu tiên từ hệ thống: <PriorityBadge value={p.priority} />
                </p>
              </>
            )}
            {p.kind && <p>Thao tác · {statusLabel(p.kind)}</p>}
            {p.text && <p>{p.text}</p>}
            {p.reason && <p>{p.reason}</p>}
            {p.result && <p>{p.result}</p>}
            {p.remaining_minutes !== undefined &&
              p.remaining_minutes !== null && (
                <p>Còn lại: {p.remaining_minutes} phút</p>
              )}
            {p.files?.map((f) => (
              <p key={f.sha256}>
                {f.filename} · {f.size_bytes} bytes · SHA-256 {f.sha256}
              </p>
            ))}
            <p>
              Phiên bản xem trước {p.version} · Hết hạn{" "}
              {new Date(p.expires_at).toLocaleString("vi-VN")}
            </p>
            <p className="assistant-receipt-digest">
              Digest: {p.preview_digest}
            </p>
            <p>Mã kết quả: {p.id}</p>
            {!command.outcome && (
              <>
                <label>
                  <input
                    type="checkbox"
                    checked={ack}
                    disabled={command.busy || command.unknown}
                    onChange={(e) => setAck(e.target.checked)}
                  />
                  Tôi đã kiểm tra nội dung và xác nhận ghi nghiệp vụ
                </label>
                <div className="automation-actions">
                  <Button
                    disabled={
                      command.busy || ((!ack || expired) && !command.unknown)
                    }
                    onClick={() => void command.confirm()}
                  >
                    {command.unknown
                      ? "Kiểm tra lại cùng thao tác"
                      : "Xác nhận ghi nghiệp vụ"}
                  </Button>
                  <Button
                    variant="secondary"
                    disabled={command.busy || command.unknown}
                    onClick={() => {
                      setAck(false);
                      command.edit();
                    }}
                  >
                    Sửa và tạo lại bản xem trước
                  </Button>
                </div>
              </>
            )}
            <Button
              variant="secondary"
              disabled={command.busy}
              onClick={() => void command.readOutcome()}
            >
              Đọc kết quả đã lưu
            </Button>
            {command.outcome && (
              <p role="status">
                Kết quả đã ghi nhận ·{" "}
                {String(
                  command.outcome.current_status ??
                    command.outcome.status ??
                    "Đã tạo yêu cầu",
                )}{" "}
                · Phiên bản{" "}
                {String(
                  command.outcome.ticket_version ??
                    command.outcome.task_version ??
                    command.outcome.version ??
                    "—",
                )}
              </p>
            )}
            {command.outcome && (
              <Link
                href={`/tickets/${String(command.outcome.ticket_id ?? command.outcome.id)}`}
              >
                Mở hồ sơ nghiệp vụ
              </Link>
            )}
          </section>
        </HostSurface>
      )}
    </>
  );
}
export function RealConfirmedActions({
  user,
  conversation,
  readable,
  locked,
  setLocked,
}: {
  user: UserView;
  conversation: ConversationView;
  readable: boolean;
  locked: boolean;
  setLocked: (locked: boolean) => void;
}) {
  const [mode, setMode] = useState("TicketDraft");
  const options = formOptions(
    { role: user.role, active: user.active, ticket: conversation.ticket_id },
    conversation.visibility === "INTERNAL",
  );

  return (
    <CommandLock.Provider value={setLocked}>
      <CurrentAuthority.Provider value={readable}>
        <HostSurface kind="ActionForm">
          <section
            className="assistant-cards"
            aria-label="Thẻ hành động có xác nhận"
          >
            <h3>Thực hiện qua biểu mẫu đã xác minh</h3>
            <label>
              Nhóm thao tác
              <select
                disabled={locked || !readable}
                value={mode}
                onChange={(e) => setMode(e.target.value)}
              >
                {Array.from(options, ([key, label]) => (
                  <option key={key} value={key}>
                    {label}
                  </option>
                ))}
              </select>
            </label>
            <CommandSurface
              selected={mode}
              options={options}
              forms={{
                TicketDraft: (
                  <TicketDraftForm
                    key={conversation.id}
                    user={user}
                    conversation={conversation}
                  />
                ),
                TicketCommand: (
                  <TicketCommandForm
                    key={conversation.id}
                    user={user}
                    conversation={conversation}
                  />
                ),
                TaskCommand: (
                  <TaskCommandForm
                    key={conversation.id}
                    user={user}
                    conversation={conversation}
                  />
                ),
              }}
            />
          </section>
        </HostSurface>
      </CurrentAuthority.Provider>
    </CommandLock.Provider>
  );
}
function TicketDraftForm({
  user,
  conversation,
}: {
  user: UserView;
  conversation: ConversationView;
}) {
  const categories = usePrivateRead(user, categoryPath, readCategories);
  const [files, setFiles] = useState<File[]>([]);
  const command = useConfirmedPreview(
    "/api/v1/assistant/ticket-drafts",
    conversation.id,
  );
  const [fileProblem, setFileProblem] = useState("");
  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const data = Object.fromEntries(new FormData(e.currentTarget));
    delete data.files;
    if (!data.asset_id) delete data.asset_id;
    try {
      const encoded = await Promise.all(files.map(encodeTicketAttachment));
      await command.prepare(
        {
          ...(!command.preview ? { conversation_id: conversation.id } : {}),
          ticket: data,
          files: encoded,
        },
        encoded,
      );
    } catch {
      setFileProblem("Không đọc được tệp; giữ bản nháp và chọn lại tệp.");
    }
  }
  return (
    <form onSubmit={submit}>
      <fieldset disabled={command.locked}>
        <label>
          Tiêu đề yêu cầu
          <input name="title" minLength={5} maxLength={180} required />
        </label>
        <label>
          Mô tả yêu cầu
          <textarea
            name="description"
            minLength={10}
            maxLength={10000}
            required
          />
        </label>
        <label>
          Danh mục
          <select name="category_id" required>
            <option value="">Chọn danh mục</option>
            {(categories.state.status === "success" ||
              categories.state.status === "empty") &&
              categories.state.data.items.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.name}
                </option>
              ))}
          </select>
        </label>
        <label>
          Loại
          <select name="type">
            <option value="INCIDENT">Sự cố</option>
            <option value="SERVICE_REQUEST">Yêu cầu dịch vụ</option>
          </select>
        </label>
        <label>
          Ảnh hưởng
          <select name="impact" defaultValue="MEDIUM">
            {Object.entries({
              LOW: "Thấp",
              MEDIUM: "Trung bình",
              HIGH: "Cao",
            }).map(([value, label]) => (
              <option key={value} value={value}>
                {label}
              </option>
            ))}
          </select>
        </label>
        <label>
          Khẩn cấp
          <select name="urgency" defaultValue="MEDIUM">
            {Object.entries({
              LOW: "Thấp",
              MEDIUM: "Trung bình",
              HIGH: "Cao",
            }).map(([value, label]) => (
              <option key={value} value={value}>
                {label}
              </option>
            ))}
          </select>
        </label>
        <RealTicketAssetPicker user={user} />
      </fieldset>
      <TicketAttachmentPicker
        label="Tệp của yêu cầu"
        files={files}
        onChange={setFiles}
        disabled={command.locked}
      />
      <AutomationReadFeedback
        status={categories.state.status}
        refresh={categories.refresh}
      />
      <p role="alert">{fileProblem}</p>
      {command.editing && (
        <Button type="submit" disabled={command.busy}>
          {command.unknown ? "Kiểm tra lại bản xem trước" : "Xem trước yêu cầu"}
        </Button>
      )}
      <PreviewReceipt
        key={command.preview?.preview_digest ?? "new"}
        command={command}
      />
    </form>
  );
}
function TicketCommandForm({
  user,
  conversation,
}: {
  user: UserView;
  conversation: ConversationView;
}) {
  const source = usePrivateRead<TicketView>(
    user,
    `/api/v1/tickets/${conversation.ticket_id}`,
  );
  const [snapshot, setSnapshot] = useState<TicketView | null>(null);
  return (
    <>
      <AutomationReadFeedback
        status={source.state.status}
        refresh={source.refresh}
      />
      {(source.state.status === "success" ||
        source.state.status === "empty") && (
        <>
          <p>
            {source.state.data.code} · {ticketLabel(source.state.data.status)}
          </p>
          <Button
            onClick={() =>
              setSnapshot(
                source.state.status === "success" ||
                  source.state.status === "empty"
                  ? source.state.data
                  : null,
              )
            }
          >
            Mở thao tác ticket
          </Button>
        </>
      )}
      {snapshot && (
        <TicketActionInput
          key={`${snapshot.id}:${snapshot.version}`}
          ticket={snapshot}
          conversation={conversation}
          user={user}
          readable={
            source.state.status === "success" || source.state.status === "empty"
          }
        />
      )}
    </>
  );
}
function TicketActionInput({
  ticket,
  conversation,
  user,
  readable,
}: {
  readable: boolean;
  ticket: TicketView;
  conversation: ConversationView;
  user: UserView;
}) {
  const command = useConfirmedPreview(
    "/api/v1/assistant/ticket-actions",
    conversation.id,
  );
  const [kind, setKind] = useState(
    conversation.visibility === "INTERNAL" ? "note" : "reply",
  );
  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const values = Object.fromEntries(new FormData(e.currentTarget));
    const body: Record<string, unknown> = {
      ticket_version: ticket.version,
      text: values.text || null,
      reason: values.reason || null,
      reason_code: values.reason_code || null,
    };
    if (!command.preview)
      Object.assign(body, { conversation_id: conversation.id, kind });
    await command.prepare(body);
  }
  const kinds =
    conversation.visibility === "INTERNAL"
      ? [["note", "Ghi chú nội bộ"]]
      : user.role === "REQUESTER"
        ? [
            ["reply", "Gửi phản hồi"],
            ["accept", "Chấp nhận hoàn tất"],
            ["reopen", "Mở lại"],
            ["cancel", "Hủy yêu cầu"],
          ]
        : [
            ["reply", "Gửi phản hồi"],
            ["wait", "Chờ phản hồi"],
            ["resolve", "Đề nghị hoàn tất"],
            ["reopen", "Mở lại"],
          ];
  return (
    <form onSubmit={submit}>
      <fieldset disabled={command.locked || !readable}>
        <label>
          Thao tác ticket
          <select
            value={kind}
            disabled={Boolean(command.preview)}
            onChange={(e) => setKind(e.target.value)}
          >
            {kinds.map(([k, l]) => (
              <option key={k} value={k}>
                {l}
              </option>
            ))}
          </select>
        </label>
        <label>
          Nội dung gửi
          <textarea name="text" maxLength={10000} />
        </label>
        <label>
          Lý do nghiệp vụ
          <textarea name="reason" maxLength={10000} />
        </label>
        <label>
          Mã lý do
          <select name="reason_code">
            <option value="">Không thêm mã</option>
            <option value="OTHER">Lý do khác</option>
          </select>
        </label>
      </fieldset>
      {command.editing && (
        <Button type="submit" disabled={command.busy}>
          Xem trước thao tác ticket
        </Button>
      )}
      <PreviewReceipt
        key={command.preview?.preview_digest ?? "new"}
        command={command}
        readable={readable}
      />
    </form>
  );
}
function TaskCommandForm({
  user,
  conversation,
}: {
  user: UserView;
  conversation: ConversationView;
}) {
  const [page, setPage] = useState(1);
  const source = usePrivateRead<{ items: TaskView[]; total: number }>(
    user,
    `/api/v1/tasks?ticket_id=${conversation.ticket_id}&page=${page}&page_size=20${user.role === "TECHNICIAN" ? "&scope=mine" : ""}`,
  );
  const [task, setTask] = useState<TaskView | null>(null);
  return (
    <>
      <AutomationReadFeedback
        status={source.state.status}
        refresh={source.refresh}
      />
      {(source.state.status === "success" ||
        source.state.status === "empty") && (
        <>
          <ul>
            {source.state.data.items.map((t) => (
              <li key={t.id}>
                <Button onClick={() => setTask(t)}>
                  {t.title} · {statusLabel(t.status)}
                </Button>
              </li>
            ))}
          </ul>
          <AutomationPaging
            page={page}
            total={source.state.data.total}
            size={20}
            onChange={setPage}
          />
        </>
      )}
      {task && (
        <TaskActionInput
          key={`${task.id}:${task.version}`}
          task={task}
          conversation={conversation}
          readable={
            (source.state.status === "success" ||
              source.state.status === "empty") &&
            source.state.data.items.some((item) => item.id === task.id)
          }
        />
      )}
    </>
  );
}
function TaskActionInput({
  task,
  conversation,
  readable,
}: {
  readable: boolean;
  task: TaskView;
  conversation: ConversationView;
}) {
  const command = useConfirmedPreview(
    "/api/v1/assistant/task-actions",
    conversation.id,
  );
  const [kind, setKind] = useState("start");
  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const values = Object.fromEntries(new FormData(e.currentTarget));
    const body: Record<string, unknown> = {
      task_version: task.version,
      remaining_minutes:
        values.remaining_minutes !== "" &&
        values.remaining_minutes !== undefined
          ? Number(values.remaining_minutes)
          : null,
      result: values.result || null,
      reason: values.reason || null,
    };
    if (!command.preview)
      Object.assign(body, {
        conversation_id: conversation.id,
        task_id: task.id,
        kind,
      });
    await command.prepare(body);
  }
  return (
    <form onSubmit={submit}>
      <h4>{readable ? task.title : "Bản nháp công việc"}</h4>
      <fieldset disabled={command.locked || !readable}>
        <label>
          Thao tác công việc
          <select
            value={kind}
            disabled={Boolean(command.preview)}
            onChange={(e) => setKind(e.target.value)}
          >
            {[
              ["start", "Bắt đầu"],
              ["block", "Báo bị chặn"],
              ["progress", "Cập nhật còn lại"],
              ["result", "Ghi kết quả"],
              ["done", "Xác nhận hoàn thành"],
            ].map(([k, l]) => (
              <option key={k} value={k}>
                {l}
              </option>
            ))}
          </select>
        </label>
        {["progress", "result", "done"].includes(kind) && (
          <>
            <label>
              Phút còn lại
              <input
                name="remaining_minutes"
                type="number"
                min={0}
                max={task.remaining_minutes}
                required={kind !== "result"}
              />
            </label>
            <label>
              Kết quả do người thực hiện ghi
              <textarea
                name="result"
                maxLength={10000}
                required={kind === "result" || kind === "done"}
              />
            </label>
          </>
        )}
        {kind === "block" && (
          <label>
            Lý do bị chặn
            <textarea name="reason" required maxLength={10000} />
          </label>
        )}
      </fieldset>
      {command.editing && (
        <Button type="submit" disabled={command.busy}>
          Xem trước thao tác công việc
        </Button>
      )}
      <PreviewReceipt
        key={command.preview?.preview_digest ?? "new"}
        command={command}
        readable={readable}
      />
    </form>
  );
}
