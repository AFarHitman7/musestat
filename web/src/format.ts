const number = new Intl.NumberFormat("en-US");

export function n(value: number): string {
  return number.format(Math.round(value || 0));
}

export function hours(seconds: number): string {
  if (!seconds) return "0 h";
  const h = seconds / 3600;
  if (h < 1) return `${Math.round(seconds / 60)} min`;
  if (h < 100) return `${h.toFixed(1)} h`;
  return `${n(h)} h`;
}

export function dateRange(start: string | null, end: string | null, timeZone?: string): string {
  if (!start || !end) return "No plays yet";
  const a = new Date(start);
  const b = new Date(end);
  const sameYear = new Intl.DateTimeFormat("en-GB", { year: "numeric", timeZone }).format(a) === new Intl.DateTimeFormat("en-GB", { year: "numeric", timeZone }).format(b);
  const fmt = new Intl.DateTimeFormat("en-GB", {
    day: "numeric",
    month: "short",
    ...(sameYear ? {} : { year: "numeric" }),
    ...(timeZone ? { timeZone } : {}),
  });
  return `${fmt.format(a)} — ${new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "short", year: "numeric", ...(timeZone ? { timeZone } : {}) }).format(b)}`;
}

export function dayLabel(iso: string): string {
  return new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "short", year: "numeric" }).format(new Date(iso));
}

export function shortDay(iso: string): string {
  return new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "short" }).format(new Date(iso + "T12:00:00"));
}

export function monthLabel(month: string): string {
  return new Intl.DateTimeFormat("en-GB", { month: "short" }).format(new Date(`${month}-02T12:00:00`));
}

export function weekdayLabel(index: number): string {
  return ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"][index] ?? "";
}

export function percent(value: number): string {
  return `${Math.round(value)}%`;
}

export function clock(iso: string | null): string {
  if (!iso) return "never";
  const d = new Date(iso);
  return new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }).format(d);
}

export function isoDay(iso: string): string {
  return iso.slice(0, 10);
}

export function plural(count: number, one: string, many = `${one}s`): string {
  return count === 1 ? one : many;
}
