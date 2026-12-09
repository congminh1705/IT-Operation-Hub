"use client";

import { useState } from "react";
import type { UserView } from "@/lib/api/types";
import {
  useAutomationRead,
  AutomationReadFeedback,
  AutomationPaging,
} from "@/features/automation/real-automation-shared";
import type { Asset, NativePage } from "./real-assets";

export function RealTicketAssetPicker({
  user,
  initialAsset,
}: {
  user: UserView;
  initialAsset?: string;
}) {
  const [query, setQuery] = useState("");
  const [page, setPage] = useState(1);
  const [selected, setSelected] = useState("");
  const { state, refresh } = useAutomationRead<NativePage<Asset>>(
    user,
    `/api/v1/assets/ticket-picker?q=${encodeURIComponent(query)}&page=${page}&page_size=20`,
  );
  const data =
    state.status === "success" || state.status === "empty" ? state.data : null;
  const visible = data?.items.some((a) => a.id === selected);
  return (
    <section aria-label="Thiết bị liên quan">
      <label>
        Tìm thiết bị
        <input
          value={query}
          maxLength={100}
          onChange={(e) => {
            setQuery(e.target.value);
            setPage(1);
            setSelected("");
          }}
        />
      </label>
      {initialAsset && (
        <p>
          Chọn lại thiết bị trong danh sách đủ điều kiện hiện tại; liên kết đầu
          vào không cấp quyền sử dụng thiết bị.
        </p>
      )}
      <AutomationReadFeedback status={state.status} refresh={refresh} />
      <label>
        Thiết bị liên quan
        <select
          name="asset_id"
          value={visible ? selected : ""}
          onChange={(e) => setSelected(e.target.value)}
        >
          <option value="">Không gắn thiết bị</option>
          {data?.items.map((a) => (
            <option key={a.id} value={a.id}>
              {a.code} · {a.asset_type}
              {initialAsset === a.id ? " · Từ hồ sơ vừa xem" : ""}
            </option>
          ))}
        </select>
      </label>
      {data && (
        <>
          <p>{data.total} thiết bị có thể gắn theo quyền hiện tại.</p>
          <AutomationPaging
            page={page}
            total={data.total}
            size={20}
            onChange={(next) => {
              setPage(next);
              setSelected("");
            }}
          />
        </>
      )}
    </section>
  );
}
