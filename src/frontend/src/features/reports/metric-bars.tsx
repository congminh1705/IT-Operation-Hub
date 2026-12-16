import Link from "next/link";
type Row = { label: string; value: number; href?: string };
export function MetricBars({
  title,
  rows,

  note,
}: {
  title: string;
  rows: Row[];

  note?: string;
}) {
  const max = Math.max(0, ...rows.map((row) => row.value));
  if (!rows.length) return null;
  return (
    <figure className="metric-bars">
      <figcaption>{title}</figcaption>
      {rows.map(({ label, value, href }, i) => {
        const content = (
          <>
            <span>{label}</span>
            <i aria-hidden="true">
              <b
                style={{
                  width: (max ? (100 * Math.max(0, value)) / max : 0) + "%",
                }}
              />
            </i>
            <strong>{value.toLocaleString("vi-VN")}</strong>
          </>
        );
        return href ? (
          <Link key={i} href={href}>
            {content}
          </Link>
        ) : (
          <div key={i}>{content}</div>
        );
      })}
      {note && <small>{note}</small>}
    </figure>
  );
}
