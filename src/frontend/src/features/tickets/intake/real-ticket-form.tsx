"use client";

import { useRouter } from "next/navigation";
import { useEffect, useMemo, useRef, useState, type FormEvent } from "react";
import { useQueryClient, useQueryState } from "@/app/providers";
import { Feedback } from "@/components/feedback/feedback";
import { Button } from "@/components/ui/button";
import type { TicketPublic } from "@/lib/api/contract.generated";
import { createHttpAccountGateway } from "@/lib/api/http-account";
import { queryKey } from "@/lib/api/query-keys";
import type { UserView } from "@/lib/api/types";
import Link from "next/link";
import { TicketAttachmentPicker } from "./ticket-attachment-picker";
import { encodeTicketAttachment } from "./real-ticket-attachments";
import "./ticket-form.css";

const gateway = createHttpAccountGateway();
type Categories = { items: { id: string; name: string }[] };

export function RealTicketForm({ user }: { user: UserView }) {
  const router = useRouter();
  const client = useQueryClient();
  const key = useMemo(
    () =>
      queryKey(
        { userId: user.id, scope: `real:${user.role}:${user.version}` },
        "ticket-categories",
      ),
    [user.id, user.role, user.version],
  );
  const categories = useQueryState<Categories>(key);
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  const [files, setFiles] = useState<File[]>([]);
  const [savedId, setSavedId] = useState("");
  const [uploadUnconfirmed, setUploadUnconfirmed] = useState(false);
  const uploadKey = useRef("");
  const attempt = useRef<{
    body: Record<string, FormDataEntryValue>;
    key: string;
  } | null>(null);
  const active = useRef(false);
  useEffect(() => {
    active.current = true;
    void client.fetch(key, (signal) =>
      gateway.readTicket<Categories>(
        "/api/v1/lookups?kind=ticket_categories&page_size=100",
        signal,
      ),
    );
    return () => {
      active.current = false;
    };
  }, [client, key]);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy) return;
    if (savedId) {
      await uploadFiles(savedId);
      return;
    }
    const data = new FormData(event.currentTarget);
    data.delete("files");
    const body = Object.fromEntries(data);
    const existing = attempt.current;
    if (existing && JSON.stringify(existing.body) !== JSON.stringify(body)) {
      setMessage(
        "Lần gửi trước chưa có kết quả. Khôi phục nội dung lần gửi trước và kiểm tra lại.",
      );
      return;
    }
    const key = existing?.key ?? crypto.randomUUID();
    attempt.current = { body, key };
    setBusy(true);
    setMessage("");
    const result = await gateway.ticket<TicketPublic>("/api/v1/tickets", {
      method: "POST",
      body,
      key,
    });
    if (!active.current) return;
    setBusy(false);
    if (result.kind === "success") {
      attempt.current = null;
      client.invalidate("tickets");
      if (files.length) {
        setSavedId(result.data.id);
        await uploadFiles(result.data.id);
      } else {
        router.replace(`/tickets/${result.data.id}`);
      }
      return;
    }
    if (
      result.kind === "unknown" ||
      result.kind === "pending" ||
      result.kind === "unavailable"
    ) {
      setMessage(
        "Chưa xác nhận đã tạo yêu cầu. Gửi lại cùng nội dung để kiểm tra kết quả của lần gửi trước.",
      );
      return;
    }
    attempt.current = null;
    setMessage(`Không thể tạo yêu cầu (${result.error.code}).`);
  }

  async function uploadFiles(id: string) {
    if (!files.length) {
      router.replace(`/tickets/${id}`);
      return;
    }
    setBusy(true);
    setMessage("");
    try {
      const encoded = await Promise.all(files.map(encodeTicketAttachment));
      if (!active.current) return;
      uploadKey.current ||= crypto.randomUUID();
      const outcome = await gateway.ticket(
        `/api/v1/tickets/${encodeURIComponent(id)}/attachments`,
        { method: "POST", key: uploadKey.current, body: { files: encoded } },
      );
      if (!active.current) return;
      if (outcome.kind === "success") {
        router.replace(`/tickets/${id}`);
      } else if (
        outcome.kind === "unknown" ||
        outcome.kind === "pending" ||
        outcome.kind === "unavailable"
      ) {
        setUploadUnconfirmed(true);
        setMessage(
          "Đã tạo yêu cầu. Chưa xác nhận kết quả tải tệp. Thử lại với cùng tệp.",
        );
      } else {
        uploadKey.current = "";
        setUploadUnconfirmed(false);
        setMessage(
          `Đã tạo yêu cầu. Không tải được tệp (${outcome.error.code}). Hãy sửa danh sách tệp rồi thử lại.`,
        );
      }
    } catch {
      if (active.current)
        setMessage("Đã tạo yêu cầu. Không đọc được tệp đã chọn.");
    } finally {
      if (active.current) setBusy(false);
    }
  }

  if (categories.status === "error") return <Feedback kind="error" />;
  if (categories.status !== "success" && categories.status !== "empty")
    return <Feedback kind="loading" />;
  return (
    <form
      className="directory-panel directory-card ticket-create-form"
      onSubmit={submit}
    >
      <h2>Tạo yêu cầu</h2>
      <fieldset disabled={busy || Boolean(savedId)}>
        <label>
          Tiêu đề
          <input name="title" required minLength={5} maxLength={180} />
        </label>
        <label>
          Mô tả
          <textarea
            name="description"
            required
            minLength={10}
            maxLength={10000}
          />
        </label>
        <label>
          Loại yêu cầu
          <select name="type">
            <option value="INCIDENT">Sự cố</option>
            <option value="SERVICE_REQUEST">Yêu cầu dịch vụ</option>
          </select>
        </label>
        <label>
          Danh mục
          <select name="category_id" required defaultValue="">
            <option value="" disabled>
              Chọn danh mục
            </option>
            {categories.data.items.map((category) => (
              <option key={category.id} value={category.id}>
                {category.name}
              </option>
            ))}
          </select>
        </label>
        <label>
          Ảnh hưởng
          <select name="impact" defaultValue="MEDIUM">
            <option value="LOW">Thấp</option>
            <option value="MEDIUM">Trung bình</option>
            <option value="HIGH">Cao</option>
          </select>
        </label>
        <label>
          Khẩn cấp
          <select name="urgency" defaultValue="MEDIUM">
            <option value="LOW">Thấp</option>
            <option value="MEDIUM">Trung bình</option>
            <option value="HIGH">Cao</option>
          </select>
        </label>
      </fieldset>
      <TicketAttachmentPicker
        label="Tệp đính kèm"
        files={files}
        onChange={setFiles}
        disabled={busy || uploadUnconfirmed}
      />
      <p role="status">{message}</p>
      {savedId && <Link href={`/tickets/${savedId}`}>Mở yêu cầu đã tạo</Link>}
      <Button
        type="submit"
        disabled={busy || categories.data.items.length === 0}
      >
        {savedId ? "Thử lại tệp đính kèm" : "Gửi yêu cầu"}
      </Button>
    </form>
  );
}
