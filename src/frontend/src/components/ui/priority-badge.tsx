export function PriorityBadge({ value }: { value?: string | null }) {
  if (!value || !/^P[1-4]$/.test(value)) return value ?? null;
  return (
    <span className="priority-badge" data-priority={value}>
      {value}
    </span>
  );
}

export function PrioritySummary({ text }: { text: string }) {
  return text
    .split(/(\bP[1-4]\b)/)
    .map((part, index) =>
      index % 2 ? <PriorityBadge key={index} value={part} /> : part,
    );
}
