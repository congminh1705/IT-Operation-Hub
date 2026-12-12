import { useId, useState } from "react";
import Link from "next/link";
import { Icon } from "@/components/layout/icon";
import { useAdminRead } from "../administration/use-admin-read";
import "./coordination.css";

type Site = { id: string; name: string; detail: string; href: string };
const tones = ["#4af5be", "#b499ff", "#ffb263", "#ff87ad", "#69deff"];

function Tower({ index }: { index: number }) {
  const id = useId();
  const center = index === 4;
  const height = [90, 108, 74, 85, 130][index];
  const width = center ? 54 : 46;
  const top = height + (index % 2 === 0 ? 49 : 27);
  return (
    <svg viewBox={`-95 -${top} 190 ${top + 58}`} aria-hidden="true">
      <defs>
        <linearGradient id={id + "glass"} x2=".9" y2="1">
          <stop stopColor="#638db5" />
          <stop offset=".38" stopColor="#244263" />
          <stop offset=".8" stopColor="#0c203c" />
          <stop offset="1" stopColor="#43668d" />
        </linearGradient>
        <pattern
          id={id + "windows"}
          width="14"
          height="10"
          patternUnits="userSpaceOnUse"
        >
          <rect width="14" height="10" fill="#05192d" opacity=".43" />
          <path d="M1 1h5v6H1z" fill="currentColor" opacity=".7" />
          <path d="M8 1h5v6H8z" fill="#a8eaff" opacity=".24" />
          <path d="M0 9h14" stroke="#8aafd5" opacity=".3" />
        </pattern>
      </defs>
      <ellipse rx="87" ry="38" cy="9" fill="#01081b" opacity=".65" />
      <path
        d="M-83 0 0 39 83 0V7L0 47 -83 7Z"
        fill="#203552"
        stroke="currentColor"
      />
      <path d="M-83 0 0 -39 83 0 0 39Z" fill="#182f4d" stroke="currentColor" />
      <path d="M-74 0 0 -34 74 0 0 34Z" fill="currentColor" opacity=".16" />
      {[1, -1].map((side) => (
        <g key={side} transform={`matrix(${side} -.47 0 1 0 ${width * 0.47})`}>
          <rect
            y={-height}
            width={width}
            height={height}
            fill={`url(#${id}glass)`}
          />
          <rect
            x="3"
            y={-height + 4}
            width={width - 6}
            height={height - 12}
            fill={`url(#${id}windows)`}
          />
          {side === 1 && (
            <rect
              width={width}
              height={height}
              y={-height}
              fill="#030b28"
              opacity=".44"
            />
          )}
          {[0, 1, 2].map((j) => (
            <path
              key={j}
              d={`M${(j * width) / 2} 0v-${height}`}
              stroke="#a4cfee"
              strokeWidth="1.4"
              opacity=".7"
            />
          ))}
          <path
            d={`M0 -5h${width}M0 -${height - 3}h${width}`}
            stroke="currentColor"
            strokeWidth="2"
          />
          <rect
            x="6"
            y="-13"
            width="10"
            height="13"
            fill="#9cddff"
            opacity=".75"
          />
        </g>
      ))}
      <g transform={`translate(0 -${height})`}>
        <path
          d={`M-${width} 0 0 -${width * 0.47} ${width} 0 0 ${width * 0.47}Z`}
          fill="#486482"
          stroke="currentColor"
          strokeWidth="2"
        />
        <path d="M-36 0 0 -17 36 0 0 17Z" fill="#102744" stroke="#98b4ce" />
        {index % 2 === 0 ? (
          <>
            <path
              d="M-23 0 0 11 23 0V-12L0 -1 -23 -12Z"
              fill="#254968"
              stroke="currentColor"
            />
            <path
              d="M-23 -12 0 -23 23 -12 0 -1Z"
              fill="#74acc9"
              stroke="#cefbff"
            />
            <path d="M0 -12v-32" stroke="#bed7eb" strokeWidth="2" />
            <circle cy="-44" r="3" fill="#ff8958" />
          </>
        ) : (
          <>
            <ellipse rx="20" ry="10" fill="none" stroke="currentColor" />
            <path
              d="M-12 -1 -2 4 M2 -4 12 1 M-7 1.5 7 -1.5"
              stroke="white"
              strokeWidth="2"
            />
          </>
        )}
      </g>
      {[-67, 58, 66].map((x, i) => (
        <g key={x} transform={`translate(${x} ${i === 1 ? 7 : 0})`}>
          <path d="M0 3V-9" stroke="#9cb9c6" strokeWidth="2" />
          <path d="M-6 -4 0 -24 6 -4 0 -1Z" fill="#1e9e91" />
          <path d="M0 -24 6 -4 0 -1Z" fill="#125867" />
        </g>
      ))}
    </svg>
  );
}

function Streets() {
  return (
    <svg className="city-streets" viewBox="0 0 800 410" aria-hidden="true">
      <defs>
        <pattern
          id="street-grid"
          patternUnits="userSpaceOnUse"
          width="80"
          height="38"
        >
          <path
            d="M0 19 40 0 80 19 40 38Z"
            stroke="#40659b"
            opacity=".32"
            fill="none"
          />
        </pattern>
      </defs>
      <rect width="800" height="410" fill="url(#street-grid)" />
      {tones.slice(0, 4).map((color, i) => (
        <g
          key={color}
          transform={`translate(400 221) scale(${i % 2 ? 1 : -1} ${i < 2 ? -1 : 1})`}
          fill="none"
        >
          <path
            d="M0 0 212 96 398 9M212 96 398 181"
            stroke="#2b4766"
            strokeWidth="24"
          />
          <path
            d="M0 0 212 96 398 9M212 96 398 181"
            stroke="#09172a"
            strokeWidth="21"
          />
          <path
            d="M0 0 212 96 398 9M212 96 398 181"
            stroke="#9bbada"
            opacity=".65"
            strokeDasharray="7 7"
          />
          <path
            className="city-traffic"
            d="M0 5 212 101 398 14"
            stroke={color}
            strokeWidth="3"
            strokeDasharray="10 84"
            strokeLinecap="round"
          />
        </g>
      ))}
    </svg>
  );
}

export function CoordinationCore({
  teams = [],
  towers,
}: {
  teams?: Site[];
  towers: Site[];
}) {
  const [teamId, setTeam] = useState("");
  const [selected, setSelected] = useState<string>();
  const team = teams.find((t) => t.id === teamId) ?? teams[0];
  const sites = team ? [...towers, team] : towers;
  const current = sites.find((t) => t.id === selected) ?? team ?? sites[0];
  return (
    <>
      <div className="city-model">
        <Streets />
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
              className="city-tower"
              data-site={index}
              key={site.id}
              aria-pressed={site === current}
              style={{ color: tones[index % 5] }}
              onClick={() => setSelected(site.id)}
              title={site.name}
            >
              <Tower index={index % 5} />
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
          towers={items.map((d) => ({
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
