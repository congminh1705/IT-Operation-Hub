"use client";
import { useEffect, useRef, useState } from "react";
import { Button } from "@/components/ui/button";
import type { DraftHandoff } from "@/lib/api/contract.generated";
import { usePrivateTransport } from "./real-private-read";

export function RealDraftHandoff({
  ticketId,
  chatId,
  turnId,
  visibility,
  composerText,
  onInsert,
}: {
  ticketId: string;
  chatId: string;
  turnId: string;
  visibility: "PUBLIC" | "INTERNAL";
  composerText: string;
  onInsert: (content: string) => void;
}) {
  const privateGateway = usePrivateTransport();
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const active = useRef(false);
  useEffect(() => {
    active.current = true;
    return () => {
      active.current = false;
    };
  }, [ticketId, chatId, turnId]);
  async function insert() {
    if (busy || composerText) return;
    setBusy(true);
    const result = await privateGateway.ticket<DraftHandoff>(
      `/api/v1/assistant/conversations/${chatId}/draft-handoff`,
      {
        method: "POST",
        key: crypto.randomUUID(),
        body: { turn_id: turnId, visibility, composer_text: composerText },
      },
    );
    if (!active.current) return;
    setBusy(false);
    if (
      result.kind === "success" &&
      result.data.ticket_id === ticketId &&
      result.data.visibility === visibility &&
      result.data.submit_path === `/api/v1/tickets/${ticketId}/comments` &&
      result.data.expected_composer_text === ""
    ) {
      onInsert(result.data.content);
      setMessage(
        "Đã xác minh bản nháp. Chỉ chèn khi ô phản hồi vẫn trống; bạn cần xem trước và xác nhận gửi riêng.",
      );
    } else
      setMessage(
        "Không thể dùng bản nháp hoặc nguồn/quyền đã thay đổi. Nội dung bạn đang soạn được giữ nguyên.",
      );
  }
  return (
    <section aria-label="Bản nháp từ trợ lý">
      <p>Bản nháp chỉ hỗ trợ soạn nội dung, không tự gửi phản hồi.</p>
      <Button
        disabled={busy || Boolean(composerText)}
        onClick={() => void insert()}
      >
        Kiểm tra nguồn và chèn bản nháp
      </Button>
      {composerText && (
        <p>Ô phản hồi có nội dung; không ghi đè bản đang soạn.</p>
      )}
      <p role="status">{message}</p>
    </section>
  );
}
