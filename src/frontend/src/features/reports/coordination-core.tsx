import { Pagination } from "@/components/ui/pagination";
import { useId, useState } from "react";
import Link from "next/link";
import { Icon } from "@/components/layout/icon";
import { useAdminRead } from "../administration/use-admin-read";
import "./coordination.css";

type Site = {
  id: string;
  name: string;
  detail: string;
  value?: React.ReactNode;
  href: string;
};
const tones = ["#4af5be", "#b499ff", "#ffb263", "#ff87ad", "#69deff"];

function Workstation({
  x,
  shirt,
  headset = false,
}: {
  x: number;
  shirt: string;
  headset?: boolean;
}) {
  return (
    <g transform={`translate(${x} 94)`}>
      <ellipse cy="12" rx="23" ry="4" fill="#102440" opacity=".35" />
      <path d="M-23 8V-5H23V8" stroke="#1b304d" strokeWidth="4" fill="none" />
      <rect x="-26" y="-9" width="52" height="5" rx="2" fill="#e7eefc" />
      <rect
        x="-17"
        y="-30"
        width="34"
        height="21"
        rx="2"
        fill="#091934"
        stroke="#b8cfed"
      />
      <path
        d="M-13 -25H6M-13 -21H-5M-13 -17H-9"
        stroke={shirt}
        strokeWidth="2"
      />
      <path d="M-6 1Q-6 -15 6 -15Q18 -15 18 1" fill={shirt} />
      <circle cx="6" cy="-21" r="7" fill="#f3b590" />
      <path d="M0 -19C-3 -32 15 -32 14 -22L12 -16H5L3 -22Z" fill="#192440" />
      {headset && (
        <path
          d="M-1 -19C-3 -32 14 -34 14 -20V-17M-2 -19V-16"
          fill="none"
          stroke="#fff"
          strokeWidth="2.5"
        />
      )}
      <rect
        x="-4"
        y="-7"
        width="20"
        height="15"
        rx="5"
        fill="#223655"
        stroke="#728eb0"
      />
      <path d="M6 8V13M0 14H12" stroke="#142846" strokeWidth="3" />
    </g>
  );
}
function Office({ index }: { index: number }) {
  const id = useId();
  const center = index === 4;
  const meeting = index === 2;
  return (
    <svg viewBox="0 0 188 130" aria-hidden="true">
      <defs>
        <linearGradient id={id + "wall"} x2="0" y2="1">
          <stop stopColor="currentColor" stopOpacity=".44" />
          <stop offset="1" stopColor="#233752" />
        </linearGradient>
        <linearGradient id={id + "floor"} x2="0" y2="1">
          <stop stopColor="#465c7b" />
          <stop offset="1" stopColor="#95acc7" />
        </linearGradient>
      </defs>
      <path
        d="M9 99L28 67H160L179 99V107Q179 114 171 114H17Q9 114 9 107Z"
        fill="#1b2b48"
        stroke="currentColor"
        strokeWidth="1.5"
      />
      <path
        d="M9 99L28 65H160L179 99Q180 106 171 106H17Q8 106 9 99"
        fill={`url(#${id}floor)`}
      />
      <path d="M28 71V22Q28 10 40 10H148Q160 10 160 22V71Z" fill="#142541" />
      <path
        d="M28 71V22Q28 10 40 10H148Q160 10 160 22V71Z"
        fill={`url(#${id}wall)`}
        stroke="currentColor"
      />
      <path
        d="M28 18L12 36V94L28 71M160 18L176 36V94L160 71"
        fill="#2a415f"
        stroke="#6a86a5"
      />
      <path
        d="M46 11H142M21 110H167"
        stroke="currentColor"
        strokeWidth="3"
        strokeLinecap="round"
      />
      <rect
        x="42"
        y="20"
        width="104"
        height="44"
        rx="5"
        fill="#0b1a33"
        stroke="#9ab3cd"
      />
      {index === 0 &&
        [0, 1, 2].map((n) => (
          <g key={n} transform={`translate(${49 + n * 32} 26)`}>
            <rect width="26" height="4" rx="2" fill="currentColor" />
            {Array.from({ length: 3 - n }, (_, i) => (
              <rect
                key={i}
                y={8 + i * 8}
                width="26"
                height="6"
                rx="1"
                fill="#d8f4ff"
              />
            ))}
          </g>
        ))}
      {index === 1 && (
        <g>
          <path
            d="M48 50L59 40L70 46L84 29L96 37L110 27"
            fill="none"
            stroke="currentColor"
            strokeWidth="3"
          />
          <path d="M125 23L137 44H113Z" fill="#ffca71" />
          <path d="M125 29V37M125 39V42" stroke="#162037" strokeWidth="3" />
        </g>
      )}
      {meeting && (
        <g>
          {[30, 42, 54].map((y) => (
            <path
              key={y}
              d={`M56 ${y}l3 3 6 -7M71 ${y}h28`}
              stroke="currentColor"
              strokeWidth="2.5"
              fill="none"
            />
          ))}
          <circle cx="122" cy="42" r="14" fill="currentColor" />
          <path
            d="M114 42L120 48L131 35"
            fill="none"
            stroke="#182947"
            strokeWidth="4"
          />
        </g>
      )}
      {index === 3 && (
        <path
          d="M63 30L51 40L63 50M84 27L72 53M93 30L105 40L93 50"
          fill="none"
          stroke="currentColor"
          strokeWidth="4"
        />
      )}
      {center && (
        <g>
          <circle cx="94" cy="42" r="18" fill="#133862" />
          <path
            d="M81 46V40A13 13 0 0 1 107 40V48Q107 54 97 54M81 39V48M107 39V48"
            fill="none"
            stroke="currentColor"
            strokeWidth="4"
            strokeLinecap="round"
          />
          {[53, 61, 69, 119, 127, 135].map((x, i) => (
            <path
              key={x}
              d={`M${x} 42v${[5, 10, 7][i % 3]}m0 -${[10, 20, 14][i % 3]}v10`}
              stroke="#70daff"
              strokeWidth="3"
            />
          ))}
        </g>
      )}
      {meeting ? (
        <g>
          {[47, 141].map((x) => (
            <g key={x}>
              <path
                d={`M${x - 11} 92v-9a11 11 0 0 1 22 0v9`}
                fill={x === 47 ? "#5367b7" : "#ffa361"}
              />
              <circle cx={x} cy="68" r="8" fill="#f4bc99" />
              <path d={`M${x - 8} 68a8 9 0 0 1 16 0l-8 -4Z`} fill="#142544" />
            </g>
          ))}
          <path d="M67 92V104M121 92V104" stroke="#1c304c" strokeWidth="5" />
          <rect x="49" y="81" width="90" height="16" rx="8" fill="#b06c4b" />
          <rect x="49" y="78" width="90" height="15" rx="8" fill="#ffcd97" />
          <path d="M71 81h15v8H71ZM103 81h15v8h-15Z" fill="white" />
        </g>
      ) : (
        <>
          <Workstation
            x={center || index === 0 ? 62 : 74}
            shirt="currentColor"
            headset={center}
          />
          {center || index === 0 ? (
            <Workstation x={124} shirt="#f7b67c" headset={center} />
          ) : (
            <g>
              {[0, 1, 2, 3].map((i) => (
                <g key={i} transform={`translate(111 ${46 + 13 * i})`}>
                  <rect
                    width="43"
                    height="13"
                    rx="3"
                    fill="#14243e"
                    stroke="#829db7"
                  />
                  <path d="M6 6H24" stroke="#657d9a" strokeWidth="3" />
                  <circle cx="36" cy="6" r="2" fill="currentColor" />
                </g>
              ))}
            </g>
          )}
        </>
      )}
      <path d="M27 83Q9 64 23 68L28 77Q30 54 36 64L31 83" fill="#51deb2" />
      <path d="M20 80H36L33 94H23Z" fill="#e6ebf7" />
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
            <path d="M0 0 240 105" stroke="#243b59" strokeWidth="8" />
            <path d="M0 0 240 105" stroke={color} strokeWidth="1.5" />
            <path
              className="office-signal"
              d="M0 0 240 105"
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
              <span>
                {site.value}
                <em>{site.name}</em>
              </span>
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
          <span aria-live="polite" aria-atomic="true">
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
        <Pagination
          page={page}
          total={total}
          size={4}
          onChange={setPage}
          label="Phân trang phòng ban"
        />
      )}
    </>
  );
}
