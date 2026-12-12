"use client";
import { Distribution } from "@/components/layout/distribution";
import Link from "next/link";
import { useRouter } from "next/navigation";
import type { WorkspaceSearch } from "@/components/layout/workspace-page";
import type { UserView } from "@/lib/api/types";
import type { AuditView, AuditViewPage } from "@/lib/api/contract.generated";
import { usePrivateRead } from "@/features/assistant/real-private-read";
import { AutomationReadFeedback } from "@/features/automation/real-automation-shared";
import { Button } from "@/components/ui/button";
import "../automation/automation.css";
import "./monitoring.css";

function auditQuery(search: WorkspaceSearch, page: number) {
  const p = new URLSearchParams({ page: String(page), page_size: "20" });
  for (const key of ["q", "actor_id", "target_id"])
    if (typeof search[key] === "string" && search[key]) p.set(key, search[key]);
  return p;
}
export function RealAudit({
  user,
  search,
}: {
  user: UserView;
  search: WorkspaceSearch;
}) {
  const router = useRouter();
  const page = Math.max(1, Math.trunc(Number(search.page) || 1));
  const query = auditQuery(search, page);
  const result = usePrivateRead<AuditViewPage>(user, `/api/v1/audit?${query}`);
  const data =
    result.state.status === "success" || result.state.status === "empty"
      ? result.state.data
      : null;
  const selected = typeof search.entry === "string" ? search.entry : "";
  return (
    <section
      className="automation automation-panel monitoring"
      aria-label="Nhật ký hoạt động"
    >
      <h2>Nhật ký hoạt động</h2>
      <p>
        {user.role === "ADMIN"
          ? "Hoạt động quản trị và nghiệp vụ được phép"
          : "Nhật ký nghiệp vụ trong phạm vi được phép"}{" "}
        · Chỉ hiển thị dữ kiện đã được che lọc; không có nội dung hội thoại
        riêng.
      </p>
      <form
        className="audit-filters"
        key={query.toString()}
        onSubmit={(e) => {
          e.preventDefault();
          const p = new URLSearchParams();
          for (const [key, value] of new FormData(e.currentTarget))
            if (String(value).trim()) p.set(key, String(value).trim());
          router.push("/audit?" + p);
        }}
      >
        <label>
          Tìm thao tác
          <input
            type="search"
            name="q"
            maxLength={80}
            defaultValue={typeof search.q === "string" ? search.q : ""}
            placeholder="Ví dụ: ticket.priority"
          />
        </label>
        <label>
          Mã người thực hiện
          <input
            name="actor_id"
            defaultValue={
              typeof search.actor_id === "string" ? search.actor_id : ""
            }
          />
        </label>
        <label>
          Mã đối tượng
          <input
            name="target_id"
            defaultValue={
              typeof search.target_id === "string" ? search.target_id : ""
            }
          />
        </label>
        <Button type="submit">Lọc nhật ký</Button>
        <Link href="/audit">Xóa bộ lọc</Link>
      </form>
      <AutomationReadFeedback
        status={result.state.status}
        refresh={result.refresh}
      />
      {data && (
        <>
          <Distribution
            title="Sự kiện"
            icon="history"
            by="Loại tác nhân"
            values={data.items.map((a) => a.actor_type)}
          />
          <p>Tổng {data.total} sự kiện được phép</p>
          <div className="audit-table-wrap">
            <table className="audit-table">
              <thead>
                <tr>
                  <th>Thời gian (GMT+7)</th>
                  <th>Người thực hiện</th>
                  <th>Thao tác</th>
                  <th>Đối tượng</th>
                  <th>Chi tiết</th>
                </tr>
              </thead>
              <tbody>
                {data.items.map((item) => (
                  <tr key={item.id}>
                    <td>
                      {new Date(item.occurred_at).toLocaleString("vi-VN", {
                        timeZone: "Asia/Ho_Chi_Minh",
                      })}
                    </td>
                    <td>
                      {item.actor_type} · {item.actor_id.slice(0, 8)}
                    </td>
                    <td>{item.safe_summary}</td>
                    <td>{item.resource_reference}</td>
                    <td>
                      <Link href={"/audit?" + query + "&entry=" + item.id}>
                        Xem sự kiện
                      </Link>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {data.total === 0 && (
            <p>Không có sự kiện trong phạm vi và bộ lọc này.</p>
          )}
          <nav className="automation-actions">
            {page > 1 && (
              <Link href={"/audit?" + auditQuery(search, page - 1)}>
                Trang trước
              </Link>
            )}
            <span>Trang {page}</span>
            {page * 20 < data.total && (
              <Link href={"/audit?" + auditQuery(search, page + 1)}>
                Trang sau
              </Link>
            )}
          </nav>
        </>
      )}
      {selected && <AuditDetail key={selected} user={user} id={selected} />}
    </section>
  );
}
function AuditDetail({ user, id }: { user: UserView; id: string }) {
  const result = usePrivateRead<AuditView>(
    user,
    `/api/v1/audit/${encodeURIComponent(id)}`,
  );
  const data =
    result.state.status === "success" || result.state.status === "empty"
      ? result.state.data
      : null;
  return (
    <section aria-label="Chi tiết sự kiện">
      <h3>Chi tiết sự kiện</h3>
      <AutomationReadFeedback
        status={result.state.status}
        refresh={result.refresh}
      />
      {data && (
        <>
          <p>
            {data.action} · {data.resource_reference}
          </p>
          <p>
            {data.reason_status === "available"
              ? `Lý do: ${data.reason_label}`
              : data.reason_status === "unavailable"
                ? "Có ghi nhận lý do, nội dung không khả dụng trong projection an toàn."
                : "Không ghi nhận lý do."}
          </p>
          <div className="report-columns">
            {(
              [
                ["Trước", data.before],
                ["Sau", data.after],
              ] as const
            ).map(([label, values]) => (
              <section key={label}>
                <h4>{label}</h4>
                <dl>
                  {Object.entries(values).map(([key, value]) => (
                    <div key={key}>
                      <dt>{key}</dt>
                      <dd>{value === null ? "Không có" : String(value)}</dd>
                    </div>
                  ))}
                </dl>
              </section>
            ))}
          </div>
        </>
      )}
    </section>
  );
}
