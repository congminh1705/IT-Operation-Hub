"use client";

import { Distribution } from "@/components/layout/distribution";
import Link from "next/link";
import {
  RealRecordChoices,
  RealRoleChoices,
} from "@/features/assistant/real-record-choices";
import { useState, type FormEvent } from "react";
import { Button } from "@/components/ui/button";
import type { UserView } from "@/lib/api/types";
import type {
  KnowledgeView,
  EditorialView,
} from "@/lib/api/contract.generated";
import { usePrivateRead } from "@/features/assistant/real-private-read";
import {
  useAutomationCommand,
  AutomationCommandFooter,
  AutomationReadFeedback,
  AutomationPaging,
} from "@/features/automation/real-automation-shared";
import "../automation/automation.css";
import "./knowledge.css";

type Page<T> = { items: T[]; total: number; page: number; page_size: number };
type Managed = { article: KnowledgeView; capabilities: string[] };
type Management = Page<Managed> & { collections: string[] };
export function RealKnowledge({
  user,
  id,
  version,
  edit = false,
}: {
  user: UserView;
  id?: string;
  version?: number;
  edit?: boolean;
}) {
  return (
    <div className="automation knowledge">
      {id ? (
        edit ? (
          <KnowledgeEditorial key={id} user={user} id={id} />
        ) : (
          <RealKnowledgeSource
            key={`${id}:${version}`}
            user={user}
            id={id}
            version={version ?? 1}
          />
        )
      ) : (
        <KnowledgeList user={user} />
      )}
    </div>
  );
}
function KnowledgeList({ user }: { user: UserView }) {
  const [query, setQuery] = useState("");
  const [page, setPage] = useState(1);
  const [manage, setManage] = useState(false);
  const result = usePrivateRead<Page<KnowledgeView>>(
    user,
    `/api/v1/knowledge?page=${page}&page_size=20${query.trim() ? `&q=${encodeURIComponent(query.trim())}` : ""}`,
  );
  return (
    <>
      <section className="automation-panel knowledge-catalog">
        <h2>Kho kiến thức</h2>
        <p>Chỉ hiển thị phiên bản đã công bố và còn quyền truy cập.</p>
        <div className="knowledge-search">
          <label>
            Tìm bài viết
            <input
              value={query}
              maxLength={200}
              onChange={(e) => {
                setQuery(e.target.value);
                setPage(1);
              }}
            />
          </label>
          {(user.role === "ADMIN" || user.role === "IT_MANAGER") && (
            <Button onClick={() => setManage(!manage)}>
              Bài viết được cấp quyền biên tập
            </Button>
          )}
        </div>
        <AutomationReadFeedback
          status={result.state.status}
          refresh={result.refresh}
        />
        {(result.state.status === "success" ||
          result.state.status === "empty") && (
          <>
            <Distribution
              title="Bài viết"
              icon="folder"
              by="Trạng thái chỉ mục"
              values={result.state.data.items.map(
                (a) => states[a.index_state]?.[0] ?? a.index_state,
              )}
            />
            <ul className="knowledge-list">
              {result.state.data.items.map((a) => (
                <li key={a.id}>
                  <Link
                    href={`/knowledge?id=${a.id}&version=${a.published_version}`}
                  >
                    {a.title}
                  </Link>
                  <p>
                    Phiên bản {a.published_version} · Chỉ mục{" "}
                    <KnowledgeStatus value={a.index_state} />
                  </p>
                </li>
              ))}
            </ul>
            {!result.state.data.total && (
              <p>Chưa có bài viết trong phạm vi của bạn.</p>
            )}
            <AutomationPaging
              page={page}
              total={result.state.data.total}
              size={20}
              onChange={setPage}
            />
          </>
        )}
      </section>
      {manage && <KnowledgeManagement user={user} />}
    </>
  );
}
export function RealKnowledgeSource({
  user,
  id,
  version,
}: {
  user: UserView;
  id: string;
  version: number;
}) {
  const result = usePrivateRead<KnowledgeView>(
    user,
    `/api/v1/knowledge/${encodeURIComponent(id)}/versions/${version}`,
  );
  return (
    <>
      <Link href="/knowledge" className="ui-button" data-variant="secondary">
        Về kho kiến thức
      </Link>
      <AutomationReadFeedback
        status={result.state.status}
        refresh={result.refresh}
      />
      {(result.state.status === "success" ||
        result.state.status === "empty") && (
        <div className="knowledge-reader">
          <article className="automation-panel">
            <h2>{result.state.data.title}</h2>
            <p className="knowledge-meta">
              Phiên bản {result.state.data.version} ·{" "}
              <KnowledgeStatus value={result.state.data.state} /> · Chỉ mục{" "}
              <KnowledgeStatus value={result.state.data.index_state} />
            </p>
            <div className="knowledge-body">
              {result.state.data.content?.split("\n").map((line, i) => (
                <p key={i}>{line}</p>
              ))}
            </div>
            <Link className="ui-button" href="/tickets/new">
              Tạo yêu cầu hỗ trợ
            </Link>
          </article>
          <aside className="automation-panel">
            <h3>Nguồn hiện tại</h3>
            <p>
              Nguồn và lịch sử được kiểm tra lại theo quyền hiện tại. Bài cũ
              hoặc bị thu hồi không được dùng như nội dung đã xác minh.
            </p>
          </aside>
        </div>
      )}
    </>
  );
}
function KnowledgeManagement({ user }: { user: UserView }) {
  const [page, setPage] = useState(1);
  const command = useAutomationCommand();
  const [title, setTitle] = useState("");
  const [collection, setCollection] = useState("");
  const result = usePrivateRead<Management>(
    user,
    `/api/v1/knowledge/editorial?page=${page}&page_size=20`,
  );
  const collections =
    result.state.status === "success" || result.state.status === "empty"
      ? result.state.data.collections
      : [];
  async function create(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const body = Object.fromEntries(new FormData(e.currentTarget));
    await command.submit(
      { path: "/api/v1/knowledge", method: "POST", body },
      result.refresh,
    );
  }
  return (
    <section className="automation-panel">
      <h2>Quyền biên tập hiện tại</h2>
      <p>Vai trò quản lý không tự cấp quyền đọc, công bố hoặc sửa ACL.</p>
      <AutomationReadFeedback
        status={result.state.status}
        refresh={result.refresh}
      />
      {(result.state.status === "success" ||
        result.state.status === "empty") && (
        <>
          <ul className="knowledge-list">
            {result.state.data.items.map((item) => (
              <li key={item.article.id}>
                <Link href={`/knowledge?id=${item.article.id}&edit=1`}>
                  {item.article.title}
                </Link>
                <p>
                  <KnowledgeStatus value={item.article.state} /> · Quyền{" "}
                  {item.capabilities.join(", ")}
                </p>
              </li>
            ))}
          </ul>
          <AutomationPaging
            page={page}
            total={result.state.data.total}
            size={20}
            onChange={setPage}
          />
        </>
      )}
      <form onSubmit={create}>
        <h3>Tạo bài viết</h3>
        <fieldset disabled={command.locked || !collections.length}>
          <label>
            Bộ sưu tập được cấp quyền
            <select
              name="collection_id"
              required
              value={collection || collections[0] || ""}
              onChange={(e) => setCollection(e.target.value)}
            >
              {collections.map((id) => (
                <option key={id} value={id}>
                  Bộ sưu tập {id.slice(0, 8)}
                </option>
              ))}
            </select>
          </label>
          <label>
            Tiêu đề
            <input
              name="title"
              required
              maxLength={180}
              value={title}
              onChange={(e) => setTitle(e.target.value)}
            />
          </label>
        </fieldset>
        {(collections.length > 0 || command.locked) && (
          <AutomationCommandFooter command={command} label="Tạo bài viết" />
        )}
      </form>
    </section>
  );
}
function KnowledgeEditorial({ user, id }: { user: UserView; id: string }) {
  const [page, setPage] = useState(1);
  const result = usePrivateRead<EditorialView>(
    user,
    `/api/v1/knowledge/${encodeURIComponent(id)}/editorial?page=${page}&page_size=20`,
  );
  const [snapshot, setSnapshot] = useState<EditorialView | null>(null);
  return (
    <>
      <Link href="/knowledge" className="ui-button" data-variant="secondary">
        Về kho kiến thức
      </Link>
      <AutomationReadFeedback
        status={result.state.status}
        refresh={result.refresh}
      />
      {(result.state.status === "success" ||
        result.state.status === "empty") && (
        <section className="automation-panel">
          <h2>{result.state.data.article.title}</h2>
          <p>
            <KnowledgeStatus value={result.state.data.article.state} /> · Chỉ
            mục{" "}
            <KnowledgeStatus value={result.state.data.article.index_state} /> ·
            Revision {result.state.data.article.revision}
          </p>
          <ul>
            {result.state.data.versions.map((v) => (
              <li key={v.version}>
                v{v.version} · <KnowledgeStatus value={v.state} /> · {v.digest}
              </li>
            ))}
          </ul>
          <nav aria-label="Phiên bản bài viết">
            <Button disabled={page === 1} onClick={() => setPage(page - 1)}>
              Phiên bản trước
            </Button>
            <Button
              disabled={result.state.data.versions.length < 20}
              onClick={() => setPage(page + 1)}
            >
              Phiên bản tiếp
            </Button>
          </nav>
          <Button
            onClick={() =>
              setSnapshot(
                result.state.status === "success" ||
                  result.state.status === "empty"
                  ? result.state.data
                  : null,
              )
            }
          >
            Mở thao tác biên tập
          </Button>
        </section>
      )}
      {snapshot && (
        <KnowledgeCommand
          key={snapshot.article.revision}
          snapshot={snapshot}
          user={user}
          id={id}
          refresh={result.refresh}
          readable={
            result.state.status === "success" || result.state.status === "empty"
          }
        />
      )}
    </>
  );
}
function KnowledgeCommand({
  user,
  snapshot,
  id,
  refresh,
  readable,
}: {
  snapshot: EditorialView;
  user: UserView;
  id: string;
  refresh: () => Promise<void>;
  readable: boolean;
}) {
  const [mode, setMode] = useState(
    snapshot.capabilities?.includes("author")
      ? "versions"
      : snapshot.capabilities?.includes("publish")
        ? "publish"
        : "access",
  );
  const command = useAutomationCommand();
  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const data = Object.fromEntries(new FormData(e.currentTarget));
    const body: Record<string, unknown> = {
      expectedVersion: snapshot.article.revision,
    };
    if (mode === "versions") body.content = data.content;
    else if (mode === "publish") body.version = Number(data.version);
    else if (mode === "retire") body.reason = data.reason;
    else
      Object.assign(body, {
        reader_user_ids: String(data.users || "")
          .split(/[\s,]+/)
          .filter(Boolean),
        reader_team_ids: String(data.teams || "")
          .split(/[\s,]+/)
          .filter(Boolean),
        reader_roles: String(data.roles || "")
          .split(/[\s,]+/)
          .filter(Boolean),
        reason: data.reason,
      });
    await command.submit(
      { path: `/api/v1/knowledge/${id}/${mode}`, method: "POST", body },
      refresh,
    );
  }
  return (
    <form className="automation-panel" onSubmit={submit}>
      <h2>Biên tập bài viết</h2>
      {!readable && (
        <p role="alert">
          Chưa xác minh được quyền hiện tại. Bản nháp của bạn vẫn còn; chưa thể
          ghi.
        </p>
      )}
      <fieldset disabled={command.locked || !readable}>
        <label>
          Thao tác
          <select value={mode} onChange={(e) => setMode(e.target.value)}>
            <option
              value="versions"
              disabled={!snapshot.capabilities?.includes("author")}
            >
              Tạo phiên bản
            </option>
            <option
              value="publish"
              disabled={!snapshot.capabilities?.includes("publish")}
            >
              Công bố
            </option>
            {snapshot.acl && <option value="access">Đổi quyền đọc</option>}
            <option
              value="retire"
              disabled={!snapshot.capabilities?.includes("publish")}
            >
              Ngừng sử dụng
            </option>
          </select>
        </label>
        {mode === "versions" ? (
          <label>
            Nội dung
            <textarea name="content" required maxLength={100000} />
          </label>
        ) : mode === "publish" ? (
          <label>
            Phiên bản công bố
            <input name="version" type="number" required min={1} />
          </label>
        ) : (
          <label>
            Lý do
            <textarea name="reason" required minLength={10} maxLength={500} />
          </label>
        )}
        {mode === "access" && (
          <>
            <p>
              Thao tác này thay toàn bộ phạm vi đọc bằng các lựa chọn mới. Bỏ
              chọn toàn bộ sẽ thu hồi quyền đọc tương ứng.
            </p>
            <RealRecordChoices
              user={user}
              path="/api/v1/lookups?kind=asset_recipients"
              name="users"
              label="Người đọc"
              multiple
            />
            <RealRecordChoices
              user={user}
              path="/api/v1/lookups?kind=automation_teams"
              name="teams"
              label="Nhóm đọc"
              multiple
            />
            <RealRoleChoices />
            <label>
              <input type="checkbox" required />
              Tôi xác nhận thay toàn bộ quyền đọc bằng các lựa chọn này
            </label>
          </>
        )}
      </fieldset>
      {readable && (
        <AutomationCommandFooter command={command} label="Xem trước thay đổi" />
      )}
    </form>
  );
}

const states: Record<string, [string, string]> = {
  Draft: ["Bản nháp", "disabled"],
  Published: ["Đã công bố", "done"],
  Retired: ["Ngừng sử dụng", "disabled"],
  NotIndexed: ["Chưa lập chỉ mục", "disabled"],
  Pending: ["Chờ lập chỉ mục", "waiting"],
  Ready: ["Sẵn sàng", "done"],
  Failed: ["Lập chỉ mục thất bại", "blocked"],
  Revoked: ["Đã thu hồi", "disabled"],
};
function KnowledgeStatus({ value }: { value: string }) {
  const [label, tone] = states[value] ?? [value, "disabled"];
  return (
    <span className="automation-status" data-tone={tone}>
      {label}
    </span>
  );
}
