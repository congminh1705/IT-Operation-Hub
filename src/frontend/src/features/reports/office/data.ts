import { useEffect, useState } from "react";
import { useOptionalRealSession } from "@/features/auth/real-session";
import { usePrivateTransport } from "@/features/assistant/real-private-read";
import type { TaskView, UserView } from "@/lib/api/contract.generated";
import type { TicketPath } from "@/lib/api/http-account";

export type Named = {
  id: string;
  name: string;
  active: boolean;
  description?: string;
  manager_name?: string;
};
export type Person = Pick<
  UserView,
  "id" | "display_name" | "active" | "role"
> & { department_id: string | null };
export type Work = Pick<
  TaskView,
  "id" | "title" | "team_id" | "status" | "remaining_minutes" | "assignee_id"
>;
export type Room = Named & {
  unmapped?: boolean;
  people?: Person[];
  tasks?: Work[];
  open?: Work[];
  blocked?: number;
  href: string;
};
type Page<T> = { items: T[]; page_size: number; total: number };
type Snapshot = { groups: Named[]; people?: Person[]; tasks?: Work[] };
type Resource =
  | "/api/v1/departments"
  | "/api/v1/users"
  | "/api/v1/tasks?scope=work"
  | "/api/v1/lookups?kind=automation_teams";

// Resolve complete pages before showing totals. A missing response is never a zero.
export function useOfficeData(departments: boolean, user: UserView) {
  const session = useOptionalRealSession()!;
  const privateGateway = usePrivateTransport();
  const admin = session.admin;
  const [revision, reload] = useState(0);
  const [snapshot, set] = useState<{ key: string; data: Snapshot | null }>();
  const key = JSON.stringify([
    user.id,
    user.role,
    user.version,
    departments,
    revision,
  ]);
  useEffect(() => {
    const controller = new AbortController();
    const { signal } = controller;
    async function collect<T extends { id: string }>(resource: Resource) {
      const items = new Map<string, T>();
      for (let page = 1; !signal.aborted; page++) {
        const suffix = "page=" + page + "&page_size=100";
        const result =
          resource === "/api/v1/users" || resource === "/api/v1/departments"
            ? await admin<Page<T>>(`${resource}?${suffix}`, { signal })
            : await privateGateway.readTicket<Page<T>>(
                `${resource}&${suffix}` as TicketPath,
                signal,
              );
        if (result.kind !== "success" || signal.aborted) return;
        for (const item of result.data.items) items.set(item.id, item);
        if (items.size >= result.data.total) return [...items.values()];
        if (
          !result.data.items.length ||
          page * (result.data.page_size || 100) >= result.data.total
        )
          return;
      }
    }
    async function read() {
      const [groups, people, tasks] = await Promise.all([
        collect<Named>(
          departments
            ? "/api/v1/departments"
            : "/api/v1/lookups?kind=automation_teams",
        ),
        departments ? collect<Person>("/api/v1/users") : undefined,
        collect<Work>("/api/v1/tasks?scope=work"),
      ]);
      if (!signal.aborted)
        set({ key, data: groups ? { groups, people, tasks } : null });
    }
    void read().catch(() => {
      if (!signal.aborted) set({ key, data: null });
    });
    return () => controller.abort();
  }, [key, admin, departments, privateGateway]);
  return {
    data: snapshot?.key === key ? snapshot.data : undefined,
    refresh: () => reload((n) => n + 1),
  };
}

export function officeRooms(
  data: Snapshot,
  departments: boolean,
  href: (id: string) => string,
): Room[] {
  const byPerson = new Map(data.people?.map((p) => [p.id, p.department_id]));
  const staff = Map.groupBy(data.people ?? [], (p) => p.department_id);
  const work = Map.groupBy(data.tasks ?? [], (t) =>
    departments ? byPerson.get(t.assignee_id ?? "") : t.team_id,
  );
  return data.groups.map((group) => {
    const people = data.people ? (staff.get(group.id) ?? []) : undefined;
    const tasks =
      data.tasks && (!departments || people)
        ? (work.get(group.id) ?? [])
        : undefined;
    const open = tasks?.filter(
      (t) => t.status !== "Done" && t.status !== "Cancelled",
    );
    return {
      ...group,
      active: group.active !== false,
      people,
      tasks,
      open,
      blocked: open?.filter((t) => t.status === "Blocked").length,
      href: departments
        ? "/admin/departments?department_id=" + encodeURIComponent(group.id)
        : href(group.id),
    };
  });
}
// Match the support areas from design/final/dashboard/dashboard.js only within the visible team directory.
const supportAreas = ["Thiết bị", "Mạng", "Phần mềm", "Tài khoản"];
export function supportRooms(teams: Room[]): Room[] {
  return supportAreas.map((name, index) => {
    const matches = teams.filter(
      (team) =>
        team.name
          .trim()
          .replace(/^nhóm\s+/iu, "")
          .localeCompare(name, "vi", { sensitivity: "accent" }) === 0,
    );
    return matches.length === 1
      ? { ...matches[0], name }
      : { id: "area-" + index, name, active: false, unmapped: true, href: "" };
  });
}
export const status = (r: Room) =>
  r.unmapped
    ? "Chưa có dữ liệu nhóm trong phạm vi của bạn"
    : r.active
      ? "Hoạt động"
      : "Đã ngừng";
export function summary(r: Room) {
  return [
    status(r),
    r.people && r.people.length + " nhân sự",
    r.open && r.open.length + " việc mở",
    r.blocked ? r.blocked + " bị chặn" : null,
  ]
    .filter(Boolean)
    .join(" · ");
}
