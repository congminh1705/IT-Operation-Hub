// Match the business calendar and datetime-local fields, regardless of runner timezone.
export function nextWorkDate(now = Date.now()) {
  const tomorrow = new Date(now + (24 + 7) * 60 * 60 * 1000);
  return tomorrow.toISOString().slice(0, 10);
}
