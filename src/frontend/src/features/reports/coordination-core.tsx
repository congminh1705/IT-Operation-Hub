import { useId, useState } from "react";
import Link from "next/link";
import { Icon } from "@/components/layout/icon";
import { useAdminRead } from "../administration/use-admin-read";
import "./coordination.css";

type Site = { id: string; name: string; detail: string; href: string };
const tones = ["#4af5be", "#b499ff", "#ffb263", "#ff87ad", "#69deff"];

function Chair({
  x,
  y,
  staff = false,
}: {
  x: number;
  y: number;
  staff?: boolean;
}) {
  return (
    <g transform={`translate(${x} ${y})`}>
      <ellipse rx="17" ry="7" fill="#061934" opacity=".5" />
      <path
        d="M-10 4 10 -4M-10 -4 10 4M0 0v-12"
        stroke="#0b172a"
        strokeWidth="3"
      />
      <path d="M-15 -13 0 -21 15 -13 0 -5Z" fill="#192d47" />
      {staff && (
        <>
          <path
            d="M-8 -14v-13q7-8 16-2l12 4 -2 5 -9 -1v7Z"
            fill="currentColor"
          />
          <circle cy="-36" r="8" fill="#ffc693" />
          <path
            d="M-8 -33Q-13 -48 2 -45Q9 -44 9 -39L4 -38 2 -32Z"
            fill="#101727"
          />
          <path
            d="M-7 -36q0-11 12-7M-5 -37v5"
            stroke="#c7f7ff"
            strokeWidth="2"
            fill="none"
          />
        </>
      )}
      <path
        d="M-15 -13 -17 -29Q-17 -33 -13 -31L-1 -25Q2 -24 1 -20L0 -5Z"
        fill="#233955"
        stroke="#7596b4"
      />
      <path
        d="M-13 -26 -3 -21M-12 -22 -4 -18"
        stroke="#52718c"
        strokeWidth="2"
      />
    </g>
  );
}

function Desk({ x, y, staff }: { x: number; y: number; staff: boolean }) {
  return (
    <g transform={`translate(${x} ${y})`}>
      <path d="M-36 4 10 -19 40 -4 -6 19Z" fill="#0a2038" opacity=".5" />
      <path
        d="M-33 -20v24m29-10v22m40-42v22"
        stroke="#162944"
        strokeWidth="5"
      />
      <path d="M-39 -20 -7 -4 39 -27V-22L-7 1 -39 -15Z" fill="#486584" />
      <path d="M-39 -20 7 -43 39 -27 -7 -4Z" fill="#c3d8e8" stroke="#f2fcff" />
      <path d="M-17 -19 3 -29 10 -25 -10 -15Z" fill="#365473" />
      <path d="M5 -26v-12" stroke="#152842" strokeWidth="4" />
      <g transform="matrix(1 .5 0 1 -12 -62)">
        <rect
          width="38"
          height="25"
          rx="2"
          fill="#09172a"
          stroke="#6388a8"
          strokeWidth="2"
        />
        <path
          d="M4 5h18M4 10h9M8 15h17M8 20h8"
          stroke="currentColor"
          strokeWidth="2"
        />
        <path d="M24 5h9M16 10h12" stroke="#fff" strokeWidth="2" />
      </g>
      <Chair x={-23} y={13} staff={staff} />
    </g>
  );
}

function ServerRack({ x, y }: { x: number; y: number }) {
  return (
    <g transform={`translate(${x} ${y})`}>
      <path d="M-22 -60 0 -71 22 -60 0 -49Z" fill="#7697b6" />
      <path d="M-22 -60 0 -49V11L-22 0Z" fill="#314462" />
      <g transform="matrix(1 -.5 0 1 0 -49)">
        <rect width="22" height="60" fill="#0b152b" stroke="#82a4c3" />
        {Array.from({ length: 8 }, (_, i) => (
          <g key={i} transform={`translate(2 ${4 + i * 7})`}>
            <rect width="18" height="5" fill="#304967" />
            <path d="M2 2h8" stroke="#101932" strokeWidth="2" />
            <circle
              cx="15"
              cy="2.5"
              r="1.5"
              fill={i % 3 ? "currentColor" : "#ffc968"}
            />
          </g>
        ))}
      </g>
    </g>
  );
}

