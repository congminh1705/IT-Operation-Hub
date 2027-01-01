import type { Action } from "./camera-controller";
import type { Room } from "./data";
import { status, summary } from "./data";
const icons = {
  in: "M5 12h14M12 5v14",
  out: "M5 12h14",
  reset: "M4 11a8 8 0 1 1 2 7M4 4v7h7",
  top: "M3 4h18v16H3zM11 4v16M11 12h10",
  iso: "M12 2 2 7v10l10 5 10-5V7L12 2ZM2 7l10 5 10-5M12 12v10",
  full: "M3 9V3h6m6 0h6v6m0 6v6h-6m-6 0H3v-6",
  labels: "M3 3h9l10 10-9 9L3 12V3Zm5 5h.01",
  close: "M6 6l12 12M6 18 18 6",
  search: "M20 20l-5-5M17 10a7 7 0 1 1-14 0 7 7 0 1 1 14 0",
  list: "M4 6h16M4 12h16M4 18h16",
};
export function Glyph({ id }: { id: keyof typeof icons }) {
  return (
    <svg
      aria-hidden="true"
      width="18"
      height="18"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.8"
      strokeLinecap="round"
      strokeLinejoin="round"
    >
      <path d={icons[id]} />
    </svg>
  );
}
export function SceneToolbar({
  act,
  labels,
  full,
}: {
  act: (key: Action | "labels" | "full") => void;
  labels: boolean;
  full: boolean;
}) {
  return (
    <div role="group" aria-label="Điều khiển bản đồ" className="dx-tools">
      {(
        [
          ["in", "Phóng to"],
          ["out", "Thu nhỏ"],
          ["reset", "Đặt lại camera"],
          ["top", "Nhìn từ trên"],
          ["iso", "Góc đẳng cự"],
          ["labels", "Nhãn thông tin"],
          ["full", full ? "Thoát toàn màn hình" : "Toàn màn hình"],
        ] as const
      ).map(([key, label]) => (
        <button
          key={key}
          type="button"
          title={label}
          aria-label={label}
          aria-pressed={
            key === "labels" ? labels : key === "full" ? full : undefined
          }
          onClick={() => act(key)}
        >
          <Glyph id={key} />
        </button>
      ))}
    </div>
  );
}
export function DepartmentLabel({
  room,
  choose,
  hover,
  metric,
}: {
  room: Room;
  metric: React.ReactNode;
  choose: () => void;
  hover: (on: boolean) => void;
}) {
  return (
    <button
      type="button"
      data-office-label=""
      aria-label={room.name + " · " + summary(room)}
      onMouseEnter={() => hover(true)}
      onMouseLeave={() => hover(false)}
      onFocus={() => hover(true)}
      onBlur={() => hover(false)}
      onPointerUp={(event) => {
        if (event.pointerType === "touch") choose();
      }}
      onClick={(event) => {
        if ((event.nativeEvent as PointerEvent).pointerType !== "touch")
          choose();
      }}
    >
      <strong>
        <i data-active={room.active} />
        <span>{room.name}</span>
        {!!room.blocked && <b>! {room.blocked}</b>}
      </strong>
      {metric || (
        <small>
          {room.people && room.people.length + " nhân sự · "}
          {room.open ? room.open.length + " việc mở" : "Chưa rõ tải"}
        </small>
      )}
      <small className="dx-tip">
        {room.name} · {status(room)} ·{" "}
        {room.people ? room.people.length + " nhân sự" : "Chưa có số nhân sự"}
      </small>
    </button>
  );
}
