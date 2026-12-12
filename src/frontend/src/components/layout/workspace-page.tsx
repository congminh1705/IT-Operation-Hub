import { notFound } from "next/navigation";
import Link from "next/link";
import type { WorkspaceIdentity } from "@/lib/workspace-identity";
import {
  getNavigation,
  activeNavigation,
  canOpenDestination,
  effectiveScope,
  getAccountLinks,
  isKnownDestination,
  isTicketDetail,
} from "@/lib/navigation";
import { Feedback } from "../feedback/feedback";
import { Motif } from "./motif";
import { Icon } from "./icon";
import "./overview.css";
import { WorkspaceShell } from "./workspace-shell";

export type WorkspaceSearch = Record<string, string | string[] | undefined>;
const first = (value: string | string[] | undefined) =>
  Array.isArray(value) ? value[0] : value;

const descriptions: Record<string, string> = {
  "/dashboard": "Theo dõi công việc và những yêu cầu cần chú ý.",
  "/tickets": "Theo dõi trạng thái, ưu tiên và thời hạn xử lý.",
  "/tickets/new": "Mô tả vấn đề và bổ sung thông tin để IT hỗ trợ.",
  "/work": "Theo dõi tiến độ, phụ thuộc và kết quả công việc.",
  "/workforce": "Kiểm tra lịch làm việc và khả năng tiếp nhận.",
  "/assistant": "Trợ lý hỗ trợ công việc và tra cứu kiến thức.",
  "/approvals": "Xem xét các đề xuất cần quyết định.",
  "/automation/policies": "Quản lý quy trình và phạm vi tự động hóa.",
  "/knowledge": "Tra cứu hướng dẫn và các bài viết đã công bố.",
  "/assets": "Theo dõi thiết bị và lịch sử sử dụng.",
  "/reports": "Phân tích khối lượng công việc và thời hạn xử lý.",
  "/notifications": "Theo dõi các cập nhật liên quan đến bạn.",
  "/audit": "Tra cứu hoạt động theo thời gian và đối tượng.",
  "/admin/users": "Quản lý tài khoản và quyền truy cập.",
  "/admin/departments": "Quản lý các phòng ban trong tổ chức.",
  "/admin/teams": "Quản lý nhóm hỗ trợ và thành viên.",
  "/admin/categories": "Phân loại yêu cầu hỗ trợ.",
  "/admin/sla": "Thiết lập thời hạn phản hồi và giải quyết theo ưu tiên.",
  "/admin/assistant": "Kiểm soát phạm vi hoạt động của trợ lý AI.",
  "/profile/security": "Cập nhật mật khẩu bảo vệ tài khoản.",
  "/automation/activity": "Theo dõi đề xuất và kết quả thực thi.",
  "/admin/users/new": "Xác minh thông tin trước khi cấp quyền truy cập.",
  "/profile": "Thông tin cá nhân và bảo mật tài khoản.",
};
const related: Record<string, string[]> = {
  "/dashboard": ["it-tickets", "work", "workforce", "reports"],
  "/tickets": ["work", "knowledge", "assets", "assistant"],
  "/work": ["it-tickets", "workforce", "approvals", "team-work"],
  "/workforce": ["work", "team-work", "it-tickets", "reports"],
  "/assets": ["my-requests", "support-assets", "knowledge", "it-tickets"],
  "/knowledge": ["assistant", "my-requests", "assets", "it-tickets"],
  "/reports": ["overview", "it-tickets", "workforce", "audit"],
  "/notifications": ["my-requests", "work", "approvals", "assistant"],
  "/audit": ["approvals", "policies", "admin-users", "reports"],
  "/approvals": ["policies", "audit", "work", "it-tickets"],
  "/automation/policies": ["approvals", "audit", "admin-assistant", "work"],
  "/automation/activity": ["approvals", "policies", "audit", "work"],
  "/admin/assistant": ["assistant", "policies", "approvals", "audit"],
};
const directory = [
  "admin-users",
  "admin-departments",
  "admin-teams",
  "admin-categories",
  "admin-sla",
];
const personal = [
  "my-requests",
  "knowledge",
  "assets",
  "assistant",
  "notifications",
  "overview",
];

