"use client";

import { MissingWorkspace } from "@/components/layout/missing-workspace";
import { useEffect } from "react";
import { useRouter } from "next/navigation";
import { RealAdmin } from "@/features/administration/real-admin";
import { RealTicketList } from "@/features/tickets/intake/real-ticket-list";
import { RealTicketDetail } from "@/features/tickets/intake/real-ticket-detail";
import { RealTicketForm } from "@/features/tickets/intake/real-ticket-form";
import { RealNotifications } from "@/features/monitoring/real-notifications";
import { RealAudit } from "@/features/monitoring/real-audit";
import { RealWorkBoard } from "@/features/work/real-work-board";
import { RealWorkforceCalendar } from "@/features/workforce/real-workforce-calendar";
import { RealAutomationPolicies } from "@/features/automation/real-automation-policies";
import { RealAutomationRuns } from "@/features/automation/real-automation-runs";
import { RealApprovals } from "@/features/automation/real-approvals";
import { RealAssets } from "@/features/assets/real-assets";
import { RealKnowledge } from "@/features/knowledge/real-knowledge";
import { RealPersonalDashboard } from "@/features/reports/real-personal-dashboard";
import {
  RealReports,
  RealReportExplanation,
} from "@/features/reports/real-reports";
import {
  RealAssistant,
  RealAssistantSettings,
} from "@/features/assistant/real-assistant";
import { Feedback } from "@/components/feedback/feedback";
import {
  WorkspacePage,
  type WorkspaceSearch,
} from "@/components/layout/workspace-page";
import {
  canOpenDestination,
  isKnownDestination,
  isTicketDetail,
} from "@/lib/navigation";
import { workspaceIdentity } from "@/lib/workspace-identity";
import { ProfileEditor } from "./profile-form";
import { PasswordEditor } from "./password-form";
import { useRealSession } from "./real-session";
import type { RealSessionStore } from "./real-session-store";
import { safeReturnPath } from "./session";

export function realReturnPath(value: string | null): string {
  const url = new URL(safeReturnPath(value), "https://itoh.invalid");
  url.searchParams.delete("demo");
  return url.pathname + url.search;
}