function Office({ index }: { index: number }) {
  const id = useId();
  const meeting = index === 2;
  return (
    <svg viewBox="0 0 240 204" aria-hidden="true">
      <defs>
        <linearGradient id={id} x2="0" y2="1">
          <stop stopColor="#475e80" />
          <stop offset="1" stopColor="#1b3354" />
        </linearGradient>
        <pattern
          id={id + "tile"}
          width="44"
          height="22"
          patternUnits="userSpaceOnUse"
        >
          <path
            d="M0 11 22 0 44 11 22 22Z"
            fill="none"
            stroke="#364b68"
            strokeWidth=".9"
          />
        </pattern>
      </defs>
      <path
        d="M8 130 120 186 232 130V141L120 197 8 141Z"
        fill="#132944"
        stroke="currentColor"
        strokeWidth="2"
      />
      <path d="M8 130 120 74 232 130 120 186Z" fill="#7892aa" />
      <path d="M8 130 120 74 232 130 120 186Z" fill={`url(#${id}tile)`} />
      <path d="M8 130V62L120 6 232 62V130L120 74Z" fill={`url(#${id})`} />
      <path d="M120 6 232 62V130L120 74Z" fill="#071d37" opacity=".46" />
      <path
        d="M8 130V62L120 6 232 62V130M120 6V74"
        stroke="#9ebbd7"
        strokeWidth="3"
        fill="none"
      />
      <path
        d="M10 68 120 13 230 68"
        fill="none"
        stroke="currentColor"
        strokeWidth="3"
      />
      <g transform="matrix(1 -.5 0 1 23 73)">
        <rect
          width="81"
          height="39"
          rx="2"
          fill="#091934"
          stroke="#9cbbd8"
          strokeWidth="2"
        />
        {index === 0 || meeting ? (
          <>
            {[5, 31, 57].map((x) => (
              <g key={x}>
                <rect x={x} y="5" width="18" height="4" fill="currentColor" />
                <rect x={x} y="13" width="18" height="9" fill="#bed7e8" />
                <rect
                  x={x}
                  y="25"
                  width="18"
                  height="8"
                  fill={x === 57 ? "#132b4e" : "#8eacd5"}
                />
              </g>
            ))}
          </>
        ) : (
          <>
            <path
              d="M4 12h73M4 24h73M15 3v33M40 3v33M65 3v33"
              stroke="#26496a"
            />
            <path
              d="M4 27 15 20 25 24 40 9 51 16 65 6 77 12"
              stroke="currentColor"
              strokeWidth="3"
              fill="none"
            />
            <path
              d="M4 32 27 29 45 32 61 20 77 26"
              stroke="#f6af73"
              strokeWidth="2"
              fill="none"
            />
          </>
        )}
      </g>
      <g transform="matrix(1 .5 0 1 133 29)">
        <rect
          width="80"
          height="34"
          fill="#10355c"
          stroke="#88aaca"
          strokeWidth="2"
        />
        {[0, 20, 40, 60].map((x) => (
          <g key={x}>
            <path d={`M${x + 1} 2h17v30h-17Z`} fill="#74c8ff" opacity=".4" />
            <path
              d={`M${x + 2} 28l15-23`}
              stroke="#cff9ff"
              strokeWidth="3"
              opacity=".35"
            />
          </g>
        ))}
      </g>
      {meeting ? (
        <>
          <Chair x={106} y={100} />
          <Chair x={155} y={119} staff />
          <path d="M90 114v23m60-19v24" stroke="#233654" strokeWidth="8" />
          <path
            d="M58 118 112 91 181 125 127 153Z"
            fill="#efc998"
            stroke="#af815b"
            strokeWidth="3"
          />
          <path
            d="M92 110 110 101 122 107 104 116ZM125 130 144 120 159 127 140 137Z"
            fill="white"
          />
          <Chair x={85} y={145} staff />
          <Chair x={126} y={164} />
        </>
      ) : (
        <>
          {index === 1 || index === 4 ? (
            <>
              <ServerRack x={147} y={94} />
              <ServerRack x={175} y={108} />
              {index === 1 && <ServerRack x={203} y={122} />}
            </>
          ) : (
            <Desk x={166} y={115} staff={index === 0} />
          )}
          <Desk x={index === 1 ? 103 : 92} y={134} staff />
        </>
      )}
      <g transform="translate(37 132)">
        <path d="M-8 -13H8L6 0H-6Z" fill="#d8e5ed" />
        <path
          d="M0 -12Q-19 -31 -12 -34Q-3 -34 0 -12Q-6 -41 3 -42Q9 -40 0 -12Q9 -36 13 -27Z"
          fill="#46d3a4"
        />
      </g>
    </svg>
  );
}