export function WorkspacePage({
  persona,
  pathname,
  search = {},
  prefix = "",
  content,
}: {
  persona: WorkspaceIdentity;
  pathname: string;
  search?: WorkspaceSearch;
  prefix?: string;
  content?: React.ReactNode;
}) {
  if (!isKnownDestination(pathname)) notFound();
  const scope = effectiveScope(persona, pathname, first(search.scope));
  const item = activeNavigation(persona, pathname, scope);
  const label =
    (pathname === "/admin/users/new" && canOpenDestination(persona, pathname)
      ? "Tạo người dùng"
      : undefined) ??
    (pathname === "/tickets/new" ? "Tạo yêu cầu" : undefined) ??
    (isTicketDetail(pathname) ? "Chi tiết yêu cầu" : undefined) ??
    (pathname === "/automation/activity" &&
    canOpenDestination(persona, pathname)
      ? "Hoạt động điều phối"
      : undefined) ??
    item?.label ??
    getAccountLinks(persona).find((item) => item.href === pathname)?.label ??
    "Không có quyền truy cập";
  const query = (first(search.q) ?? "").trim().slice(0, 180);
  const allowed = canOpenDestination(persona, pathname);
  const form =
    pathname.endsWith("/new") ||
    isTicketDetail(pathname) ||
    pathname.startsWith("/profile") ||
    !!search.id;
  const navigation = getNavigation(persona);
  const preferred =
    related[pathname] ??
    (pathname.startsWith("/admin/") ? directory : personal);
  const destinations = Array.from(new Set([...preferred, ...personal]))
    .flatMap((id) => {
      const target = navigation.find((entry) => entry.id === id);
      return target && target.href.split("?")[0] !== pathname ? [target] : [];
    })
    .slice(0, 4);
  const shortcuts =
    allowed &&
    content &&
    pathname !== "/admin/departments" &&
    pathname !== "/assistant" &&
    destinations.length > 0 ? (
      <nav className="hub-links" aria-label="Tài nguyên liên quan">
        {destinations.map(({ id, href, label, icon }, index) => (
          <Link
            key={id}
            href={prefix + href}
            prefetch={false}
            aria-label={`Mở nhanh · ${label}`}
          >
            <Motif index={index} />
            <Icon name={icon} />
            <strong>{label}</strong>
            <Icon name="arrow-right" />
          </Link>
        ))}
      </nav>
    ) : null;
  return (
    <WorkspaceShell
      persona={persona}
      pathname={pathname}
      scope={scope}
      query={query}
      prefix={prefix}
    >
      <p className="workspace-breadcrumb">
        Không gian làm việc <span aria-hidden="true">/</span> {label}
      </p>
      <div
        className="workspace-heading"
        data-hub={allowed && !!content && pathname !== "/admin/departments"}
      >
        <h1>{content && pathname === "/profile" ? "Hồ sơ cá nhân" : label}</h1>
        {allowed && descriptions[pathname] && <p>{descriptions[pathname]}</p>}
      </div>
      {!form && shortcuts}
      {allowed ? (
        (content ?? (
          <div className="shell-pending" data-effective-scope={scope}>
            {pathname === "/tickets" && query && (
              <p className="shell-search-summary">
                Từ khóa: <strong>{query}</strong>. Chưa thực hiện tìm kiếm dữ
                liệu.
              </p>
            )}
            <Feedback
              kind="empty"
              title="Chức năng chưa triển khai"
              description={
                pathname === "/logout"
                  ? "Chưa thực hiện đăng xuất. Phiên hiện tại chưa bị thay đổi; đây là màn chờ triển khai chức năng."
                  : "Điều hướng đã sẵn sàng. Nội dung và thao tác nghiệp vụ sẽ được bổ sung ở bước triển khai tiếp theo; chưa có dữ liệu được tải hoặc thay đổi."
              }
            />
            <Link href={`${prefix}/dashboard`} className="shell-return-link">
              Về tổng quan
            </Link>
          </div>
        ))
      ) : (
        <div className="shell-pending workspace-recovery">
          <Feedback kind="forbidden" />
          <Link className="ui-button" href={`${prefix}/dashboard`}>
            Về tổng quan
          </Link>
        </div>
      )}
      {form && shortcuts}
    </WorkspaceShell>
  );
}
