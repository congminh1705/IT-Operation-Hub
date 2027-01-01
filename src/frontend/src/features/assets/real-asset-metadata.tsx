"use client";

import { assetTypeLabel } from "./asset-labels";
import { useState, type FormEvent } from "react";
import type { UserView } from "@/lib/api/types";
import {
  useAutomationCommand,
  useAutomationRead,
  AutomationCommandFooter,
  AutomationReadFeedback,
  AutomationPaging,
} from "@/features/automation/real-automation-shared";
import type { Asset, NativePage } from "./real-assets";

export function RealAssetMetadata({
  user,
  asset,
  refresh,
}: {
  user: UserView;
  asset?: Asset;
  refresh: () => Promise<void>;
}) {
  const command = useAutomationCommand();
  const [version] = useState(asset?.version);
  const [saved, setSaved] = useState(false);
  const [page, setPage] = useState(1);
  const teams = useAutomationRead<NativePage<{ id: string; name: string }>>(
    user,
    `/api/v1/lookups?kind=automation_teams&page=${page}&page_size=20`,
  );
  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const data = Object.fromEntries(new FormData(e.currentTarget));
    const body: Record<string, unknown> = {
      code: data.code,
      serial: data.serial || null,
      asset_type: data.asset_type,
      purchase_date: data.purchase_date || null,
      warranty_expiry: data.warranty_expiry || null,
    };
    if (asset) body.expected_version = version;
    else
      Object.assign(body, {
        team_id: data.team_id,
        state: "In Stock",
        source_ref: data.source_ref,
        source_version: Number(data.source_version),
      });
    await command.submit(
      {
        path: asset
          ? `/api/v1/assets/${asset.id}`
          : "/api/v1/assets/planning-inventory",
        method: asset ? "PATCH" : "POST",
        body,
      },
      async () => {
        setSaved(true);
        await refresh();
      },
    );
  }
  return (
    <form
      className="automation-panel"
      onSubmit={submit}
      aria-label="Thông tin tài sản"
    >
      <h2>{asset ? "Sửa thông tin tài sản" : "Thêm tài sản"}</h2>
      <p>
        Người giữ và trạng thái được thay đổi bằng cấp phát / thu hồi, không sửa
        qua thông tin.
      </p>
      <fieldset className="asset-form-grid" disabled={command.locked}>
        <label>
          Mã tài sản
          <input
            name="code"
            required
            maxLength={80}
            defaultValue={asset?.code}
            pattern="[a-zA-Z0-9][a-zA-Z0-9._-]*"
          />
        </label>
        <label>
          Serial
          <input
            name="serial"
            maxLength={80}
            defaultValue={asset?.serial ?? ""}
            pattern="[a-zA-Z0-9][a-zA-Z0-9._-]*"
          />
        </label>
        <label>
          Loại
          <select
            name="asset_type"
            defaultValue={asset?.asset_type ?? "LAPTOP"}
          >
            {["LAPTOP", "DESKTOP", "MONITOR", "PRINTER", "NETWORK-DEVICE"].map(
              (type) => (
                <option key={type} value={type}>
                  {assetTypeLabel(type)}
                </option>
              ),
            )}
          </select>
        </label>
        <label>
          Ngày mua
          <input
            name="purchase_date"
            type="date"
            defaultValue={asset?.purchase_date ?? ""}
          />
        </label>
        <label>
          Hết bảo hành
          <input
            name="warranty_expiry"
            type="date"
            defaultValue={asset?.warranty_expiry ?? ""}
          />
        </label>
        {!asset && (
          <>
            <label>
              Nhóm quản lý
              <select name="team_id" required defaultValue="">
                <option value="">Chọn nhóm</option>
                {(teams.state.status === "success" ||
                  teams.state.status === "empty") &&
                  teams.state.data.items.map((t) => (
                    <option key={t.id} value={t.id}>
                      {t.name}
                    </option>
                  ))}
              </select>
            </label>
            <label>
              Nguồn ghi nhận
              <input
                name="source_ref"
                required
                maxLength={80}
                pattern="[a-zA-Z0-9][a-zA-Z0-9._-]*"
                placeholder="Mã phiếu nhập hoặc hồ sơ nguồn"
              />
            </label>
            <label>
              Phiên bản nguồn
              <input
                name="source_version"
                type="number"
                min={1}
                max={2147483647}
                defaultValue={1}
                required
              />
            </label>
          </>
        )}
      </fieldset>
      {!asset && (
        <>
          <AutomationReadFeedback
            status={teams.state.status}
            refresh={teams.refresh}
          />
          {(teams.state.status === "success" ||
            teams.state.status === "empty") && (
            <AutomationPaging
              page={page}
              total={teams.state.data.total}
              size={20}
              onChange={setPage}
            />
          )}
        </>
      )}
      <AutomationCommandFooter
        command={command}
        label={asset ? "Lưu thông tin tài sản" : "Tạo tài sản"}
      />
      {saved && (
        <p>
          Đã tải lại dữ liệu hiện tại; đối chiếu kết quả thao tác phía trên
          trước khi thực hiện tiếp.
        </p>
      )}
    </form>
  );
}