function Connections({ count }: { count: number }) {
  return (
    <svg
      className="office-links"
      viewBox="0 0 800 455"
      preserveAspectRatio="none"
      aria-hidden="true"
    >
      {count === 2 ? (
        <path d="M200 225H600" stroke="#6ebfd1" strokeWidth="3" />
      ) : (
        tones.slice(0, Math.min(count, 4)).map((color, i) => (
          <g
            key={color}
            transform={`translate(400 242) scale(${i % 2 ? 1 : -1} ${i < 2 ? -1 : 1})`}
            fill="none"
          >
            <path d="M0 0 212 105" stroke="#243b59" strokeWidth="8" />
            <path d="M0 0 212 105" stroke={color} strokeWidth="1.5" />
            <path
              className="office-signal"
              d="M0 0 212 105"
              stroke="#fff"
              strokeWidth="3"
              strokeDasharray="6 88"
              strokeLinecap="round"
            />
          </g>
        ))
      )}
    </svg>
  );
}
export function CoordinationCore({
  teams = [],
  rooms,
}: {
  teams?: Site[];
  rooms: Site[];
}) {
  const [teamId, setTeam] = useState("");
  const [selected, setSelected] = useState<string>();
  const team = teams.find((t) => t.id === teamId) ?? teams[0];
  const sites = team ? [...rooms, team] : rooms;
  const current = sites.find((t) => t.id === selected) ?? team ?? sites[0];
  return (
    <>
      <div className="office-map">
        {sites.length > 1 && <Connections count={sites.length} />}
        {sites.map((site, i) => {
          const index = team
            ? i
            : sites.length === 1
              ? 4
              : sites.length === 2
                ? i + 5
                : i;
          return (
            <button
              type="button"
              className="office-room"
              data-site={index}
              key={site.id}
              aria-pressed={site === current}
              style={{ color: tones[index % 5] }}
              onClick={() => setSelected(site.id)}
              title={site.name}
            >
              <Office
                index={
                  team
                    ? i
                    : /^(công nghệ thông tin|it|phòng it)$/iu.test(site.name)
                      ? 4
                      : i === 2
                        ? 2
                        : i === 1
                          ? 3
                          : 0
                }
              />
              <span>{site.name}</span>
            </button>
          );
        })}
      </div>
      <div className="ops-map">
        {teams.length > 1 && (
          <select
            aria-label="Chọn nhóm IT"
            value={team.id}
            onChange={(e) => {
              setTeam(e.target.value);
              setSelected(e.target.value);
            }}
          >
            {teams.map((t) => (
              <option key={t.id} value={t.id}>
                {t.name}
              </option>
            ))}
          </select>
        )}
        <Link
          href={current.href}
          aria-label={current.detail + " · " + current.name}
        >
          <span>
            <strong>{current.name}</strong>
            <small>{current.detail}</small>
          </span>
          {team ? "Xem báo cáo" : "Quản lý phòng ban"}
          <Icon name="arrow-right" />
        </Link>
      </div>
    </>
  );
}

export function DepartmentCity() {
  const [page, setPage] = useState(1);
  const { state, reload } = useAdminRead<{
    items: { id: string; name: string; active: boolean }[];
    total: number;
  }>(`/api/v1/departments?page=${page}&page_size=4`);
  if (!state) return <p role="status">Đang tải phòng ban…</p>;
  if (state.kind !== "success")
    return (
      <p role="alert">
        Không tải được phòng ban. <button onClick={reload}>Thử lại</button>
      </p>
    );
  const { items, total } = state.data;
  return (
    <>
      {items.length ? (
        <CoordinationCore
          key={page}
          rooms={items.map((d) => ({
            id: d.id,
            name: d.name,
            detail: d.active ? "Hoạt động" : "Đã ngừng",
            href: `/admin/departments?department_id=${encodeURIComponent(d.id)}`,
          }))}
        />
      ) : (
        <p>Không có phòng ban trên trang này.</p>
      )}
      {(page > 1 || total > 4) && (
        <div className="ops-layers">
          <button disabled={page === 1} onClick={() => setPage(page - 1)}>
            Trang trước
          </button>
          <button
            disabled={page * 4 >= total}
            onClick={() => setPage(page + 1)}
          >
            Trang sau
          </button>
        </div>
      )}
    </>
  );
}
