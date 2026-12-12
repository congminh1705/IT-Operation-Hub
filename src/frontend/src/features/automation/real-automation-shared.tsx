"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { useQueryClient, useQueryState } from "@/app/providers";
import { Button } from "@/components/ui/button";
import { Feedback } from "@/components/feedback/feedback";
import {
  createHttpAccountGateway,
  type TicketPath,
} from "@/lib/api/http-account";
import { queryKey } from "@/lib/api/query-keys";
import type { UserView } from "@/lib/api/types";

export const automationGateway = createHttpAccountGateway();
export function automationTone(status: string) {
  return ["Succeeded", "Processed"].includes(status)
    ? "done"
    : ["Failed", "Conflict", "Rejected"].includes(status)
      ? "blocked"
      : ["Claimed", "Running"].includes(status)
        ? "active"
        : [
              "Pending",
              "Queued",
              "RetryScheduled",
              "Approved",
              "AwaitingApproval",
            ].includes(status)
          ? "waiting"
          : "disabled";
}
export function useAutomationRead<T>(user: UserView, path: TicketPath) {
  const client = useQueryClient();
  const key = useMemo(
    () =>
      queryKey(
        { userId: user.id, scope: `real:${user.role}:${user.version}` },
        "native-automation",
        { path },
      ),
    [user.id, user.role, user.version, path],
  );
  const state = useQueryState<T>(key);
  useEffect(() => {
    const read = (signal: AbortSignal) =>
      automationGateway.readTicket<T>(path, signal);
    void client.fetch(key, read);
    return client.poll(key, read);
  }, [client, key, path]);
  return {
    state,
    refresh: () =>
      client.refresh(key, (signal) =>
        automationGateway.readTicket<T>(path, signal),
      ),
  };
}

type Intent = {
  path: TicketPath;
  method: "POST" | "PATCH";
  body: Record<string, unknown>;
};
export function useAutomationCommand() {
  const [preview, setPreview] = useState(false);
  const [busy, setBusy] = useState(false);
  const [unknown, setUnknown] = useState(false);
  const [message, setMessage] = useState("");
  const receipt = useRef<(Intent & { key: string }) | null>(null);
  async function submit(intent: Intent, refresh: () => Promise<void>) {
    if (busy) return;
    if (!receipt.current) {
      receipt.current = {
        ...structuredClone(intent),
        key: crypto.randomUUID(),
      };
      setPreview(true);
      setMessage("");
      return;
    }
    setBusy(true);
    const request = receipt.current;
    const result = await automationGateway.ticket(request.path, request);
    if (result.kind === "success") {
      receipt.current = null;
      setUnknown(false);
      setPreview(false);
      setMessage(
        "Đã ghi nhận thao tác. Kết quả thực thi xem ở trạng thái hiện tại.",
      );
    } else if (
      result.kind === "unknown" ||
      result.kind === "unavailable" ||
      result.kind === "pending"
    ) {
      setUnknown(true);
      setMessage(
        result.kind === "pending"
          ? "Đã tiếp nhận yêu cầu; chưa xác nhận kết quả thực thi."
          : "Chưa xác nhận kết quả. Kiểm tra lại cùng nội dung và mã thao tác.",
      );
    } else {
      receipt.current = null;
      setUnknown(false);
      setPreview(false);
      setMessage(
        `Không thể thực hiện (${result.error.code}). Đối chiếu dữ liệu mới trước khi thử lại.`,
      );
    }
    await refresh();
    setBusy(false);
    return result;
  }
  return {
    preview,
    busy,
    unknown,
    locked: preview || busy || unknown,
    message,
    submit,
    cancel: () => {
      if (busy || unknown) return;
      receipt.current = null;
      setPreview(false);
    },
  };
}
export function AutomationCommandFooter({
  command,
  label,
}: {
  command: ReturnType<typeof useAutomationCommand>;
  label: string;
}) {
  return (
    <>
      <p role="status">{command.message}</p>
      {command.preview && (
        <p>Đối chiếu các giá trị đang khóa phía trên trước khi xác nhận.</p>
      )}
      <div className="automation-actions">
        {command.preview && !command.unknown && (
          <Button
            type="button"
            disabled={command.busy}
            onClick={command.cancel}
          >
            Quay lại chỉnh sửa
          </Button>
        )}
        <Button type="submit" disabled={command.busy}>
          {command.unknown
            ? "Kiểm tra lại kết quả"
            : command.preview
              ? "Xác nhận thao tác"
              : label}
        </Button>
      </div>
    </>
  );
}
export function AutomationReadFeedback({
  status,
  refresh,
}: {
  status: string;
  refresh: () => Promise<void>;
}) {
  return status === "error" ? (
    <Feedback
      kind="error"
      action={{ label: "Thử lại", onClick: () => void refresh() }}
    />
  ) : status === "pending" || status === "idle" ? (
    <Feedback kind="loading" />
  ) : null;
}
export function AutomationPaging({
  page,
  total,
  size,
  onChange,
}: {
  page: number;
  total: number;
  size: number;
  onChange: (page: number) => void;
}) {
  if (page === 1 && total <= size) return null;
  return (
    <nav className="automation-actions" aria-label="Phân trang">
      <Button disabled={page <= 1} onClick={() => onChange(page - 1)}>
        Trang trước
      </Button>
      <span>Trang {page}</span>
      <Button
        disabled={page * size >= total}
        onClick={() => onChange(page + 1)}
      >
        Trang sau
      </Button>
    </nav>
  );
}
