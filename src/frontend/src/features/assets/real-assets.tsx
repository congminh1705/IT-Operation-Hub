"use client";

import { Distribution } from "@/components/layout/distribution";
import Link from "next/link";
import { useState } from "react";
import { Button } from "@/components/ui/button";
import { Feedback } from "@/components/feedback/feedback";
import type { UserView } from "@/lib/api/types";
import type { TicketPublic } from "@/lib/api/contract.generated";
import {
  useAutomationRead,
  AutomationReadFeedback,
  AutomationPaging,
} from "@/features/automation/real-automation-shared";
import { RealAssetMetadata } from "./real-asset-metadata";
import { RealAssetLifecycle } from "./real-asset-lifecycle";
import "../automation/automation.css";
import "./assets.css";

export type Asset = {
  id: string;
  code: string;
  asset_type: string;
  state: string;
  version?: number;
  serial?: string | null;
  purchase_date?: string | null;
  warranty_expiry?: string | null;
};
export type Assignment = {
  id: string;
  holder_id: string;
  holder_name?: string | null;
  assigned_at: string;
  returned_at: string | null;
};
export type AssetDetail = {
  asset: Asset;
  current_assignment: Assignment | null;
  assignment_history: Assignment[];
  related_ticket_ids: string[];
};
export type NativePage<T> = {
  items: T[];
  total: number;
  page: number;
  page_size: number;
};
export const assetLabels: Record<string, string> = {
  "In Stock": "Trong kho",
  "In Use": "Đang sử dụng",
  "Under Repair": "Đang sửa chữa",
  Retired: "Ngừng sử dụng",
};
export const assetTone: Record<string, string> = {
  "In Stock": "stock",
  "In Use": "assigned",
  "Under Repair": "repair",
  Retired: "retired",
};

