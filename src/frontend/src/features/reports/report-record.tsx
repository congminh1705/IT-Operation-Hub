import { assetLabels } from "../assets/asset-labels";
import Link from "next/link";
import { Icon } from "@/components/layout/icon";

const states: Record<string, [string, string]> = {
  New: ["Mới", "blue"],
  Open: ["Đã mở", "blue"],
  "In Progress": ["Đang xử lý", "teal"],
  Pending: ["Đang chờ", "amber"],
  Resolved: ["Đã giải quyết", "teal"],
  Closed: ["Đã đóng", "gray"],
  Cancelled: ["Đã hủy", "gray"],
  "To Do": ["Cần làm", "gray"],
  Ready: ["Sẵn sàng", "blue"],
  Blocked: ["Bị chặn", "red"],
  Done: ["Hoàn thành", "teal"],
};

export function ReportRecord({
  href,
  code,
  title,
  status,
}: {
  href: string;
  code: string;
  title?: string;
  status?: string;
}) {
  const [label, tone] =
    status && Object.hasOwn(states, status)
      ? states[status]
      : [
          status && Object.hasOwn(assetLabels, status)
            ? assetLabels[status]
            : status,
          "gray",
        ];
  return (
    <Link className="report-record" href={href}>
      <span className="record-code">{code}</span>
      <span className="record-title">{title}</span>
      {label && (
        <span className="record-state" data-tone={tone}>
          {label}
        </span>
      )}
      <Icon name="arrow-right" />
    </Link>
  );
}
