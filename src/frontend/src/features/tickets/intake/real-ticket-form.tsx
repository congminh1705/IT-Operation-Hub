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
import { RealTicketAssetPicker } from "@/features/assets/real-ticket-asset-picker";
import { encodeTicketAttachment } from "./real-ticket-attachments";
import "./ticket-form.css";

const gateway = createHttpAccountGateway();
type Categories = { items: { id: string; name: string }[] };

export function RealTicketForm({
  user,
  initialAsset,
}: {
  user: UserView;
  initialAsset?: string;
}) {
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
  const [preview, setPreview] = useState<Record<
    string,
    FormDataEntryValue
  > | null>(null);
  const uploadKey = useRef("");
  const [createKey, setCreateKey] = useState("");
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
    if (!preview) {
      const data = new FormData(event.currentTarget);
      data.delete("files");
      if (!data.get("asset_id")) data.delete("asset_id");
      setPreview(Object.fromEntries(data));
      setMessage("");
      return;
    }
    const key = createKey || crypto.randomUUID();
    setCreateKey(key);
    setBusy(true);
    setMessage("");
    const result = await gateway.ticket<TicketPublic>("/api/v1/tickets", {
      method: "POST",
      body: preview,
      key,
    });
    if (!active.current) return;
    setBusy(false);
    if (result.kind === "success") {
      setCreateKey("");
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
    setCreateKey("");
    setPreview(null);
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
    <div className="directory-grid">
      <form
        className="directory-panel directory-card ticket-create-form"
        onSubmit={submit}
      >
        <h2>Thông tin yêu cầu</h2>
        <fieldset disabled={busy || Boolean(preview) || Boolean(savedId)}>
          <div className="directory-pair">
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
          </div>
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
          <div className="directory-pair">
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
          </div>
          <RealTicketAssetPicker user={user} initialAsset={initialAsset} />
        </fieldset>
        <TicketAttachmentPicker
          label="Tệp đính kèm"
          files={files}
          onChange={setFiles}
          disabled={busy || uploadUnconfirmed || (Boolean(preview) && !savedId)}
        />
        {preview && !savedId && (
          <section
            className="directory-preview access-result"
            aria-label="Xem trước yêu cầu"
          >
            <h3>Xem trước yêu cầu</h3>
            <p>{String(preview.title)}</p>
            <p className="ticket-draft-description">
              {String(preview.description)}
            </p>
            <div className="directory-actions">
              {!createKey && (
                <Button
                  type="button"
                  variant="secondary"
                  disabled={busy}
                  onClick={() => setPreview(null)}
                >
                  Quay lại chỉnh sửa
                </Button>
              )}
            </div>
          </section>
        )}
        <p role="status">{message}</p>
        {savedId && <Link href={`/tickets/${savedId}`}>Mở yêu cầu đã tạo</Link>}
        <div className="directory-actions">
          {!savedId && !createKey && (
            <Link
              className="ui-button"
              data-variant="secondary"
              href="/tickets"
            >
              Hủy
            </Link>
          )}
          <Button
            type="submit"
            disabled={busy || categories.data.items.length === 0}
          >
            {savedId
              ? "Thử lại tệp đính kèm"
              : preview
                ? "Gửi yêu cầu"
                : "Xem trước yêu cầu"}
          </Button>
        </div>
      </form>
      <aside className="directory-panel directory-card">
        <h2>Trước khi gửi</h2>
        <p>
          Cho IT biết vấn đề bắt đầu khi nào, có thông báo lỗi gì và ảnh hưởng
          đến ai.
        </p>
        <p>
          Nhóm tiếp nhận do cấu hình hệ thống xác định. Không ghi mật khẩu hoặc
          thông tin bí mật vào yêu cầu.
        </p>
      </aside>
    </div>
  );
}
