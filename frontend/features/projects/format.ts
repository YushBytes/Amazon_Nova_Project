const absolute = new Intl.DateTimeFormat("en-GB", {
  day: "numeric",
  month: "short",
  year: "numeric",
  hour: "2-digit",
  minute: "2-digit",
});
const relative = new Intl.RelativeTimeFormat("en", { numeric: "auto" });

/** "14 Dec 2026, 09:30" in the viewer's time zone. */
export function formatDateTime(iso: string): string {
  return absolute.format(new Date(iso));
}

/** "3 hours ago", "yesterday", or the date for anything older than a month. */
export function formatRelative(iso: string, now: number = Date.now()): string {
  const seconds = Math.round((new Date(iso).getTime() - now) / 1000);
  const steps: Array<[Intl.RelativeTimeFormatUnit, number]> = [
    ["second", 60],
    ["minute", 60],
    ["hour", 24],
    ["day", 30],
  ];
  let value = seconds;
  for (const [unit, size] of steps) {
    if (Math.abs(value) < size)
      return unit === "second" ? "just now" : relative.format(value, unit);
    value = Math.round(value / size);
  }
  return absolute.format(new Date(iso)).split(",")[0] ?? absolute.format(new Date(iso));
}
