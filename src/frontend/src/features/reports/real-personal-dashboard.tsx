"use client";
import { assetTypeLabel } from "../assets/asset-labels";
import { MetricBars } from "./metric-bars";
import { MetricArt } from "@/components/layout/metric-art";
import Link from "next/link";
import { ReportRecord } from "./report-record";
import { useState } from "react";
import type { UserView } from "@/lib/api/types";
import type {
  RequesterDashboard,
  TechnicianDashboard,
} from "@/lib/api/contract.generated";
import { usePrivateRead } from "@/features/assistant/real-private-read";
import {
  AutomationReadFeedback,
  AutomationPaging,
} from "@/features/automation/real-automation-shared";
import "../automation/automation.css";
import "./reports.css";

export function SourceTime({ at }: { at: string }) {
  return (
    <p className="report-source">
      Dữ liệu tại{" "}
      <time dateTime={at}>
        {new Date(at).toLocaleString("vi-VN", { timeZone: "Asia/Ho_Chi_Minh" })}
      </time>{" "}
      · GMT+7
    </p>
  );
}
export function RealPersonalDashboard({ user }: { user: UserView }) {
  const [pages, setPages] = useState<Record<string, number>>({});
  const page = (key: string) => pages[key] ?? 1;
  const requester = user.role === "REQUESTER";
  const result = usePrivateRead<RequesterDashboard | TechnicianDashboard>(
    user,
    requester
      ? `/api/v1/dashboards/requester?request_page=${page("MET11")}&asset_page=${page("MET12")}&page_size=10`
      : `/api/v1/dashboards/technician?assigned_page=${page("MET13")}&unclaimed_page=${page("MET14")}&risk_page=${page("risk")}&breach_page=${page("breached")}&task_page=${page("tasks")}&page_size=10`,
  );
  const data =
    result.state.status === "success" || result.state.status === "empty"
      ? result.state.data
      : null;
  if (
    data &&
    ("waiting_requests" in data !== requester ||
      "assigned_tickets" in data === requester)
  )
    return (
      <p role="alert">Không thể hiển thị tổng quan trong phạm vi hiện tại.</p>
    );
  const sections = data
    ? "waiting_requests" in data
      ? [
          {
            key: "MET11",
            title: "Yêu cầu cần bạn phản hồi",
            ...data.waiting_requests,
            kind: "ticket",
          },
          {
            key: "MET12",
            title: "Thiết bị đang được cấp",
            ...data.assigned_assets,
            kind: "asset",
          },
        ]
      : [
          {
            key: "MET13",
            title: "Ticket đang giao cho bạn",
            ...data.assigned_tickets,
            kind: "ticket",
          },
          {
            key: "MET14",
            title: "Ticket nhóm chưa phân công",
            ...data.unclaimed_tickets,
            kind: "ticket",
          },
          {
            key: "risk",
            title: "SLA có nguy cơ trễ",
            ...data.sla_at_risk,
            kind: "ticket",
          },
          {
            key: "breached",
            title: "SLA đã quá hạn",
            ...data.sla_breached,
            kind: "ticket",
          },
          {
            key: "tasks",
            title: "Công việc được giao",
            ...data.assigned_tasks,
            kind: "task",
          },
        ]
    : [];
  return (
    <div className="automation reports-view">
      <section className="report-hero">
        <h2>{requester ? "Không gian của bạn" : "Công việc trong ca"}</h2>
        <Link
          className="ui-button"
          href={requester ? "/tickets/new" : "/work?scope=mine"}
        >
          {requester ? "Tạo yêu cầu" : "Xem việc của tôi"}
        </Link>
      </section>
      <AutomationReadFeedback
        status={result.state.status}
        refresh={result.refresh}
      />
      {data && (
        <>
          <SourceTime at={data.as_of} />
          <div className="report-kpis">
            {sections.map((section, index) => (
              <a
                className="report-kpi metric-tile"
                data-metric={
                  section.key === "risk"
                    ? "MET03"
                    : section.key === "breached"
                      ? "MET04"
                      : undefined
                }
                key={section.key}
                href={`#dashboard-${section.key}`}
              >
                <MetricArt
                  linked
                  index={index}
                  icon={
                    section.kind === "asset"
                      ? "laptop"
                      : section.kind === "task"
                        ? "toolbox"
                        : section.key === "risk"
                          ? "clock"
                          : section.key === "breached"
                            ? "history"
                            : "ticket"
                  }
                />
                <span>{section.title}</span>
                <strong>{section.total}</strong>
                <small>Xem chi tiết</small>
              </a>
            ))}
          </div>
          <MetricBars
            title={
              requester
                ? "Yêu cầu và thiết bị của bạn"
                : "Khối lượng theo nhóm việc"
            }
            rows={sections.map((s) => ({
              label: s.title,
              value: s.total,
              href: "#dashboard-" + s.key,
            }))}
            note={requester ? undefined : "Một ticket có thể thuộc nhiều nhóm."}
          />
          <div className="report-group-grid personal-sections">
            {sections.map((section) => (
              <section
                key={section.key}
                className="automation-panel"
                id={`dashboard-${section.key}`}
                aria-label={section.title}
              >
                <h2>{section.title}</h2>
                <p>Tổng {section.total}</p>
                <ul className="report-list">
                  {section.items.map((item) => (
                    <li key={item.id}>
                      <ReportRecord
                        href={
                          section.kind === "asset"
                            ? `/assets?scope=mine&id=${item.id}`
                            : section.kind === "task"
                              ? `/work?scope=mine&task=${item.id}`
                              : `/tickets/${item.id}`
                        }
                        code={"code" in item ? item.code : "Công việc"}
                        title={
                          "title" in item
                            ? item.title
                            : "asset_type" in item
                              ? assetTypeLabel(item.asset_type)
                              : undefined
                        }
                        status={
                          "status" in item
                            ? item.status
                            : "state" in item
                              ? item.state
                              : undefined
                        }
                      />
                      {"remaining_minutes" in item && (
                        <p>Còn {item.remaining_minutes} phút</p>
                      )}
                      {"next_actions" in item && (
                        <p>
                          {item.next_actions
                            .map(
                              (action) =>
                                ({
                                  REPLY: "Bổ sung thông tin",
                                  ACCEPT: "Xác nhận kết quả",
                                  REOPEN: "Mở lại",
                                })[action],
                            )
                            .join(" · ")}
                        </p>
                      )}
                    </li>
                  ))}
                </ul>
                {section.total === 0 && (
                  <p>Chưa có dữ liệu trong phạm vi này.</p>
                )}
                <AutomationPaging
                  page={page(section.key)}
                  total={section.total}
                  size={10}
                  onChange={(n) =>
                    setPages((old) => ({ ...old, [section.key]: n }))
                  }
                />
              </section>
            ))}
          </div>
        </>
      )}
    </div>
  );
}
