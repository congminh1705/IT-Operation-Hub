import Link from "next/link";
import { useEffect, useRef } from "react";
import { roleLabels } from "@/lib/navigation";
import { status, type Room } from "./data";
import { Glyph } from "./controls";

export function DepartmentDetailPanel({
  room,
  department,
  close,
}: {
  room: Room;
  department: boolean;
  close: () => void;
}) {
  const ref = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    ref.current?.focus({ preventScroll: true });
  }, [room.id]);
  if (room.unmapped)
    return (
      <aside className="dx-panel" aria-label="Chi tiết phòng">
        <header>
          <h3>Nhóm {room.name}</h3>
          <button
            type="button"
            aria-label="Đóng chi tiết"
            ref={ref}
            onClick={close}
          >
            <Glyph id="close" />
          </button>
        </header>
        <p>— yêu cầu đang mở</p>
        <p>{status(room)}.</p>
      </aside>
    );
  const measured = room.tasks?.filter((t) => t.status !== "Cancelled");
  const done = measured?.filter((t) => t.status === "Done").length ?? 0;
  const rate = measured?.length
    ? Math.round((100 * done) / measured.length)
    : null;
  const minutes = room.open?.reduce((n, t) => n + t.remaining_minutes, 0);
  return (
    <aside
      className="dx-panel"
      aria-label="Chi tiết phòng"
      onKeyDown={(e) => {
        if (e.key === "Escape") {
          e.preventDefault();
          close();
        }
      }}
    >
      <header>
        <div>
          <small>
            {department ? "Phòng ban" : "Nhóm hỗ trợ"} · {status(room)}
          </small>
          <h3>{room.name}</h3>
        </div>
        <button
          type="button"
          aria-label="Đóng chi tiết"
          ref={ref}
          onClick={close}
        >
          <Glyph id="close" />
        </button>
      </header>
      <p>
        {room.description ||
          (department
            ? "Thống kê theo người được giao việc thuộc phòng ban."
            : "Thống kê theo công việc giao cho nhóm trong phạm vi của bạn.")}
      </p>
      {department && (
        <p>
          Trưởng phòng ·{" "}
          <strong>{room.manager_name ?? "Chưa có thông tin"}</strong>
        </p>
      )}
      <dl>
        <div>
          <dt>Thành viên</dt>
          <dd>{room.people?.length ?? "—"}</dd>
        </div>
        <div>
          <dt>Việc đang mở</dt>
          <dd>{room.open?.length ?? "—"}</dd>
        </div>
        <div>
          <dt>Khối lượng còn lại</dt>
          <dd>
            {minutes === undefined
              ? "—"
              : minutes.toLocaleString("vi-VN") + " phút"}
          </dd>
        </div>
      </dl>
      <h4>Tỷ lệ hoàn thành {rate !== null && "· " + rate + "%"}</h4>
      {rate !== null ? (
        <>
          <progress
            value={done}
            max={measured!.length}
            aria-label="Tỷ lệ hoàn thành"
          />
          <small>
            {done}/{measured!.length} công việc · loại trừ việc đã hủy
          </small>
        </>
      ) : (
        <p>Chưa đủ dữ liệu để tính.</p>
      )}
      {!!room.blocked && (
        <p className="dx-alert">{room.blocked} công việc bị chặn</p>
      )}
      <h4>Công việc đang mở</h4>
      {room.open?.length ? (
        <ul>
          {room.open.map((t) => (
            <li key={t.id}>
              <Link href={"/work?scope=work&task=" + encodeURIComponent(t.id)}>
                {t.title}
              </Link>
              <small>
                {t.status === "Blocked" ? "Bị chặn · " : ""}
                {t.remaining_minutes} phút
              </small>
            </li>
          ))}
        </ul>
      ) : (
        <p>{room.open ? "Không có việc mở." : "Chưa có dữ liệu."}</p>
      )}
      <h4>Nhân sự</h4>
      {room.people?.length ? (
        <ul>
          {room.people.map((p) => (
            <li key={p.id}>
              {p.display_name}
              <small>
                {roleLabels[p.role]}
                {!p.active ? " · Đã khóa" : ""}
              </small>
            </li>
          ))}
        </ul>
      ) : (
        <p>
          {room.people
            ? "Chưa có thành viên."
            : "Chưa có danh sách trong phạm vi này."}
        </p>
      )}
      <Link className="dx-link" href={room.href}>
        {department ? "Xem chi tiết phòng ban" : "Xem báo cáo nhóm"} →
      </Link>
    </aside>
  );
}
