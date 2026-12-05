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
    const body = Object.fromEntries(new FormData(event.currentTarget));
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
      router.replace(`/tickets/${result.data.id}`);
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

  if (categories.status === "error") return <Feedback kind="error" />;
  if (categories.status !== "success" && categories.status !== "empty")
    return <Feedback kind="loading" />;
  return (
    <form className="ticket-form" onSubmit={submit}>
      <h2>Tạo yêu cầu</h2>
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
      <p role="status">{message}</p>
      <Button
        type="submit"
        disabled={busy || categories.data.items.length === 0}
      >
        Gửi yêu cầu
      </Button>
    </form>
  );
}
