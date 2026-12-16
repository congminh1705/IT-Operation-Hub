import Link from "next/link";
import "./pagination.css";

type Props = {
  page: number;
  label?: string;
  previous?: string;
  next?: string;
} & (
  | { total: number; size: number; hasNext?: never }
  | { total?: never; size?: never; hasNext: boolean }
) &
  (
    | { href: (page: number) => string; onChange?: never }
    | { href?: never; onChange: (page: number) => void }
  );

export function pageRange(page: number, last: number) {
  if (last <= 7) return Array.from({ length: last }, (_, i) => i + 1);
  if (page <= 4) return [1, 2, 3, 4, 5, null, last];
  if (page >= last - 3)
    return [1, null, last - 4, last - 3, last - 2, last - 1, last];
  return [1, null, page - 1, page, page + 1, null, last];
}

export function Pagination(props: Props) {
  const {
    page,
    label = "Phân trang",
    previous = "Trang trước",
    next = "Trang sau",
  } = props;
  const last =
    props.total === undefined
      ? undefined
      : Math.max(1, Math.ceil(props.total / props.size));
  const canNext = last === undefined ? props.hasNext : page < last;
  if (page === 1 && !canNext) return null;
  function control(
    target: number,
    name: string,
    arrow?: "prev" | "next",
    disabled = false,
  ) {
    const active = target === page;
    const attrs = {
      "aria-label": name,
      "aria-current": active ? ("page" as const) : undefined,
      className: "pager-control",
      "data-arrow": arrow,
    };
    const content = arrow ? (
      <svg
        width="18"
        height="18"
        viewBox="0 0 24 24"
        fill="none"
        stroke="currentColor"
        strokeWidth="2"
        strokeLinecap="round"
        strokeLinejoin="round"
        aria-hidden="true"
      >
        <path d={arrow === "prev" ? "m15 6-6 6 6 6" : "m9 6 6 6-6 6"} />
      </svg>
    ) : (
      target
    );
    if (disabled)
      return (
        <button key={arrow} {...attrs} type="button" disabled>
          {content}
        </button>
      );
    if (props.href)
      return (
        <Link
          key={arrow ?? target}
          {...attrs}
          prefetch={false}
          href={props.href(target)}
        >
          {content}
        </Link>
      );
    return (
      <button
        key={arrow ?? target}
        {...attrs}
        type="button"
        onClick={() => {
          if (!active) props.onChange(target);
        }}
      >
        {content}
      </button>
    );
  }
  return (
    <nav className="hub-pager" aria-label={label}>
      <div className="pager-strip">
        {control(page - 1, previous, "prev", page <= 1)}
        {last !== undefined && page <= last && (
          <div className="pager-numbers">
            {pageRange(page, last).map((n, i) =>
              n === null ? (
                <span key={"gap" + i} aria-hidden="true">
                  …
                </span>
              ) : (
                control(n, "Trang " + n)
              ),
            )}
          </div>
        )}
        <span className="pager-summary" aria-live="polite">
          Trang {page}
          {last !== undefined && page <= last && <> / {last}</>}
        </span>
        {control(page + 1, next, "next", !canNext)}
      </div>
    </nav>
  );
}