export function RealWorkspaceEntry({
  store,
  pathname,
  search,
}: {
  store: RealSessionStore;
  pathname: string;
  search: WorkspaceSearch;
}) {
  const state = useRealSession(store);
  const router = useRouter();
  const logout = pathname === "/logout";
  const params = new URLSearchParams();
  for (const [key, value] of Object.entries(search)) {
    if (typeof value === "string") params.set(key, value);
  }
  const target = realReturnPath(`${pathname}?${params}`);
  useEffect(() => {
    if (logout) void store.logout();
    else void store.refresh();
  }, [logout, pathname, store]);
  useEffect(() => {
    if (state.status === "signed-out")
      router.replace(
        logout ? "/login" : `/login?returnTo=${encodeURIComponent(target)}`,
      );
  }, [state.status, logout, target, router]);

  if (state.status === "password-required" && !logout)
    return (
      <main className="workspace-main">
        <h1>Đổi mật khẩu tạm thời</h1>
        <PasswordEditor changePassword={store.changeOwnPassword} />
      </main>
    );
  if (state.status === "logout-error")
    return (
      <Feedback
        kind="error"
        title="Chưa xác nhận đăng xuất"
        action={{ label: "Thử lại", onClick: () => void store.logout() }}
      />
    );
  if (state.status === "unavailable")
    return (
      <Feedback
        kind="error"
        title="Chưa kiểm tra được phiên"
        action={{ label: "Thử lại", onClick: () => void store.refresh() }}
      />
    );
  if (logout || state.status !== "authenticated")
    return <p role="status">Đang kiểm tra phiên đăng nhập…</p>;
  if (!isKnownDestination(pathname))
    return (
      <MissingWorkspace
        persona={workspaceIdentity(state.user)}
        pathname={pathname}
      />
    );

  const persona = workspaceIdentity(state.user);
  return (
    <WorkspacePage
      persona={persona}
      pathname={pathname}
      search={search}
      content={
        pathname === "/dashboard" ? (
          state.user.role === "REQUESTER" ||
          state.user.role === "TECHNICIAN" ? (
            <RealPersonalDashboard
              key={JSON.stringify([
                state.user.id,
                state.user.role,
                state.user.version,
              ])}
              user={state.user}
            />
          ) : (
            <RealReports user={state.user} search={search} dashboard />
          )
        ) : pathname === "/reports" ? (
          <RealReports user={state.user} search={search} />
        ) : pathname === "/tickets" ? (
          <RealTicketList user={state.user} search={search} />
        ) : pathname === "/knowledge" ? (
          <RealKnowledge
            key={JSON.stringify([
              state.user.id,
              state.user.role,
              state.user.version,
              search.id,
              search.version,
              search.edit,
            ])}
            user={state.user}
            id={typeof search.id === "string" ? search.id : undefined}
            version={
              typeof search.version === "string" &&
              /^[1-9]\d*$/.test(search.version)
                ? Number(search.version)
                : undefined
            }
            edit={search.edit === "1"}
          />
        ) : pathname === "/assistant" ? (
          <>
            {search.source === "report" &&
              canOpenDestination(persona, "/reports") &&
              (search.metric !== "MET22" || state.user.role === "ADMIN") && (
                <RealReportExplanation user={state.user} search={search} />
              )}
            <RealAssistant
              key={JSON.stringify([
                state.user.id,
                state.user.role,
                state.user.version,
                search.id,
              ])}
              user={state.user}
              id={typeof search.id === "string" ? search.id : undefined}
            />
          </>
        ) : pathname === "/admin/assistant" ? (
          state.user.role === "ADMIN" ? (
            <RealAssistantSettings
              key={JSON.stringify([state.user.id, state.user.version])}
              user={state.user}
            />
          ) : (
            <Feedback kind="forbidden" />
          )
        ) : pathname === "/assets" ? (
          <RealAssets
            key={JSON.stringify([
              state.user.id,
              state.user.role,
              state.user.version,
              search.id,
              search.scope,
            ])}
            user={state.user}
            id={typeof search.id === "string" ? search.id : undefined}
            own={search.scope === "mine" || state.user.role === "REQUESTER"}
          />
        ) : pathname === "/work" ? (
          canOpenDestination(persona, pathname) ? (
            <RealWorkBoard
              key={JSON.stringify([
                state.user.id,
                state.user.role,
                state.user.version,
              ])}
              user={state.user}
              search={search}
            />
          ) : (
            <Feedback kind="forbidden" />
          )
        ) : pathname === "/workforce" ? (
          canOpenDestination(persona, pathname) ? (
            <RealWorkforceCalendar
              key={JSON.stringify([
                state.user.id,
                state.user.role,
                state.user.version,
              ])}
              user={state.user}
            />
          ) : (
            <Feedback kind="forbidden" />
          )
        ) : pathname === "/automation/policies" ||
          pathname === "/automation/activity" ||
          pathname === "/approvals" ? (
          (state.user.role === "ADMIN" || state.user.role === "IT_MANAGER") &&
          canOpenDestination(persona, pathname) ? (
            pathname === "/automation/policies" ? (
              <RealAutomationPolicies
                key={JSON.stringify([
                  state.user.id,
                  state.user.role,
                  state.user.version,
                ])}
                user={state.user}
              />
            ) : pathname === "/automation/activity" ? (
              <RealAutomationRuns
                key={JSON.stringify([
                  state.user.id,
                  state.user.role,
                  state.user.version,
                ])}
                user={state.user}
              />
            ) : (
              <RealApprovals
                key={JSON.stringify([
                  state.user.id,
                  state.user.role,
                  state.user.version,
                  search.id,
                ])}
                user={state.user}
                selected={typeof search.id === "string" ? search.id : undefined}
              />
            )
          ) : (
            <Feedback kind="forbidden" />
          )
        ) : pathname === "/audit" ? (
          <RealAudit
            key={JSON.stringify([
              state.user.id,
              state.user.role,
              state.user.version,
            ])}
            user={state.user}
            search={search}
          />
        ) : pathname === "/notifications" ? (
          <RealNotifications
            key={JSON.stringify([
              state.user.id,
              state.user.role,
              state.user.version,
            ])}
            user={state.user}
          />
        ) : pathname === "/tickets/new" ? (
          <RealTicketForm
            key={JSON.stringify([
              state.user.id,
              state.user.role,
              state.user.version,
            ])}
            user={state.user}
            initialAsset={
              typeof search.asset === "string" ? search.asset : undefined
            }
          />
        ) : isTicketDetail(pathname) ? (
          <RealTicketDetail
            key={JSON.stringify([
              state.user.id,
              state.user.role,
              state.user.version,
              pathname,
            ])}
            id={pathname.slice("/tickets/".length)}
            user={state.user}
            assistantDraft={
              typeof search.assistant_chat === "string" &&
              /^[0-9a-f-]{36}$/.test(search.assistant_chat) &&
              typeof search.assistant_turn === "string" &&
              /^[0-9a-f-]{36}$/.test(search.assistant_turn)
                ? {
                    chatId: search.assistant_chat,
                    turnId: search.assistant_turn,
                  }
                : undefined
            }
          />
        ) : pathname === "/profile" ? (
          <ProfileEditor
            key={state.user.id}
            user={state.user}
            saveProfile={store.updateOwnProfile}
            reload={async () => {
              await store.refresh();
              const latest = store.getSnapshot();
              return latest.status === "authenticated"
                ? latest.user
                : undefined;
            }}
          />
        ) : pathname === "/profile/security" ? (
          <PasswordEditor
            key={state.user.id}
            changePassword={store.changeOwnPassword}
          />
        ) : [
            "/admin/users",
            "/admin/users/new",
            "/admin/departments",
            "/admin/categories",
            "/admin/teams",
            "/admin/sla",
          ].includes(pathname) && canOpenDestination(persona, pathname) ? (
          <RealAdmin
            departmentId={
              pathname === "/admin/departments" &&
              typeof search.department_id === "string"
                ? search.department_id
                : undefined
            }
            key={JSON.stringify([
              state.user.id,
              state.user.role,
              state.user.version,
              pathname,
            ])}
            pathname={pathname}
          />
        ) : undefined
      }
    />
  );
}
