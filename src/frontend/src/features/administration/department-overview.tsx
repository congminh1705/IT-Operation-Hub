import Link from "next/link";
import { Icon } from "@/components/layout/icon";
import { roleLabels } from "@/lib/navigation";
import type { Role } from "@/lib/api/types";
import "./department-overview.css";

const resources = [
  ["users", "users", "Người dùng", "Tài khoản và quyền truy cập"],
  ["teams", "toolbox", "Nhóm IT", "Thành viên và tiếp nhận"],
  ["categories", "folder", "Danh mục", "Phân loại yêu cầu"],
  ["sla", "clock", "Chính sách SLA", "Thời hạn hỗ trợ"],
] as const;
const roles: Role[] = ["REQUESTER", "TECHNICIAN", "IT_MANAGER", "ADMIN"];

function Motif({ index }: { index: number }) {
  return (
    <svg
      className="dept-motif"
      viewBox="0 0 140 112"
      fill="none"
      aria-hidden="true"
    >
      {index === 0 &&
        [0, 1, 2, 3].map((i) => (
          <path
            key={i}
            transform={`translate(${i * 25} ${-i * 14})`}
            fill="currentColor"
            opacity=".18"
            d="M0 112 60 54 120 112V190H0Z"
          />
        ))}
      {index === 1 &&
        [62, 48, 34, 20].map((r) => (
          <circle
            key={r}
            cx="109"
            cy="88"
            r={r}
            stroke="currentColor"
            strokeWidth="8"
            opacity=".23"
          />
        ))}
      {index === 2 &&
        [0, 1, 2, 3].map((i) => (
          <path
            key={i}
            transform={`translate(0 ${i * 21})`}
            d="M30 58 90 25 150 58 90 91Z"
            fill="currentColor"
            opacity=".18"
          />
        ))}
      {index === 3 &&
        Array.from({ length: 12 }, (_, i) => (
          <path
            key={i}
            d={`M${16 + i * 9} 120 Q${34 + i * 7} ${44 + i * 6} 150 ${20 + i * 7}`}
            stroke="currentColor"
            strokeWidth="3"
            opacity=".27"
          />
        ))}
    </svg>
  );
}

export function DepartmentOverview({
  departments,
  accounts,
  failed = false,
  retry,
}: {
  departments: readonly { active: boolean }[];
  accounts?: readonly { role: Role; active: boolean }[];
  failed?: boolean;
  retry?: () => void;
}) {
  const total = departments.length;
  const active = departments.filter((d) => d.active).length;
  const percent = total ? Math.round((active / total) * 100) : 0;
  const enabled = accounts?.filter((a) => a.active).length ?? 0;
  const missing = failed ? "Chưa tải được tài khoản" : "Đang tải tài khoản…";
  return (
    <div className="dept-overview">
      <section aria-label="Thống kê tổ chức" className="dept-grid dept-stats">
        <article>
          <h2>Phòng ban</h2>
          <div className="dept-total">
            <strong>{total}</strong>
            <svg aria-hidden="true" viewBox="0 0 110 76" fill="none">
              {[
                [4, 31],
                [63, 22],
                [34, 4],
              ].map(([x, y], i) => (
                <g key={x} transform={`translate(${x} ${y})`}>
                  <path
                    d="M0 10 20 0 41 10 21 21Z"
                    fill={i === 2 ? "#64d5bc" : "#ade5d8"}
                  />
                  <path
                    d={`M0 10 21 21V${75 - y}L0 ${64 - y}Z`}
                    fill={i === 2 ? "#11968b" : "#66c8b6"}
                  />
                  <path
                    d={`M21 21 41 10V${64 - y}L21 ${75 - y}Z`}
                    fill={i === 2 ? "#06685f" : "#289c91"}
                  />
                  {Array.from({ length: i === 2 ? 5 : 2 }, (_, j) => (
                    <path
                      key={j}
                      transform={`translate(0 ${j * 9})`}
                      stroke="#d9fff4"
                      strokeWidth="3"
                      d="M5 20v4m6-1v4m5-1v4m11-5v4m6-7v4"
                    />
                  ))}
                </g>
              ))}
            </svg>
          </div>
          <small>
            {active} hoạt động · {total - active} đã ngừng
          </small>
        </article>
        <article>
          <h2>Tỷ lệ hoạt động</h2>
          <div className="dept-ratio">
            <div
              className="dept-ring"
              style={{
                background: `conic-gradient(#087f78 ${percent}%,#e4eeeb 0)`,
              }}
            >
              <b>{total ? percent + "%" : "—"}</b>
            </div>
            <span>
              <b>
                {active} / {total}
              </b>
              phòng ban
            </span>
          </div>
        </article>
        <article>
          <h2>Tài khoản</h2>
          {accounts ? (
            <>
              <strong>{accounts.length}</strong>
              <div className="dept-track">
                <i
                  style={{
                    width:
                      (accounts.length
                        ? (100 * enabled) / accounts.length
                        : 0) + "%",
                  }}
                />
              </div>
              <small>
                {enabled} hoạt động · {accounts.length - enabled} đã khóa
              </small>
            </>
          ) : (
            <p role="status">{missing}</p>
          )}
        </article>
        <article>
          <h2>Cơ cấu vai trò</h2>
          {accounts ? (
            <div className="dept-roles">
              {roles.map((role) => {
                const count = accounts.filter(
                  (item) => item.role === role,
                ).length;
                return (
                  <div key={role}>
                    <span>{roleLabels[role]}</span>
                    <div className="dept-track">
                      <i
                        style={{
                          width:
                            (accounts.length
                              ? (100 * count) / accounts.length
                              : 0) + "%",
                        }}
                      />
                    </div>
                    <b>{count}</b>
                  </div>
                );
              })}
            </div>
          ) : failed ? (
            <button
              type="button"
              className="ui-button"
              data-variant="secondary"
              onClick={retry}
            >
              Thử lại
            </button>
          ) : (
            <p>{missing}</p>
          )}
        </article>
      </section>
      <section aria-labelledby="dept-resources">
        <h2 id="dept-resources">Tài nguyên quản lý</h2>
        <nav aria-label="Tài nguyên quản lý" className="dept-grid dept-links">
          {resources.map(([path, icon, label, detail], index) => (
            <Link key={path} href={`/admin/${path}`}>
              <Motif index={index} />
              <Icon name={icon} />
              <strong>{label}</strong>
              <small>{detail}</small>
              <Icon name="arrow-right" />
            </Link>
          ))}
        </nav>
      </section>
    </div>
  );
}
