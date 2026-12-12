import { Icon } from "./icon";
import type { IconName } from "@/lib/navigation";
import "./metric-art.css";
export function MetricArt({
  index,
  icon,
  linked = false,
}: {
  index: number;
  icon: IconName;
  linked?: boolean;
}) {
  return (
    <span aria-hidden="true" className="metric-art">
      <Motif index={index % 4} />
      <Icon name={icon} />
      {linked && <Icon name="arrow-right" />}
    </span>
  );
}
export function Motif({ index }: { index: number }) {
  return (
    <svg
      className="metric-motif"
      viewBox="0 0 140 112"
      fill="none"
      aria-hidden="true"
    >
      {index === 0 &&
        [0, 1, 2, 3].map((i) => (
          <path
            key={i}
            transform={`translate(${i * 25} ${-i * 14})`}
            fill="currentColor"
            opacity=".18"
            d="M0 112 60 54 120 112V190H0Z"
          />
        ))}
      {index === 1 &&
        [62, 48, 34, 20].map((r) => (
          <circle
            key={r}
            cx="109"
            cy="88"
            r={r}
            stroke="currentColor"
            strokeWidth="8"
            opacity=".23"
          />
        ))}
      {index === 2 &&
        [0, 1, 2, 3].map((i) => (
          <path
            key={i}
            transform={`translate(0 ${i * 21})`}
            d="M30 58 90 25 150 58 90 91Z"
            fill="currentColor"
            opacity=".18"
          />
        ))}
      {index === 3 &&
        Array.from({ length: 12 }, (_, i) => (
          <path
            key={i}
            d={`M${16 + i * 9} 120 Q${34 + i * 7} ${44 + i * 6} 150 ${20 + i * 7}`}
            stroke="currentColor"
            strokeWidth="3"
            opacity=".27"
          />
        ))}
    </svg>
  );
}
