"use client";

import { useState, type FormEvent } from "react";
import { Dialog } from "@/components/ui/dialog";
import { Button } from "@/components/ui/button";
import type { UserView } from "@/lib/api/types";
import {
  useAutomationCommand,
  useAutomationRead,
  AutomationCommandFooter,
  AutomationReadFeedback,
  AutomationPaging,
} from "@/features/automation/real-automation-shared";
import { assetLabels, type AssetDetail, type NativePage } from "./real-assets";

export function RealAssetLifecycle({
  user,
  detail,
  refresh,
  close,
}: {
  user: UserView;
  detail: AssetDetail;
  refresh: () => Promise<void>;
  close: () => void;
}) {
  const [snapshot] = useState(detail);
  const [mode, setMode] = useState(
    snapshot.current_assignment
      ? "return"
      : snapshot.asset.state === "In Stock"
        ? "issue"
        : "transition",
  );
  const [page, setPage] = useState(1);
  const [completed, setCompleted] = useState(false);
  const command = useAutomationCommand();
  const people = useAutomationRead<NativePage<{ id: string; name: string }>>(
    user,
    `/api/v1/lookups?kind=asset_recipients&page=${page}&page_size=20`,
  );
  const asset = snapshot.asset;
  const [recipient, setRecipient] = useState("");
  const [state, setState] = useState("In Stock");
  const [reason, setReason] = useState("");
  const eligible =
    people.state.status === "success" || people.state.status === "empty"
      ? people.state.data.items
      : [];
  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const body: Record<string, unknown> = { expected_version: asset.version };
    if (mode === "issue")
      Object.assign(body, { user_id: recipient, notes: reason || null });
    else if (mode === "return") body.state = state;
    else Object.assign(body, { state, reason });
    const result = await command.submit(
      {
        path: `/api/v1/assets/${asset.id}/${mode === "issue" ? "assignments" : mode === "return" ? "returns" : "transitions"}`,
        method: "POST",
        body,
      },
      refresh,
    );
    if (result?.kind === "success") setCompleted(true);
  }
  const requestClose = () => {
    if (!command.busy && !command.unknown) close();
  };
  return (
    <Dialog
      open
      title="Cấp phát / thu hồi"
      description="Đối chiếu người giữ và trạng thái hiện tại trước khi xác nhận. Backend kiểm tra lại quyền, phiên bản và điều kiện cấp phát khi ghi."
      className="asset-action-dialog automation assets"
      onRequestClose={requestClose}
    >
      <p>
        <strong>{asset.code}</strong> · {assetLabels[asset.state]} · Phiên bản{" "}
        {asset.version}
      </p>
      <p>
        Người giữ hiện tại:{" "}
        {snapshot.current_assignment?.holder_name ??
          snapshot.current_assignment?.holder_id ??
          "Chưa cấp phát"}
      </p>
      <form onSubmit={submit}>
        <fieldset
          disabled={command.locked || completed}
          className="asset-form-grid"
        >
          <label>
            Thao tác
            <select
              value={mode}
              onChange={(e) => {
                setMode(e.target.value);
                setState("In Stock");
              }}
            >
              <option
                value="issue"
                disabled={
                  asset.state !== "In Stock" ||
                  Boolean(snapshot.current_assignment)
                }
              >
                Cấp phát
              </option>
              <option value="return" disabled={!snapshot.current_assignment}>
                Thu hồi
              </option>
              <option value="transition" disabled={asset.state === "Retired"}>
                Đổi trạng thái
              </option>
            </select>
          </label>
          {mode === "issue" ? (
            <label>
              Người nhận
              <select
                required
                value={
                  eligible.some((p) => p.id === recipient) ? recipient : ""
                }
                onChange={(e) => setRecipient(e.target.value)}
              >
                <option value="">Chọn người nhận đang hoạt động</option>
                {eligible.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.name}
                  </option>
                ))}
              </select>
            </label>
          ) : (
            <label>
              Trạng thái sau thao tác
              <select value={state} onChange={(e) => setState(e.target.value)}>
                {(mode === "return"
                  ? ["In Stock", "Under Repair"]
                  : ["In Stock", "In Use", "Under Repair", "Retired"]
                ).map((s) => (
                  <option key={s} value={s}>
                    {assetLabels[s]}
                  </option>
                ))}
              </select>
            </label>
          )}
          {mode !== "return" && (
            <label>
              {mode === "issue" ? "Ghi chú cấp phát" : "Lý do đổi trạng thái"}
              <textarea
                required={mode === "transition"}
                maxLength={mode === "issue" ? 1000 : 500}
                value={reason}
                onChange={(e) => setReason(e.target.value)}
              />
            </label>
          )}
        </fieldset>
        {mode === "issue" && !command.locked && (
          <>
            <AutomationReadFeedback
              status={people.state.status}
              refresh={people.refresh}
            />
            {(people.state.status === "success" ||
              people.state.status === "empty") && (
              <AutomationPaging
                page={page}
                total={people.state.data.total}
                size={20}
                onChange={(p) => {
                  setPage(p);
                  setRecipient("");
                }}
              />
            )}
          </>
        )}
        {command.preview && (
          <section
            className="automation-notice"
            aria-label="Xem trước vòng đời"
          >
            <h3>Đối chiếu trước khi ghi</h3>
            <p>
              {mode === "issue"
                ? `Cấp cho ${eligible.find((p) => p.id === recipient)?.name ?? recipient}`
                : `${assetLabels[asset.state]} → ${assetLabels[state]}`}
            </p>
            {reason && <p>{reason}</p>}
          </section>
        )}
        {!completed ? (
          <AutomationCommandFooter
            command={command}
            label="Xem trước thao tác"
          />
        ) : (
          <p role="status">
            Đã hoàn tất thao tác và tải lại hồ sơ. Đóng hộp thoại để xem lịch sử
            mới.
          </p>
        )}
        {!completed && (
          <p>
            Nếu có xung đột, nội dung vẫn được giữ. Đóng và mở lại sau khi đối
            chiếu hồ sơ mới để tạo thao tác khác; không tự đổi phiên bản của bản
            nháp.
          </p>
        )}
        <Button
          variant="secondary"
          disabled={command.busy || command.unknown}
          onClick={requestClose}
        >
          Đóng và xem hồ sơ
        </Button>
      </form>
    </Dialog>
  );
}
