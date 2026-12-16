"use client";

import { useEffect, useMemo, useRef, useState, type FormEvent } from "react";
import { useQueryClient, useQueryState } from "@/app/providers";
import { Button } from "@/components/ui/button";
import { createHttpAccountGateway } from "@/lib/api/http-account";
import { queryKey } from "@/lib/api/query-keys";
import type { UserView } from "@/lib/api/types";

const gateway = createHttpAccountGateway();
type Attachments = {
  items: { id: string; filename: string; size_bytes: number }[];
};

export async function encodeTicketAttachment(file: File) {
  const bytes = new Uint8Array(await file.arrayBuffer());
  let binary = "";
  for (let start = 0; start < bytes.length; start += 8192) {
    binary += String.fromCharCode(...bytes.subarray(start, start + 8192));
  }
  return {
    filename: file.name,
    media_type: file.type,
    content_base64: btoa(binary),
  };
}

export function RealTicketAttachments({
  id,
  commentId,
  user,
  canUpload,
}: {
  id: string;
  commentId?: string;
  user: UserView;
  canUpload: boolean;
}) {
  const client = useQueryClient();
  const suffix = commentId
    ? `?comment_id=${encodeURIComponent(commentId)}`
    : "";
  const path =
    `/api/v1/tickets/${encodeURIComponent(id)}/attachments${suffix}` as const;
  const key = useMemo(
    () =>
      queryKey(
        { userId: user.id, scope: `real:${user.role}:${user.version}` },
        "ticket-attachments",
        { path },
      ),
    [path, user.id, user.role, user.version],
  );
  const listing = useQueryState<Attachments>(key);
  const [busy, setBusy] = useState(false);
  const [unconfirmed, setUnconfirmed] = useState(false);
  const [message, setMessage] = useState("");
  const active = useRef(false);
  const intent = useRef<string | null>(null);

  useEffect(() => {
    active.current = true;
    const read = (signal: AbortSignal) =>
      gateway.readTicket<Attachments>(path, signal);
    void client.fetch(key, read);
    const stop = client.poll(key, read);
    return () => {
      active.current = false;
      stop();
    };
  }, [client, key, path]);

  async function upload(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy) return;
    const form = event.currentTarget;
    const picker = form.elements.namedItem("files") as HTMLInputElement;
    const files = Array.from(picker.files ?? []);
    if (
      !files.length ||
      files.length > 5 ||
      files.some(
        (file) => !file.type || file.size === 0 || file.size > 10_000_000,
      )
    ) {
      setMessage("Chọn từ 1 đến 5 tệp hợp lệ, tối đa 10 MB mỗi tệp.");
      picker.focus();
      return;
    }
    intent.current ??= crypto.randomUUID();
    setBusy(true);
    setMessage("");
    try {
      const encoded = await Promise.all(files.map(encodeTicketAttachment));
      if (!active.current) return;
      const outcome = await gateway.ticket<Attachments>(path, {
        method: "POST",
        body: { files: encoded },
        key: intent.current,
      });
      if (!active.current) return;
      if (outcome.kind === "success") {
        intent.current = null;
        setUnconfirmed(false);
        form.reset();
        setMessage("Đã tải tệp lên.");
      } else if (
        outcome.kind === "unknown" ||
        outcome.kind === "pending" ||
        outcome.kind === "unavailable"
      ) {
        setUnconfirmed(true);
        setMessage(
          "Chưa xác nhận kết quả. Danh sách sẽ được tải lại. Gửi lại cùng tệp để kiểm tra.",
        );
      } else {
        intent.current = null;
        setUnconfirmed(false);
        setMessage(`Không thể tải tệp (${outcome.error.code}).`);
        picker.focus();
      }
      void client.fetch(key, (signal) =>
        gateway.readTicket<Attachments>(path, signal),
      );
    } catch {
      if (active.current)
        setMessage("Không đọc được tệp. Kiểm tra lại tệp đã chọn.");
    } finally {
      if (active.current) setBusy(false);
    }
  }

  const data =
    listing.status === "success" || listing.status === "empty"
      ? listing.data
      : undefined;
  return (
    <section aria-label={commentId ? "Tệp phản hồi" : "Tệp đính kèm"}>
      {data?.items.length ? (
        <ul>
          {data.items.map((file) => (
            <li key={file.id}>
              <a
                href={`/api/v1/attachments/${encodeURIComponent(file.id)}/download`}
              >
                {file.filename}
              </a>
            </li>
          ))}
        </ul>
      ) : null}
      {listing.status === "error" && (
        <p role="status">Không tải được danh sách tệp.</p>
      )}
      {canUpload && (
        <form
          className="ticket-upload"
          onSubmit={(event) => void upload(event)}
        >
          <label>
            {commentId ? "Tệp phản hồi" : "Tệp đính kèm"}
            <input
              name="files"
              type="file"
              multiple
              disabled={busy || unconfirmed}
            />
          </label>
          <Button type="submit" disabled={busy}>
            {unconfirmed ? "Kiểm tra lại tải lên" : "Tải tệp lên"}
          </Button>
          <p role="status">{message}</p>
        </form>
      )}
    </section>
  );
}
