"use client";
import { useState } from "react";
import type { UserView } from "@/lib/api/types";
import type { TicketPath } from "@/lib/api/http-account";
import { usePrivateRead } from "./real-private-read";
import {
  AutomationPaging,
  AutomationReadFeedback,
} from "@/features/automation/real-automation-shared";

export function RealRoleChoices() {
  const [roles, setRoles] = useState<string[]>([]);
  return (
    <fieldset>
      <legend>Vai trò đọc</legend>
      <input type="hidden" name="roles" value={roles.join(",")} />
      {[
        ["REQUESTER", "Người yêu cầu"],
        ["TECHNICIAN", "Chuyên viên IT"],
        ["IT_MANAGER", "Trưởng phòng IT"],
        ["ADMIN", "Quản trị viên"],
      ].map(([role, label]) => (
        <label key={role}>
          <input
            type="checkbox"
            checked={roles.includes(role)}
            onChange={(e) =>
              setRoles((old) =>
                e.target.checked
                  ? [...old, role]
                  : old.filter((item) => item !== role),
              )
            }
          />
          {label}
        </label>
      ))}
    </fieldset>
  );
}

export function RealRecordChoices({
  user,
  path,
  name,
  label,
  multiple = false,
  initialId = "",
}: {
  user: UserView;
  path: TicketPath;
  name: string;
  label: string;
  multiple?: boolean;
  initialId?: string;
}) {
  const [page, setPage] = useState(1);
  const [selected, setSelected] = useState<Record<string, string>>(() =>
    initialId ? { [initialId]: initialId } : {},
  );
  const result = usePrivateRead<{
    items: { id: string; name?: string; title?: string; code?: string }[];
    total: number;
  }>(
    user,
    `${path}${path.includes("?") ? "&" : "?"}page=${page}&page_size=20` as TicketPath,
  );
  const data =
    result.state.status === "success" || result.state.status === "empty"
      ? result.state.data
      : null;
  return (
    <section aria-label={label}>
      <h4>{label}</h4>
      <AutomationReadFeedback
        status={result.state.status}
        refresh={result.refresh}
      />
      <input
        type="hidden"
        name={name}
        value={Object.keys(selected).join(",")}
      />
      {data && (
        <>
          <ul className="knowledge-list">
            {data.items.map((item) => {
              const title = item.name ?? `${item.code} · ${item.title}`;
              return (
                <li key={item.id}>
                  <label>
                    <input
                      type={multiple ? "checkbox" : "radio"}
                      checked={Boolean(selected[item.id])}
                      onChange={(e) =>
                        setSelected((old) => {
                          const next = multiple ? { ...old } : {};
                          if (e.target.checked) next[item.id] = title;
                          else delete next[item.id];
                          return next;
                        })
                      }
                    />
                    {title}
                  </label>
                </li>
              );
            })}
          </ul>
          <AutomationPaging
            page={page}
            total={data.total}
            size={20}
            onChange={setPage}
          />
        </>
      )}
      {Object.keys(selected).length > 0 && (
        <p>Đã chọn: {Object.values(selected).join(", ")}</p>
      )}
    </section>
  );
}