export function RealAssets({
  user,
  id,
  own,
}: {
  user: UserView;
  id?: string;
  own: boolean;
}) {
  return id ? (
    <NativeAssetDetail user={user} id={id} own={own} />
  ) : (
    <NativeAssetList user={user} own={own} />
  );
}
function NativeAssetList({ user, own }: { user: UserView; own: boolean }) {
  const [query, setQuery] = useState("");
  const [assetState, setAssetState] = useState("");
  const [page, setPage] = useState(1);
  const [create, setCreate] = useState(false);
  const manager = user.role === "ADMIN" || user.role === "IT_MANAGER";
  const scope = own ? "own" : manager ? "catalog" : "support";
  const { state, refresh } = useAutomationRead<NativePage<Asset>>(
    user,
    `/api/v1/assets?scope=${scope}${assetState ? `&state=${encodeURIComponent(assetState)}` : ""}&q=${encodeURIComponent(query)}&page=${page}&page_size=20`,
  );
  return (
    <div className="automation assets">
      <section className="automation-panel">
        <header className="asset-toolbar">
          <h2>
            {own
              ? "Thiết bị đang được cấp cho bạn"
              : manager
                ? "Danh mục tài sản"
                : "Thiết bị hỗ trợ"}
          </h2>
          <div className="automation-actions">
            <Link
              className="ui-button"
              href={`/assets?scope=${own ? "work" : "mine"}`}
            >
              {own ? "Danh mục được phép xem" : "Thiết bị của tôi"}
            </Link>
            {manager && (
              <Button onClick={() => setCreate(!create)}>Thêm tài sản</Button>
            )}
          </div>
        </header>
        <div className="asset-filters asset-search">
          <label>
            Tìm tài sản
            <input
              value={query}
              maxLength={100}
              onChange={(e) => {
                setQuery(e.target.value);
                setPage(1);
              }}
              placeholder="Mã, loại hoặc serial trong phạm vi được phép"
            />
          </label>
          <label>
            Trạng thái tài sản
            <select
              value={assetState}
              onChange={(e) => {
                setAssetState(e.target.value);
                setPage(1);
              }}
            >
              <option value="">Tất cả trạng thái</option>
              {Object.entries(assetLabels).map(([value, label]) => (
                <option key={value} value={value}>
                  {label}
                </option>
              ))}
            </select>
          </label>
        </div>
        <AutomationReadFeedback status={state.status} refresh={refresh} />
        {(state.status === "success" || state.status === "empty") && (
          <>
            <Distribution
              title="Tài sản"
              icon="laptop"
              by="Tình trạng thiết bị"
              values={state.data.items.map(
                (a) => assetLabels[a.state] ?? a.state,
              )}
            />
            <p>{state.data.total} tài sản trong phạm vi hiện tại</p>
            {!state.data.items.length ? (
              <Feedback kind="empty" />
            ) : (
              <ul className="asset-table" aria-label="Danh sách tài sản">
                <li className="asset-column-headings">
                  <span>Mã tài sản</span>
                  <span>Loại</span>
                  <span>Serial</span>
                  <span>Trạng thái</span>
                  <span>Chi tiết</span>
                </li>
                {state.data.items.map((a) => (
                  <li key={a.id}>
                    <strong>{a.code}</strong>
                    <span>{a.asset_type}</span>
                    <span>{a.serial ?? "—"}</span>
                    <span data-asset-state={assetTone[a.state]}>
                      {assetLabels[a.state] ?? a.state}
                    </span>
                    <Link
                      href={`/assets?scope=${own ? "mine" : "work"}&id=${a.id}`}
                    >
                      Xem hồ sơ {a.code}
                    </Link>
                  </li>
                ))}
              </ul>
            )}
            <AutomationPaging
              page={page}
              total={state.data.total}
              size={20}
              onChange={setPage}
            />
          </>
        )}
      </section>
      {create && manager && <RealAssetMetadata user={user} refresh={refresh} />}
    </div>
  );
}
function NativeAssetDetail({
  user,
  id,
  own,
}: {
  user: UserView;
  id: string;
  own: boolean;
}) {
  const [edit, setEdit] = useState(false);
  const [lifecycle, setLifecycle] = useState(false);
  const { state, refresh } = useAutomationRead<AssetDetail>(
    user,
    `/api/v1/assets/${encodeURIComponent(id)}`,
  );
  const [tab, setTab] = useState("info");
  const manager = user.role === "ADMIN" || user.role === "IT_MANAGER";
  if (state.status !== "success" && state.status !== "empty")
    return <AutomationReadFeedback status={state.status} refresh={refresh} />;
  const detail = state.data;
  const asset = detail.asset;
  return (
    <div className="automation assets">
      <Link
        className="ui-button"
        data-variant="secondary"
        href={`/assets?scope=${own ? "mine" : "work"}`}
      >
        Về danh sách tài sản
      </Link>
      <section className="automation-panel" aria-label="Hồ sơ tài sản">
        <h2>{asset.code}</h2>
        <p>
          {asset.asset_type}
          {asset.serial ? ` · ${asset.serial}` : ""}
        </p>
        <p data-asset-state={assetTone[asset.state]}>
          {assetLabels[asset.state] ?? asset.state}
        </p>
        <div className="automation-actions">
          {manager && (
            <Button onClick={() => setEdit(!edit)}>Sửa thông tin</Button>
          )}
          {manager && asset.state !== "Retired" && (
            <Button onClick={() => setLifecycle(true)}>
              Cấp phát / thu hồi
            </Button>
          )}
          {asset.state !== "Retired" &&
            (manager || detail.current_assignment?.holder_id === user.id) && (
              <Link
                className="ui-button"
                data-variant="secondary"
                href={`/tickets/new?asset=${asset.id}`}
              >
                Yêu cầu hỗ trợ thiết bị
              </Link>
            )}
        </div>
        <nav className="automation-actions" aria-label="Nội dung hồ sơ tài sản">
          {[
            ["info", "Thông tin"],
            ["history", "Lịch sử cấp phát"],
            ["tickets", "Ticket liên quan"],
          ].map(([key, label]) => (
            <Button
              key={key}
              variant={tab === key ? "primary" : "secondary"}
              aria-pressed={tab === key}
              onClick={() => setTab(key)}
            >
              {label}
            </Button>
          ))}
        </nav>
        {tab === "info" && (
          <dl className="automation-facts">
            <div>
              <dt>Loại</dt>
              <dd>{asset.asset_type}</dd>
            </div>
            <div>
              <dt>Ngày mua</dt>
              <dd>{asset.purchase_date ?? "—"}</dd>
            </div>
            <div>
              <dt>Bảo hành</dt>
              <dd>{asset.warranty_expiry ?? "—"}</dd>
            </div>
            <div>
              <dt>Người giữ</dt>
              <dd className="asset-reference">
                {detail.current_assignment?.holder_name ??
                  detail.current_assignment?.holder_id ??
                  "Chưa cấp phát"}
              </dd>
            </div>
          </dl>
        )}
        {tab === "history" && (
          <NativeAssetHistory key={asset.version} user={user} id={id} />
        )}
        {tab === "tickets" && <NativeAssetTickets user={user} id={id} />}
      </section>
      {lifecycle && manager && (
        <RealAssetLifecycle
          user={user}
          detail={detail}
          refresh={refresh}
          close={() => setLifecycle(false)}
        />
      )}
      {edit && manager && (
        <RealAssetMetadata
          key={asset.id}
          user={user}
          asset={asset}
          refresh={refresh}
        />
      )}
    </div>
  );
}
function NativeAssetHistory({ user, id }: { user: UserView; id: string }) {
  const [page, setPage] = useState(1);
  const { state, refresh } = useAutomationRead<NativePage<Assignment>>(
    user,
    `/api/v1/assets/${encodeURIComponent(id)}/assignments?page=${page}&page_size=10`,
  );
  return (
    <section aria-label="Lịch sử cấp phát">
      <h3>Lịch sử cấp phát</h3>
      <AutomationReadFeedback status={state.status} refresh={refresh} />
      {(state.status === "success" || state.status === "empty") && (
        <>
          {state.data.items.length ? (
            <ol>
              {state.data.items.map((a) => (
                <li key={a.id}>
                  <span className="asset-reference">
                    {a.holder_name ?? a.holder_id}
                  </span>{" "}
                  · {new Date(a.assigned_at).toLocaleString("vi-VN")} ·{" "}
                  {a.returned_at
                    ? `Đã thu hồi ${new Date(a.returned_at).toLocaleString("vi-VN")}`
                    : "Đang giữ"}
                </li>
              ))}
            </ol>
          ) : (
            <p>Chưa có lịch sử trong phạm vi của bạn.</p>
          )}
          <AutomationPaging
            page={page}
            total={state.data.total}
            size={10}
            onChange={setPage}
          />
        </>
      )}
    </section>
  );
}
function NativeAssetTickets({ user, id }: { user: UserView; id: string }) {
  const [page, setPage] = useState(1);
  const { state, refresh } = useAutomationRead<NativePage<TicketPublic>>(
    user,
    `/api/v1/assets/${encodeURIComponent(id)}/tickets?page=${page}&page_size=10`,
  );
  return (
    <section aria-label="Ticket liên quan">
      <h3>Ticket liên quan</h3>
      <p>Quyền xem tài sản không cấp thêm quyền xem ticket.</p>
      <AutomationReadFeedback status={state.status} refresh={refresh} />
      {(state.status === "success" || state.status === "empty") && (
        <>
          {state.data.items.length ? (
            <ul>
              {state.data.items.map((t) => (
                <li key={t.id}>
                  <Link href={`/tickets/${t.id}`}>
                    {t.code} · {t.title}
                  </Link>
                </li>
              ))}
            </ul>
          ) : (
            <p>Chưa có ticket liên quan trong phạm vi của bạn.</p>
          )}
          <AutomationPaging
            page={page}
            total={state.data.total}
            size={10}
            onChange={setPage}
          />
        </>
      )}
    </section>
  );
}
