"use client";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { usePrivateRead } from "@/features/assistant/real-private-read";
import type { UserView } from "@/lib/api/types";
import { Pagination } from "@/components/ui/pagination";
import { DepartmentDetailPanel } from "./department-detail-panel";
import { DepartmentLabel, Glyph, SceneToolbar } from "./controls";
import {
  officeRooms,
  supportRooms,
  summary,
  useOfficeData,
  type Room,
} from "./data";
import type { OfficeScene } from "./office-scene";
import "./explorer.css";

function supportsWebGL(el: HTMLCanvasElement) {
  try {
    return !!el.getContext("webgl2", {
      antialias: true,
      alpha: true,
      powerPreference: "low-power",
    });
  } catch {
    return false;
  }
}
const normalize = (s: string) =>
  s.normalize("NFD").replace(/\p{M}/gu, "").toLowerCase().replaceAll("đ", "d");
type Scene = ReturnType<typeof OfficeScene>;
const size = 6;
function TeamMetric({
  user,
  room,
  metric,
}: {
  user: UserView;
  room: Room;
  metric: string;
}) {
  const query = new URLSearchParams(room.href.split("?")[1]);
  const id = query.get("metric");
  query.delete("metric");
  query.set("metric_id", id ?? "MET01");
  query.set("page_size", "1");
  const { state } = usePrivateRead<{ total: number }>(
    user,
    id === "MET16"
      ? `/api/v1/reports/coordination?${query}`
      : `/api/v1/reports?${query}`,
  );
  return (
    <small>
      {metric} ·{" "}
      {state.status === "success" || state.status === "empty"
        ? state.data.total
        : state.status === "error"
          ? "—"
          : "…"}
    </small>
  );
}
export function Department3DExplorer({
  list,
  setList,
  user,
  department,
  areas,
  teamId,
  href,
  metric,
}: {
  list: boolean;
  setList: (list: boolean) => void;
  user: UserView;
  department: boolean;
  areas: boolean;
  teamId: string;
  href: (id: string) => string;
  metric: string;
}) {
  const { data, refresh } = useOfficeData(department, user);
  const [filter, setFilter] = useState("all");
  const [query, setQuery] = useState("");
  const [page, setPage] = useState(1);
  const [failed, setFailed] = useState(false);
  const [full, setFull] = useState(false);
  const [labels, setLabels] = useState(true);
  const [selected, select] = useState("");
  const [ready, setReady] = useState("");
  const [panel, setPanel] = useState(false);
  const canvas = useRef<HTMLCanvasElement>(null);
  const root = useRef<HTMLDivElement>(null);
  const scene = useRef<Scene | null>(null);
  const source = data
    ? officeRooms(data, department, href).filter(
        (room) => department || !teamId || room.id === teamId,
      )
    : [];
  const rooms = areas ? supportRooms(source) : source;
  const filtered = rooms.filter(
    (r) =>
      normalize(r.name).includes(normalize(query.trim())) &&
      (filter === "all" ||
        (filter === "blocked"
          ? !!r.blocked
          : r.active === (filter === "active"))),
  );
  const visible = filtered.slice((page - 1) * size, page * size);
  const current = visible.find((r) => r.id === selected);
  const inventory = JSON.stringify(visible.map(({ id, name }) => [id, name]));
  function choose(room: Room) {
    select(room.id);
    setPanel(true);
    scene.current?.select(visible.indexOf(room), room.id !== selected);
  }
  function reset() {
    select("");
    setPanel(false);
    setPage(1);
  }
  function close() {
    setPanel(false);
    (
      canvas.current ??
      root.current?.querySelector<HTMLElement>("[aria-current=true]")
    )?.focus({ preventScroll: true });
  }
  useEffect(() => {
    const el = canvas.current;
    if (!el || list || !supportsWebGL(el)) {
      if (el && !list)
        queueMicrotask(() => {
          if (el.isConnected) {
            setFailed(true);
            setList(true);
          }
        });
      return;
    }
    const items = JSON.parse(inventory) as [string, string][];
    let stopped = false;
    function fail() {
      if (!stopped) {
        setFailed(true);
        setList(true);
      }
    }
    import("./office-scene")
      .then(({ OfficeScene }) => {
        if (stopped) return;
        scene.current = OfficeScene(
          el,
          items.map((item) => item[1]),
          (i) => {
            select(items[i][0]);
            setPanel(true);
            scene.current?.select(i, true);
          },
          fail,
        );
        setReady(inventory);
      })
      .catch(fail);
    return () => {
      stopped = true;
      scene.current?.dispose();
      scene.current = null;
    };
  }, [inventory, list, setList]);
  useEffect(() => {
    if (ready === inventory)
      scene.current?.select(
        (JSON.parse(inventory) as [string, string][]).findIndex(
          ([id]) => id === selected,
        ),
        false,
      );
  }, [ready, inventory, selected]);
  useEffect(() => {
    const change = () => setFull(document.fullscreenElement === root.current);
    const escape = (e: KeyboardEvent) => {
      if (e.key === "Escape" && !e.defaultPrevented) {
        if (panel) setPanel(false);
        else if (full) setFull(false);
      }
    };
    document.addEventListener("fullscreenchange", change);
    document.addEventListener("keydown", escape);
    return () => {
      document.removeEventListener("fullscreenchange", change);
      document.removeEventListener("keydown", escape);
    };
  }, [full, panel]);
  async function fullscreen() {
    if (document.fullscreenElement === root.current) {
      await document.exitFullscreen();
      return;
    }
    if (full) {
      setFull(false);
      return;
    }
    try {
      await root.current!.requestFullscreen();
    } catch {
      setFull(true);
    }
  }
  const selectedRoom = current ?? visible[0];
  return (
    <div className="dx" ref={root} data-full={full}>
      <header className="dx-header">
        <h3>
          {areas ? "Nhóm hỗ trợ nội bộ" : "Department Explorer"}{" "}
          <span>
            {data ? rooms.length : "…"} {department ? "phòng ban" : "nhóm"}
          </span>
        </h3>
        <div role="group" aria-label="Chế độ xem">
          <button
            type="button"
            aria-pressed={!list}
            onClick={() => {
              if (list) {
                setFailed(false);
                setReady("");
                setList(false);
              }
            }}
          >
            <Glyph id="iso" />
            3D
          </button>
          <button
            type="button"
            aria-pressed={list}
            onClick={() => setList(true)}
          >
            <Glyph id="list" />
            Danh sách
          </button>
          {full && (list || !visible.length) && (
            <button
              type="button"
              aria-label="Thoát toàn màn hình"
              onClick={fullscreen}
            >
              <Glyph id="close" />
            </button>
          )}
        </div>
      </header>
      <div className="dx-filters">
        <label>
          <Glyph id="search" />
          <input
            type="search"
            aria-label="Tìm trên bản đồ"
            placeholder={department ? "Tìm phòng ban…" : "Tìm nhóm hỗ trợ…"}
            value={query}
            onChange={(e) => {
              reset();
              setQuery(e.target.value);
            }}
          />
        </label>
        <select
          aria-label="Lọc trên bản đồ"
          value={filter}
          onChange={(e) => {
            reset();
            setFilter(e.target.value);
          }}
        >
          <option value="all">Tất cả trạng thái</option>
          <option value="active">Hoạt động</option>
          {department && <option value="inactive">Đã ngừng</option>}
          <option
            value="blocked"
            disabled={!data?.tasks || (department && !data.people)}
          >
            Có việc bị chặn
          </option>
        </select>
        <button
          type="button"
          onClick={() => {
            reset();
            setQuery("");
            setFilter("all");
            refresh();
          }}
          aria-label="Tải lại dữ liệu bản đồ"
          title="Tải lại dữ liệu"
        >
          <Glyph id="reset" />
        </button>
      </div>
      {failed && (
        <p role="status">
          Không thể hiển thị WebGL. Đã chuyển sang danh sách. Chọn 3D để thử
          lại.
        </p>
      )}
      {data === undefined ? (
        <p role="status">Đang tải không gian làm việc…</p>
      ) : data === null ? (
        <p role="alert">
          Không tải được dữ liệu.{" "}
          <button type="button" onClick={refresh}>
            Thử lại
          </button>
        </p>
      ) : (
        <>
          {(!data.tasks || (department && !data.people)) && (
            <p role="status">
              Thiếu dữ liệu{" "}
              {department && !data.people ? "nhân sự" : "công việc"}.{" "}
              <button type="button" onClick={refresh}>
                Thử lại
              </button>
            </p>
          )}
          {!visible.length ? (
            <p role="status">
              {rooms.length
                ? "Không tìm thấy kết quả phù hợp."
                : "Chưa có dữ liệu trong phạm vi của bạn."}
              {!department && (
                <span className="ops-map">
                  {" "}
                  <Link href={href("")}>{metric} →</Link>
                </span>
              )}
            </p>
          ) : (
            <>
              {areas && (
                <div
                  className="dx-areas"
                  role="group"
                  aria-label="Chọn nhóm hỗ trợ"
                >
                  {visible.map((r) => (
                    <button
                      type="button"
                      key={r.id}
                      aria-pressed={r.id === selectedRoom.id}
                      onClick={() => choose(r)}
                    >
                      {r.name}
                    </button>
                  ))}
                </div>
              )}
              <div className="dx-stage">
                {list ? (
                  <ul className="dx-list">
                    {visible.map((room) => (
                      <li key={room.id}>
                        <button
                          type="button"
                          aria-current={current === room}
                          onClick={() => choose(room)}
                        >
                          <span>
                            {room.name}
                            {areas && !room.unmapped ? (
                              <TeamMetric
                                user={user}
                                room={room}
                                metric={metric}
                              />
                            ) : (
                              <small>{summary(room)}</small>
                            )}
                          </span>
                          →
                        </button>
                      </li>
                    ))}
                  </ul>
                ) : (
                  <>
                    <div className="dx-viewport" data-labels={labels}>
                      <canvas
                        ref={canvas}
                        tabIndex={0}
                        aria-label="Văn phòng 3D. Dùng phím mũi tên để xoay, Tab để chọn phòng."
                      />
                      {visible.map((room, i) => (
                        <DepartmentLabel
                          key={room.id}
                          metric={
                            room.unmapped ? (
                              <small>Yêu cầu đang mở · —</small>
                            ) : (
                              !department && (
                                <TeamMetric
                                  user={user}
                                  room={room}
                                  metric={metric}
                                />
                              )
                            )
                          }
                          room={room}
                          choose={() => choose(room)}
                          hover={(on) => scene.current?.hover(on ? i : -1)}
                        />
                      ))}
                      {ready !== inventory && (
                        <p role="status">Đang dựng văn phòng 3D…</p>
                      )}
                    </div>
                    <SceneToolbar
                      labels={labels}
                      full={full}
                      act={(key) => {
                        if (key === "labels") setLabels(!labels);
                        else if (key === "full") void fullscreen();
                        else scene.current?.action(key);
                      }}
                    />
                  </>
                )}
                {panel && current && (
                  <DepartmentDetailPanel
                    room={current}
                    department={department}
                    close={close}
                  />
                )}
              </div>
              {!list && (
                <p className="dx-help">
                  Kéo để xoay · Cuộn để thu phóng · Kéo chuột phải hoặc dùng hai
                  ngón để di chuyển
                </p>
              )}
              <div className="ops-map dx-footer">
                <button type="button" onClick={() => choose(selectedRoom)}>
                  {areas ? "Nhóm " : ""}
                  {selectedRoom.name} · Chi tiết
                </button>
                {selectedRoom.unmapped ? (
                  <span>— yêu cầu đang mở</span>
                ) : (
                  <Link href={selectedRoom.href}>
                    {areas ? (
                      <TeamMetric
                        user={user}
                        room={selectedRoom}
                        metric={metric}
                      />
                    ) : department ? (
                      "Quản lý phòng ban"
                    ) : (
                      metric
                    )}{" "}
                    →
                  </Link>
                )}
              </div>
              {filtered.length > size && (
                <Pagination
                  page={page}
                  total={filtered.length}
                  size={size}
                  label="Phân trang bản đồ"
                  onChange={(n) => {
                    select("");
                    setPanel(false);
                    setPage(n);
                  }}
                />
              )}
            </>
          )}
        </>
      )}
    </div>
  );
}
