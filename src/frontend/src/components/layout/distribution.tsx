import { Icon } from "./icon";
import type { IconName } from "@/lib/navigation";

const colors = ["#088574", "#4567bc", "#8253b7", "#b75426"];

export function Distribution({
  title,
  icon,
  values,
  by,
  complete = false,
}: {
  title: string;
  icon: IconName;
  values: readonly string[];
  by: string;
  complete?: boolean;
}) {
  if (!values.length) return null;
  const counts = new Map<string, number>();
  for (const value of values) counts.set(value, (counts.get(value) ?? 0) + 1);
  const groups = Array.from(counts).sort((a, b) => b[1] - a[1]);
  if (groups.length > 4) {
    const rest = groups.splice(3);
    groups.push(["Khác", rest.reduce((n, [, count]) => n + count, 0)]);
  }
  const stops = groups.map((_, i) => {
    const sum = groups
      .slice(0, i + 1)
      .reduce((total, [, count]) => total + count, 0);
    return colors[i] + " 0 " + (sum * 100) / values.length + "%";
  });
  return (
    <section className="hub-distribution" aria-label={title + " · " + by}>
      <div>
        <span>{title}</span>
        <strong>{values.length}</strong>
        <small>{complete ? "Toàn bộ" : "Trang hiện tại"}</small>
        <Icon name={icon} />
      </div>
      <div>
        <span>{by}</span>
        <div
          className="hub-ring"
          aria-hidden="true"
          style={{ background: "conic-gradient(" + stops.join(",") + ")" }}
        />
        <ul>
          {groups.map(([name, count], i) => (
            <li key={i}>
              <i style={{ background: colors[i] }} />
              {name}
              <b>{count}</b>
            </li>
          ))}
        </ul>
      </div>
    </section>
  );
}
